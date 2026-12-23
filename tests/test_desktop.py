import asyncio
import threading
import time

import pytest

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
