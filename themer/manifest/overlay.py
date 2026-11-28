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

The file may hold anything else an overlay can (extra [[extension]] tables,
settings, comments). Writing touches only these two tables and keeps the rest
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


def _table(name: str, values: list[str]) -> str:
    if not values:
        return ""
    body = "".join(f"  {json.dumps(v, ensure_ascii=False)},\n" for v in values)
    return f"[{name}]\n{TABLES[name]} = [\n{body}]\n"


def _set(text: str, name: str, values: list[str]) -> str:
    values = list(dict.fromkeys(values))
    m = re.search(rf"(?m)^[ \t]*\[{name}\][ \t]*(#.*)?\n", text)
    if m:
        end = _NEXT.search(text, m.end())
        stop = end.start() if end else len(text)
        new = _table(name, values)
        tail = text[stop:]
        return text[:m.start()] + new + ("\n" if new and tail else "") + tail
    if not values:
        return text
    base = text if text.strip() else HEADER
    sep = "" if base.endswith("\n\n") else ("\n" if base.endswith("\n") else "\n\n")
    return base + sep + _table(name, values)


def render(text: str, keys: list[str], added: list[str] | None = None) -> str:
    """text with its [disable] table listing keys (and [add] listing added, when given)."""
    out = _set(text, "disable", keys)
    if added is not None:
        out = _set(out, "add", added)
    out = re.sub(r"\n{3,}", "\n\n", out)
    try:
        tomllib.loads(out)
    except tomllib.TOMLDecodeError as e:
        raise ManifestError(f"couldn't update overlay.toml safely: {e}") from None
    return out


def write(path: Path, keys: list[str], added: list[str] | None = None) -> None:
    """Save the [disable] keys, and the [add] extensions when given (None keeps them)."""
    text = path.read_text() if path.is_file() else ""
    if not keys and not added and not text:
        return
    atomic_write(path, render(text, keys, added))
