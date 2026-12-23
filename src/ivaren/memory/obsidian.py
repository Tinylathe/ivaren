"""Opens the memory folder: in Obsidian when it is set up there, otherwise in File Explorer.

Setting Obsidian up is the installer's job: scripts/setup-obsidian.ps1.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Callable
from urllib.parse import quote


def obsidian_config() -> Path:
    return Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "obsidian" / "obsidian.json"


def _same(a: str, b: Path) -> bool:
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(str(b)))


def _opens_links() -> bool:
    """True when a program is registered for obsidian:// links, so Obsidian is really installed."""
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"obsidian\shell\open\command"))
        return True
    except OSError:
        return False


class Notes:
    def __init__(self, vault: Path, config: Path | None = None, opens_links: Callable[[], bool] = _opens_links,
                 start: Callable[[str], None] | None = None) -> None:
        self.vault, self.config = vault, config or obsidian_config()
        self.opens_links, self.start = opens_links, start or os.startfile

    def in_obsidian(self) -> bool:
        try:
            vaults = json.loads(self.config.read_text(encoding="utf-8-sig")).get("vaults", {}).values()
            return any(_same(str(v.get("path", "")), self.vault) for v in vaults) and self.opens_links()
        except (OSError, ValueError, AttributeError):
            return False

    def snapshot(self) -> dict:
        return {"path": str(self.vault), "obsidian": self.in_obsidian()}

    def open(self) -> bool:
        if not self.vault.is_dir():
            return False
        about = self.vault / "About Me.md"
        target = about if about.is_file() else self.vault
        try:
            self.start(f"obsidian://open?path={quote(str(target), safe='')}" if self.in_obsidian() else str(self.vault))
            return True
        except OSError:
            return False
