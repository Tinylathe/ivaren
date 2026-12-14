"""Which clicks and keys need a spoken yes: the ones that delete, send, buy, install or submit (pure, no Win32 calls).

Windows tells the name of most buttons. One that has no name, such as an icon drawn by a web page, can't be
recognised here; the AI is told to ask about those itself.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PureWindowsPath

from jarvis.computer.guard import WindowInfo

BUTTON, INPUT, ITEM, OTHER = "button", "input", "item", "other"


@dataclass(frozen=True)
class Element:
    """What Windows says is under the pointer, or has the keyboard."""
    name: str = ""
    kind: str = OTHER


_RISKY = re.compile(
    r"(?<!\w)(delete|remove|erase|discard|don['’]t save|empty|uninstall|install|send|submit|post|publish|tweet|buy"
    r"|purchase|pay|place (your |the )?order|order now|check ?out|subscribe|donate|transfer|confirm|overwrite|replace"
    r"|reset|move to (the )?(recycle bin|trash)|recycle bin|trash"
    r"|supprimer|effacer|ne pas enregistrer|vider|désinstaller|installer|envoyer|soumettre|publier|poster|acheter"
    r"|payer|commander|passer (la |ma )?commande|s['’]abonner|transférer|virement|confirmer|valider|écraser|remplacer"
    r"|réinitialiser|corbeille)(?!\w)", re.I)
_AGREES = re.compile(r"^(yes|oui)\b", re.I)
_GOES_ON = re.compile(r"^(ok|okay|continue|continuer|proceed|next|suivant|finish|terminer|allow|autoriser)\b", re.I)
_LOOKS_UP = re.compile(r"search|find|address|\burl\b|filter|file ?name|recherche|adresse|filtrer|nom (du|de) fichier", re.I)
_EDITORS = {"notepad.exe", "notepad++.exe", "winword.exe", "excel.exe", "powerpnt.exe", "onenote.exe", "wordpad.exe",
            "code.exe", "obsidian.exe"}


def _short(name: str) -> str:
    name = " ".join(name.split())
    return name if len(name) <= 40 else name[:40].rstrip() + "…"


def is_risky(el: Element | None, window: WindowInfo | None) -> bool:
    if el is None or not el.name.strip():
        return False
    name = " ".join(el.name.split())
    if el.kind == BUTTON:
        if len(name) <= 80 and _RISKY.search(name) or _AGREES.match(name):
            return True
        return bool(_GOES_ON.match(name) and window and _RISKY.search(window.title))
    if el.kind == INPUT:
        return False
    # Plain text can be a button that a web page drew itself, but a sentence about deleting is only a sentence.
    return len(name.split()) <= 3 and bool(_RISKY.search(name))


def click_question(action: str, target: Element | None, window: WindowInfo | None) -> str | None:
    if not is_risky(target, window):
        return None
    if action == "drag":
        return f"Shall I drop it on {_short(target.name)}?"
    return f"Shall I click {_short(target.name)}?"


def key_question(parts: list[str], text: str | None, focused: Element | None, window: WindowInfo | None) -> str | None:
    """parts: the pressed keys, normalized. text: typed text, where a line break is the Enter key."""
    keys = set(parts)
    mods = keys & {"ctrl", "alt", "shift", "win"}
    enter = "enter" in keys or "\n" in (text or "")
    kind = focused.kind if focused else None
    app = PureWindowsPath(window.exe or "").name.lower() if window else ""
    if ("delete" in keys or keys == {"ctrl", "d"}) and kind != INPUT and app not in _EDITORS:
        return "Shall I press Delete?"
    if (enter or "space" in keys) and is_risky(focused, window):
        return f"Shall I press {_short(focused.name)}?"
    if enter and "shift" not in mods and app not in _EDITORS:
        if mods & {"ctrl", "alt"}:
            return "That may send something. Shall I press it?"
        harmless = kind in (BUTTON, ITEM) or (focused is not None and _LOOKS_UP.search(focused.name))
        if not harmless:
            return "Pressing Enter may send or submit this. Shall I go ahead?"
    return None
