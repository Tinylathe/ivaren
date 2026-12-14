import asyncio
import threading
import time

import pytest

from jarvis.local_commands import parse_local_command
from jarvis.ui.loop_thread import LoopThread
from jarvis.ui.tray import STATE_COLORS, make_icon


@pytest.mark.parametrize("text,cmd", [
    ("show dashboard", "show_dashboard"), ("Open the dashboard.", "show_dashboard"),
    ("hide the dashboard", "hide_dashboard"), ("close dashboard", "hide_dashboard"),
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
    from jarvis.config import load_config
    from jarvis.ui.desktop import DesktopApp

    class Window:
        said = []
        def show(self): pass
        def hide(self): pass
        def maximize(self): pass
        def evaluate_js(self, js): self.said.append(js.split("jarvisShown")[-1])
    app = DesktopApp(load_config(user=False))
    app.dash = Window()
    for action, expected in ((app.show_dashboard, "(true)"), (app.hide_dashboard, "(false)")):
        action()
        end = time.time() + 2
        while (not Window.said or Window.said[-1] != expected) and time.time() < end:
            time.sleep(0.01)
        assert Window.said[-1] == expected
