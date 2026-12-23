"""Ivaren runs all day, so what it loads, reads and keeps matters."""
import asyncio
import json
import logging
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from fakes import wait_until
from ivaren.assistant import State
from ivaren.config import load_config
from ivaren.events import EventBus
from ivaren.ui.provider import DashboardProvider
from test_assistant import make, running


def test_listening_does_not_load_training_code():
    code = ("import sys; from ivaren.vad import skip_training_code; skip_training_code(); import openwakeword.model; "
            "print(sorted({'sklearn', 'scipy'} & set(sys.modules)))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "[]", out.stderr


def test_only_the_end_of_a_long_request_log_is_read(tmp_path, monkeypatch):
    from ivaren import reqlog
    path = tmp_path / "requests.jsonl"
    path.write_text("".join(json.dumps({"n": i, "text": "é\u2028" * 5}, ensure_ascii=False) + "\n" for i in range(500)),
                    encoding="utf-8")
    monkeypatch.setattr(reqlog, "TAIL_BYTES", 1000)
    got = [r["n"] for r in reqlog.read_requests(path, 200)]
    assert 5 < len(got) < 100 and got == list(range(500 - len(got), 500))
    monkeypatch.setattr(reqlog, "TAIL_BYTES", 10**6)
    assert [r["n"] for r in reqlog.read_requests(path, 3)] == [497, 498, 499]


def test_the_log_file_does_not_grow_for_ever(tmp_path):
    from ivaren.__main__ import setup_logging
    root = logging.getLogger()
    before = list(root.handlers)
    level = root.level
    try:
        setup_logging(SimpleNamespace(paths=SimpleNamespace(logs=tmp_path)), False)
        added = [h for h in root.handlers if h not in before]
        assert any(getattr(h, "maxBytes", 0) and h.backupCount for h in added)
    finally:
        for h in [h for h in root.handlers if h not in before]:
            root.removeHandler(h)
            h.close()
        root.setLevel(level)


def test_index_counts_come_from_a_file_until_the_index_changes(tmp_path):
    from ivaren.memory.rag import NO_COUNTS, RagStore, rag_counts
    folder = tmp_path / "rag"
    assert rag_counts(folder) == NO_COUNTS and not folder.exists()

    def add(h):
        RagStore(folder).add(source="a", kind="image", title="a", item_hash=h, mtime=1.0, chunks=["x"], vectors=[[1, 0]])
    add("h1")
    assert rag_counts(folder) == {"chunks": 1, "items": 1, "by_kind": {"image": 1}}
    saved = json.loads((tmp_path / "rag_counts.json").read_text())
    saved["counts"]["items"] = 7
    (tmp_path / "rag_counts.json").write_text(json.dumps(saved))
    assert rag_counts(folder)["items"] == 7  # nothing changed: only the file is read
    time.sleep(0.02)
    add("h2")
    assert rag_counts(folder)["items"] == 2


async def test_the_voice_loads_while_the_ai_thinks_and_is_dropped_when_unused(monkeypatch, tmp_path):
    from ivaren.audio import speaker as module
    piper = Mock()
    monkeypatch.setitem(sys.modules, "piper", piper)
    monkeypatch.setattr(module, "KEEP_VOICE_SECONDS", 0.1)
    piper.PiperVoice.load.return_value.config.sample_rate = 16000
    piper.PiperVoice.load.return_value.synthesize.return_value = []
    s = module.Speaker(tmp_path / "voice.onnx")
    s._play_blocking = lambda audio: True
    loaded_before_text = []

    async def sentences():
        await wait_until(lambda: "voice" in s.__dict__)
        loaded_before_text.append(True)
        yield "Hello."
        await asyncio.sleep(0.25)  # longer than the voice is kept: still in use
        assert "voice" in s.__dict__
        yield "Bye."
    assert await s.speak(sentences()) and loaded_before_text
    piper.PiperVoice.load.assert_called_once()
    await wait_until(lambda: "voice" not in s.__dict__)
    assert await s.say("Again.")
    assert piper.PiperVoice.load.call_count == 2


def dashboard(tmp_path, bus, assistant=None, **kw):
    return DashboardProvider(bus=bus, assistant=assistant, requests_path=tmp_path / "r", nightly_path=tmp_path / "n",
                             usage=dict, memory=kw.pop("memory", dict), weather=None, mic_level=lambda: 0.0, **kw)


async def test_the_window_works_before_the_models_are_loaded(tmp_path):
    p = dashboard(tmp_path, EventBus())
    assert p.live_snapshot()["state"] == "starting" and p.snapshot()["muted"] is False
    assert not await p.action("chat", "hello") and not await p.action("interrupt")
    assert await p.action("mute") and p.live_snapshot()["muted"] is True
    assistant = Mock(state=None, muted=False)
    p.attach(assistant)
    assistant.set_muted.assert_called_once_with(True)


async def test_a_window_opened_during_a_reply_gets_the_text_so_far(tmp_path):
    bus = EventBus()
    p = dashboard(tmp_path, bus)
    bus.publish("transcript", text="Hi", typed=True)
    bus.publish("reply_delta", text="Good ")
    bus.publish("reply_delta", text="morn")
    assert p.live_snapshot()["pending"] == "Good morn"
    bus.publish("reply_done", text="Good morning.")
    assert p.live_snapshot()["pending"] == ""


async def test_a_window_opened_while_ivaren_listens_gets_the_sound_level(tmp_path):
    bus = EventBus()
    p = dashboard(tmp_path, bus, assistant=Mock(state="listening", muted=False))
    run = asyncio.create_task(p.run())
    await asyncio.sleep(0.01)  # no window: it sleeps until something happens
    q = p.subscribe()
    seen = []
    try:
        await wait_until(lambda: not q.empty() and seen.append(q.get_nowait()["kind"]) is None and "mic_level" in seen, 1)
        assert set(seen) == {"mic_level"}  # what woke it is no business of the pages
    finally:
        run.cancel()


async def test_the_window_learns_why_the_microphone_is_silent(tmp_path):
    bus = EventBus()
    p, q = dashboard(tmp_path, bus), bus.subscribe()
    assert p.live_snapshot()["mic"] == {"ok": True, "problem": ""}
    p.set_mic("lost", "Windows is blocking the microphone")
    assert (await q.get())["mic"] == {"ok": False, "problem": "Windows is blocking the microphone"}
    p.set_mic("ok")
    assert p.live_snapshot()["mic"]["ok"]


async def test_details_are_read_in_a_thread(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer
    from ivaren.ui.server import create_app
    threads = []

    def memory():
        threads.append(threading.current_thread())
        return {"conversations": []}
    p = dashboard(tmp_path, EventBus(), memory=memory)
    c = TestClient(TestServer(create_app(p, port=8765, key="k")))
    await c.start_server()
    try:
        r = await c.get("/api/snapshot", headers={"Host": "127.0.0.1:8765", "X-Ivaren-Key": "k"})
        data = await r.json()
        assert data["state"] == "starting" and data["memory"] == {"conversations": []}
        assert threads and threads[0] is not threading.main_thread()
    finally:
        await c.close()


async def test_a_typed_message_is_answered_at_once_while_ivaren_waits_for_more():
    a, mic, bus, resp, ended = make(["wake"], [16000], ["first"], frames=5)
    waiting = a.recorder

    async def recorder(frames, timeout):
        if waiting.script:
            return await waiting(frames, timeout)
        await asyncio.sleep(60)  # nobody says anything
    a.recorder = recorder
    async with running(a):
        await wait_until(lambda: a.state == State.FOLLOWUP)
        a.submit_text("second")
        await wait_until(lambda: len(resp.calls) == 2)
        await wait_until(lambda: a.state == State.IDLE)
    assert [t for t, _ in resp.calls] == ["first", "second"]
    assert [d["interrupted"] for k, d in bus.events if k == "reply_done"] == [False, False]


@pytest.mark.parametrize("typed_while", ["talking", "transcribing"])
async def test_a_typed_message_does_not_drop_what_is_being_said_in_the_follow_up(typed_while):
    a, mic, bus, resp, ended = make(["wake"], [16000], ["first", "and a timer"], frames=5)
    first, reached, go = a.recorder, asyncio.Event(), asyncio.Event()
    transcribe = a.transcriber.transcribe

    async def recorder(frames, timeout):
        if first.script:
            return await first(frames, timeout)
        if reached.is_set():
            await asyncio.sleep(60)  # nobody says anything more
        a.heard_speech()  # the user starts to talk
        if typed_while == "talking":
            reached.set()
            await go.wait()
        return np.zeros(16000, dtype=np.int16)

    async def slow_transcribe(audio, **kw):
        if typed_while == "transcribing" and a.transcriber.lengths:  # the follow-up, not the first request
            reached.set()
            await go.wait()
        return await transcribe(audio, **kw)
    a.recorder, a.transcriber.transcribe = recorder, slow_transcribe
    async with running(a):
        await asyncio.wait_for(reached.wait(), 2)
        a.submit_text("typed")
        await asyncio.sleep(0.02)
        go.set()
        await wait_until(lambda: len(resp.calls) == 3)  # at once, not after another wait for more
    assert [t for t, _ in resp.calls] == ["first", "and a timer", "typed"]


async def test_the_window_hears_that_the_recording_is_over_before_the_text_is_ready():
    a, mic, bus, resp, ended = make(["wake"], [16000, None], ["What time is it?"])
    async with running(a):
        await wait_until(lambda: ended)
    kinds = [k for k, _ in bus.events]
    assert kinds.index("heard") < kinds.index("transcript") and kinds.count("heard") == 1


def test_hidden_windows_are_suspended_and_woken_before_any_script(monkeypatch):
    from ivaren.ui import desktop
    done = []
    for name in ("hide", "suspend", "wake"):
        monkeypatch.setattr(desktop.rest, name, lambda w, name=name: done.append(name))
    app = desktop.DesktopApp(load_config(user=False))
    app.dash = Mock()
    app.dash.evaluate_js.side_effect = lambda js: done.append(js.split("ivarenShown")[-1])

    def settled(last):
        end = time.time() + 2
        while done[-1:] != [last] and time.time() < end:
            time.sleep(0.01)
        return list(done)
    app.hide_dashboard()
    assert settled("suspend") == ["hide", "(false)", "suspend"]
    done.clear()
    app.show_dashboard()
    assert settled("(true)") == ["wake", "wake", "(true)"]


def test_the_window_comes_back_in_the_size_the_user_gave_it():
    from ivaren.ui.desktop import DesktopApp
    app = DesktopApp(load_config(user=False))
    app.dash = Mock()
    app.show_dashboard()
    app.dash.restore.assert_called_once()
    app.dash.maximize.assert_not_called()
    app._on_dash_size(True)
    app.show_dashboard()
    app.dash.maximize.assert_called_once()


def test_the_full_display_changes_outside_the_listening_thread():
    from ivaren.ui.desktop import DesktopApp
    app = DesktopApp(load_config(user=False))
    app.hud, threads, done = Mock(), [], threading.Event()

    def change(w, mode, opening):
        threads.append((threading.current_thread(), mode, opening))
        done.set()
    app._change_hud = change
    app.on_hud_event({"kind": "state", "state": "listening"})
    assert done.wait(2)
    assert threads[0][0] is not threading.current_thread() and threads[0][1:] == ("full", True)


class Page:
    """A window as far as desktop.py sees it. A real script on a suspended page never returns."""
    def __init__(self):
        self.suspended, self.said, self.stuck = False, [], []

    def evaluate_js(self, js):
        (self.stuck if self.suspended else self.said).append(js.split("ivarenShown")[-1])

    def show(self): pass
    def restore(self): pass
    def maximize(self): pass


def resting_pages(monkeypatch):
    from ivaren.ui import desktop
    monkeypatch.setattr(desktop.rest, "hide", lambda w: None)
    monkeypatch.setattr(desktop.rest, "suspend", lambda w: setattr(w, "suspended", True))
    monkeypatch.setattr(desktop.rest, "wake", lambda w: setattr(w, "suspended", False))
    return desktop


def settle():
    for t in threading.enumerate():
        if t.name == "dash-visibility":
            t.join(2)


def test_no_script_runs_on_a_window_that_is_already_resting(monkeypatch):
    app = resting_pages(monkeypatch).DesktopApp(load_config(user=False))
    app.dash = page = Page()
    app.hide_dashboard()  # before the page has loaded
    settle()
    app._dash_visibility()  # then it loads
    settle()
    app.hide_dashboard()  # "Hide to tray" once more
    settle()
    assert page.stuck == [] and page.said == ["(false)"] and page.suspended
    app.show_dashboard()
    settle()
    app.hide_dashboard()
    settle()
    assert page.stuck == [] and page.said == ["(false)", "(true)", "(false)"] and page.suspended


def test_the_display_has_its_answer_before_it_rests(monkeypatch):
    desktop = resting_pages(monkeypatch)
    app = desktop.DesktopApp(load_config(user=False))
    app.hud = page = Page()
    app.hud_ctl.mode = app._hud_shown = "full"
    desktop._HudApi(app).dismiss()  # a click on the display
    page.evaluate_js("answer")  # pywebview does this as soon as the call has returned
    end = time.time() + 2
    while not page.suspended and time.time() < end:
        time.sleep(0.01)
    assert page.suspended and page.stuck == []
