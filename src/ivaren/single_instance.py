"""One Ivaren per Windows session, via a named mutex (released automatically when the process exits).

A second start asks the running one to show its window, via a named event. It can ask for nothing else.
"""
from __future__ import annotations

import ctypes
import logging
import threading
from typing import Callable

log = logging.getLogger(__name__)
ERROR_ALREADY_EXISTS = 183
DEFAULT_NAME = "Local\\IvarenVoiceAssistant"
SHOW_NAME = "Local\\IvarenShowWindow"
EVENT_MODIFY_STATE = 0x0002
WAIT_OBJECT_0 = 0
WAIT_MS = 2000  # a request ends the wait at once; this only decides how soon the thread notices a stop

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.restype = ctypes.c_void_p
_k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
_k32.CloseHandle.argtypes = [ctypes.c_void_p]
_k32.CreateEventW.restype = _k32.OpenEventW.restype = ctypes.c_void_p
_k32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_bool, ctypes.c_wchar_p]
_k32.OpenEventW.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_wchar_p]
_k32.SetEvent.argtypes = [ctypes.c_void_p]
_k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]


def acquire(name: str = DEFAULT_NAME):
    """A handle if this is the only instance, None if another one already holds `name`."""
    handle = _k32.CreateMutexW(None, False, name)
    if not handle:
        return None
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        _k32.CloseHandle(handle)
        return None
    return handle


def release(handle) -> None:
    if handle:
        _k32.CloseHandle(handle)


def on_show_request(show: Callable[[], None], stop: threading.Event, name: str = SHOW_NAME) -> threading.Thread | None:
    """Call show() whenever Ivaren is started again, until stop is set."""
    handle = _k32.CreateEventW(None, False, False, name)  # resets itself after each request
    if not handle:
        log.warning("a second start won't show the window (error %s)", ctypes.get_last_error())
        return None

    def wait():
        try:
            while not stop.is_set():
                if _k32.WaitForSingleObject(handle, WAIT_MS) == WAIT_OBJECT_0 and not stop.is_set():
                    try:
                        show()
                    except Exception:
                        log.exception("could not show the window")
        finally:
            _k32.CloseHandle(handle)
    t = threading.Thread(target=wait, name="show-window", daemon=True)
    t.start()
    return t


def request_show(name: str = SHOW_NAME) -> bool:
    """Ask the running Ivaren to show its window. False when it has none."""
    handle = _k32.OpenEventW(EVENT_MODIFY_STATE, False, name)
    if not handle:
        return False
    try:
        return bool(_k32.SetEvent(handle))
    finally:
        _k32.CloseHandle(handle)
