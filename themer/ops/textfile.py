"""Shared rules for ops that edit a file the user owns (block, keyfile, json).

If the file is a symlink, edits go to the file it points at: that's the user's
real file. Writing through a new temp file would silently turn their symlink
into a plain copy.
"""
from __future__ import annotations

import os
from pathlib import Path

from themer.core.errors import OpError
from themer.core.fs import atomic_write, make_parents


def real_path(path: str | Path) -> Path:
    p = Path(path)
    return Path(os.path.realpath(p)) if p.is_symlink() else p


def read_text(path: str | Path) -> str | None:
    """The file as it is, Windows line ends included (None: there's no file)."""
    p = real_path(path)
    try:
        with p.open(newline="") as f:
            return f.read()
    except FileNotFoundError:
        return None
    except UnicodeDecodeError:
        raise OpError(f"{path} isn't text in UTF-8; themer won't rewrite it") from None


def line_end(text: str) -> str:
    """How the file ends its lines, for the ones themer adds."""
    ends = text.count("\n")
    return "\r\n" if ends and text.count("\r\n") == ends else "\n"


def write_text(path: str | Path, text: str, state: dict) -> None:
    """Write, creating parents if needed; records created folders/file in state once."""
    p = real_path(path)
    if not p.exists():
        if "created_file" not in state:
            state["created_file"] = True
            state["created"] = make_parents(p)
    else:
        state.setdefault("created_file", False)
    atomic_write(p, text)


def drop_if_created_and_empty(path: str | Path, state: dict) -> None:
    from themer.core.fs import remove_empty_dirs
    p = real_path(path)
    if state.get("created_file") and p.exists() and not p.read_text().strip():
        p.unlink()
        remove_empty_dirs(state.get("created", []))
