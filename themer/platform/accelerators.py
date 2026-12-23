"""Keyboard shortcuts as GNOME writes them ('<Super><Shift>e') and as people do (Super+Shift+E).

    label('<Super>slash')      Super+/
    typed('super+shift+e')     '<Super><Shift>e'     (what's typed in themer ui; ValueError says what's wrong)
    canon('<Shift><Super>E')   'super+shift+e'       (the same for every way to write one shortcut)

A terminal never sees the Super key, so themer ui can't ask for a shortcut by having it
pressed: it's typed out instead.
"""
from __future__ import annotations

import re

ORDER = ("Super", "Ctrl", "Alt", "Shift")
MODIFIERS = {"super": "Super", "meta": "Super", "win": "Super", "windows": "Super", "mod4": "Super",
             "ctrl": "Ctrl", "control": "Ctrl", "primary": "Ctrl", "alt": "Alt", "mod1": "Alt", "shift": "Shift"}
GNOME = {"Super": "<Super>", "Ctrl": "<Control>", "Alt": "<Alt>", "Shift": "<Shift>"}

# GNOME's name for a key: how it's shown, and what else it may be typed as
KEYS = {"Return": ("Enter", "enter", "return"), "space": ("Space", "space"), "Tab": ("Tab", "tab"),
        "Escape": ("Esc", "esc", "escape"), "BackSpace": ("Backspace", "backspace"),
        "Delete": ("Del", "del", "delete"), "Insert": ("Insert", "ins", "insert"), "Print": ("PrtSc", "prtsc", "print"),
        "Home": ("Home", "home"), "End": ("End", "end"),
        "Page_Up": ("PgUp", "pgup", "pageup", "page_up"), "Page_Down": ("PgDn", "pgdn", "pagedown", "page_down"),
        "Left": ("←", "left", "←"), "Right": ("→", "right", "→"), "Up": ("↑", "up", "↑"), "Down": ("↓", "down", "↓"),
        "slash": ("/", "/", "slash"), "backslash": ("\\", "\\", "backslash"), "comma": (",", ",", "comma"),
        "period": (".", ".", "period"), "semicolon": (";", ";", "semicolon"), "apostrophe": ("'", "'", "apostrophe"),
        "grave": ("`", "`", "grave"), "minus": ("-", "-", "minus"), "equal": ("=", "=", "equal"),
        "bracketleft": ("[", "[", "bracketleft"), "bracketright": ("]", "]", "bracketright")}
SHOWN = {k.lower(): names[0] for k, names in KEYS.items()} | {"above_tab": "`", "plus": "+"}
TYPED = {name: k for k, names in KEYS.items() for name in names[1:]}
ALONE = re.compile(r"^(F([1-9]|1\d|2[0-4])|XF86\w+|Print)$")     # keys that may be a shortcut on their own


def split(accel: str) -> tuple[list[str], str] | None:
    """'<Shift><Super>e' → (['Super', 'Shift'], 'e'); None if it isn't one."""
    m = re.fullmatch(r"((?:<[^<>]+>)*)([^<>\s]+)", accel.strip())
    if not m:
        return None
    mods = [MODIFIERS.get(n.lower()) for n in re.findall(r"<([^<>]+)>", m[1])]
    if None in mods:
        return None
    return [n for n in ORDER if n in mods], m[2]


def canon(accel: str) -> str:
    parts = split(accel)
    return "+".join([*parts[0], parts[1]]).lower() if parts else ""


def label(accel: str) -> str:
    parts = split(accel)
    if not parts:
        return accel
    mods, key = parts
    name = SHOWN.get(key.lower()) or (key.upper() if len(key) == 1 else key.removeprefix("XF86").replace("_", " "))
    return "+".join([*mods, name])


def typed(text: str) -> str:
    """What someone typed → GNOME's way to write it."""
    text = text.strip()
    if text.startswith("<"):
        parts = split(text)
        if not parts:
            raise ValueError(f"{text} isn't a shortcut: write it like Super+Shift+E")
        mods, words = list(parts[0]), [parts[1]]
    else:
        words = [w for w in re.split(r"[+\s]+", text) if w]
        mods = [MODIFIERS[w.lower()] for w in words if w.lower() in MODIFIERS]
        words = [w for w in words if w.lower() not in MODIFIERS]
    if not words:
        raise ValueError("it needs a key too, like Super+E" if mods else "write it like Super+Shift+E")
    if len(words) > 1:
        raise ValueError(f"one key at a time, with Super, Ctrl, Alt or Shift: not {' and '.join(words)}")
    key = _key(words[0])
    if not set(mods) - {"Shift"} and not ALONE.match(key):
        raise ValueError(f"{label(''.join(GNOME[m] for m in mods) + key)} is for typing: add Super, Ctrl or Alt")
    return "".join(GNOME[m] for m in ORDER if m in mods) + key


def _key(word: str) -> str:
    low = word.lower()
    if low in TYPED:
        return TYPED[low]
    known = {k.lower(): k for k in KEYS}
    if low in known:
        return known[low]
    if re.fullmatch(r"f([1-9]|1\d|2[0-4])", low):
        return word.upper()
    if re.fullmatch(r"XF86\w+", word):
        return word
    if len(word) == 1 and word.isalnum():
        return low
    raise ValueError(f"{word} isn't a key themer knows. Letters, digits, F1 to F24, and names like Space, "
                     "Enter, Left or PgUp work")
