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
settings, comments). Writing touches only the lines of what changed and keeps the
rest of the text exactly as it was, your comments included (tables.py); the result
is parsed again before it's saved, so a write can't leave a broken file behind.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

from themer.core.errors import ManifestError
from themer.core.fs import atomic_write
from themer.manifest.tables import set_table

HEADER = ("# Your changes to this profile. Kept when the profile updates.\n"
          "# [disable] and [add] are written by `themer ui` / `themer disable` / `themer enable`;\n"
          "# edit them by hand too if you like.\n")
TABLES = {"disable": "items", "add": "extensions"}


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


def _set(text: str, name: str, values, **how) -> str:
    if not isinstance(values, dict):            # a list under one key: [disable] items, [add] extensions
        values, how = {TABLES[name]: list(dict.fromkeys(values))} if values else {}, {"tall": True}
    if values and not text.strip():
        text = HEADER
    return set_table(text, name, values, **how)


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
        out = _set(out, "cities", cities, ordered=True, keep_empty=True)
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
