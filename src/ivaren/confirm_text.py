"""Interpret a spoken yes/no answer. Anything unclear is None (callers treat None as NO).

A yes only counts when the whole answer is a yes. "I didn't say yes" and "are you sure?" contain a yes word,
but they don't agree to anything.
"""
from __future__ import annotations

import re

from ivaren.wake_text import NAME

_ACTION = re.compile(  # only after a yes: "yes, please delete it"
    r"(?:delete|remove|send|install|uninstall|run|start|open|close|overwrite|replace|save|move|rename|empty"
    r"|post|publish|buy|pay|push|click|press|submit|restart|shut down)"
    r" (?:it|that|them|this|these|those|everything|all of (?:it|them))(?= |$)")
_AGREE = re.compile(
    r"(?:yes|yeah|yep|yup|yes yes|sure|of course|absolutely|definitely|certainly|affirmative|confirm(?:ed)?|correct"
    r"|please do|do it|do that|go ahead|go for it|i confirm|i agree|i(?:'m| am) sure|you (?:can|may)(?: do (?:it|that))?)(?= |$)")
_FILLER = re.compile(rf"(?:please|{NAME}|hey|um|uh|er|ah|oh|well|ok|okay|alright|right|thanks|thank you|and|now|sir)(?= |$)")
_NO = re.compile(r"\b(no|nope|nah|cancel|stop|don't|do not|abort|negative|never mind|leave it)\b")
_UNSURE = re.compile(r"\b(maybe|not sure|don't know|do not know|later)\b")


def _only_agrees(words: str) -> bool:
    agreed = False
    while words:
        m = _AGREE.match(words)
        agreed = agreed or bool(m)
        m = m or _FILLER.match(words) or (agreed and _ACTION.match(words))
        if not m:
            return False
        words = words[m.end():].lstrip()
    return agreed


def parse_yes_no(text: str) -> bool | None:
    lowered = text.lower().replace("’", "'")
    words = " ".join(re.sub(r"[^\w\s']", " ", lowered).split())
    if not words or "?" in lowered or _UNSURE.search(words):
        return None
    if _only_agrees(words):
        return True
    # A no next to a yes ("no, do it") is unclear. Both answers mean no to the caller.
    return False if _NO.search(words) and not re.search(r"\b(yes|yeah|yep|yup|sure|do it|go ahead)\b", words) else None
