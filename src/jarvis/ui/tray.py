"""System tray icon (pystray): colour = state; menu = status, dashboard, mute, quit."""
from __future__ import annotations

from typing import Callable

from PIL import Image, ImageDraw

STATE_COLORS = {
    "idle": (212, 182, 255), "listening": (255, 188, 148), "followup": (255, 188, 148),
    "thinking": (255, 144, 182), "speaking": (255, 234, 164),
    "muted": (155, 146, 163), "lost": (255, 123, 111),
}


def make_icon(state: str) -> Image.Image:
    color = STATE_COLORS.get(state, STATE_COLORS["idle"])
    img = Image.new("RGBA", (64, 64))
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, 63, 63), fill="#201b2c")
    ring = Image.new("RGBA", img.size)
    ImageDraw.Draw(ring).ellipse((11, 5, 52, 58), outline=color, width=6)
    for angle in (0, 60, 120):
        img.alpha_composite(ring.rotate(angle, resample=Image.Resampling.BICUBIC))
    for x, height in ((24, 5), (32, 10), (40, 5)):
        d.line((x, 32 - height, x, 32 + height), fill=color, width=4)
    if state == "lost":
        d.ellipse((42, 0, 63, 21), fill="white")
        d.line((47, 10, 58, 10), fill="#8c2330", width=4)
    return img


class Tray:
    def __init__(self, *, on_show: Callable[[], None], on_hide: Callable[[], None], on_toggle_mute: Callable[[], None],
                 on_quit: Callable[[], None], is_muted: Callable[[], bool]) -> None:
        import pystray
        self.state = "idle"
        menu = pystray.Menu(
            pystray.MenuItem(lambda _: f"Jarvis — {self.state}", None, enabled=False),
            pystray.MenuItem("Show dashboard", lambda *_: on_show(), default=True),
            pystray.MenuItem("Hide to tray", lambda *_: on_hide()),
            pystray.MenuItem("Mute", lambda *_: on_toggle_mute(), checked=lambda _: is_muted()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit Jarvis", lambda *_: on_quit()),
        )
        self.icon = pystray.Icon("jarvis", make_icon("idle"), "Jarvis — idle", menu)

    def start(self) -> None:
        self.icon.run_detached()

    def set_state(self, state: str) -> None:
        if state == self.state:
            return
        self.state = state
        self.icon.icon = make_icon(state)
        self.icon.title = f"Jarvis — {state}"
        self.icon.update_menu()

    def stop(self) -> None:
        try:
            self.icon.stop()
        except Exception:
            pass
