"""The AI behind Jarvis: builds the Claude or the ChatGPT (Codex) engine and switches between them while running."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, AsyncIterator, Awaitable, Callable

from jarvis.claude.prompts import build_system_prompt
from jarvis.claude.router import Router, make_router_ask
from jarvis.claude.runner import ClaudeResponder, ClaudeRunner, ClientPool, make_ask, make_options
from jarvis.claude.usage import UsageTracker
from jarvis.config import PROJECT_ROOT, AuthCfg
from jarvis.memory.summarize import SUMMARY_SYSTEM_PROMPT
from jarvis.reqlog import make_turn_logger

log = logging.getLogger(__name__)
NOT_CONNECTED = "I'm not connected to an AI yet. Open my window and choose ChatGPT or Claude under Connections."


@dataclass
class Engine:
    mode: str
    responder: ClaudeResponder
    pools: list
    summary_ask: Callable[[str], Awaitable[str]]
    usage: UsageTracker
    active: int = 0  # running requests; a replaced engine closes when the last one ends
    retired: bool = False

    async def warm_up(self) -> None:
        await asyncio.gather(*(p.warm_up() for p in self.pools))

    async def close(self) -> None:
        await self.responder.close()
        await asyncio.gather(*(p.close() for p in self.pools), return_exceptions=True)


@dataclass
class Shared:
    """What both engines use: Jarvis's tools, the safety hook, the memory notes."""
    cfg: Any
    bus: Any
    vault: Any
    jarvis_tools: list
    hook: Callable
    claude_options: dict = field(default_factory=dict)


def _finish(shared: Shared, cfg, mode, runner, pool, pools, router, ask, usage) -> Engine:
    def on_rate_limit(info):
        usage.update_from_event(info)
        shared.bus.publish("usage", windows={k: vars(w) for k, w in usage.snapshot().items()})
    runner.on_rate_limit = on_rate_limit
    responder = ClaudeResponder(cfg, runner, pool, route=router.route)
    responder.router, responder.usage = router, usage
    responder.cap = lambda tier: usage.apply_cap(tier, cfg.claude.cap_at_5h_utilization)
    responder.on_turn_done = make_turn_logger(cfg.paths.logs / "requests.jsonl", router, shared.bus.publish)
    return Engine(mode, responder, pools, ask, usage)


def build_claude(shared: Shared, mode: str) -> Engine:
    cfg = replace(shared.cfg, auth=AuthCfg(mode))
    # Keep the time-sensitive router warm. Start only the response tier it actually chooses.
    pool = ClientPool(lambda tier, resume=None: make_options(
        cfg, tier, resume=resume, system_prompt=build_system_prompt(shared.vault.about_me()), **shared.claude_options))
    router_ask, router_pool = make_router_ask(cfg, ClaudeRunner, ClientPool, make_options)
    ask, summary_pool = make_ask(cfg, cfg.tier("simple"), SUMMARY_SYSTEM_PROMPT)
    return _finish(shared, cfg, mode, ClaudeRunner(), pool, [pool, router_pool, summary_pool], Router(cfg, router_ask),
                   ask, UsageTracker(cfg.paths.data / "usage.json"))


def build_codex(shared: Shared, server) -> Engine:
    from jarvis.claude.auth import without_keys
    from jarvis.codex.engine import CodexPool, CodexRunner, make_codex_ask, rate_infos
    from jarvis.codex.tools import TOOLS_PROMPT, ToolBridge, make_pc_tools, readable
    cfg = replace(shared.cfg, auth=AuthCfg("chatgpt-account"),
                  claude=replace(shared.cfg.claude, tiers=shared.cfg.codex_tiers or shared.cfg.claude.tiers))
    home = Path.home()

    def env() -> dict:  # the shell never sees a key
        return without_keys(dict(os.environ))
    bridge = ToolBridge(make_pc_tools(cwd=cfg.paths.workspace, home=home, allowed=readable(cfg, home), env=env),
                        shared.jarvis_tools, shared.hook)
    on_tool_call = server.on_tool_call = bridge.call
    pool = CodexPool(server, cfg, lambda: build_system_prompt(shared.vault.about_me(), TOOLS_PROMPT), bridge.specs())
    ask, summary_pool = make_codex_ask(server, cfg, cfg.tier("simple"), SUMMARY_SYSTEM_PROMPT)
    runner = CodexRunner()
    # A router call would use up a message of the plan for every request, so there is none.
    engine = _finish(shared, cfg, "chatgpt-account", runner, pool, [pool, summary_pool], Router(cfg, None), ask,
                     UsageTracker(cfg.paths.data / "usage-codex.json"))

    def on_notice(method: str, params: dict) -> None:
        if method == "account/rateLimits/updated":
            for info in rate_infos(params.get("rateLimits")):
                runner.on_rate_limit(info)
    server.listen(on_notice)
    warm, close = engine.warm_up, engine.close

    async def warm_up():
        await warm()
        with contextlib.suppress(Exception):
            on_notice("account/rateLimits/updated", await server.request("account/rateLimits/read"))

    async def close_all():
        server.unlisten(on_notice)
        await close()
        if server.on_tool_call is on_tool_call:  # not taken over by a newer engine: nobody needs Codex any more
            server.on_tool_call = None
            await server.close()
    engine.warm_up, engine.close = warm_up, close_all
    return engine


class EngineSwitch:
    """The assistant's responder. It passes each request to the connected engine, which can change at any time."""

    def __init__(self, build: Callable[[str], Engine]) -> None:
        self._build = build
        self.engine: Engine | None = None
        self._modes: dict[str, list[str]] = {}  # conversation id -> the AIs that saw it, latest last
        self._closing: set[asyncio.Task] = set()

    async def use(self, mode: str | None) -> None:
        new = self._build(mode) if mode else None
        old, self.engine = self.engine, new
        if old:
            old.retired = True
            if not old.active:
                self._close(old)
        if new:
            await new.warm_up()

    def _close(self, engine: Engine) -> None:
        t = asyncio.create_task(engine.close())
        self._closing.add(t)
        t.add_done_callback(self._closing.discard)

    async def respond(self, text: str, conv) -> AsyncIterator[str]:
        e = self.engine
        if e is None:
            yield NOT_CONNECTED
            return
        modes = self._modes.setdefault(conv.id, [])
        if modes and modes[-1] != e.mode:  # the other AI holds this conversation: start afresh
            conv.session_id = None
        if modes[-1:] != [e.mode]:
            modes.append(e.mode)
        e.active += 1
        try:
            async with contextlib.aclosing(e.responder.respond(text, conv)) as deltas:
                async for d in deltas:
                    yield d
        finally:
            e.active -= 1
            if e.retired and not e.active:
                self._close(e)

    def on_first_audio(self) -> None:
        if self.engine:
            self.engine.responder.on_first_audio()

    def on_turn_end(self) -> None:
        if self.engine:
            self.engine.responder.on_turn_end()

    async def end(self, conv) -> None:
        self._modes.pop(conv.id, None)
        if self.engine:
            await self.engine.responder.end(conv)

    def summary_ask(self, conv) -> Callable[[str], Awaitable[str]]:
        """Who may summarize this conversation: only the AI it was held with, never the one switched to."""
        if self.engine and self._modes.get(conv.id) == [self.engine.mode]:
            return self.engine.summary_ask

        async def nobody(text: str) -> str:
            raise RuntimeError("this conversation belongs to another AI; filing it without a summary")
        return nobody

    def snapshot(self) -> dict:  # the dashboard's usage panel
        return self.engine.usage.snapshot() if self.engine else {}

    async def close(self) -> None:
        if self.engine:
            self._close(self.engine)
            self.engine = None
        if self._closing:
            await asyncio.wait(list(self._closing), timeout=15)


def build_hook(cfg, bus, confirmer: Callable, active: Callable[[], bool] | None = None):
    from jarvis.tools.hook import make_pre_tool_use_hook
    return make_pre_tool_use_hook(confirmer, home=Path.home(), cwd=cfg.paths.workspace, project=PROJECT_ROOT,
                                  publish=bus.publish, protect=cfg.protect, active=active)
