"""Until version 0.3.1 this app was called Jarvis. Setup runs this, so that whoever used it then keeps everything: their
settings, sign-in, files and notes get the new name. The text of a note is never changed, and no file is ever replaced.
It can run again at any time: it continues where it stopped.

    python -m ivaren.old_name        0 = done, 2 = a setting needs your help, 3 = a folder is in use
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UNFINISHED = ROOT / ".move-unfinished"   # exists while the folders are being moved: the app doesn't start then
KEY_VAR = "JARVIS_ANTHROPIC_API_KEY"
WORKSPACE = "JarvisWorkspace"
PRIVATE = (".jarvis", r"AppData\Roaming\Jarvis")   # stay off limits to the AI, in case a copy is left somewhere
MARKERS = (".jarvis", r"roaming\jarvis")
BEFORE = "(before 0.4.0)"


# --- folders -------------------------------------------------------------------
def _is_link(p: Path) -> bool:
    return p.is_symlink() or getattr(os.lstat(p), "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1)


def _free(p: Path) -> Path:
    names = (p.with_name(f"{p.stem} {BEFORE}{f' {n}' if n > 1 else ''}{p.suffix}") for n in range(1, 1000))
    return p if not os.path.lexists(p) else next(n for n in names if not os.path.lexists(n))


def _move(old: Path, new: Path) -> None:
    """Rename the folder. If one with the new name exists (the app was opened too early), put the old files into it:
    where both have the same file, the older one is kept beside it."""
    if not os.path.lexists(new):
        new.parent.mkdir(parents=True, exist_ok=True)
        os.rename(old, new)
        return
    for child in list(old.iterdir()):
        target = new / child.name
        if child.is_dir() and target.is_dir() and not _is_link(child) and not _is_link(target):
            _move(child, target)
        else:
            os.rename(child, _free(target))
    old.rmdir()


def _merge_about_me(old: Path, new: Path) -> None:
    """The facts the app remembers are one file, so two of them must become one."""
    from ivaren.memory.vault import ABOUT_HEADER
    a, b = old / "About Me.md", new / "About Me.md"
    if not (a.is_file() and b.is_file()):
        return
    now = b.read_text(encoding="utf-8")
    if now == ABOUT_HEADER:
        b.unlink()   # only the empty page that the app makes; the old one takes its place
        return
    known = set(now.splitlines())
    facts = [x for x in a.read_text(encoding="utf-8").splitlines() if x.startswith("- ") and x not in known]
    if facts:
        with b.open("a", encoding="utf-8") as f:
            f.write(("" if now.endswith("\n") else "\n") + "\n".join(facts) + "\n")


# --- settings ------------------------------------------------------------------
def _toml(value, table: str = "") -> str:
    if isinstance(value, dict):
        name = lambda k: k if re.fullmatch(r"[\w-]+", k, re.A) else json.dumps(k, ensure_ascii=False)  # noqa: E731
        lines = [f"{name(k)} = {_toml(v)}" for k, v in value.items() if not isinstance(v, dict)]
        for k, v in value.items():
            if isinstance(v, dict):
                lines += ["", f"[{table}{name(k)}]", _toml(v, f"{table}{name(k)}.")]
        return "\n".join(lines)
    if isinstance(value, list):
        return "[" + ", ".join(_toml(v) for v in value) + "]"
    return json.dumps(value, ensure_ascii=False) if isinstance(value, (str, bool)) else str(value)


def _both(older: dict, newer: dict, section: str = "") -> dict:
    """The newer settings win, but what must stay private is added up."""
    out = dict(older)
    for k, v in newer.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            v = _both(out[k], v, k)
        elif isinstance(v, list) and isinstance(out.get(k), list) and (section == "protect" or k.startswith("exclude_")):
            v = out[k] + [x for x in v if x not in out[k]]
        out[k] = v
    return out


def _save(path: Path, text: str, wanted: dict) -> None:
    try:
        ok = tomllib.loads(text) == wanted
    except tomllib.TOMLDecodeError:
        ok = False
    if not ok:   # never save settings that are broken or say something else
        raise ValueError(f"{path} is written in an unusual way")
    temp = path.with_suffix(".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)


def _with_new_names(text: str, moved: list[tuple[Path, Path]]) -> tuple[str, dict]:
    """The settings, where every path into a moved folder leads to its new place. Comments and layout stay."""
    home, found = Path.home(), {}

    def change(value, where: tuple[str, ...]):
        if isinstance(value, dict):
            return {k: change(v, (*where, k)) for k, v in value.items()}
        if isinstance(value, list):
            return [change(v, where) for v in value]
        if not isinstance(value, str):
            return value
        after = value
        if where == ("wake", "model") and value.startswith("hey_jarvis"):
            after = "hey_ivaren"
        elif where == ("stt", "prompt"):
            after = re.sub("jarvis", "Ivaren", value, flags=re.I)
        elif where[0] != "claude":
            path = Path(os.path.expandvars(os.path.expanduser(value)))
            for old, new in moved:
                if path.is_absolute() and path.is_relative_to(old):
                    path = new / path.relative_to(old)
                    after = "~/" + path.relative_to(home).as_posix() if value.startswith("~") else str(path)
                    break
        if after != value:
            found[value] = after
        return after

    wanted = change(tomllib.loads(text), ())
    for before, after in found.items():
        for written in (json.dumps(before, ensure_ascii=False), f"'{before}'"):
            text = text.replace(written, json.dumps(after, ensure_ascii=False))
    return text, wanted


# --- Obsidian ------------------------------------------------------------------
def _obsidian_is_open() -> bool:
    import psutil
    return any((p.info["name"] or "").lower() == "obsidian.exe" for p in psutil.process_iter(["name"]))


def _in_obsidian(settings: Path, folder: Path) -> tuple[dict, list[dict]]:
    """Obsidian's list of folders, and the entries in it for this one."""
    try:
        data = json.loads(settings.read_text(encoding="utf-8"))
        return data, [v for v in data["vaults"].values() if os.path.normcase(v["path"].rstrip("\\/")) == os.path.normcase(str(folder))]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}, []  # no Obsidian, or a list we don't understand


def _tell_obsidian(settings: Path, old: Path, new: Path) -> None:
    """Change this one address in its list, and keep a copy of the list from before."""
    data, mine = _in_obsidian(settings, old)
    if not mine:
        return
    try:
        for vault in mine:
            vault["path"] = str(new)
        shutil.copy2(settings, settings.with_name(settings.name + ".before-ivaren"))
        temp = settings.with_name(settings.name + ".ivaren-new")
        temp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(temp, settings)
    except OSError as e:
        print(f"  Obsidian doesn't know the new folder yet ({e}). In Obsidian, choose 'Open folder as vault': {new}")


# --- all of it -----------------------------------------------------------------
def main() -> int:
    from ivaren.config import load_config, user_config_path   # here: the app imports this file for the names above
    from ivaren.setup_user import save_settings
    home, appdata = Path.home(), Path(os.environ.get("APPDATA") or Path.home())
    programs = Path(os.environ.get("LOCALAPPDATA") or home) / "Programs"
    config, obsidian = user_config_path(), appdata / "obsidian" / "obsidian.json"
    settings, sign_in = (appdata / "Jarvis", config.parent), (home / ".jarvis", home / ".ivaren")
    notes, app = (home / "JarvisVault", home / "IvarenVault"), (programs / "Jarvis", programs / "Ivaren")
    known = [settings, sign_in, (home / WORKSPACE, home / "IvarenWorkspace"), notes, app]

    def moved() -> list[tuple[Path, Path]]:
        return [(old, new) for old, new in known if new.is_dir() and not old.is_dir()]

    if not UNFINISHED.exists() and not any(old.is_dir() for old, _ in known):
        return 0
    try:   # first make sure that the settings can be read and changed: until then, nothing is moved
        texts = [f.read_text(encoding="utf-8-sig") for f in (settings[0] / "config.toml", config) if f.is_file()]
        for text in texts:
            changed, wanted = _with_new_names(text, known)
            if tomllib.loads(changed) != wanted:
                raise ValueError("a folder in it is written in an unusual way: put it between \"quotes\" on one line")
    except (OSError, ValueError) as e:   # a TOML mistake is a ValueError
        print(f"  Your settings (config.toml in {settings[0]} or {settings[1]}) can't be used: {e}\n"
              "  Correct that line, then run setup again. Nothing was moved.")
        return 2

    UNFINISHED.write_text("Setup is still moving your settings and notes. Run it again.\n", encoding="utf-8")
    try:
        if len(texts) == 2:
            both = _both(*map(tomllib.loads, texts))
            _save(config, "# Your own Ivaren settings\n" + _toml(both) + "\n", both)
        for old, new in (settings, sign_in):
            if old.is_dir():
                _move(old, new)
                print(f"  {old} is now {new}")

        for name in ("workspace", "vault"):   # the folders with the usual names; another folder that you chose stays
            old, new = known[2] if name == "workspace" else notes
            paths = load_config().paths
            if not old.is_dir() or not any(p == new or p.is_relative_to(old) for p in (paths.workspace, paths.vault)):
                continue
            fresh = not new.exists()
            try:
                if name == "vault" and _in_obsidian(obsidian, old)[1] and _obsidian_is_open():
                    raise OSError("it is open in Obsidian")
                if name == "vault" and not fresh:
                    _merge_about_me(old, new)
                _move(old, new)
                print(f"  {old} is now {new}")
            except OSError as e:
                if not fresh or new.exists():
                    raise
                if getattr(paths, name) == new:   # keep working with the folder as it is
                    save_settings(config, {"paths": {name: str(old)}})
                print(f"  {old} keeps its name ({e}). To change it, close what uses it and run setup again.")

        if ROOT == app[1] and app[0].is_dir() and not any((app[0] / x).exists() for x in (".git", "src", "setup.ps1")):
            for part in ("data", "logs"):   # what the uninstaller of the old version left
                if (app[0] / part).is_dir():
                    _move(app[0] / part, app[1] / part)
            if not any(app[0].iterdir()):
                app[0].rmdir()

        if config.is_file():
            before = config.read_text(encoding="utf-8-sig")
            after, wanted = _with_new_names(before, moved())
            if after != before:
                _save(config, after, wanted)
    except (OSError, ValueError) as e:
        print(f"  {e}\n  Close Obsidian and the programs that use this folder, then run setup again. Nothing was lost.")
        return 3

    if notes in moved():
        _tell_obsidian(obsidian, *notes)
    for log in load_config().paths.logs.glob("jarvis.log*"):
        try:
            os.rename(log, _free(log.with_name(log.name.replace("jarvis", "before-0.4.0"))))
        except OSError:
            pass   # only a name
    UNFINISHED.unlink()
    return 0


if __name__ == "__main__":
    sys.exit(main())
