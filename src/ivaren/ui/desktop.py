"""Desktop shell: pywebview windows (dashboard + corner pill) on the main thread, tray icon,
and the asyncio core in a background LoopThread."""
from __future__ import annotations

import logging
import threading
from typing import Awaitable, Callable

from ivaren.ui import rest
from ivaren.ui.loop_thread import LoopThread
from ivaren.ui.tray import Tray

log = logging.getLogger(__name__)
PILL_W, PILL_H = 340, 72
STRIP_W, STRIP_H = 520, 48
DASH_W, DASH_H = 1120, 820
BACKGROUND = "#11130F"  # the pages' own colour, so nothing flashes before the first paint
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x20, 0x80, 0x80000, 0x08000000
WDA_EXCLUDEFROMCAPTURE = 0x11
EXCLUDE_FROM_CAPTURE = True  # tests may switch this off to screenshot the HUD itself


def _set_window_style(hwnd: int, click_through: bool) -> None:
    """Never steals focus, not in Alt+Tab, invisible to screenshots; click-through only as the strip."""
    import ctypes
    u = ctypes.windll.user32
    u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    ex = u.GetWindowLongPtrW(ctypes.c_void_p(hwnd), GWL_EXSTYLE) | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_LAYERED
    ex = ex | WS_EX_TRANSPARENT if click_through else ex & ~WS_EX_TRANSPARENT
    u.SetWindowLongPtrW(ctypes.c_void_p(hwnd), GWL_EXSTYLE, ex)
    u.SetLayeredWindowAttributes(ctypes.c_void_p(hwnd), 0, 255, 2)  # LWA_ALPHA, fully opaque
    u.SetWindowDisplayAffinity(ctypes.c_void_p(hwnd), WDA_EXCLUDEFROMCAPTURE if EXCLUDE_FROM_CAPTURE else 0)


class _HudApi:
    """The only thing the HUD page may call (window.pywebview.api.dismiss)."""
    def __init__(self, app: "DesktopApp") -> None:
        self._app = app

    def dismiss(self) -> None:
        # A moment later: pywebview runs a script with this call's answer, and a resting page never takes it.
        threading.Timer(0.1, self._app.dismiss_hud).start()


class DesktopApp:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self.ready = threading.Event()
        from ivaren.ui.server import new_key
        self.key = new_key()  # opens the local server to this app's own windows only
        self.assistant = None
        self.provider = None  # the window's server, once it is up
        self.muted = False  # chosen while the voice models still load; attach() applies it
        self.dash = self.pill = self.hud = None
        self.tray: Tray | None = None
        self.loop_thread: LoopThread | None = None
        self._quitting = False
        self._closing = False
        self._windows_ready = threading.Event()
        self._close_lock = threading.Lock()
        self.on_quit: Callable[[], None] | None = None
        self._in_tray = False
        self.show_on_start = False  # desktop shortcut: open the big window right away
        from ivaren.ui.hud_controller import HudController
        self.hud_ctl = HudController(cfg.hud)
        self._hud_lock = threading.Lock()
        self._hud_shown = "hidden"
        self._hud_apply_lock = threading.Lock()
        self._dash_shown = False
        self._dash_resting = False  # its page is suspended: a script would wait for ever
        self._dash_maximized = False  # how the user last had it
        self._dash_lock = threading.Lock()

    # -- called from the asyncio thread ------------------------------------
    def attach(self, assistant) -> None:
        if self.muted:  # off before anything is heard
            assistant.set_muted(True)
        self.assistant = assistant

    def is_muted(self) -> bool:
        return bool(self.assistant.muted if self.assistant else self.muted)

    def on_state(self, state: str) -> None:
        if self.tray:
            self.tray.set_state(state)

    def on_hud_event(self, e: dict) -> None:
        with self._hud_lock:
            if self._in_tray or self._closing:
                return
            mode = self.hud_ctl.on_event(e)
        if mode:  # its own thread: listening must not wait for a window
            threading.Thread(target=self._apply_hud, name="hud", daemon=True).start()

    def dismiss_hud(self) -> None:
        with self._hud_lock:
            mode = self.hud_ctl.dismiss()
        if mode:
            self._apply_hud()

    def _apply_hud(self) -> None:
        with self._hud_apply_lock:  # one at a time, and always the newest mode
            mode = self.hud_ctl.mode
            if self.hud and mode != self._hud_shown:
                was, self._hud_shown = self._hud_shown, mode
                self._change_hud(self.hud, mode, was == "hidden")

    def _change_hud(self, w, mode: str, opening: bool = False) -> None:
        try:
            if mode == "hidden":
                rest.hide(w)
                w.evaluate_js("window.ivarenMode && window.ivarenMode('hidden')")
                rest.suspend(w)
                return
            import webview
            rest.wake(w)
            screens = webview.screens
            sc = screens[self.cfg.hud.monitor] if self.cfg.hud.monitor < len(screens) else screens[0]
            if mode == "full":
                w.resize(sc.width, sc.height)
                w.move(sc.x, sc.y)
            else:
                w.resize(STRIP_W, STRIP_H)
                w.move(sc.x + (sc.width - STRIP_W) // 2, sc.y + 8)
            # The page rested while hidden: tell it what is going on, so its first picture is right.
            state = {"full": "'listening'", "strip": "'working'"}[mode] if opening else "null"
            w.evaluate_js(f"window.ivarenMode && window.ivarenMode('{mode}', {state})")
            import ctypes
            u = ctypes.windll.user32
            hwnd = int(w.native.Handle.ToInt64())
            prev = u.GetForegroundWindow()
            _set_window_style(hwnd, click_through=(mode == "strip"))
            if self._in_tray or self._closing:
                return
            w.show()  # must go through pywebview, or WebView2 never paints
            if prev and prev != hwnd and u.GetForegroundWindow() != prev:
                u.SetForegroundWindow(prev)  # hand the keyboard straight back to what the user was using
        except Exception as e:
            log.warning("HUD window update failed: %s", e)

    def _on_hud_loaded(self) -> None:
        with self._hud_apply_lock:
            if self._hud_shown == "hidden":
                rest.hide(self.hud)
                rest.suspend(self.hud)

    def window_action(self, name: str) -> None:
        if name == "quit":
            self.quit()
        elif name == "show_dashboard":
            self.show_dashboard()
        elif name == "hide_dashboard":
            self.hide_dashboard()
        elif name in ("mute", "unmute"):
            self._follow_mute(name == "mute")

    def _follow_mute(self, muted: bool) -> None:
        """On the asyncio thread: the tray follows a mute, from its own menu or from the window."""
        self.muted = muted
        if not self.assistant:
            self.on_state("muted" if muted else "idle")  # no voice part yet that reports a state
        if self.tray:
            self.tray.refresh()

    # -- window control (thread-safe pywebview calls) ------------------------
    def _dash_visibility(self, shown: bool | None = None) -> None:
        """Tell the page if anybody can see it. Hidden, it neither moves nor listens, and then it is suspended."""
        if shown is not None:
            self._dash_shown = shown

        def tell():
            with self._dash_lock:
                shown = self._dash_shown
                if not shown and self._dash_resting:  # hidden twice, or loaded after it was hidden
                    return
                try:
                    if shown:
                        self._dash_resting = False
                        rest.wake(self.dash)
                    self.dash.evaluate_js(f"window.ivarenShown && window.ivarenShown({str(shown).lower()})")
                    if not shown and not self._dash_shown:  # not opened again meanwhile
                        rest.suspend(self.dash)
                        self._dash_resting = True
                except Exception as e:
                    log.debug("window visibility: %s", e)
        # its own thread: this can be called from the window thread, which evaluate_js needs
        threading.Thread(target=tell, name="dash-visibility", daemon=True).start()

    def show_soon(self) -> None:
        """show_dashboard() for the asyncio thread, while the windows may not exist yet."""
        def wait():
            self._windows_ready.wait()
            self.show_dashboard()
        threading.Thread(target=wait, name="show-soon", daemon=True).start()

    def show_dashboard(self) -> None:
        if self._closing:
            return
        self._in_tray = False
        if self.dash:
            self._dash_resting = False  # before wake(), so a hide that runs now can't leave it wrong
            rest.wake(self.dash)
            self.dash.show()
            # Back from minimized too, in the size the user gave it.
            (self.dash.maximize if self._dash_maximized else self.dash.restore)()
            self._dash_visibility(True)
        self._drop_pill()

    def _drop_pill(self) -> None:
        """The pill only shows at sign-in, until Ivaren is opened or hidden once. Closing it frees its whole page."""
        pill, self.pill = self.pill, None
        if not pill:
            return

        def close():
            try:
                pill.hide()
                pill.destroy()
            except Exception as e:
                log.debug("pill: %s", e)
        threading.Thread(target=close, name="drop-pill", daemon=True).start()

    def _on_dash_size(self, maximized: bool) -> None:
        self._dash_maximized = maximized
        self._dash_visibility(True)

    def hide_dashboard(self) -> None:
        if self._closing:
            return
        self._in_tray = True
        self.dismiss_hud()
        if self.dash:
            rest.hide(self.dash)
            self._dash_visibility(False)
        self._drop_pill()

    def toggle_mute(self) -> None:
        if not self.loop_thread:
            return

        def toggle():
            muted = not self.is_muted()
            a = self.assistant
            if a:
                a.set_muted(muted)
                a.bus.publish("ui", action="mute" if muted else "unmute")  # windows show it during a reply too
            elif self.provider:  # still starting: the window shows it at once
                self.provider.mute_early(muted)
            self._follow_mute(muted)
        self.loop_thread.call_soon(toggle)

    def quit(self, closing=None) -> None:
        with self._close_lock:
            if self._quitting:
                return
            self._quitting = True
        if self.on_quit:
            self.on_quit()
        self.close_windows(closing)
        if self.loop_thread:
            self.loop_thread.request_stop()

    def close_windows(self, closing=None) -> None:
        """Also used for a core failure, which must still return a failure to Task Scheduler."""
        with self._close_lock:
            if self._closing:
                return
            self._closing = True

        def destroy():
            # A voice command can arrive while the WebViews are still being created.
            self._windows_ready.wait()
            for window in (self.hud, self.pill, self.dash):
                if window is not None and window is not closing:
                    try:
                        window.destroy()
                    except Exception:
                        log.exception("could not destroy a window")

        # WinForms invokes closing synchronously. Never re-enter Close on the same form.
        threading.Thread(target=destroy, name="close-windows", daemon=True).start()

    def _on_dash_closing(self):
        if not self._closing:
            self.quit(self.dash)
        return True

    def _start_hang_watch(self, stop: threading.Event) -> None:
        """Log all thread stacks if the window thread freezes (Windows then kills Ivaren)."""
        from ivaren.ui.hang_watch import HangWatch, win32_ping
        cached: dict = {}

        def hwnd():
            if "h" not in cached:
                try:
                    cached["h"] = int(self.dash.native.Handle.ToInt64())  # read once; the handle never changes
                except Exception:
                    return None
            return cached["h"]
        watch = HangWatch(win32_ping(hwnd))
        threading.Thread(target=watch.run, args=(stop,), name="hang-watch", daemon=True).start()

    def _dash_size(self, webview) -> dict:
        try:
            screen = webview.screens[0]
            return {"width": min(DASH_W, screen.width), "height": min(DASH_H, int(screen.height * 0.9))}
        except Exception:
            return {"width": DASH_W, "height": DASH_H}

    # -- main thread -----------------------------------------------------------
    def run(self, core: Callable[["DesktopApp"], Awaitable[int]]) -> int:
        self.loop_thread = LoopThread(lambda: core(self))
        self.loop_thread.start()
        import webview  # while the core starts its server
        while not self.ready.wait(0.5):
            if not self.loop_thread.thread.is_alive():
                if self.loop_thread.error:
                    raise self.loop_thread.error
                return 1
        url = f"http://127.0.0.1:{self.cfg.ui.port}"
        self.dash = webview.create_window("Ivaren", f"{url}/#{self.key}", **self._dash_size(webview), min_size=(336, 480),
                                          hidden=not self.show_on_start, background_color=BACKGROUND)
        self._dash_shown = self.show_on_start
        self.dash.events.closing += self._on_dash_closing
        self.dash.events.loaded += lambda: self._dash_visibility()
        self.dash.events.minimized += self.hide_dashboard
        self.dash.events.restored += lambda: self._on_dash_size(False)
        self.dash.events.maximized += lambda: self._on_dash_size(True)
        if self.cfg.ui.pill and not self.show_on_start:
            try:
                screen = webview.screens[0]
                x, y = screen.width - PILL_W - 24, screen.height - PILL_H - 64
            except Exception:
                x = y = None
            self.pill = pill = webview.create_window("Ivaren pill", f"{url}/pill#{self.key}", width=PILL_W, height=PILL_H, x=x, y=y,
                                              frameless=True, on_top=True, easy_drag=True, resizable=False,
                                              focus=False, background_color=BACKGROUND)
            pill.events.closing += lambda: self._closing or self.pill is not pill
        if self.cfg.hud.fullscreen_on_wake or self.cfg.hud.strip_while_working:
            self.hud = webview.create_window("Ivaren display", f"{url}/display#{self.key}", width=STRIP_W, height=STRIP_H,
                                             frameless=True, on_top=True, focus=False, hidden=True, resizable=False,
                                             background_color=BACKGROUND, js_api=_HudApi(self))
            self.hud.events.closing += lambda: self._closing
            self.hud.events.loaded += self._on_hud_loaded
        self.tray = Tray(on_show=self.show_dashboard, on_hide=self.hide_dashboard,
                         on_toggle_mute=self.toggle_mute, on_quit=self.quit,
                         is_muted=self.is_muted)
        self.tray.start()
        self._windows_ready.set()
        stop_watch = threading.Event()
        from ivaren.single_instance import on_show_request
        on_show_request(self.show_dashboard, stop_watch)  # Ivaren was started again: show the window
        self._start_hang_watch(stop_watch)
        try:
            webview.start(gui="edgechromium")
        finally:
            stop_watch.set()
            self.tray.stop()
            if self._closing and not self._quitting:
                # The core closed the windows and is still cleaning up. A cancel now would lose its error.
                self.loop_thread.thread.join(20)
            self.loop_thread.stop()
        if self.loop_thread.error and not self._quitting:
            raise self.loop_thread.error  # traceback on the console and exit code 1
        return 0
