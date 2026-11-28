"""copy: put a real copy of src at dest, for consumers that can't follow symlinks."""
from __future__ import annotations

import uuid
from pathlib import Path

from themer.core.errors import OpError
from themer.core.fs import copy_any, lexists, make_parents, remove_empty_dirs, remove_path, tree_hash
from themer.ops.base import MISSING, MODIFIED, OK, Check, Op, register


@register
class CopyOp(Op):
    kind = "copy"

    def __init__(self, src, dest, **kw):
        super().__init__(src=str(src), dest=str(dest), src_hash=tree_hash(src) if lexists(src) else None, **kw)

    def ident(self):
        return self.spec["dest"]

    def describe(self):
        return f"{self.spec['dest']} ⇐ {self.spec['src']}"

    def prepare(self, ctx, prev):
        state = dict(prev["state"]) if prev else {"backup": None, "created": [], "hash": None}
        state["next_backup"] = uuid.uuid4().hex[:12]
        return state

    def apply(self, ctx, state, prev):
        src, dest = Path(self.spec["src"]), Path(self.spec["dest"])
        if not lexists(src):
            raise OpError(f"copy source is missing: {src}")
        if lexists(dest):
            ours = state.get("hash") and tree_hash(dest) == state["hash"]
            if ours:
                remove_path(dest)
            elif state.get("backup"):
                raise OpError(f"{dest} is occupied again and an older backup is still held")
            else:
                state["backup"] = ctx.backups.stash_as(dest, state["next_backup"])
        else:
            state["created"] = state.get("created", []) + make_parents(dest)
        copy_any(src, dest)
        state["hash"] = tree_hash(dest)
        state.pop("next_backup", None)
        return state

    @classmethod
    def check(cls, ctx, entry):
        dest = Path(entry["spec"]["dest"])
        if not lexists(dest):
            return Check(MISSING)
        if tree_hash(dest) != entry["state"].get("hash"):
            return Check(MODIFIED, "the copy was edited")
        return Check(OK)

    @classmethod
    def undo(cls, ctx, entry):
        dest = Path(entry["spec"]["dest"])
        st = entry["state"]
        if lexists(dest):
            if tree_hash(dest) == st.get("hash"):
                remove_path(dest)
            else:
                ctx.console.warn(f"left {ctx.paths.show(dest)} in place: it was edited after themer copied it")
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
        # a crash may have left a partial copy: never trust it
        if lexists(dest) and st.get("hash") is None:
            remove_path(dest)
        if st.get("backup") and ctx.backups.exists(st["backup"]) and not lexists(dest):
            ctx.backups.restore(st["backup"], dest)
        return False
