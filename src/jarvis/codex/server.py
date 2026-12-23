"""One `codex app-server` process: JSON-RPC over stdio (the interface OpenAI ships for apps that build on Codex).

Codex gets a home folder of its own, so it never loads the user's Codex plugins, MCP servers or instructions,
and signing out here doesn't sign out Codex elsewhere. Its built-in tools are switched off: Ivaren offers its own
tools instead (codex/tools.py), and each call passes Ivaren's safety policy.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import shutil
import sys
from collections import deque
from pathlib import Path
from typing import Any, Awaitable, Callable

from jarvis import __version__
from jarvis.claude.auth import without_keys
from jarvis.config import kept

log = logging.getLogger(__name__)
LINE_LIMIT = 64 * 1024 * 1024  # one message can carry a screenshot

OFF = ("shell_tool", "unified_exec", "apps", "plugins", "remote_plugin", "hooks", "browser_use",
       "browser_use_external", "in_app_browser", "computer_use", "image_generation", "goals", "tool_suggest",
       "view_image", "sleep_tool", "memories", "skill_mcp_dependency_install", "workspace_dependencies",
       "shell_snapshot")
CONFIG = """# Written by Ivaren at every start; changes here are lost.
approval_policy = "never"
sandbox_mode = "read-only"
web_search = "live"
project_doc_max_bytes = 0
include_permissions_instructions = false

[analytics]
enabled = false

[history]
persistence = "none"

[agents]
enabled = false

[skills]
include_instructions = false

[skills.bundled]
enabled = false

[features]
""" + "".join(f"{name} = false\n" for name in OFF)


class CodexError(RuntimeError):
    pass


class CodexRefused(CodexError):
    """Codex answered with an error. Its text may name the account, so it isn't shown for sign-in problems."""


def codex_cli() -> str | None:
    """The copy installed with Ivaren (a pinned version), else `codex` on PATH."""
    try:
        from codex_cli_bin import bundled_codex_path
        return str(bundled_codex_path())
    except (ImportError, FileNotFoundError):
        return shutil.which("codex")


def codex_home() -> Path:
    # Not AppData: Python from the Microsoft Store gets a private copy of it, which Codex doesn't see.
    return kept(Path.home() / ".ivaren" / "codex", Path.home() / ".jarvis" / "codex")


def codex_env(home: Path) -> dict[str, str]:
    """No API key reaches Codex, so it can only use the ChatGPT plan."""
    return {**without_keys(dict(os.environ)), "CODEX_HOME": str(home)}


class CodexServer:
    def __init__(self, command: list[str] | None = None, home: Path | None = None, config: str = CONFIG) -> None:
        self.command = command
        self.home = home or codex_home()
        self.config = config
        self.on_tool_call: Callable[[dict], Awaitable[dict]] | None = None
        self._listeners: list[Callable[[str, dict], None]] = []
        self._proc: asyncio.subprocess.Process | None = None
        self._tasks: set[asyncio.Task] = set()
        self._tools: dict[str, set[asyncio.Task]] = {}  # thread id -> running tool calls
        self._turns: dict[str, str | None] = {}  # threads whose tools may run -> turn id (None: not known yet)
        self._over: deque[str] = deque(maxlen=200)  # turns that ended or were stopped
        self._pending: dict[int, asyncio.Future] = {}
        self._n = 0
        self._verified = False  # no tool call is accepted before the restrictions are confirmed
        self._lock = asyncio.Lock()

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    def listen(self, fn: Callable[[str, dict], None]) -> None:
        self._listeners.append(fn)

    def unlisten(self, fn) -> None:
        if fn in self._listeners:
            self._listeners.remove(fn)

    async def start(self) -> None:
        async with self._lock:
            if self.running:
                return
            command = self.command
            if command is None:
                cli = codex_cli()
                if not cli:
                    raise CodexError("Codex isn't installed. Run Install-Ivaren.bat again to add it.")
                command = [cli, "app-server"]
            self.home.mkdir(parents=True, exist_ok=True)
            (self.home / "config.toml").write_text(self.config, encoding="utf-8")
            flags = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # no console window
            try:
                self._proc = await asyncio.create_subprocess_exec(
                    *command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL, limit=LINE_LIMIT, env=codex_env(self.home), cwd=str(self.home),
                    **flags)
            except OSError as e:
                raise CodexError(f"Codex couldn't start ({e}).") from e
            try:
                self._spawn(self._read(self._proc))
                await self._call("initialize", {
                    "clientInfo": {"name": "ivaren", "title": "Ivaren", "version": __version__},
                    "capabilities": {"experimentalApi": True, "requestAttestation": False}}, 30)
                await self._send({"method": "initialized"})
                await self._verify()
                self._verified = True
            except BaseException:  # also when cancelled: a Codex that wasn't checked must not stay around
                await self._stop()
                raise

    async def _verify(self) -> None:
        """Never use a Codex that didn't load the restrictions above (wrong folder, renamed setting...)."""
        loaded = (await self._call("config/read", {}, 30))["config"]
        features = loaded.get("features") or {}
        still_on = [f for f in ("shell_tool", "unified_exec", "apps", "plugins", "hooks") if features.get(f) is not False]
        if still_on or loaded.get("sandbox_mode") != "read-only" or loaded.get("approval_policy") != "never":
            log.error("codex ignored its restrictions (%s); not using it", ", ".join(still_on) or "sandbox")
            raise CodexError("Codex didn't accept Ivaren's safety settings, so it wasn't started.")

    async def request(self, method: str, params: dict | None = None, timeout: float = 60) -> Any:
        await self.start()
        return await self._call(method, params or {}, timeout)

    def open_turn(self, thread_id: str, turn_id: str | None = None) -> None:
        """Tool calls of this thread are accepted from now on."""
        self._turns[thread_id] = turn_id

    def end_turn(self, thread_id: str, turn_id: str | None) -> None:
        """A call that arrives late must not act: the user may have pressed Stop."""
        self._turns.pop(thread_id, None)
        if turn_id:
            self._over.append(turn_id)

    def cancel_tools(self, thread_id: str) -> None:
        for t in self._tools.get(thread_id, ()):
            t.cancel()

    async def close(self) -> None:
        async with self._lock:
            await self._stop()

    async def _stop(self) -> None:
        self._verified = False
        self._turns.clear()
        proc, self._proc = self._proc, None
        if proc and proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
        for t in list(self._tasks):
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    # -- internals ----------------------------------------------------------
    def _spawn(self, coro) -> asyncio.Task:
        t = asyncio.create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)
        return t

    async def _call(self, method: str, params: dict, timeout: float) -> Any:
        self._n += 1
        n, fut = self._n, asyncio.get_running_loop().create_future()
        self._pending[n] = fut
        try:
            await self._send({"id": n, "method": method, "params": params})
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            raise CodexError(f"Codex didn't answer ({method}).") from None
        finally:
            self._pending.pop(n, None)

    async def _send(self, message: dict) -> None:
        if not self.running:
            raise CodexError("Codex stopped.")
        try:
            self._proc.stdin.write((json.dumps(message) + "\n").encode())
            await self._proc.stdin.drain()
        except (ConnectionError, OSError) as e:
            raise CodexError("Codex stopped.") from e

    async def _read(self, proc) -> None:
        try:
            while line := await proc.stdout.readline():
                try:
                    m = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if "method" in m and "id" in m:
                    self._on_request(m)
                elif "method" in m:
                    self._notify(m["method"], m.get("params") or {})
                elif (fut := self._pending.get(m.get("id"))) and not fut.done():
                    if "error" in m:
                        fut.set_exception(CodexRefused(str(m["error"].get("message", "unknown error"))))
                    else:
                        fut.set_result(m.get("result"))
        except ValueError as e:  # a line over LINE_LIMIT
            log.warning("codex sent an oversized message: %s", e)
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
        finally:
            if self._proc in (proc, None):  # the next request may start a new one
                self._proc, self._verified = None, False
                for fut in self._pending.values():
                    if not fut.done():
                        fut.set_exception(CodexError("Codex stopped."))
                self._notify("closed", {})

    def _notify(self, method: str, params: dict) -> None:
        for fn in list(self._listeners):
            try:
                fn(method, params)
            except Exception:
                log.exception("codex listener failed")

    def _on_request(self, m: dict) -> None:
        if m["method"] == "item/tool/call" and self.on_tool_call and self._verified:
            thread, turn = m["params"].get("threadId", ""), m["params"].get("turnId")
            if thread not in self._turns or turn in self._over or self._turns[thread] not in (None, turn):
                log.warning("refused a tool call of a turn that is over")
                self._spawn(self._reply({"id": m["id"], "result": {"success": False, "contentItems": [
                    {"type": "inputText", "text": "The user stopped this request. Don't do anything more."}]}}))
                return
            t = self._spawn(self._tool(m))
            running = self._tools.setdefault(thread, set())
            running.add(t)

            def done(t, thread=thread, running=running):
                running.discard(t)
                if not running and self._tools.get(thread) is running:
                    del self._tools[thread]
            t.add_done_callback(done)
            return
        # Anything else Codex asks for (run a command, change a file, more permissions) is refused.
        log.warning("refused codex request: %s", m["method"])
        self._spawn(self._reply({"id": m["id"], "error": {"code": -32000, "message": "Not permitted by Ivaren."}}))

    async def _tool(self, m: dict) -> None:
        def out(text: str) -> dict:
            return {"contentItems": [{"type": "inputText", "text": text}], "success": False}
        try:
            result = await self.on_tool_call(m["params"])
        except asyncio.CancelledError:
            result = out("Cancelled.")
        except Exception as e:
            log.exception("tool call failed")
            result = out(f"That failed: {type(e).__name__}: {e}")
        await self._reply({"id": m["id"], "result": result})

    async def _reply(self, message: dict) -> None:
        with contextlib.suppress(CodexError):
            await self._send(message)
