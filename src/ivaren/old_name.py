"""Until version 0.3.1 this app was called Jarvis. Setup runs this once, so that whoever used it then keeps everything:
their settings, sign-in, files and notes get the new name. Nothing inside a note is changed.

    python -m ivaren.old_name
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

KEY_VAR = "JARVIS_ANTHROPIC_API_KEY"
PRIVATE = (".jarvis", r"AppData\Roaming\Jarvis")   # stay off limits to the AI, in case a copy is left somewhere
MARKERS = (".jarvis", r"roaming\jarvis")


def _rename(old: Path, new: Path) -> bool:
    """All or nothing. A folder with the new name is never touched, so nothing can be replaced."""
    if not old.is_dir():
        return False
    if new.exists():
        print(f"  {old} was left as it is: {new} exists already")
        return False
    new.parent.mkdir(parents=True, exist_ok=True)
    os.rename(old, new)
    print(f"  {old} is now {new}")
    return True


def _obsidian_is_open() -> bool:
    import psutil
    return any((p.info["name"] or "").lower() == "obsidian.exe" for p in psutil.process_iter(["name"]))


def _tell_obsidian(old: Path, new: Path, settings: Path) -> None:
    """Obsidian keeps a list of its folders. Change this one address in it, and keep a copy of the list from before."""
    try:
        data = json.loads(settings.read_text(encoding="utf-8"))
        mine = [v for v in data["vaults"].values() if os.path.normcase(v["path"].rstrip("\\/")) == os.path.normcase(str(old))]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return  # no Obsidian, or a list we don't understand: it then asks for the folder again
    if mine:
        for vault in mine:
            vault["path"] = str(new)
        shutil.copy2(settings, settings.with_name(settings.name + ".before-ivaren"))
        temp = settings.with_name(settings.name + ".ivaren-new")
        temp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(temp, settings)


def main() -> int:
    from ivaren.config import load_config, user_config_path   # here: the app imports this file for the names above
    from ivaren.setup_user import save_settings
    home, appdata = Path.home(), Path(os.environ.get("APPDATA") or Path.home())
    try:
        _rename(appdata / "Jarvis", user_config_path().parent)
        _rename(home / ".jarvis", home / ".ivaren")
    except OSError as e:
        print(f"  {e}\n  Close the programs that use this folder, then run setup again.")
        return 1

    for name in ("Workspace", "Vault"):
        old, new = home / f"Jarvis{name}", home / f"Ivaren{name}"
        if getattr(load_config().paths, name.lower()) != new:
            continue  # this user chose a folder
        try:
            if name == "Vault" and old.is_dir() and _obsidian_is_open():
                raise OSError("Obsidian is open")
            if _rename(old, new) and name == "Vault":
                _tell_obsidian(old, new, appdata / "obsidian" / "obsidian.json")
        except OSError as e:   # in use: keep working with the folder as it is
            save_settings(user_config_path(), {"paths": {name.lower(): str(old)}})
            print(f"  {old} keeps its name for now ({e})")
    for log in load_config().paths.logs.glob("jarvis.log*"):
        log.replace(log.with_name(log.name.replace("jarvis", "before-0.4.0")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
