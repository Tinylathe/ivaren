"""Sign-in checks for Ivaren's AI.

Three modes ([auth] mode in config.toml):
- "claude-account" (default): the local Claude Code subscription login; any API key in the environment is removed,
  so it can never silently bill the API.
- "anthropic-key": an Anthropic API key, read only from IVAREN_ANTHROPIC_API_KEY (a deliberate opt-in).
- "chatgpt-account": a ChatGPT plan through Codex, see connections.py and codex/server.py.

We ask the CLI (`claude auth status`) and read only `loggedIn` / `authMethod` / `loginExpiresAt`.
Credential files are never opened.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import Callable, Mapping, MutableMapping

BLOCKED_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX")


@dataclass(frozen=True)
class LoginStatus:
    ok: bool
    cli_path: str | None
    auth_method: str | None
    message: str
    expires: str | None = None


def scrub_env(env: MutableMapping[str, str]) -> list[str]:
    """Remove API-key style variables in place. Returns the removed NAMES (never values)."""
    removed = [k for k in list(env) if k.upper() in BLOCKED_ENV]
    for k in removed:
        del env[k]
    return removed


MODES = ("claude-account", "anthropic-key", "chatgpt-account")
KEY_VAR = "IVAREN_ANTHROPIC_API_KEY"
OLD_KEY_VAR = "JARVIS_ANTHROPIC_API_KEY"  # its name until 0.3.1, still read


# Other sign-ins and keys. A program gets only its own.
OTHER_KEYS = (KEY_VAR, OLD_KEY_VAR, "GROQ_API_KEY", "OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN")


def own_key(env: Mapping[str, str] = os.environ) -> str:
    """The Anthropic key the user gave this app, if any."""
    return env.get(KEY_VAR) or env.get(OLD_KEY_VAR) or ""


def without_keys(env: MutableMapping[str, str]) -> dict[str, str]:
    """For programs that need none of Ivaren's keys: the shell, Codex, sign-in windows."""
    scrub_env(env)
    mine = {*OTHER_KEYS, "CLAUDE_CODE_OAUTH_TOKEN"}
    return {k: v for k, v in env.items() if k.upper() not in mine}


def sdk_env(mode: str = "claude-account") -> dict[str, str]:
    env = dict(os.environ)
    scrub_env(env)
    key = own_key(env)
    for k in [k for k in env if k.upper() in OTHER_KEYS]:
        env[k] = ""  # blank, not removed: the Agent SDK adds these values on top of Ivaren's own environment
    if mode == "anthropic-key" and key:
        env["ANTHROPIC_API_KEY"] = key
    return env


def cli_path() -> str | None:
    """`claude` on PATH, else the copy bundled with the Claude Agent SDK (no separate install needed)."""
    found = shutil.which("claude")
    if found:
        return found
    try:
        import claude_agent_sdk
        from pathlib import Path
        p = Path(claude_agent_sdk.__file__).parent / "_bundled" / ("claude.exe" if os.name == "nt" else "claude")
        return str(p) if p.exists() else None
    except ImportError:
        return None


def check_login(mode: str = "claude-account", run: Callable = subprocess.run) -> LoginStatus:
    if mode == "claude-account":
        return check_claude_login(run)
    if mode == "anthropic-key":
        key = own_key()
        if not key.startswith("sk-ant-"):
            return LoginStatus(False, cli_path(), "api-key",
                               f"No Anthropic API key found. Set the {KEY_VAR} environment variable "
                               "(run Install-Ivaren.bat again to enter it).")
        return LoginStatus(True, cli_path(), "api-key", "Using your Anthropic API key (pay-per-use).")
    if mode == "chatgpt-account":  # whether someone is signed in is known only once Codex runs
        from jarvis.codex.server import codex_cli
        cli = codex_cli()
        return LoginStatus(bool(cli), cli, "chatgpt", "Using your ChatGPT plan." if cli else
                           "Codex isn't installed. Run Install-Ivaren.bat again to add it.")
    return LoginStatus(False, None, None, f"Unknown sign-in mode '{mode}'. Use one of: {', '.join(MODES)}.")


def check_claude_login(run: Callable = subprocess.run) -> LoginStatus:
    cli = cli_path()
    if not cli:
        return LoginStatus(False, None, None,
                           "Claude Code is not installed (no 'claude' on PATH). Install it, then run: claude auth login")
    try:
        r = run([cli, "auth", "status"], capture_output=True, text=True, timeout=30, env=sdk_env())
        data = json.loads(r.stdout or "{}")
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as e:
        return LoginStatus(False, cli, None, f"Could not read 'claude auth status' ({type(e).__name__}).")
    method = data.get("authMethod")
    if r.returncode != 0 or not data.get("loggedIn", True) or method in (None, "none"):
        return LoginStatus(False, cli, method, "Claude Code is not logged in. Run: claude auth login")
    if method != "claude.ai":
        return LoginStatus(False, cli, method,
                           f"Claude Code is using '{method}' instead of your claude.ai subscription login. "
                           "Ivaren refuses to run on API billing. Run: claude auth login")
    return LoginStatus(True, cli, method, "Logged in with your Claude subscription.", data.get("loginExpiresAt"))
