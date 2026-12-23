"""Until version 0.3.1 this app was called Jarvis. Setup runs this, so that whoever used it then keeps everything: their
settings, sign-in, files and notes get the new name. The text of a note is never changed, and no file is ever replaced.
It can run again at any time: it continues where it stopped.

    python -m ivaren.old_name [--other-copy]     0 = done, 2 = a setting needs your help, 3 = something is in use

--other-copy: an older version in another folder still uses the old settings. They stay; only the private list is copied.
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
APPDATA = Path(os.environ.get("APPDATA") or Path.home())
UNFINISHED = APPDATA / "Ivaren.unfinished"   # while this file exists, the app doesn't start (setup.ps1 makes it too)
UNFINISHED_TEXT = "The update of Ivaren didn't finish. Run setup again: it says what is missing. Nothing was lost."
KEY_VAR = "JARVIS_ANTHROPIC_API_KEY"
WORKSPACE = "JarvisWorkspace"
PRIVATE = (".jarvis", r"AppData\Roaming\Jarvis")   # stay off limits to the AI, in case a copy is left somewhere
MARKERS = (".jarvis", r"roaming\jarvis")
BEFORE = "(before 0.4.0)"
TUNED = ("threshold", "speaking_threshold", "candidate_threshold")   # [wake] numbers that fit one wake word only


# --- folders -------------------------------------------------------------------
def _is_link(p: Path) -> bool:
    return p.is_symlink() or getattr(os.lstat(p), "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1)


def _free(p: Path) -> Path:
    names = (p.with_name(f"{p.stem} {BEFORE}{f' {n}' if n > 1 else ''}{p.suffix}") for n in range(1, 1000))
    return p if not os.path.lexists(p) else next(n for n in names if not os.path.lexists(n))


def _remove_empty(folder: Path) -> None:
    try:
        folder.rmdir()
    except PermissionError:   # Windows marks a folder with its own icon as read-only
        os.chmod(folder, stat.S_IRWXU)
        folder.rmdir()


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
    _remove_empty(old)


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
def _value(v) -> str:
    if isinstance(v, dict):
        return "{" + ", ".join(f"{_key(k)} = {_value(x)}" for k, x in v.items()) + "}"
    if isinstance(v, list):
        return "[" + ", ".join(map(_value, v)) + "]"
    return json.dumps(v, ensure_ascii=False) if isinstance(v, (str, bool)) else str(v)


def _key(name: str) -> str:
    return name if re.fullmatch(r"[\w-]+", name, re.A) else json.dumps(name, ensure_ascii=False)


def _toml(data: dict, table: str = "") -> str:
    lines = [f"{_key(k)} = {_value(v)}" for k, v in data.items() if not isinstance(v, dict)]
    for k, v in data.items():
        if isinstance(v, dict):
            lines += ["", f"[{table}{_key(k)}]", _toml(v, f"{table}{_key(k)}.")]
    return "\n".join(lines)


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
    """Save the settings, and keep a copy of the ones from before."""
    try:
        ok = tomllib.loads(text) == wanted
    except tomllib.TOMLDecodeError:
        ok = False
    if not ok:   # an unusual layout: write them anew
        text = "# Your own Ivaren settings\n" + _toml(wanted) + "\n"
    if path.is_file() and tomllib.loads(path.read_text(encoding="utf-8-sig")) != wanted:
        shutil.copy2(path, _free(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())   # a power cut must not leave an empty file
    os.replace(temp, path)


def _drop_old_sensitivity(file: Path, older: dict, newer: dict) -> None:
    """Numbers set for the old wake word say nothing about the new one, so they are taken out of the old settings (a
    copy of the file is kept). For a wake word of the user's own that stays in use, they stay."""
    wake = older.get("wake", {})
    mine = str(wake.get("model", "hey_jarvis"))   # not written down: the wake word the old version came with
    kept = mine == newer.get("wake", {}).get("model", mine) and not mine.startswith("hey_jarvis")
    if kept or not any(k in wake for k in TUNED):
        return
    for k in TUNED:
        wake.pop(k, None)
    line = rf"(?m)^[ \t]*(?:wake\.)?(?:{'|'.join(TUNED)})[ \t]*=.*\n?"
    _save(file, re.sub(line, "", file.read_text(encoding="utf-8-sig")), older)
    print("  Ivaren has a new wake word, so your old sensitivity settings for it were left out. A copy of your old settings is kept.")


def _new_name(text: str) -> str:
    return re.sub("jarvis", lambda m: "Ivaren" if m[0][0].isupper() else "ivaren", text, flags=re.I)


def _with_new_names(text: str, moved: list[tuple[Path, Path]]) -> tuple[str, dict]:
    """The settings, where every path into a moved folder leads to its new place. Comments and layout stay."""
    home, found = Path.home(), {}

    def written(path: Path, like: str) -> str:
        return "~/" + path.relative_to(home).as_posix() if like.startswith("~") and path.is_relative_to(home) else str(path)

    def change(value: str, where: tuple[str, ...]) -> list[str]:
        """The new text, and for a private file or word: what has to be private too."""
        if where in (("protect", "keywords"), ("nightly", "exclude_dirs")):
            return [value, _new_name(value)]
        if where == ("wake", "model") and value.startswith("hey_jarvis"):
            return ["hey_ivaren"]
        if where == ("stt", "prompt"):
            return [_new_name(value)]
        if where[0] == "claude":
            return [value]
        path = Path(os.path.normpath(ROOT / os.path.expandvars(os.path.expanduser(value))))   # as config.py reads it
        for old, new in moved:
            if path.is_relative_to(old):
                path = new / path.relative_to(old)
                value = written(path, value)
                break
        older = []   # both folders had this file, so the older one lies beside it
        for part in (path, *path.parents) if where in (("protect", "paths"), ("nightly", "exclude_paths")) else ():
            # Look only where something was moved: another drive can be locked.
            if any(part.parent.is_relative_to(new) for _, new in moved) and part.parent.is_dir():
                start = f"{part.stem} {BEFORE}".lower()
                older += [f / path.relative_to(part) for f in sorted(part.parent.iterdir()) if f.name.lower().startswith(start)]
        return [value, *(written(f, value) for f in older if f.exists())]

    def walk(value, where: tuple[str, ...]):
        if isinstance(value, dict):
            return {k: walk(v, (*where, k)) for k, v in value.items()}
        if isinstance(value, list):
            out = []
            for v in value:
                new = change(v, where) if isinstance(v, str) else [walk(v, where)]
                new = new[:1] + [x for x in new[1:] if x not in out and x not in value and x != new[0]]
                found.update({v: new} if isinstance(v, str) and new != [v] else {})
                out += new
            return out
        if isinstance(value, str) and (new := change(value, where)[0]) != value:
            found[value] = [new]
            return new
        return value

    wanted = walk(tomllib.loads(text), ())
    text = text.replace("# Your own Jarvis settings", "# Your own Ivaren settings")
    for before, after in found.items():
        for literal in (json.dumps(before, ensure_ascii=False), f"'{before}'"):
            text = text.replace(literal, ", ".join(json.dumps(x, ensure_ascii=False) for x in after))
    return text, wanted


# --- Obsidian ------------------------------------------------------------------
def _obsidian_is_open() -> bool:
    import psutil
    return any((p.info["name"] or "").lower() == "obsidian.exe" for p in psutil.process_iter(["name"]))


def _in_obsidian(settings: Path, folder: Path) -> tuple[dict, list[dict]]:
    """Obsidian's list of folders, and the entries in it for this one or a folder in it."""
    try:
        data = json.loads(settings.read_text(encoding="utf-8"))
        return data, [v for v in data["vaults"].values() if Path(v["path"]).is_relative_to(folder)]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}, []  # no Obsidian, or a list we don't understand


def _tell_obsidian(settings: Path, old: Path, new: Path) -> None:
    """Change only these addresses in its list, and keep a copy of the list from before."""
    data, mine = _in_obsidian(settings, old)
    if not mine:
        return
    try:
        for vault in mine:
            vault["path"] = str(new / Path(vault["path"]).relative_to(old))
        shutil.copy2(settings, settings.with_name(settings.name + ".before-ivaren"))
        temp = settings.with_name(settings.name + ".ivaren-new")
        temp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(temp, settings)
    except OSError as e:
        print(f"  Obsidian doesn't know the new folder yet ({e}). In Obsidian, choose 'Open folder as vault': {mine[0]['path']}")


# --- all of it -----------------------------------------------------------------
def _move_notes_or_files(name: str, old: Path, new: Path, config: Path, obsidian: Path) -> None:
    """The folders with the usual names. Another folder that the user chose stays where it is."""
    from ivaren.config import load_config
    from ivaren.setup_user import save_settings
    paths = load_config().paths
    if not old.is_dir() or not any(p == new or p.is_relative_to(old) for p in (paths.workspace, paths.vault)):
        return
    fresh = not os.path.lexists(new)
    link = not fresh and (_is_link(old) or _is_link(new))   # the files are really somewhere else: never move those
    try:
        if link:
            raise OSError(f"it or {new.name} is a link to another folder")
        if _in_obsidian(obsidian, old)[1] and _obsidian_is_open():
            raise OSError("it is open in Obsidian")
        if name == "vault" and not fresh:
            _merge_about_me(old, new)
        _move(old, new)
        print(f"  {old} is now {new}")
    except OSError as e:
        if not link and (not fresh or new.exists()):
            raise
        if getattr(paths, name) == new:   # keep working with the folder as it is
            keep = {"paths": {name: str(old)}}
            try:
                save_settings(config, keep)
            except ValueError:   # an unusual layout: write them anew
                _save(config, "", _both(tomllib.loads(config.read_text(encoding="utf-8-sig")), keep))
        print(f"  {old} keeps its name: {e}." + ("" if link else " To change it, close what uses it and run setup again."))


def _is_ours(text: str, defaults: Path) -> bool:
    """Is this settings file from this app? When in doubt, a list of private folders must not be forgotten."""
    if "# Your own Jarvis settings" in text or re.search(r"""^\s*(\[?\s*["']?protect|\[\s*nightly)""", text, re.M):
        return True
    try:
        names = set(tomllib.loads(text))
    except tomllib.TOMLDecodeError:
        return False
    return bool(names) and names <= set(tomllib.loads(defaults.read_text(encoding="utf-8")))


def _run(other_copy: bool) -> int:
    from ivaren.config import DEFAULT_CONFIG, load_config, user_config_path   # here: the app imports this file for the names above
    home, config, obsidian = Path.home(), user_config_path(), APPDATA / "obsidian" / "obsidian.json"
    programs = Path(os.environ.get("LOCALAPPDATA") or home) / "Programs"
    settings, sign_in = (APPDATA / "Jarvis", config.parent), (home / ".jarvis" / "codex", home / ".ivaren" / "codex")
    work, notes, app = (home / WORKSPACE, home / "IvarenWorkspace"), (home / "JarvisVault", home / "IvarenVault"), (programs / "Jarvis", programs / "Ivaren")
    known = [settings, sign_in, (home / ".jarvis", home / ".ivaren"), work, notes, app]

    def moved() -> list[tuple[Path, Path]]:
        return [(old, new) for old, new in known if new.is_dir() and not old.is_dir()]

    # Other programs are called Jarvis too: take only what this app made.
    before = settings[0] / "config.toml"
    folders = any(old.is_dir() for old, _ in (sign_in, work, notes))
    ours = before.is_file() and (folders or _is_ours(before.read_text(encoding="utf-8-sig", errors="replace"), DEFAULT_CONFIG))
    left = ROOT == app[1] and app[0].is_dir() and {x.name for x in app[0].iterdir()} <= {"data", "logs"}   # by its uninstaller
    started = UNFINISHED.exists() and UNFINISHED.read_text(encoding="utf-8", errors="replace").startswith("moving")
    if not (ours or folders or left or started):
        UNFINISHED.unlink(missing_ok=True)
        return 0

    if not started:
        UNFINISHED.parent.mkdir(parents=True, exist_ok=True)
        UNFINISHED.write_text("setup\n", encoding="utf-8")
    texts = []
    for file in ([before] if ours else []) + ([config] if config.is_file() else []):
        try:   # can the app use these settings? Until then, nothing is moved
            load_config(user=file)
        except Exception as e:   # a wrong word or number can fail in many ways
            if isinstance(e, OSError) or isinstance(e.__cause__, OSError):
                raise
            print(f"  Your settings file can't be used: {file}. {str(e).removeprefix(f'Cannot read {file}: ')}\n"
                  "  Correct that line, then run setup again. Nothing was moved.")
            return 2
        texts.append(tomllib.loads(file.read_text(encoding="utf-8-sig")))

    if other_copy and not started:
        if ours:
            mine = texts[1] if len(texts) == 2 else {}
            private = {"protect": texts[0].get("protect", {}),
                       "nightly": {k: v for k, v in texts[0].get("nightly", {}).items() if k.startswith("exclude_")}}
            both = _both({k: v for k, v in private.items() if v}, mine)
            if both != mine:
                _save(config, "", both)
        UNFINISHED.unlink()
        return 0

    UNFINISHED.write_text("moving\n", encoding="utf-8")
    if ours:   # before anything is renamed, so that a move that stops halfway can't bring the old numbers along
        _drop_old_sensitivity(before, texts[0], texts[1] if len(texts) == 2 else {})
    if len(texts) == 2:
        _save(config, "", _both(*texts))
    if ours:
        settings[1].mkdir(parents=True, exist_ok=True)
        for file in sorted(settings[0].iterdir()):   # not glob: that hides a folder it can't read
            if re.fullmatch(r"config.*\.(toml|tmp)", file.name, re.I):
                os.rename(file, _free(settings[1] / file.name))
        print(f"  Your settings are now in {settings[1]}")
    if sign_in[0].is_dir():
        _move(*sign_in)
    for old in (settings[0], sign_in[0].parent):
        if old.is_dir() and not any(old.iterdir()):
            _remove_empty(old)
    for name, pair in (("workspace", work), ("vault", notes)):
        _move_notes_or_files(name, *pair, config, obsidian)
    if left:
        for part in app[0].iterdir():
            _move(part, app[1] / part.name)
        _remove_empty(app[0])

    if config.is_file():
        text = config.read_text(encoding="utf-8-sig")
        after, wanted = _with_new_names(text, moved())
        if after != text or wanted != tomllib.loads(text):
            _save(config, after, wanted)
    paths = load_config().paths
    for pair in moved():
        _tell_obsidian(obsidian, *pair)
    for log in paths.logs.glob("jarvis.log*"):
        try:
            os.rename(log, _free(log.with_name(log.name.replace("jarvis", "before-0.4.0"))))
        except OSError:
            pass   # only a name
    for folder in notes:
        if folder != paths.vault and folder.is_dir() and any(folder.rglob("*.md")):
            print(f"  There are also notes in {folder}. Ivaren uses {paths.vault}.")
    UNFINISHED.unlink()
    return 0


def main(other_copy: bool = False) -> int:
    from ivaren.config import ConfigError
    try:
        return _run(other_copy)
    except (OSError, ConfigError) as e:
        print(f"  {e}\n  Close Obsidian and the programs that use this, then run setup again. Nothing was lost.")
        return 3


if __name__ == "__main__":
    sys.exit(main("--other-copy" in sys.argv))
