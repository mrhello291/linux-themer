"""The switches in a user's overlay.toml: items they switched off, extensions they added.

    ~/.config/themer/overlay/<profile>/overlay.toml

    [disable]
    items = [
      "extensions/blur-my-shell@aunetx",
      "dconf/ptyxis.ini",
    ]

    [add]
    extensions = [
      "caffeine@patapon.info",          # installed here already; the profile switches it on
    ]

    [resolve]                           # answers to the profile's extension conflicts
    "dash-to-dock@micxgx.gmail.com" = "mine"    # your copy (or "profile": the profile's)
    "ubuntu-dock@ubuntu.com" = "off"            # keep off while applied (or "keep": leave it)

    [choose]                            # where the profile has several and one is used: your pick
    shell = "Graphite-Solid"            # one of the profile's shell themes (shell/<Name>/)
    cursor = "Bibata-Modern-Classic"    # the pointer ("yours": leave it as you have it)
    "icons/Graphite-Colloid" = "Light"  # a pack's variant
    "fonts/monospace" = "Fira Code 10"  # a role's font ("yours": leave the setting alone)

    [order]                             # your order, first first: the first that has it wins
    icons = ["Numix-Circle", "Graphite-Colloid"]
    fonts = ["Symbols Nerd Font", "Noto Color Emoji"]   # fallback fonts

    [prefer]                            # one icon from a pack that wouldn't win it
    firefox = "Graphite-Colloid"

    [shortcuts]                         # the keys that open a part of the profile
    "nova-power@linux-themer/toggle-power" = "<Super>p"

    [cities]                            # the weather's cities, in the order they're shown
    Oslo = [59.91, 10.75]

The file may hold anything else an overlay can (extra [[extension]] tables,
settings, comments). Writing touches only these tables and keeps the rest
of the text exactly as it was; the result is parsed again before it's saved,
so a write can't leave a broken file behind.
"""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from themer.core.errors import ManifestError
from themer.core.fs import atomic_write

HEADER = ("# Your changes to this profile. Kept when the profile updates.\n"
          "# [disable] and [add] are written by `themer ui` / `themer disable` / `themer enable`;\n"
          "# edit them by hand too if you like.\n")
TABLES = {"disable": "items", "add": "extensions"}
_NEXT = re.compile(r"(?m)^[ \t]*\[")


def _load(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        return tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise ManifestError(f"{path}: {e}") from None


def read(path: Path) -> list[str]:
    """The [disable] keys."""
    return [str(k) for k in _load(path).get("disable", {}).get("items", [])]


def read_added(path: Path) -> list[str]:
    """The [add] extension uuids."""
    return [str(k) for k in _load(path).get("add", {}).get("extensions", [])]


def read_chosen(path: Path) -> dict[str, str]:
    """The [choose] picks: {area: name}."""
    return {str(k): str(v) for k, v in _load(path).get("choose", {}).items()}


def read_order(path: Path) -> dict[str, list[str]]:
    return {str(k): [str(n) for n in v] for k, v in _load(path).get("order", {}).items()}


def read_prefer(path: Path) -> dict[str, str]:
    return {str(k): str(v) for k, v in _load(path).get("prefer", {}).items()}


def read_resolve(path: Path) -> dict[str, str]:
    """The [resolve] answers: {uuid: choice}."""
    return {str(k): str(v) for k, v in _load(path).get("resolve", {}).items()}


_BARE = re.compile(r"^[A-Za-z0-9_-]+$")


def _key(k: str) -> str:
    """A TOML key: bare when it can be (shell), quoted otherwise (uuids with @ and .)."""
    return k if _BARE.match(k) else json.dumps(k, ensure_ascii=False)


def _table(name: str, values) -> str:
    if not values:
        return ""
    if isinstance(values, dict):
        body = "".join(f"{_key(k)} = {json.dumps(v, ensure_ascii=False)}\n" for k, v in values.items())
        return f"[{name}]\n{body}"
    body = "".join(f"  {json.dumps(v, ensure_ascii=False)},\n" for v in values)
    return f"[{name}]\n{TABLES[name]} = [\n{body}]\n"


def _set(text: str, name: str, values, empty: bool = False) -> str:
    """text with its [name] table holding values. Without any, the table goes; empty keeps its
    heading ("no cities" isn't the same as not saying)."""
    values = dict(values) if isinstance(values, dict) else list(dict.fromkeys(values))
    m = re.search(rf"(?m)^[ \t]*\[{name}\][ \t]*(#.*)?\n", text)
    if m:
        end = _NEXT.search(text, m.end())
        stop = end.start() if end else len(text)
        new = _table(name, values) or (f"[{name}]\n" if empty else "")
        tail = text[stop:]
        return text[:m.start()] + new + ("\n" if new and tail else "") + tail
    if not values and not empty:
        return text
    base = text if text.strip() else HEADER
    sep = "" if base.endswith("\n\n") else ("\n" if base.endswith("\n") else "\n\n")
    return base + sep + (_table(name, values) or f"[{name}]\n")


def render(text: str, keys: list[str], added: list[str] | None = None,
           resolve: dict[str, str] | None = None, chosen: dict[str, str] | None = None,
           order: dict | None = None, prefer: dict | None = None, shortcuts: dict | None = None,
           cities: dict | None = None) -> str:
    """text with its [disable] table listing keys ([add], [resolve], [choose], [order],
    [prefer], [shortcuts], [cities] too, when given)."""
    out = _set(text, "disable", keys)
    if added is not None:
        out = _set(out, "add", added)
    if resolve is not None:
        out = _set(out, "resolve", resolve)
    if chosen is not None:
        out = _set(out, "choose", chosen)
    if order is not None:
        out = _set(out, "order", {k: v for k, v in order.items() if v})
    if prefer is not None:
        out = _set(out, "prefer", prefer)
    if shortcuts is not None:
        out = _set(out, "shortcuts", shortcuts)
    if cities is not None:
        out = _set(out, "cities", cities, empty=True)
    out = re.sub(r"\n{3,}", "\n\n", out)
    try:
        tomllib.loads(out)
    except tomllib.TOMLDecodeError as e:
        raise ManifestError(f"couldn't update overlay.toml safely: {e}") from None
    return out


def write(path: Path, keys: list[str], added: list[str] | None = None,
          resolve: dict[str, str] | None = None, chosen: dict[str, str] | None = None,
          order: dict | None = None, prefer: dict | None = None, shortcuts: dict | None = None,
          cities: dict | None = None) -> None:
    """Save the [disable] keys, and the other tables when given (None keeps them)."""
    text = path.read_text() if path.is_file() else ""
    if not text and cities is None and not any((keys, added, resolve, chosen, order, prefer, shortcuts)):
        return
    atomic_write(path, render(text, keys, added, resolve, chosen, order, prefer, shortcuts, cities))


def update(path: Path, disabled: list[str] | None = None, added: list[str] | None = None,
           resolve: dict[str, str] | None = None, chosen: dict[str, str] | None = None,
           order: dict | None = None, prefer: dict | None = None, shortcuts: dict | None = None,
           cities: dict | None = None) -> None:
    """Change some tables, keep the others as they are."""
    path.parent.mkdir(parents=True, exist_ok=True)
    write(path, read(path) if disabled is None else disabled, added, resolve, chosen, order, prefer,
          shortcuts, cities)
