"""Ivaren — personal voice assistant. Personal use only; uses your own ChatGPT or Claude sign-in."""
__version__ = "0.5.0"


def _load_cpp_libraries() -> None:
    """On a PC without Microsoft's C++ libraries, setup puts a copy next to Ivaren's own Python (no administrator
    needed). Speech recognition and the voice find them only if they are loaded first."""
    import ctypes
    import sys
    from pathlib import Path
    for name in ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "msvcp140_atomic_wait.dll", "concrt140.dll"):
        dll = Path(sys.prefix) / name
        if dll.is_file():
            try:
                ctypes.WinDLL(str(dll))
            except OSError:
                pass


_load_cpp_libraries()
