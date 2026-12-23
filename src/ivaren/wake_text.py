"""Text-side wake word handling (bare "ivaren" fallback) and Whisper noise filtering."""
from __future__ import annotations

import re

_FILLER = r"(?:uh|um|so|oh|ah|well)"
_HEY = r"(?:heya?|he|hay|hei|ey|hi|ok|okay|yo|a)"
# The name is made up, so it is written as it sounds: Evarin, Avaren, Yavarren, Ivarens, Varen. No English word fits this.
NAME = r"(?:(?:[iyea]{1,2}v[aeo]h?rr?[aeiou]|var[ae])n[sd]?)"
# After "hey" more is allowed ("Hey, Veron", "Hey, a Vahren"). Alone, that could be a person's name.
_HEY_NAME = rf"{_HEY}\W+(?:{NAME}|(?:(?:a|of)\s)?v[ae]h?rr?[aeio]n[sd]?)"
# optionally after one filler word ("Uh, hey Ivaren, ...")
_WAKE = re.compile(rf"^\W*(?:{_FILLER}\W+)?(?:(?:{_HEY}\W+)?{_HEY_NAME}|{NAME})\b\W*(.*)$", re.I | re.S)
# With an accent, "Hey Ivaren" often comes out as "Hey Ivan" or "Ivan." ("Ivan is here" is about somebody).
_IVAN = re.compile(rf"^\W*(?:(?:{_HEY}\W+){{1,2}}[iy]van\b(?!['\u2019])|[iy]van(?=[.,!?]))\W*(.*)$", re.I | re.S)

_NOISE = {
    "you", "you.", "thank you", "thank you.", "thanks.", "thanks for watching", "thanks for watching!",
    "thanks for watching.", "bye", "bye.", ".", "...", "okay.", "hmm", "hmm.", "uh", "um",
}


def strip_wake_prefix(text: str, sounded_like_it: bool = False) -> tuple[bool, str]:
    """sounded_like_it: the wake word model half recognised the name, so "Ivan" counts too."""
    m = _WAKE.match(text) or (_IVAN.match(text) if sounded_like_it else None)
    if not m:
        return False, text
    return True, m.group(1).strip()


def is_noise_transcript(text: str) -> bool:
    t = text.strip().lower()
    return len(t) <= 1 or t in _NOISE
