"""System tray icon (pystray): colour = state; menu = status, dashboard, mute, quit."""
from __future__ import annotations

from functools import lru_cache
from typing import Callable

from PIL import Image, ImageDraw

STATE_COLORS = {
    "idle": (233, 240, 220), "listening": (198, 242, 78), "followup": (198, 242, 79),
    "thinking": (124, 214, 196), "speaking": (238, 255, 170),
    "muted": (138, 146, 126), "lost": (255, 138, 118),
}
DISCS = (9, 16, 24, 13, 20, 13, 24, 16, 9)  # half heights: the outline of a turned spindle, Ivaren's mark


@lru_cache(maxsize=None)
def make_icon(state: str) -> Image.Image:
    color = STATE_COLORS.get(state, STATE_COLORS["idle"])
    img = Image.new("RGBA", (64, 64))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, 63, 63), radius=14, fill="#11130f")
    for i, half in enumerate(DISCS):
        x = 6 + i * 6
        d.rectangle((x, 32 - half, x + 3, 31 + half), fill=color)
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
            pystray.MenuItem(lambda _: f"Ivaren — {self.state}", None, enabled=False),
            pystray.MenuItem("Show dashboard", lambda *_: on_show(), default=True),
            pystray.MenuItem("Hide to tray", lambda *_: on_hide()),
            pystray.MenuItem("Mute", lambda *_: on_toggle_mute(), checked=lambda _: is_muted()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit Ivaren", lambda *_: on_quit()),
        )
        self.icon = pystray.Icon("ivaren", make_icon("idle"), "Ivaren — idle", menu)

    def start(self) -> None:
        self.icon.run_detached()

    def set_state(self, state: str) -> None:
        if state == self.state:
            return
        self.state = state
        self.icon.icon = make_icon(state)
        self.icon.title = f"Ivaren — {state}"
        self.icon.update_menu()

    def refresh(self) -> None:
        self.icon.update_menu()  # the Mute checkbox

    def stop(self) -> None:
        try:
            self.icon.stop()
        except Exception:
            pass
