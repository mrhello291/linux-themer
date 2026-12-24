"""Putting a finished file or folder in place of what's there, for copy and generated.

The new one is made right next to its place and only then moved in, whole. So a disk that
fills up, or a run that dies halfway, leaves what was there before, and never half a file
that looks like an edit of yours. In order, with what the journal knows at each step:

    prepare   names for the new one and for a backup are chosen          (journal: the names)
    make      the new one is written under its name
    set aside something that isn't themer's goes to the backups
    record    the new one's hash                                         (journal: + "landing")
    move in   by one rename (a folder: the old one out first, then the new one in)

After a crash the journal therefore says whose file is there: with "landing" recorded and
matching it's the new one; otherwise it's what was there before, which is left alone.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Callable

from themer.core.errors import OpError
from themer.core.fs import lexists, make_parents, remove_empty_dirs, remove_path, tree_hash


def prepare(dest: Path, prev: dict | None) -> dict:
    state = dict(prev["state"]) if prev else {"backup": None, "created": [], "hash": None}
    state["next_backup"] = uuid.uuid4().hex[:12]
    state["making"] = f".{dest.name}.{state['next_backup']}"
    return state


def _beside(dest: Path, state: dict) -> tuple[Path, Path]:
    """Where the new one is made and the old folder waits: in the same folder, so that moving
    them is a rename."""
    return dest.with_name(state["making"] + ".new"), dest.with_name(state["making"] + ".old")


def put(ctx, state: dict, dest: Path, make: Callable[[Path], None], replace_any: bool = False) -> dict:
    """make(path) writes the new one; it ends up at dest. replace_any: dest is themer's whatever
    is in it (an edited one is simply made again)."""
    new, old = _beside(dest, state)
    made = make_parents(dest)
    try:
        make(new)
        if not lexists(new):
            raise OpError(f"nothing was made for {dest}")
        landing = tree_hash(new)
        ours = replace_any or (state.get("hash") and lexists(dest) and tree_hash(dest) == state["hash"])
        if lexists(dest) and not ours:
            if state.get("backup"):
                raise OpError(f"{dest} is occupied again and an older backup is still held")
            state["backup"] = ctx.backups.stash_as(dest, state["next_backup"])
        state["created"] = state.get("created", []) + made
        state["landing"] = landing
        ctx.record(state)
        _move_in(new, old, dest)
    except BaseException:           # Ctrl-C too
        _put_back(new, old, dest)
        remove_empty_dirs(made)
        raise
    _tidy(new, old)
    state["hash"] = landing
    for name in ("next_backup", "making", "landing"):
        state.pop(name, None)
    return state


def _move_in(new: Path, old: Path, dest: Path) -> None:
    folder = any(p.is_dir() and not p.is_symlink() for p in (new, dest))
    if folder and lexists(dest):    # a folder can't be replaced in one step
        os.rename(dest, old)
    os.replace(new, dest)


def _put_back(new: Path, old: Path, dest: Path) -> None:
    if lexists(old) and not lexists(dest):
        os.rename(old, dest)
    _tidy(new, old)


def _tidy(*leftovers: Path) -> None:
    for p in leftovers:
        try:
            remove_path(p)
        except OSError:
            pass                    # it's in nobody's way


def recover(ctx, state: dict, dest: Path) -> bool:
    """After a run that died or failed: did the new one get there? If not, what was there
    before is back in its place."""
    names = {k: state.pop(k, None) for k in ("next_backup", "making", "landing")}
    aside = names["next_backup"] if names["next_backup"] and ctx.backups.exists(names["next_backup"]) else None
    if aside:
        state["backup"] = aside
    if names["making"]:
        _put_back(*_beside(dest, names), dest)
    if names["landing"] and lexists(dest) and tree_hash(dest) == names["landing"]:
        state["hash"] = names["landing"]
        return True
    if aside and not lexists(dest):
        ctx.backups.restore(aside, dest)
    if not lexists(dest) and not state.get("hash"):     # it was the first time: the folders made for it
        remove_empty_dirs(state.get("created", []))
    return False
