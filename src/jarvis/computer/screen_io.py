"""Real screen/mouse/keyboard I/O for the primary monitor (Win32 + pyautogui). Visible on purpose:
the cursor glides to each target so the user can watch."""
from __future__ import annotations

import contextlib
import ctypes
import logging
import os
import threading
import time
from ctypes import wintypes

from jarvis.computer.consent import BUTTON, INPUT, ITEM, OTHER, Element
from jarvis.computer.guard import WindowInfo

log = logging.getLogger(__name__)
GLIDE = 0.3
KINDS = {  # UI Automation control types
    50000: BUTTON, 50005: BUTTON, 50011: BUTTON, 50031: BUTTON,  # button, link, menu item, split button
    50003: INPUT, 50004: INPUT, 50030: INPUT,  # combo box, edit, document
    50007: ITEM, 50024: ITEM, 50029: ITEM}  # list, tree and data items
KEY_ALIASES = {"win": "winleft", "windows": "winleft", "cmd": "winleft", "control": "ctrl", "escape": "esc",
               "return": "enter", "del": "delete", "pgup": "pageup", "pgdn": "pagedown"}


def make_dpi_aware() -> None:
    """Physical pixels everywhere (screenshots, window rects, mouse). Call once, early."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


# -- unicode typing via SendInput ------------------------------------------------
KEYEVENTF_UNICODE, KEYEVENTF_KEYUP, INPUT_KEYBOARD = 0x0004, 0x0002, 1


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _send_unicode(ch: str) -> None:
    for unit in ch.encode("utf-16-le").decode("utf-16-le"):
        code = ord(unit)
        down = _INPUT(type=INPUT_KEYBOARD, ki=_KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, 0))
        up = _INPUT(type=INPUT_KEYBOARD, ki=_KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0))
        arr = (_INPUT * 2)(down, up)
        ctypes.windll.user32.SendInput(2, arr, ctypes.sizeof(_INPUT))


class Win32ScreenIO:
    def __init__(self) -> None:
        import pyautogui
        pyautogui.FAILSAFE = True   # mouse into the top-left corner aborts
        pyautogui.PAUSE = 0.05
        self.pg = pyautogui
        self.cancel = threading.Event()  # set by the Stop button; checked before every input
        self._pid = os.getpid()
        self._com = False

    # -- reading ------------------------------------------------------------
    def size(self) -> tuple[int, int]:
        return ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)

    def grab(self):
        from PIL import ImageGrab
        return ImageGrab.grab()  # primary monitor

    def _explorer_folders(self) -> dict[int, list[str]] | None:
        """HWND -> paths of all its Explorer tabs (tabs share the HWND). None = lookup failed."""
        out: dict[int, list[str]] = {}
        try:
            import pythoncom
            import win32com.client
            if not self._com:
                pythoncom.CoInitialize()
                self._com = True
            for w in win32com.client.Dispatch("Shell.Application").Windows():
                try:
                    out.setdefault(int(w.HWND), []).append(str(w.Document.Folder.Self.Path))
                except Exception:
                    continue
        except Exception as e:
            log.warning("explorer folder lookup failed: %s", e)
            return None
        return out

    def _automation(self):
        if getattr(self, "_uia", None) is None:
            import comtypes.client
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen.UIAutomationClient import CUIAutomation, IUIAutomation
            self._uia = comtypes.client.CreateObject(CUIAutomation, interface=IUIAutomation)
        return self._uia

    def _describe(self, el) -> Element:
        """The button around an icon or a label counts as that button."""
        if not el:
            return Element()
        walker, own = self._automation().ControlViewWalker, str(el.CurrentName or "")
        for depth in range(4):
            kind = KINDS.get(int(el.CurrentControlType), OTHER)
            if kind != OTHER:
                return Element(str(el.CurrentName or "") or own, kind)
            el = walker.GetParentElement(el) if depth < 3 else None
            if not el:
                break
        return Element(own, OTHER)

    def element(self, x: int, y: int) -> Element:
        from ctypes.wintypes import POINT
        return self._describe(self._automation().ElementFromPoint(POINT(int(x), int(y))))

    def focused(self) -> Element:
        return self._describe(self._automation().GetFocusedElement())

    def element_name(self, x: int, y: int) -> str:
        """Name of the UI item under a point (e.g. a file/folder in Explorer) via UI Automation."""
        from ctypes.wintypes import POINT
        el = self._automation().ElementFromPoint(POINT(int(x), int(y)))
        return str(el.CurrentName or "") if el else ""

    def _info(self, hwnd: int, folders: dict[int, list[str]] | None) -> WindowInfo:
        import psutil
        import win32gui
        import win32process
        cls = win32gui.GetClassName(hwnd)
        if folders is None:
            paths = ["?"] if cls == "CabinetWClass" else []
        else:
            paths = folders.get(int(hwnd), [])
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        try:
            proc = psutil.Process(pid)
            try:
                exe = proc.exe()
            except psutil.AccessDenied:
                exe = proc.name()
        except psutil.Error:
            exe = ""
        return WindowInfo(int(hwnd), win32gui.GetWindowText(hwnd), exe, tuple(win32gui.GetWindowRect(hwnd)),
                          paths[0] if paths else None, cls=cls, extra_folders=tuple(paths[1:]))

    @staticmethod
    def _cloaked(hwnd: int) -> bool:
        val = ctypes.c_int(0)
        try:
            ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(val), ctypes.sizeof(val))
        except Exception:
            return False
        return bool(val.value)

    def windows(self) -> list[WindowInfo]:
        import win32gui
        import win32process
        hwnds: list[int] = []

        def cb(h, _):
            if not win32gui.IsWindowVisible(h) or win32gui.IsIconic(h) or self._cloaked(h):
                return True
            left, top, right, bottom = win32gui.GetWindowRect(h)
            if right - left < 2 or bottom - top < 2:
                return True
            if win32process.GetWindowThreadProcessId(h)[1] == self._pid:
                return True  # Jarvis's own HUD
            hwnds.append(h)
            return True
        win32gui.EnumWindows(cb, None)  # z-order, top-most first
        folders = self._explorer_folders()
        return [self._info(h, folders) for h in hwnds]

    def foreground(self) -> WindowInfo | None:
        import win32gui
        h = win32gui.GetForegroundWindow()
        if not h:
            return None
        return self._info(h, self._explorer_folders())

    # -- acting (all visible) -------------------------------------------------
    # Each action keeps the cancel event it started with: a new request gets a fresh one, so an action that was
    # stopped can't come back to life.
    def _check(self, stop: threading.Event) -> None:
        if stop.is_set() or tuple(self.pg.position()) == (0, 0):
            raise self.pg.FailSafeException("stopped by the user")

    def _glide(self, stop: threading.Event, x: int, y: int, duration: float = GLIDE) -> None:
        x0, y0 = self.pg.position()
        steps = max(1, round(duration / 0.015))
        for i in range(1, steps + 1):
            self._check(stop)
            t = i / steps
            self.pg.moveTo(round(x0 + (x - x0) * t), round(y0 + (y - y0) * t), _pause=False)
            time.sleep(0.015)
        self._check(stop)

    def move(self, x: int, y: int, duration: float = GLIDE) -> None:
        self._glide(self.cancel, x, y, duration)

    def click(self, x: int, y: int, button: str = "left", count: int = 1) -> None:
        stop = self.cancel
        self._glide(stop, x, y)
        for i in range(count):
            if i:
                time.sleep(0.08)
            self._check(stop)
            self.pg.click(x, y, button=button, _pause=False)

    def drag(self, x1: int, y1: int, x2: int, y2: int) -> None:
        stop = self.cancel
        self._glide(stop, x1, y1)
        self.pg.mouseDown(button="left", _pause=False)
        try:
            self._glide(stop, x2, y2, 0.6)
        except BaseException:
            with contextlib.suppress(Exception):
                self._let_go()
            raise
        self.pg.mouseUp(button="left", _pause=False)

    def _let_go(self) -> None:
        """End a drag without dropping: Escape first, then release the button."""
        safe, self.pg.FAILSAFE = self.pg.FAILSAFE, False  # the pointer may be in the corner that stops everything
        try:
            self.pg.press("esc", _pause=False)
            self.pg.mouseUp(button="left", _pause=False)
        finally:
            self.pg.FAILSAFE = safe

    def scroll(self, x: int, y: int, amount: int) -> None:
        stop = self.cancel
        self._glide(stop, x, y)
        self.pg.scroll(int(amount) * 120)

    def type_text(self, text: str) -> None:
        stop = self.cancel
        for ch in text:
            self._check(stop)
            if ch == "\n":
                self.pg.press("enter")
            elif ch == "\t":
                self.pg.press("tab")
            else:
                _send_unicode(ch)
            time.sleep(0.02)

    def hotkey(self, *keys: str) -> None:
        self._check(self.cancel)
        keys = tuple(KEY_ALIASES.get(k, k) for k in keys)
        if len(keys) == 1:
            self.pg.press(keys[0])
        else:
            self.pg.hotkey(*keys)
