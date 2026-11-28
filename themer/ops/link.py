"""link: make dest a symlink to src, keeping whatever was there in backups."""
from __future__ import annotations

import os
import uuid
from pathlib import Path

from themer.core.errors import OpError
from themer.core.fs import lexists, make_parents, remove_empty_dirs
from themer.ops.base import (DANGLING, FOREIGN, MISSING, OK, REPLACED, Check, Context, Op,
                             register)


@register
class LinkOp(Op):
    kind = "link"

    def __init__(self, src, dest, **kw):
        super().__init__(src=str(src), dest=str(dest), **kw)

    def ident(self):
        return self.spec["dest"]

    def describe(self):
        return f"{self.spec['dest']} → {self.spec['src']}"

    def prepare(self, ctx, prev):
        state = dict(prev["state"]) if prev else {"backup": None, "created": []}
        state["next_backup"] = uuid.uuid4().hex[:12]
        return state

    def apply(self, ctx: Context, state: dict, prev):
        src, dest = self.spec["src"], Path(self.spec["dest"])
        if not lexists(src):
            raise OpError(f"link source is missing: {src}")
        if dest.is_symlink() and os.readlink(dest) == src:
            state.pop("next_backup", None)
            return state
        if lexists(dest):
            ours = prev is not None and dest.is_symlink() and os.readlink(dest) == prev["spec"]["src"]
            if ours:
                dest.unlink()
            elif state.get("backup"):
                raise OpError(f"{dest} is occupied again and an older backup is still held")
            else:
                state["backup"] = ctx.backups.stash_as(dest, state["next_backup"])
        else:
            state["created"] = state.get("created", []) + make_parents(dest)
        os.symlink(src, dest)
        state.pop("next_backup", None)
        return state

    @classmethod
    def check(cls, ctx, entry):
        src, dest = entry["spec"]["src"], Path(entry["spec"]["dest"])
        if dest.is_symlink():
            target = os.readlink(dest)
            if target != src:
                return Check(FOREIGN, f"now points at {target}")
            if not os.path.exists(dest):
                return Check(DANGLING, f"{src} no longer exists")
            return Check(OK)
        if lexists(dest):
            return Check(REPLACED, "a real file/folder replaced our link")
        return Check(MISSING)

    @classmethod
    def undo(cls, ctx, entry):
        src, dest = entry["spec"]["src"], Path(entry["spec"]["dest"])
        st = entry["state"]
        if dest.is_symlink() and os.readlink(dest) == src:
            dest.unlink()
        if st.get("backup") and ctx.backups.exists(st["backup"]):
            if lexists(dest):
                ctx.console.warn(f"{ctx.paths.show(dest)} was changed by someone else; "
                                 f"its original is kept in {ctx.paths.show(ctx.backups.root / st['backup'])}")
            else:
                ctx.backups.restore(st["backup"], dest)
        remove_empty_dirs(st.get("created", []))

    @classmethod
    def recover(cls, ctx, entry):
        st = entry["state"]
        nb = st.pop("next_backup", None)
        if nb and ctx.backups.exists(nb):
            st["backup"] = nb
        if cls.check(ctx, entry).status == OK:
            return True
        cls.undo(ctx, entry)  # put back anything half-moved
        return False
