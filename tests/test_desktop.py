import asyncio
import contextlib
import os
import threading
import time

import pytest

from fakes import wait_until
from ivaren.local_commands import parse_local_command
from ivaren.ui.loop_thread import LoopThread
from ivaren.ui.tray import STATE_COLORS, make_icon


@pytest.mark.parametrize("text,cmd", [
    ("show dashboard", "show_dashboard"), ("Open the dashboard.", "show_dashboard"),
    ("hide the dashboard", "hide_dashboard"), ("close dashboard", "hide_dashboard"),
    ("hide Ivaren", "hide_dashboard"), ("quit", "quit"), ("Please close Ivaren.", "quit"),
    ("Quit Ivaren!", "quit"), ("don't quit", None), ("close Ivaren notes", None),
    ("Close Evarin!", "quit"), ("Please close Avarin.", "quit"), ("Exit Avarin", "quit"), ("hide Ivarin", "hide_dashboard"),
    ("close Ivan", None), ("close Aaron", None), ("quit Warren", None), ("close everyone", None), ("hide the variant", None),
    ("go to sleep", "mute"), ("Mute.", "mute"), ("stop listening", "mute"),
    ("what's on my dashboard at work?", None), ("mute the TV in the living room", None), ("hello", None),
])
def test_parse_local_command(text, cmd):
    assert parse_local_command(text) == cmd


def test_tray_color_for_each_state():
    for state in ("idle", "listening", "thinking", "speaking", "followup", "muted", "lost"):
        img = make_icon(state)
        assert img.size == (64, 64)
        assert img.getpixel((32, 32))[:3] == STATE_COLORS[state]
    assert len(set(STATE_COLORS.values())) >= 5


def test_loop_thread_runs_and_quits_cleanly():
    started, cancelled = threading.Event(), threading.Event()

    async def forever():
        started.set()
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            cancelled.set()
            raise
    lt = LoopThread(forever)
    lt.start()
    assert started.wait(3)
    t0 = time.time()
    lt.stop(timeout=5)
    assert cancelled.is_set() and not lt.thread.is_alive() and time.time() - t0 < 5


def test_loop_thread_call_runs_coroutine_on_loop():
    async def idle():
        await asyncio.sleep(3600)
    lt = LoopThread(idle)
    lt.start()

    async def add(a, b):
        return a + b
    assert lt.call(add(2, 3), timeout=2) == 5
    lt.stop()


def test_window_animation_is_paused_while_the_window_is_hidden():
    from ivaren.config import load_config
    from ivaren.ui.desktop import DesktopApp

    class Window:
        said = []
        def show(self): pass
        def hide(self): pass
        def maximize(self): pass
        def restore(self): pass
        def evaluate_js(self, js): self.said.append(js.split("ivarenShown")[-1])
    app = DesktopApp(load_config(user=False))
    app.dash = Window()
    for action, expected in ((app.show_dashboard, "(true)"), (app.hide_dashboard, "(false)")):
        action()
        end = time.time() + 2
        while (not Window.said or Window.said[-1] != expected) and time.time() < end:
            time.sleep(0.01)
        assert Window.said[-1] == expected


def test_hide_to_tray_stays_hidden_until_show_then_x_quits_once():
    from unittest.mock import Mock
    from ivaren.config import load_config
    from ivaren.ui.desktop import DesktopApp

    app = DesktopApp(load_config(user=False))
    app.on_quit = Mock()
    app._windows_ready.set()
    app.loop_thread = Mock()
    app.pill, app.dash, app.hud = pill, _, _ = Mock(), Mock(), Mock()
    app.hud_ctl.mode = app._hud_shown = "full"
    app.window_action("hide_dashboard")
    app.on_hud_event({"kind": "state", "state": "listening"})
    for window in (app.dash, app.hud):
        window.hide.assert_called_once()
        window.show.assert_not_called()
        window.destroy.assert_not_called()
    end = time.time() + 2
    while not pill.destroy.called and time.time() < end:  # it never comes back, so its page is freed
        time.sleep(0.01)
    pill.destroy.assert_called_once()
    assert app.pill is None
    app.loop_thread.request_stop.assert_not_called()
    app.window_action("show_dashboard")
    app.dash.show.assert_called_once()
    assert app._on_dash_closing() is True
    app.quit()
    app.on_quit.assert_called_once()
    app.loop_thread.request_stop.assert_called_once()


def test_quit_destroys_all_windows_and_stops_core():
    from unittest.mock import Mock
    from ivaren.config import load_config
    from ivaren.ui.desktop import DesktopApp

    app = DesktopApp(load_config(user=False))
    app.loop_thread = Mock()
    app.pill, app.dash, app.hud = Mock(), Mock(), Mock()
    done = threading.Event()
    app.dash.destroy.side_effect = done.set
    app._windows_ready.set()
    app.window_action("quit")
    assert done.wait(2)
    for window in (app.dash, app.pill, app.hud):
        window.destroy.assert_called_once()
    app.loop_thread.request_stop.assert_called_once()


def test_quit_blocks_retries_only_until_reopen_or_next_login(tmp_path, monkeypatch):
    from ivaren import login

    monkeypatch.setattr(login, "current_login", lambda: "first")
    start = login.LoginStart(tmp_path)
    assert start.allowed(explicit=False)
    start.quit()
    assert not start.allowed(explicit=False)
    assert not start.allowed(explicit=False)
    assert start.allowed(explicit=True)
    assert start.allowed(explicit=False)
    start.quit()
    monkeypatch.setattr(login, "current_login", lambda: "second")
    assert start.allowed(explicit=False)


def test_mute_in_the_tray_works_while_ivaren_is_still_starting(tmp_path):
    from unittest.mock import Mock
    from ivaren.config import load_config
    from ivaren.events import EventBus
    from ivaren.ui.desktop import DesktopApp
    from ivaren.ui.provider import DashboardProvider

    app = DesktopApp(load_config(user=False))
    app.tray = Mock()
    app.loop_thread = Mock(call_soon=lambda fn, *a: fn(*a))
    bus = EventBus()
    events = bus.subscribe()
    app.provider = DashboardProvider(bus=bus, assistant=None, requests_path=tmp_path / "r", nightly_path=tmp_path / "n",
                                     usage=dict, memory=dict, weather=None, mic_level=lambda: 0.0,
                                     on_window=app.window_action)
    app.toggle_mute()
    assert app.is_muted() and app.provider.live_snapshot()["muted"]
    assert events.get_nowait()["action"] == "mute"  # the window shows it at once
    app.tray.set_state.assert_called_with("muted")
    app.toggle_mute()
    assert not app.is_muted() and not app.provider.live_snapshot()["muted"]
    asyncio.run(app.provider.action("mute"))  # the window's own button
    assert app.is_muted()
    app.tray.set_state.assert_called_with("muted")
    assistant = Mock(muted=True)
    app.attach(assistant)
    assistant.set_muted.assert_called_once_with(True)


@pytest.fixture
def core(monkeypatch, tmp_path):
    """The real amain, window object and server, without a microphone, voice models or an AI."""
    import argparse
    import dataclasses
    import socket
    from types import SimpleNamespace
    from unittest.mock import Mock
    from ivaren import __main__ as main
    from ivaren.audio import mic as mic_module
    from ivaren.config import load_config

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    cfg = load_config(user=False)
    cfg = dataclasses.replace(cfg, ui=dataclasses.replace(cfg.ui, port=port), paths=dataclasses.replace(
        cfg.paths, **{f.name: tmp_path / f.name for f in dataclasses.fields(cfg.paths)}))

    class Mic:
        level, status, on_status = 0.0, "ok", None
        listening = threading.Event()
        on_subscribe = staticmethod(lambda: None)

        def __init__(self, *a, **kw): pass
        def start(self): pass
        def stop(self): pass
        def unsubscribe(self, q): pass

        def subscribe(self):  # the assistant starts to listen
            self.on_subscribe()
            self.listening.set()
            return asyncio.Queue()

    monkeypatch.setattr(os, "startfile", lambda path: None, raising=False)  # Windows only
    monkeypatch.setattr(main, "load_config", lambda path=None: cfg)
    monkeypatch.setattr(main, "load_listening", lambda cfg: (object(), Mock()))
    monkeypatch.setattr(mic_module, "MicStream", Mic)
    args = argparse.Namespace(config=None, echo=True, no_ui=False, serve=False, simulate=None, out_dir=None)
    return SimpleNamespace(main=main, cfg=cfg, args=args, mic=Mic)


@pytest.mark.parametrize("case", ["tray", "window", "unmuted while connecting"])
async def test_a_mute_chosen_while_loading_holds_before_anything_is_heard(case, core, monkeypatch):
    import json
    import urllib.request
    from types import SimpleNamespace
    from unittest.mock import Mock
    from ivaren.assistant import EchoResponder
    from ivaren.ui.desktop import DesktopApp

    loop, muted_when_first_heard, connected = asyncio.get_running_loop(), [], asyncio.Event()
    app = DesktopApp(core.cfg)
    app.tray = Mock()
    app.loop_thread = SimpleNamespace(call_soon=loop.call_soon_threadsafe)
    app._windows_ready.set()
    core.mic.on_subscribe = staticmethod(lambda: muted_when_first_heard.append(app.assistant.muted))

    def window_says(action):
        url = f"http://127.0.0.1:{core.cfg.ui.port}/api/action"
        request = urllib.request.Request(url, json.dumps({"action": action}).encode(),
                                         {"X-Ivaren-Key": app.key, "Content-Type": "application/json"})
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=5)

    def load(cfg):  # in a thread: the window and the tray work meanwhile
        app.toggle_mute() if case == "tray" else window_says("mute")
        return object(), Mock()

    class Echo(EchoResponder):
        async def close(self): pass

    async def close(): pass
    connections = SimpleNamespace(begin=connected.wait, in_use="ai", snapshot=dict, close=close)
    monkeypatch.setattr(core.main, "load_listening", load)
    monkeypatch.setattr(core.main, "build_responder", lambda *a: (Echo(), connections))
    running = asyncio.create_task(core.main.amain(core.args, app))
    try:
        if case == "unmuted while connecting":
            await wait_until(lambda: app.provider and app.provider.assistant, 5)
            app.toggle_mute()
            await asyncio.sleep(0.02)
        connected.set()
        await wait_until(lambda: muted_when_first_heard, 5)
        muted = case != "unmuted while connecting"
        assert muted_when_first_heard == [muted]
        assert app.is_muted() is muted and app.assistant.muted is muted
        await wait_until(lambda: app.tray.set_state.call_args and app.tray.set_state.call_args.args == (
            "muted" if muted else "idle",))
    finally:
        running.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await running


@pytest.mark.parametrize("breaks", [True, False], ids=["loading fails", "normal quit"])
def test_a_failure_behind_the_open_window_is_logged_and_shown(breaks, core, monkeypatch, capsys):
    import logging
    import sys
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from ivaren.ui import desktop

    destroyed = threading.Event()

    class Event:
        def __iadd__(self, handler): return self

    def create_window(*a, **kw):
        window = MagicMock(native=None)
        window.events = SimpleNamespace(**{n: Event() for n in ("closing", "loaded", "minimized", "restored", "maximized")})
        window.destroy.side_effect = destroyed.set
        return window

    def start(**kw):  # the window thread, until the windows are gone
        if not breaks:
            assert core.mic.listening.wait(5)
            app.quit()
        assert destroyed.wait(5)

    def load(cfg):
        if breaks:
            raise RuntimeError("the wake word model is damaged")
        return object(), MagicMock()

    close = core.main._Dashboard.close

    async def slow_close(self):  # the windows are gone before the core has finished
        await asyncio.sleep(0.3)
        await close(self)

    monkeypatch.setitem(sys.modules, "webview", SimpleNamespace(create_window=create_window, start=start, screens=[]))
    monkeypatch.setitem(sys.modules, "ivaren.single_instance", SimpleNamespace(on_show_request=lambda *a: None))
    monkeypatch.setattr(desktop, "Tray", MagicMock())
    monkeypatch.setattr(desktop.DesktopApp, "_start_hang_watch", lambda self, stop: None)
    monkeypatch.setattr(core.main, "load_listening", load)
    monkeypatch.setattr(core.main._Dashboard, "close", slow_close)
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    core.main.setup_logging(core.cfg, False)
    app = desktop.DesktopApp(core.cfg)
    try:
        if breaks:
            with pytest.raises(RuntimeError, match="damaged"):  # to the console, and exit code 1
                app.run(lambda d: core.main.amain(core.args, d))
        else:
            assert app.run(lambda d: core.main.amain(core.args, d)) == 0
    finally:
        for handler in [h for h in root.handlers if h not in before]:
            root.removeHandler(handler)
            handler.close()
        root.setLevel(level)
    written = (core.cfg.paths.logs / "ivaren.log").read_text(encoding="utf-8")
    assert ("ERROR __main__.amain" in written and "RuntimeError" in written) is breaks
    assert ("ERROR" in written) is breaks
    assert "Ivaren stopped" not in capsys.readouterr().err  # the console shows the traceback once, not twice


async def test_the_app_tells_the_assistant_when_speech_starts(core, monkeypatch):
    from unittest.mock import Mock
    import numpy as np
    from ivaren.ui.desktop import DesktopApp

    monkeypatch.setattr(core.main, "load_listening", lambda cfg: (Mock(predict=Mock(return_value=1.0)), Mock()))
    app = DesktopApp(core.cfg)
    app._windows_ready.set()
    running = asyncio.create_task(core.main.amain(core.args, app))
    try:
        await wait_until(core.mic.listening.is_set, 5)
        app.assistant.heard_speech = Mock()
        frames = asyncio.Queue()
        for _ in range(300):
            frames.put_nowait(np.zeros(1280, dtype=np.int16))
        await app.assistant.recorder(frames, 1)
        app.assistant.heard_speech.assert_called_once_with()
    finally:
        running.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await running
