"""The real WebView2 windows (Windows only): a hidden window rests, and comes back at once."""
import os
import subprocess
import sys

import pytest

SCRIPT = r'''
import asyncio, faulthandler, os, socket, sys, threading, time
from types import SimpleNamespace as N
faulthandler.dump_traceback_later(80, exit=True)
from ivaren.events import EventBus
from ivaren.ui import desktop, rest
from ivaren.ui.provider import DashboardProvider
from ivaren.ui.server import start_server
from pathlib import Path

with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
cfg = N(ui=N(port=port, pill=False), hud=N(fullscreen_on_wake=True, strip_while_working=True, monitor=0))
app = desktop.DesktopApp(cfg)
app.show_on_start = True
providers = []


async def core(app):
    bus, none = EventBus(), Path("missing")
    provider = DashboardProvider(bus=bus, assistant=N(state="idle", muted=False), requests_path=none, nightly_path=none,
                                 usage=dict, memory=dict, weather=None, mic_level=lambda: 0.0)
    providers.append(provider)
    runner = await start_server(provider, port, app.key)
    app.ready.set()
    try:
        await provider.run()
    finally:
        await runner.cleanup()


def until(what, check, seconds=15):
    start, error = time.monotonic(), None
    while time.monotonic() < start + seconds:
        try:
            if check():
                return print("ok", what, round(time.monotonic() - start, 2), "s", flush=True)
        except Exception as e:
            error = repr(e)
        time.sleep(0.05)
    print("FAILED", what, "- last error:", error, "- loaded:", app.dash.events.loaded.is_set(), flush=True)
    print(app.dash.evaluate_js("JSON.stringify([location.href.split('#')[0], document.readyState, document.hidden, document.body.dataset, "
                               "typeof session == 'object' && [session.state, session.online]])"), flush=True)
    os._exit(1)


def suspended(window):
    out = []
    rest._on_window_thread(window, lambda view: out.append(view.CoreWebView2.IsSuspended))
    return out == [True]


def drive():
    app._windows_ready.wait()
    page = lambda js: app.dash.evaluate_js(js)
    watching = lambda n: lambda: providers[0]._watching == n
    until("the window shows its state", lambda: page("document.body.dataset.state") == "idle", 40)
    until("the display rests from the start", lambda: suspended(app.hud))
    until("one page is connected", watching(1))
    app.hide_dashboard()
    until("a hidden window is not connected", watching(0))
    until("a hidden window is suspended", lambda: suspended(app.dash))
    start = time.monotonic()
    app.show_dashboard()
    until("it is connected again", watching(1))
    until("its page is awake", lambda: page("document.hidden") is False and page("document.body.dataset.state") == "idle")
    print("back after", round(time.monotonic() - start, 2), "s", flush=True)
    app.hide_dashboard()
    app.show_dashboard()
    until("hiding and showing quickly ends shown", lambda: watching(1)() and not suspended(app.dash))
    app.on_hud_event({"kind": "state", "state": "listening"})
    until("the display opens", lambda: app.hud.evaluate_js("document.body.dataset.mode") == "full")
    app.on_hud_event({"kind": "state", "state": "idle"})
    until("the display rests again", lambda: suspended(app.hud))
    print("DONE", flush=True)
    app.quit()


threading.Thread(target=drive, daemon=True).start()
code = app.run(core)
print("EXIT", code, flush=True)
os._exit(code)
'''


@pytest.mark.skipif(sys.platform != "win32", reason="needs WebView2")
def test_hidden_windows_rest_and_come_back(tmp_path):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}
    done = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True, timeout=100, env=env, cwd=tmp_path)
    print(done.stdout)
    assert done.returncode == 0 and "DONE" in done.stdout, done.stdout + done.stderr[-4000:]
