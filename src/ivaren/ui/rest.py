"""Let hidden windows rest. After a window is hidden, WebView2 still runs its page as if it could be seen, because
WinForms doesn't tell the browser control inside. So tell it: hide(), then suspend() once the page has settled.

Each step may fail with an old WebView2. Then the window is only as busy as before.
"""
from __future__ import annotations

import logging
from typing import Callable

log = logging.getLogger(__name__)


def _on_window_thread(window, fn: Callable[[object], None]) -> None:
    def job():
        try:
            fn(window.native.webview)
        except Exception as e:
            log.debug("window rest: %s", e)
    try:
        form = window.native
        if form.InvokeRequired:
            from System import Action
            form.Invoke(Action(job))
        else:
            job()
    except Exception as e:
        log.debug("window rest: %s", e)


def _memory(core, level: str) -> None:
    from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel as Level
    core.MemoryUsageTargetLevel = getattr(Level, level)


def hide(window) -> None:
    def off(view):
        view.Visible = False  # before the window itself: afterwards WinForms no longer passes it on
    _on_window_thread(window, off)
    window.hide()


def suspend(window) -> None:
    """Stop the hidden page and give memory back. A script would now wait for ever: call wake() first."""
    def off(view):
        core = view.CoreWebView2
        if core is not None:
            _memory(core, "Low")
            core.TrySuspendAsync()
    _on_window_thread(window, off)


def wake(window) -> None:
    """Undo hide() and suspend(). Call it before window.show()."""
    def on(view):
        view.Visible = True
        core = view.CoreWebView2
        if core is not None:
            if core.IsSuspended:
                core.Resume()
            _memory(core, "Normal")
    _on_window_thread(window, on)
