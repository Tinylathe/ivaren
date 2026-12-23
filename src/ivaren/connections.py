"""Connecting an AI: which accounts are signed in, the sign-in itself, and which one Ivaren uses.

Ivaren never sees a password or a token. ChatGPT sign-in is done by Codex and Claude sign-in by Claude Code, both in
the company's own browser page; those programs keep the login.

In a terminal:  python -m ivaren.connections [chatgpt-account | claude-account]
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import sys
import webbrowser
from typing import Awaitable, Callable

from ivaren.claude.auth import check_login, cli_path, own_key, without_keys
from ivaren.codex.server import CodexError, CodexRefused, CodexServer, codex_cli

log = logging.getLogger(__name__)
CHATGPT, CLAUDE, KEY = "chatgpt-account", "claude-account", "anthropic-key"
NAMES = {CHATGPT: "ChatGPT", CLAUDE: "Claude", KEY: "Anthropic API key"}
PLANS = {"free": "Free", "go": "Go", "plus": "Plus", "pro": "Pro", "prolite": "Pro", "promax": "Pro", "team": "Team",
         "business": "Business", "enterprise": "Enterprise", "edu": "Edu"}
SIGN_IN_SECONDS = 600
NOT_FINISHED = "Sign-in didn't finish. Try again."


def _explain(e: Exception) -> str:
    """Ivaren's own messages only: what Codex says about an account can contain the e-mail address."""
    return "ChatGPT had a problem. Try again." if isinstance(e, CodexRefused) else str(e)


async def claude_sign_in() -> asyncio.subprocess.Process:
    """Claude Code's own sign-in, in its own window: it opens the browser and can ask for a code."""
    cli = cli_path()
    if not cli:
        raise CodexError("Claude Code isn't installed. Run Install-Ivaren.bat again to add it.")
    flags = {"creationflags": 0x10} if sys.platform == "win32" else {}  # CREATE_NEW_CONSOLE
    return await asyncio.create_subprocess_exec(cli, "auth", "login", env=without_keys(dict(os.environ)), **flags)


class Connections:
    def __init__(self, mode: str, server: CodexServer, *, on_use: Callable[[str | None], Awaitable[None]] | None = None,
                 save: Callable[[str], None] | None = None, publish: Callable[..., None] | None = None,
                 open_url: Callable[[str], object] = webbrowser.open, check: Callable = check_login,
                 claude_login: Callable = claude_sign_in) -> None:
        self.mode, self.server = mode, server
        self.on_use, self.save, self.publish = on_use, save, publish or (lambda kind, **d: None)
        self.open_url, self.check, self.claude_login = open_url, check, claude_login
        self.in_use: str | None = None
        self.on_switched: Callable[[], None] | None = None
        self.items = {m: {"status": "checking", "detail": ""} for m in (CHATGPT, CLAUDE)}
        if mode == KEY or own_key():
            self.items[KEY] = {"status": "checking", "detail": ""}
        self._task: asyncio.Task | None = None  # one sign-in, check or switch at a time
        self._connecting = self._closing = False

    # -- what the window shows ------------------------------------------------
    def snapshot(self) -> dict:
        return {"in_use": self.in_use, "busy": bool(self._task and not self._task.done()),
                "items": [{"id": m, "name": NAMES[m], **v} for m, v in self.items.items()]}

    def _set(self, mode: str, status: str, detail: str = "") -> None:
        self.items[mode] = {"status": status, "detail": detail}
        self._changed()

    def _changed(self) -> None:
        self.publish("connections", connections=self.snapshot())

    # -- buttons --------------------------------------------------------------
    def act(self, name: str, value=None) -> bool:
        """Start what a button asks for; the result arrives as a "connections" event."""
        if name == "cancel_connect":
            if self._task and self._connecting:
                self._task.cancel()
            return True
        if self._task and not self._task.done():
            return False
        if name == "check_connections":
            job = self.refresh()
        elif value in self.items and name in ("connect", "use_ai", "disconnect"):
            job = {"connect": self.connect, "use_ai": self.use, "disconnect": self.disconnect}[name](value)
        else:
            return False
        self._task = asyncio.create_task(job)
        self._task.add_done_callback(self._done)
        self._changed()
        return True

    def _done(self, task: asyncio.Task) -> None:
        if not task.cancelled() and task.exception():
            log.error("connection action failed", exc_info=task.exception())
        asyncio.get_running_loop().call_soon(self._changed)  # the buttons work again

    # -- jobs -----------------------------------------------------------------
    def begin(self) -> asyncio.Task:
        """start(), with the buttons off until it is done: the window can already be open."""
        self._task = asyncio.create_task(self.start())
        self._task.add_done_callback(self._done)
        return self._task

    async def start(self) -> None:
        """At launch: check every account, then connect the one the settings name."""
        await self.refresh()
        if self.connected(self.mode):
            await self._switch(self.mode)

    def connected(self, mode: str) -> bool:
        return self.items.get(mode, {}).get("status") == "connected"

    async def refresh(self) -> None:
        await asyncio.gather(*(self._check(m) for m in self.items))
        if self.in_use and not self.connected(self.in_use):  # signed out somewhere else
            await self._switch(None)
        await self._rest_codex()

    async def _check(self, mode: str) -> None:
        if mode == CHATGPT:
            await self._check_chatgpt()
            return
        st = await asyncio.to_thread(self.check, mode)
        if st.ok:
            self._set(mode, "connected", "Your Claude plan" if mode == CLAUDE else "Pay per use")
        elif st.cli_path is None:
            self._set(mode, "missing", "Run Install-Ivaren.bat again to add Claude Code.")
        else:
            self._set(mode, "disconnected", "" if st.auth_method in (None, "none") else st.message)

    async def _check_chatgpt(self) -> None:
        if not codex_cli() and self.server.command is None:
            self._set(CHATGPT, "missing", "Run Install-Ivaren.bat again to add Codex.")
            return
        try:
            account = (await self.server.request("account/read", {"refreshToken": False}))["account"]
        except CodexError as e:
            self._set(CHATGPT, "error", _explain(e))
            return
        if account and account["type"] == "chatgpt":
            plan = PLANS.get(account.get("planType"))
            self._set(CHATGPT, "connected", f"ChatGPT {plan} plan" if plan else "Your ChatGPT plan")
        else:
            self._set(CHATGPT, "disconnected")

    async def _rest_codex(self) -> None:
        """Codex keeps running only while it is the AI in use."""
        if self.in_use != CHATGPT:
            await self.server.close()

    async def connect(self, mode: str) -> bool:
        self._connecting = True
        self._set(mode, "connecting", "Finish signing in, in your browser.")
        problem = ""
        try:
            async with asyncio.timeout(SIGN_IN_SECONDS):
                problem = await (self._sign_in_chatgpt() if mode == CHATGPT else self._sign_in_claude())
        except asyncio.CancelledError:
            self._connecting = False
            if self._closing:
                raise
            await self._check(mode)  # it may have been connected before
            await self._rest_codex()
            raise
        except TimeoutError:
            problem = "That took too long. Try again."
        except (CodexError, OSError) as e:
            problem = _explain(e)
        finally:
            self._connecting = False
        await self._check(mode)
        if self.connected(mode):
            return await self.use(mode)
        if problem and self.items[mode]["status"] == "disconnected":
            self._set(mode, "disconnected", problem)
        await self._rest_codex()
        return False

    async def _sign_in_chatgpt(self) -> str:
        done = asyncio.get_running_loop().create_future()

        def on_notice(method: str, params: dict) -> None:
            if method in ("account/login/completed", "closed") and not done.done():
                done.set_result((method, params))
        self.server.listen(on_notice)
        login, asked = None, False
        try:
            asked = True
            login = await self.server.request("account/login/start", {"type": "chatgpt"})
            url = login.get("authUrl", "")
            if not url.startswith("https://"):
                raise CodexError("Codex didn't give a sign-in page.")
            if await asyncio.to_thread(self.open_url, url) is False:
                return "Your browser didn't open. Choose a default browser in Windows, then try again."
            method, params = await done
            if method == "closed":
                return "Codex stopped. Try again."
            login, asked = None, False
            return "" if params.get("success") else NOT_FINISHED
        finally:
            self.server.unlisten(on_notice)
            if asked and (not login or self._closing):  # a sign-in we can't cancel by name
                await self.server.close()
            elif login and self.server.running:
                with contextlib.suppress(CodexError):
                    await self.server.request("account/login/cancel", {"loginId": login["loginId"]}, timeout=5)

    async def _sign_in_claude(self) -> str:
        proc = await self.claude_login()
        try:
            await proc.wait()
        finally:
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
        return "" if proc.returncode == 0 else NOT_FINISHED

    async def use(self, mode: str) -> bool:
        if not self.connected(mode):
            return False
        if mode != self.in_use:
            await self._switch(mode)
        self.mode = mode
        if self.save:
            try:
                self.save(mode)
            except (OSError, ValueError) as e:  # it works now, but won't be remembered
                log.warning("could not save the choice: %s", e)
        return True

    async def _switch(self, mode: str | None) -> None:
        self.in_use = mode
        if self.on_use:
            await self.on_use(mode)
        self._changed()
        if self.on_switched:
            self.on_switched()

    async def disconnect(self, mode: str) -> bool:
        """Signs Ivaren out of ChatGPT. Claude Code's login is shared with other programs, so Ivaren leaves it."""
        if mode != CHATGPT:
            return False
        if self.in_use == CHATGPT:
            await self._switch(None)
        try:
            await self.server.request("account/logout")
        except CodexError as e:
            self._set(CHATGPT, "error", _explain(e))
            return False
        await self._check_chatgpt()
        await self._rest_codex()
        return True

    async def close(self) -> None:
        self._closing = True
        if self._task and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        await self.server.close()


async def _cli(mode: str | None) -> int:
    c = Connections(mode or CLAUDE, CodexServer())
    try:
        await c.refresh()
        if mode and not c.connected(mode):
            print("   Your browser opens: sign in there, then come back here.", flush=True)
            await c.connect(mode)
        for m, item in c.items.items():
            print(f"   {NAMES[m]}: {item['status']}{' - ' + item['detail'] if item['detail'] else ''}")
        return 0 if not mode or c.connected(mode) else 1
    finally:
        await c.close()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] not in (CHATGPT, CLAUDE):
        raise SystemExit(__doc__)
    raise SystemExit(asyncio.run(_cli(sys.argv[1] if len(sys.argv) > 1 else None)))
