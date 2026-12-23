"""Collects everything the dashboard shows and handles its buttons."""
from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from pathlib import Path
from typing import Callable

from ivaren.reqlog import read_requests
from ivaren.ui.data import request_stats

LOGGED = {"state", "transcript", "reply_done", "request", "confirm", "tool", "memory", "error", "computer"}


def _short(e: dict) -> str:
    k = e["kind"]
    if k == "state":
        return e.get("state", "")
    if k in ("transcript", "reply_done"):
        return e.get("text", "")
    if k == "request":
        return f"{e.get('tier')} · {e.get('model')} · {e.get('first_audio_ms') or '-'} ms"
    if k == "tool":
        return f"{e.get('tool')} → {e.get('action')}"
    if k == "confirm":
        return e.get("question", "") + ("" if "answer" not in e else f" → {'yes' if e['answer'] else 'no'}")
    if k == "memory":
        return f"saved: {e.get('title')}"
    if k == "computer":
        return str(e.get("action", ""))
    return str(e.get("message", ""))


CHAT_MAX_CHARS = 4000
HISTORY = 60  # messages kept for a window that opens later


class DashboardProvider:
    def __init__(self, *, bus, assistant, requests_path: Path, nightly_path: Path, usage: Callable[[], dict],
                 memory: Callable[[], dict], weather, mic_level: Callable[[], float],
                 voice_level: Callable[[], float] = lambda: 0.0, notes=None, vitals=None, on_window: Callable[[str], None] | None = None, time_offset_minutes: float = 0,
                 connections=None) -> None:
        self.connections = connections
        self.time_offset_minutes = time_offset_minutes
        self.bus, self.assistant = bus, assistant
        self.requests_path, self.nightly_path = requests_path, nightly_path
        self.usage, self.memory, self.weather, self.mic_level = usage, memory, weather, mic_level
        self.voice_level, self.notes = voice_level, notes
        self.vitals, self.on_window = vitals, on_window
        self._q = bus.subscribe()
        self._log: deque = deque(maxlen=80)
        self._transcript = self._reply = ""
        self._messages: deque = deque(maxlen=HISTORY)
        self._confirm: str | None = None   # the question that waits for a spoken answer
        self._activity: str | None = None  # what Ivaren is doing on the screen
        self._vitals_last: dict | None = None
        self._weather_last: dict | None = None

    def _drain(self, first=None) -> None:
        while first is not None or not self._q.empty():
            e, first = first if first is not None else self._q.get_nowait(), None
            kind, text = e["kind"], e.get("text", "")
            if kind == "transcript":
                self._transcript = text
                if text:
                    self._messages.append({"who": "typed" if e.get("typed") else "voice", "text": text,
                                           "ts": e.get("ts", time.time())})
            elif kind == "reply_done":
                self._reply, self._activity, self._confirm = text, None, None
                if text:
                    self._messages.append({"who": "ivaren", "text": text, "ts": e.get("ts", time.time()),
                                           "stopped": bool(e.get("interrupted"))})
            elif kind == "confirm":
                self._confirm = None if "answer" in e else e.get("question")
            elif kind == "computer":
                self._activity = e.get("action")
            elif kind == "chat_switched" or (kind == "ui" and e.get("action") == "new_chat"):
                self._messages.clear()
            if e["kind"] in LOGGED and not (e["kind"] == "state" and e.get("state") in ("idle",)):
                self._log.append({"ts": e.get("ts", time.time()), "kind": e["kind"], "text": _short(e)})

    def live_snapshot(self) -> dict:
        self._drain()
        state = getattr(self.assistant, "state", None)
        return {"state": str(state.value if hasattr(state, "value") else state or "starting"),
                "muted": getattr(self.assistant, "muted", False), "mic_level": self.mic_level(), "voice_level": self.voice_level(),
                "messages": list(self._messages), "confirm": self._confirm, "activity": self._activity,
                "transcript": self._transcript, "reply": self._reply, "ts": time.time(),
                "log": list(self._log),
                "time_offset_minutes": self.time_offset_minutes,
                "connections": self.connections.snapshot() if self.connections else None,
                # pages show UTC + this, so the browser engine's own time-zone idea doesn't matter
                "clock_offset_minutes": time.localtime().tm_gmtoff / 60 + self.time_offset_minutes}

    def snapshot(self) -> dict:
        stats = request_stats(read_requests(self.requests_path, 300))
        try:
            nightly = json.loads(self.nightly_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            nightly = {"state": "not run yet"}
        return {**self.live_snapshot(), **stats, "nightly": nightly, "usage": self.usage(),
                "notes": self.notes.snapshot() if self.notes else None,
                "vitals": self._vitals_last, "weather": self._weather_last, "memory": self.memory()}

    async def reading(self, kind: str):
        if kind == "vitals" and self.vitals:
            self._vitals_last = await asyncio.to_thread(self.vitals.sample)
            return self._vitals_last
        if kind == "weather" and self.weather:
            self._weather_last = await self.weather.get()
            return self._weather_last

    async def action(self, name: str, value=None) -> bool:
        if name == "chat":
            text = value.strip() if isinstance(value, str) else ""
            if not text or len(text) > CHAT_MAX_CHARS:
                return False
            self.assistant.submit_text(text)
            return True
        if name == "new_chat":
            self.assistant.new_chat()
            self.bus.publish("ui", action=name, value=None)  # other windows empty their chat too
            return True
        if name in ("connect", "cancel_connect", "disconnect", "use_ai", "check_connections"):
            return bool(self.connections) and self.connections.act(name, value)
        if name in ("mute", "unmute"):
            self.assistant.set_muted(name == "mute")
        elif name == "interrupt" and hasattr(self.assistant, "interrupt"):
            self.assistant.interrupt()
        elif name == "open_notes" and self.notes:
            return await asyncio.to_thread(self.notes.open)
        elif name in ("show_dashboard", "hide_dashboard", "quit") and self.on_window:
            self.on_window(name)
        else:
            return False
        self.bus.publish("ui", action=name, value=value)
        return True

    def subscribe(self):
        return self.bus.subscribe()

    def unsubscribe(self, q) -> None:
        self.bus.unsubscribe(q)

    async def run(self) -> None:
        """Sleep between events. Only a moving audio meter needs periodic updates."""
        next_level = 0.0
        while True:
            timeout = None
            if self.assistant.state in ("listening", "followup", "speaking"):
                now = time.monotonic()
                if now >= next_level:
                    self.bus.publish("mic_level", level=round(self.mic_level(), 3), voice=round(self.voice_level(), 3))
                    next_level = now + 0.1
                timeout = next_level - now
            try:
                self._drain(await asyncio.wait_for(self._q.get(), timeout))
            except TimeoutError:
                pass
