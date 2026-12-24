"""copy: put a real copy of src at dest, for consumers that can't follow symlinks."""
from __future__ import annotations

from pathlib import Path

from themer.core.errors import OpError
from themer.core.fs import copy_any, lexists, remove_empty_dirs, remove_path, tree_hash
from themer.ops import inplace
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
        return inplace.prepare(Path(self.spec["dest"]), prev)

    def apply(self, ctx, state, prev):
        src, dest = Path(self.spec["src"]), Path(self.spec["dest"])
        if not lexists(src):
            raise OpError(f"copy source is missing: {src}")
        return inplace.put(ctx, state, dest, lambda out: copy_any(src, out))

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
        return inplace.recover(ctx, entry["state"], Path(entry["spec"]["dest"]))
