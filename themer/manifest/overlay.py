"""The [disable] table of a user's overlay.toml: which items they switched off.

    ~/.config/themer/overlay/<profile>/overlay.toml

    [disable]
    items = [
      "extensions/blur-my-shell@aunetx",
      "dconf/ptyxis.ini",
    ]

The file may hold anything else an overlay can (extra [[extension]] tables,
settings, comments). Writing touches only the [disable] table and keeps the
rest of the text exactly as it was; the result is parsed again before it's
saved, so a write can't leave a broken file behind.
"""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from themer.core.errors import ManifestError
from themer.core.fs import atomic_write

HEADER = ("# Your changes to this profile. Kept when the profile updates.\n"
          "# [disable] is written by `themer ui` / `themer disable`; edit it by hand too if you like.\n")
_TABLE = re.compile(r"(?m)^[ \t]*\[disable\][ \t]*(#.*)?\n")
_NEXT = re.compile(r"(?m)^[ \t]*\[")


def read(path: Path) -> list[str]:
    if not path.is_file():
        return []
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise ManifestError(f"{path}: {e}") from None
    return [str(k) for k in data.get("disable", {}).get("items", [])]


def _table(keys: list[str]) -> str:
    if not keys:
        return ""
    body = "".join(f"  {json.dumps(k, ensure_ascii=False)},\n" for k in keys)
    return f"[disable]\nitems = [\n{body}]\n"


def render(text: str, keys: list[str]) -> str:
    """text with its [disable] table replaced by one listing keys (removed if empty)."""
    keys = list(dict.fromkeys(keys))
    m = _TABLE.search(text)
    if m:
        end = _NEXT.search(text, m.end())
        stop = end.start() if end else len(text)
        new = _table(keys)
        tail = text[stop:]
        out = text[:m.start()] + new + ("\n" if new and tail else "") + tail
    else:
        base = text if text.strip() else HEADER
        sep = "" if base.endswith("\n\n") else ("\n" if base.endswith("\n") else "\n\n")
        out = base + (sep + _table(keys) if keys else "")
    out = re.sub(r"\n{3,}", "\n\n", out)
    try:
        tomllib.loads(out)
    except tomllib.TOMLDecodeError as e:
        raise ManifestError(f"couldn't update the [disable] table safely: {e}") from None
    return out


def write(path: Path, keys: list[str]) -> None:
    text = path.read_text() if path.is_file() else ""
    if not keys and not text:
        return
    atomic_write(path, render(text, keys))
