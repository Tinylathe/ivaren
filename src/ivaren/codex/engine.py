"""Codex turns for the shared responder: one app-server thread per conversation, streamed text, plan limits."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from dataclasses import dataclass
from typing import Any, AsyncIterator, Callable

from ivaren.claude.runner import MISSING_SESSION, TurnResult
from ivaren.codex.server import CodexError, CodexServer
from ivaren.config import Tier

log = logging.getLogger(__name__)
LIMIT_ERRORS = ("usageLimitExceeded", "rateLimitExceeded")


@dataclass(frozen=True)
class RateInfo:
    """The same fields as the Agent SDK's rate-limit info, so the usage panel treats both alike."""
    rate_limit_type: str
    utilization: float
    resets_at: int | None
    status: str = "allowed"
    label: str | None = None


def rate_infos(snapshot: dict | None) -> list[RateInfo]:
    """Free and paid plans have different windows; the length says which gauge each one belongs to."""
    out = []
    for key in ("primary", "secondary"):
        w = (snapshot or {}).get(key)
        if not w or w.get("usedPercent") is None:
            continue
        minutes = w.get("windowDurationMins") or (300 if key == "primary" else 10080)
        kind = "five_hour" if minutes <= 1440 else "seven_day"
        label = (f"{round(minutes / 60)}-hour" if minutes <= 1440 else
                 "Weekly" if minutes <= 10080 else "Monthly" if minutes >= 40000 else f"{round(minutes / 1440)}-day")
        used = float(w["usedPercent"])
        out.append(RateInfo(kind, used / 100, w.get("resetsAt"), "rejected" if used >= 100 else "allowed", label))
    return out


def pick_model(models: list[dict], tier: Tier) -> tuple[str | None, str | None]:
    """(model, effort) this account can really use. Plans differ, so an unknown model means the account's default."""
    if not models:
        return tier.model or None, tier.effort
    by_id = {m["model"]: m for m in models}
    m = by_id.get(tier.model) or next((m for m in models if m.get("isDefault")), models[0])
    efforts = [e["reasoningEffort"] for e in m.get("supportedReasoningEfforts", [])]
    return m["model"], tier.effort if tier.effort in efforts else None


class CodexThread:
    """One conversation. Offers what the responder expects of a client: query, receive_response, interrupt."""

    def __init__(self, server: CodexServer, thread_id: str, tier: Tier, models: list[dict]) -> None:
        self.server, self.id, self.models = server, thread_id, models
        self.set_tier(tier)
        self._q: asyncio.Queue = asyncio.Queue()
        self._turn: str | None = None
        self._starting: asyncio.Task | None = None  # a turn that was stopped before Codex had named it
        self._lost = False  # the server stopped, so this thread must be loaded again
        server.listen(self._on)

    def set_tier(self, tier: Tier) -> None:
        self.model, self.effort = pick_model(self.models, tier)

    def _on(self, method: str, params: dict) -> None:
        if method == "closed":
            self._lost = True
        if method == "closed" or params.get("threadId") == self.id:
            self._q.put_nowait((method, params))

    async def query(self, prompt: str) -> None:
        if self._starting:
            await asyncio.wait({self._starting}, timeout=15)
            self._starting = None
        while not self._q.empty():
            self._q.get_nowait()
        if self._lost:
            await self.server.request("thread/resume", {"threadId": self.id, "excludeTurns": True})
            self._lost = False
        self.server.open_turn(self.id)
        start = asyncio.create_task(self.server.request("turn/start", {
            "threadId": self.id, "input": [{"type": "text", "text": prompt, "text_elements": []}],
            "model": self.model, "effort": self.effort, "environments": []}))
        try:
            r = await asyncio.shield(start)
        except asyncio.CancelledError:  # stopped already, but Codex may still start it
            self.server.end_turn(self.id, None)
            self.server.cancel_tools(self.id)
            self._starting = asyncio.create_task(self._stop_late(start))
            raise
        except BaseException:
            self.server.end_turn(self.id, None)
            raise
        self._turn = r["turn"]["id"]
        self.server.open_turn(self.id, self._turn)

    async def _stop_late(self, start: asyncio.Task) -> None:
        with contextlib.suppress(Exception):
            turn = (await start)["turn"]["id"]
            self.server.end_turn(self.id, turn)
            await self.server.request("turn/interrupt", {"threadId": self.id, "turnId": turn}, timeout=10)

    async def receive_response(self) -> AsyncIterator[tuple[str, dict]]:
        while self._turn:
            method, params = await self._q.get()
            if method == "closed":
                self._turn = None
                raise CodexError("Codex stopped.")
            turn = params.get("turnId") or (params.get("turn") or {}).get("id")
            if turn != self._turn:
                continue
            if method == "turn/completed":
                self.server.end_turn(self.id, self._turn)
                self._turn = None
            yield method, params

    async def interrupt(self) -> None:
        self.server.end_turn(self.id, self._turn)
        self.server.cancel_tools(self.id)
        if self._turn:
            await self.server.request("turn/interrupt", {"threadId": self.id, "turnId": self._turn}, timeout=10)

    async def disconnect(self) -> None:
        self.server.unlisten(self._on)
        self.server.end_turn(self.id, self._turn)
        self.server.cancel_tools(self.id)
        if self.server.running:
            await self.server.request("thread/unsubscribe", {"threadId": self.id}, timeout=10)


class CodexPool:
    """Same interface as ClientPool. Starting a thread is quick, so nothing needs to wait in reserve."""

    def __init__(self, server: CodexServer, cfg, instructions: Callable[[], str], tools: list[dict] | None = None,
                 ephemeral: bool = False) -> None:
        self.server, self.cfg, self.instructions = server, cfg, instructions
        self.tools, self.ephemeral = tools or [], ephemeral
        self._models: list[dict] | None = None
        self._tasks: set[asyncio.Task] = set()

    async def models(self) -> list[dict]:
        if self._models is None:
            self._models = [m for m in (await self.server.request("model/list", {}))["data"] if not m.get("hidden")]
        return self._models

    async def warm_up(self) -> None:
        try:
            await self.models()
        except CodexError as e:
            log.warning("could not start codex: %s", e)

    async def take(self, tier: Tier, resume: str | None = None) -> CodexThread:
        models = await self.models()
        common = {"cwd": str(self.cfg.paths.workspace), "approvalPolicy": "never", "sandbox": "read-only",
                  "baseInstructions": self.instructions(), "model": pick_model(models, tier)[0]}
        if resume:
            try:
                r = await self.server.request("thread/resume", {"threadId": resume, "excludeTurns": True, **common})
            except CodexError as e:
                raise CodexError(f"{MISSING_SESSION}: {e}") from e
        else:
            r = await self.server.request("thread/start", {
                **common, "environments": [], "dynamicTools": self.tools, "ephemeral": self.ephemeral})
        return CodexThread(self.server, r["thread"]["id"], tier, models)

    def release(self, client: CodexThread) -> None:
        async def stop():
            with contextlib.suppress(Exception):
                await client.disconnect()
        t = asyncio.create_task(stop())
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    async def invalidate(self) -> None:
        pass  # instructions are read when a thread starts

    async def close(self) -> None:
        if self._tasks:
            await asyncio.wait(list(self._tasks), timeout=10)


class CodexRunner:
    provider = "ChatGPT"
    on_rate_limit: Callable[[Any], None] | None = None

    async def stream(self, client: CodexThread, prompt: str, state: TurnResult) -> AsyncIterator[str]:
        await client.query(prompt)
        state.session_id, state.model, state.effort = client.id, client.model or "", client.effort
        item = None
        streamed: set[str] = set()
        async for method, p in client.receive_response():
            if method == "item/agentMessage/delta":
                streamed.add(p["itemId"])
                if state.first_text_ms is None:
                    state.first_text_ms = (time.perf_counter() - state.started) * 1000
                if item not in (None, p["itemId"]):
                    yield "\n"  # a new message after a tool call: keep the sentences apart
                item = p["itemId"]
                yield p["delta"]
            elif method == "item/completed":
                it = p.get("item") or {}
                if it.get("type") == "agentMessage" and it.get("id") not in streamed and it.get("text"):
                    yield ("\n" if item else "") + it["text"]
                    item = it["id"]
            elif method == "turn/completed":
                turn = p["turn"]
                state.duration_ms = (time.perf_counter() - state.started) * 1000
                if turn["status"] == "failed":
                    err = turn.get("error") or {}
                    state.ok, state.error = False, err.get("message") or "the turn failed"
                    if err.get("codexErrorInfo") in LIMIT_ERRORS:
                        state.rate_limit = await self._limit(client.server)

    async def _limit(self, server: CodexServer) -> RateInfo:
        infos: list[RateInfo] = []
        with contextlib.suppress(CodexError):
            infos = rate_infos((await server.request("account/rateLimits/read", timeout=10)).get("rateLimits"))
        worst = max(infos, key=lambda i: i.utilization, default=None)
        return RateInfo("five_hour", 1.0, worst.resets_at if worst else None, "rejected")


def make_codex_ask(server: CodexServer, cfg, tier: Tier, system_prompt: str):
    """One-shot call without tools -> (ask(text) -> str, pool). Used to title and summarize conversations."""
    pool, runner = CodexPool(server, cfg, lambda: system_prompt, ephemeral=True), CodexRunner()

    async def ask(text: str) -> str:
        client = await pool.take(tier)
        try:
            return "".join([d async for d in runner.stream(client, text, TurnResult())])
        finally:
            pool.release(client)
    return ask, pool
