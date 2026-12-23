"""Ivaren's tools for Codex, as app-server "dynamic tools".

Claude brings its own file and shell tools; Codex's are switched off, so the same set is provided here. Every call
goes through the same PreToolUse hook as Claude's (block / spoken confirm / allow) before anything runs.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import fnmatch
import logging
import os
import re
import sys
import time
from pathlib import Path
from typing import Awaitable, Callable

from claude_agent_sdk import SdkMcpTool, tool

from jarvis.tools.policy import classify_tool_call, normalize_path

log = logging.getLogger(__name__)
MAX_CHARS = 30_000
MAX_FILE = 5_000_000
SEARCH_SECONDS = 20
SHELL_SECONDS = 120
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "appdata", "$recycle.bin"}
_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}


def _text(s: str) -> dict:
    return {"content": [{"type": "text", "text": s if len(s) <= MAX_CHARS else s[:MAX_CHARS] + "\n[cut: too long]"}]}


def _schema(required: list[str], **props: str) -> dict:
    return {"type": "object", "required": required,
            "properties": {k: {"type": v} for k, v in props.items()}}


def _walk(root: Path, allowed: Callable[[Path], bool], deadline: float):
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and allowed(Path(folder) / d)]
        for name in files:
            if time.monotonic() > deadline:
                return
            p = Path(folder) / name
            if allowed(p):
                yield p


def _matches(p: Path, root: Path, pattern: str) -> bool:
    rel = p.relative_to(root).as_posix().lower()
    pattern = pattern.replace("\\", "/").lower()
    if "/" not in pattern:
        return fnmatch.fnmatch(p.name.lower(), pattern)
    return fnmatch.fnmatch(rel, pattern) or (pattern.startswith("**/") and fnmatch.fnmatch(rel, pattern[3:]))


async def run_powershell(command: str, cwd: Path, env: dict[str, str], timeout: float = SHELL_SECONDS) -> str:
    script = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; " + command
    flags = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    p = await asyncio.create_subprocess_exec(
        "powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand",
        base64.b64encode(script.encode("utf-16-le")).decode(), cwd=str(cwd), env=env,
        stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, **flags)
    try:
        out, _ = await asyncio.wait_for(p.communicate(), timeout)
    except (asyncio.TimeoutError, asyncio.CancelledError) as e:
        killer = await asyncio.create_subprocess_exec(  # the command's own children too
            "taskkill", "/PID", str(p.pid), "/T", "/F", stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL, **flags)
        await killer.wait()
        if isinstance(e, asyncio.CancelledError):
            raise
        return f"Stopped after {timeout:.0f} seconds."
    text = out.decode("utf-8", "replace").strip()
    return (text or "(no output)") + (f"\n[exit code {p.returncode}]" if p.returncode else "")


def make_pc_tools(*, cwd: Path, home: Path, allowed: Callable[[Path], bool], env: Callable[[], dict]) -> list[SdkMcpTool]:
    """PowerShell, Read, Write, Edit, Glob, Grep. The names and arguments are the ones the safety policy knows."""
    def path(raw) -> Path:
        p = normalize_path(str(raw or "."), cwd, home)
        if p is None:
            raise ValueError("that path can't be used")
        return p

    def load(p: Path) -> str:
        if p.stat().st_size > MAX_FILE:
            raise ValueError("that file is too big to read")
        data = p.read_bytes()
        if b"\0" in data[:4096]:
            raise ValueError("that isn't a text file")
        return data.decode("utf-8-sig", "replace")

    @tool("PowerShell", "Run a Windows PowerShell command. Each call starts a new shell in the Ivaren workspace "
          "folder. Deleting, installing, sending and running programs need the user's spoken yes.",
          _schema(["command"], command="string"))
    async def _ps(a):
        return _text(await run_powershell(str(a["command"]), cwd, env()))

    @tool("Read", "Read a text file. Optional: offset (first line, from 1) and limit (number of lines).",
          _schema(["file_path"], file_path="string", offset="integer", limit="integer"))
    async def _read(a):
        lines = (await asyncio.to_thread(load, path(a["file_path"]))).splitlines()
        first = max(1, int(a.get("offset") or 1))
        part = lines[first - 1:first - 1 + int(a.get("limit") or 2000)]
        return _text("\n".join(part) + (f"\n[lines {first}-{first + len(part) - 1} of {len(lines)}]"
                                        if len(part) < len(lines) else ""))

    @tool("Write", "Create a text file or replace it completely.",
          _schema(["file_path", "content"], file_path="string", content="string"))
    async def _write(a):
        p = path(a["file_path"])
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(str(a["content"]), encoding="utf-8", newline="")
        return _text(f"Wrote {p}.")

    @tool("Edit", "Replace old_string with new_string in a text file. old_string must appear exactly once, "
          "unless replace_all is true.",
          _schema(["file_path", "old_string", "new_string"], file_path="string", old_string="string",
                  new_string="string", replace_all="boolean"))
    async def _edit(a):
        p, old = path(a["file_path"]), str(a["old_string"])
        data = p.read_bytes().decode("utf-8")  # strict: never damage a file that isn't UTF-8
        n = data.count(old) if old else 0
        if n == 0 or (n > 1 and not a.get("replace_all")):
            return _text(f"Nothing changed: old_string appears {n} times.")
        p.write_bytes(data.replace(old, str(a["new_string"])).encode("utf-8"))
        return _text(f"Changed {p}.")

    @tool("Glob", "Find files by name below a folder, newest first. pattern: for example *.pdf or **/notes/*.md. "
          "path: the folder (default: the Ivaren workspace).", _schema(["pattern"], pattern="string", path="string"))
    async def _glob(a):
        root, pattern = path(a.get("path")), str(a["pattern"])
        if re.match(r"^([A-Za-z]:|~|[\\/])", pattern):
            return _text("Put the folder in path and only the name pattern in pattern.")

        def find():
            end = time.monotonic() + SEARCH_SECONDS
            hits = []
            for p in _walk(root, allowed, end):
                if _matches(p, root, pattern):
                    with contextlib.suppress(OSError):
                        hits.append((p.stat().st_mtime, str(p)))
            return [p for _, p in sorted(hits, reverse=True)[:200]]
        return _text("\n".join(await asyncio.to_thread(find)) or "Nothing found.")

    @tool("Grep", "Search text files below a folder with a regular expression (case-insensitive). "
          "path: the folder or file (default: the Ivaren workspace). glob: only files with this name pattern.",
          _schema(["pattern"], pattern="string", path="string", glob="string"))
    async def _grep(a):
        root, rx, names = path(a.get("path")), re.compile(str(a["pattern"]), re.I), a.get("glob")

        def find():
            end, hits = time.monotonic() + SEARCH_SECONDS, []
            for p in ([root] if root.is_file() else _walk(root, allowed, end)):
                if names and not _matches(p, root if root.is_dir() else root.parent, str(names)):
                    continue
                with contextlib.suppress(OSError, ValueError):
                    for n, line in enumerate(load(p).splitlines(), 1):
                        if rx.search(line):
                            hits.append(f"{p}:{n}: {line.strip()[:300]}")
                            if len(hits) >= 200:
                                return hits
            return hits
        return _text("\n".join(await asyncio.to_thread(find)) or "Nothing found.")

    return [_ps, _read, _write, _edit, _glob, _grep]


def json_schema(schema) -> dict:
    """{"name": str} (the Agent SDK's shorthand) or a JSON schema -> JSON schema."""
    if isinstance(schema.get("type"), str) and "properties" in schema or schema.get("type") == "object":
        return schema
    return {"type": "object", "required": list(schema),
            "properties": {k: {"type": _TYPES.get(t, "string")} for k, t in schema.items()}}


# In Codex's "code mode" a tool result reaches the model's script as one string: the picture, a line break, the text.
PICTURE_HINT = (' From a script, show the picture like this: const s = await tools.screen_look({}); '
                'const i = s.indexOf("\\n"); image(s.slice(0, i)); text(s.slice(i + 1));')


TOOLS_PROMPT = """Your tools act on the user's real PC: PowerShell, Read, Write, Edit, Glob and Grep work in the user's folders, and the others control apps, the screen and memory. Ivaren checks every call itself and asks the user out loud when it must, so just call the tool that fits; if a call is refused, say so briefly. There is no other way to run commands or change files."""


class ToolBridge:
    def __init__(self, pc_tools: list[SdkMcpTool], jarvis_tools: list[SdkMcpTool],
                 hook: Callable[..., Awaitable[dict]]) -> None:
        self.hook = hook
        self._tools = {t.name: (t.name, t) for t in pc_tools}
        self._tools.update({t.name: (f"mcp__jarvis__{t.name}", t) for t in jarvis_tools})

    def specs(self) -> list[dict]:
        return [{"type": "function", "name": t.name, "inputSchema": json_schema(t.input_schema),
                 "description": t.description + (PICTURE_HINT if t.name == "screen_look" else "")}
                for _, t in self._tools.values()]

    async def call(self, params: dict) -> dict:
        def out(text: str, ok: bool) -> dict:
            return {"contentItems": [{"type": "inputText", "text": text}], "success": ok}
        known = self._tools.get(params.get("tool", ""))
        if not known or params.get("namespace"):
            return out(f"There is no tool called {params.get('tool')}.", False)
        policy_name, t = known
        args = params.get("arguments")
        args = args if isinstance(args, dict) else {}
        if t.name in ("Glob", "Grep"):
            args = {"path": ".", **{k: v for k, v in args.items() if v is not None}}  # the policy judges the real folder
        missing = [k for k in json_schema(t.input_schema).get("required", []) if args.get(k) is None]
        if t.name in ("PowerShell", "Read", "Write", "Edit", "Glob", "Grep") and missing:
            return out(f"Missing: {', '.join(missing)}.", False)
        verdict = (await self.hook({"tool_name": policy_name, "tool_input": args}, params.get("callId"), None)
                   )["hookSpecificOutput"]
        if verdict["permissionDecision"] != "allow":
            return out(verdict["permissionDecisionReason"], False)
        try:
            result = await t.handler(args)
        except (OSError, ValueError, KeyError, TypeError, re.error) as e:
            return out(f"That failed: {e}", False)
        items = []
        for c in result.get("content", []):
            if c["type"] == "image":
                items.append({"type": "inputImage", "imageUrl": f"data:{c['mimeType']};base64,{c['data']}"})
            else:
                items.append({"type": "inputText", "text": c.get("text", "")})
        return {"contentItems": items, "success": True}


def readable(cfg, home: Path) -> Callable[[Path], bool]:
    """May a search look at this path? The same answer the policy gives for reading it."""
    from jarvis.config import PROJECT_ROOT
    return lambda p: classify_tool_call("Read", {"file_path": str(p)}, home=home, cwd=cfg.paths.workspace,
                                        project=PROJECT_ROOT, protect=cfg.protect).action == "allow"
