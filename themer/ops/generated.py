"""generated: a file or folder the engine builds (combined icon theme, merged CSS,
launcher copies).

The builder is a Python callable given at plan time; it's not stored, because
undo never needs it: undo just deletes the output if it's still exactly what we
built. `fingerprint` (a hash of the inputs) is part of the spec, so changed
inputs mean a rebuild.

`owned=True` means the output lives in themer's own data folder, so an edited
copy is simply rebuilt. Outside it (e.g. ~/.local/share/applications) an edit
means the user took the file over.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Callable

from themer.core.errors import OpError
from themer.core.fs import lexists, make_parents, remove_empty_dirs, remove_path, tree_hash
from themer.ops.base import MISSING, MODIFIED, OK, STALE, Check, Op, register


@register
class GeneratedOp(Op):
    kind = "generated"

    def __init__(self, dest, fingerprint: str, build: Callable[[Path], None] | None = None,
                 owned: bool = True, **kw):
        super().__init__(dest=str(dest), fingerprint=fingerprint, owned=owned, **kw)
        self.build = build

    def ident(self):
        return self.spec["dest"]

    def prepare(self, ctx, prev):
        state = dict(prev["state"]) if prev else {"backup": None, "created": [], "hash": None}
        state["next_backup"] = uuid.uuid4().hex[:12]
        return state

    def apply(self, ctx, state, prev):
        if self.build is None:
            raise OpError(f"no builder for {self.spec['dest']}")
        dest = Path(self.spec["dest"])
        if not dest.parent.exists():
            state["created"] = state.get("created", []) + make_parents(dest)
        tmpdir = Path(tempfile.mkdtemp(dir=dest.parent, prefix=f".{dest.name}."))
        try:
            out = tmpdir / dest.name
            self.build(out)
            if not lexists(out):
                raise OpError(f"builder produced nothing for {dest}")
            if lexists(dest):
                ours = state.get("hash") and tree_hash(dest) == state["hash"]
                if ours or self.spec["owned"]:
                    remove_path(dest)
                elif not state.get("backup"):
                    state["backup"] = ctx.backups.stash_as(dest, state["next_backup"])
                else:
                    raise OpError(f"{dest} is occupied again and an older backup is still held")
            os.rename(out, dest)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
        state["hash"] = tree_hash(dest)
        state.pop("next_backup", None)
        return state

    @classmethod
    def check(cls, ctx, entry):
        dest = Path(entry["spec"]["dest"])
        if not lexists(dest):
            return Check(MISSING)
        if tree_hash(dest) != entry["state"].get("hash"):
            return Check(STALE if entry["spec"]["owned"] else MODIFIED, "output was changed")
        return Check(OK)

    @classmethod
    def undo(cls, ctx, entry):
        dest = Path(entry["spec"]["dest"])
        st = entry["state"]
        if lexists(dest):
            if entry["spec"]["owned"] or tree_hash(dest) == st.get("hash"):
                remove_path(dest)
            else:
                ctx.console.warn(f"left {ctx.paths.show(dest)}: it was edited after themer made it")
        if st.get("backup") and ctx.backups.exists(st["backup"]) and not lexists(dest):
            ctx.backups.restore(st["backup"], dest)
        remove_empty_dirs(st.get("created", []))

    @classmethod
    def recover(cls, ctx, entry):
        st = entry["state"]
        nb = st.pop("next_backup", None)
        if nb and ctx.backups.exists(nb):
            st["backup"] = nb
        dest = Path(entry["spec"]["dest"])
        if lexists(dest) and st.get("hash") is None and entry["spec"]["owned"]:
            remove_path(dest)
        if st.get("backup") and ctx.backups.exists(st["backup"]) and not lexists(dest):
            ctx.backups.restore(st["backup"], dest)
        return False
