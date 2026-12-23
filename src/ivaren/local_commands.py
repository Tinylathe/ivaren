"""Voice commands handled locally, without an AI call."""
from __future__ import annotations

import re

from ivaren.wake_text import NAME

_RULES = [
    (re.compile(rf"^(?:please\s+)?(?:quit|(?:quit|close|exit)\s+{NAME})[.!?]?$", re.I), "quit"),
    (re.compile(rf"^(?:please\s+)?hide\s+(?:{NAME}|to\s+tray)[.!?]?$", re.I), "hide_dashboard"),
    (re.compile(r"^(?:please\s+)?(?:show|open|bring up)\s+(?:the\s+|my\s+)?dashboard[.!]?$", re.I), "show_dashboard"),
    (re.compile(r"^(?:please\s+)?(?:hide|close)\s+(?:the\s+|my\s+)?dashboard[.!]?$", re.I), "hide_dashboard"),
    (re.compile(r"^(?:please\s+)?(?:mute|go to sleep|stop listening|sleep)(?:\s+now)?[.!]?$", re.I), "mute"),
]


def parse_local_command(text: str) -> str | None:
    t = text.strip()
    for rx, cmd in _RULES:
        if rx.match(t):
            return cmd
    return None
