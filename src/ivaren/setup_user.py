"""Installer helper: write this user's own settings to %APPDATA%\\Ivaren\\config.toml.

    python -m ivaren.setup_user --mode claude-account --city "Lyon"

Keys are never written here (the installer stores them as user environment variables).
"""
from __future__ import annotations

import argparse
import json
import re
import tomllib
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

from ivaren.claude.auth import MODES
from ivaren.config import user_config_path

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"


def _fetch_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)


def geocode(city: str, fetch: Callable[[str], dict] = _fetch_json) -> dict | None:
    url = f"{GEOCODE_URL}?{urllib.parse.urlencode({'name': city, 'count': 1, 'language': 'en'})}"
    res = (fetch(url) or {}).get("results") or []
    if not res:
        return None
    r = res[0]
    label = ", ".join(x for x in (r.get("name"), r.get("country")) if x)
    return {"label": label, "lat": float(r["latitude"]), "lon": float(r["longitude"])}


def _value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)  # a JSON string is a valid TOML basic string
    raise TypeError(f"unsupported TOML value: {type(v).__name__}")


def _key(name: str) -> str:
    escaped = re.escape(name)
    return rf"""(?:{escaped}|"{escaped}"|'{escaped}')"""


def _comment(line: str) -> str:
    # A # inside a quoted string is part of the value.
    for i, char in enumerate(line):
        if char == "#":
            try:
                tomllib.loads(line[:i])
            except tomllib.TOMLDecodeError:
                continue
            return line[len(line[:i].rstrip()):]
    return ""


def save_settings(path: Path, changes: dict[str, dict]) -> None:
    """Change only these settings ({section: {key: value}}); the others, and the user's comments, stay as they are."""
    try:
        before = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        before = "# Your own Ivaren settings (layered over the shipped config.toml). Not part of the app's files.\n"
    wanted = tomllib.loads(before)
    lines = before.splitlines()
    for section, values in changes.items():
        wanted.setdefault(section, {}).update(values)
        header = re.compile(rf"\s*\[\s*{_key(section)}\s*\]\s*(#.*)?$")
        start = next((i for i, s in enumerate(lines) if header.match(s)), None)
        if start is None:
            lines += ([""] if lines and lines[-1].strip() else []) + [f"[{section}]"]
            start = len(lines) - 1
        for key, value in values.items():
            end = next((i for i in range(start + 1, len(lines)) if re.match(r"\s*\[", lines[i])), len(lines))
            at = next((i for i in range(start + 1, end) if re.match(rf"\s*{_key(key)}\s*=", lines[i])), None)
            new = f"{key} = {_value(value)}"
            if at is None:
                lines.insert(start + 1, new)
            else:
                prefix = lines[at].split("=", 1)[0]
                lines[at] = f"{prefix}= {_value(value)}" + _comment(lines[at])
    text = "\n".join(lines) + "\n"
    try:
        unchanged_else = tomllib.loads(text) == wanted
    except tomllib.TOMLDecodeError:
        unchanged_else = False
    if not unchanged_else:  # an unusual layout: never save a file that is broken or says something else
        raise ValueError(f"couldn't update {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def save_mode(path: Path, mode: str) -> None:
    update_user_config(path, mode=mode)


def update_user_config(path: Path, mode: str | None = None, weather: dict | None = None,
                       cloud_speech: bool | None = None) -> None:
    changes: dict[str, dict] = {}
    if mode is not None:
        if mode not in MODES:
            raise ValueError(f"unknown sign-in mode {mode!r}")
        changes["auth"] = {"mode": mode}
    if weather is not None:
        changes["weather"] = dict(weather)
    if cloud_speech is not None:
        changes["stt"] = {"cloud": "groq" if cloud_speech else ""}
    save_settings(path, changes)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", choices=MODES)
    ap.add_argument("--city")
    ap.add_argument("--cloud-speech", choices=("groq", "off"), help="send voice clips to Groq for transcription")
    args = ap.parse_args()
    weather = None
    if args.city:
        try:
            weather = geocode(args.city)
        except OSError as e:
            print(f"Couldn't look up the city ({e}); weather stays off. Re-run setup later.")
        if args.city and weather is None:
            print(f"City '{args.city}' not found; weather stays off.")
        elif weather:
            print(f"Weather: {weather['label']}")
    update_user_config(user_config_path(), mode=args.mode, weather=weather,
                       cloud_speech=None if args.cloud_speech is None else args.cloud_speech == "groq")
    print(f"Saved your settings to {user_config_path()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
