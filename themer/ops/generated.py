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

from pathlib import Path
from typing import Callable

from themer.core.errors import OpError
from themer.core.fs import lexists, remove_empty_dirs, remove_path, tree_hash
from themer.ops import inplace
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
        return inplace.prepare(Path(self.spec["dest"]), prev)

    def apply(self, ctx, state, prev):
        if self.build is None:
            raise OpError(f"no builder for {self.spec['dest']}")
        return inplace.put(ctx, state, Path(self.spec["dest"]), self.build, replace_any=self.spec["owned"])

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
        return inplace.recover(ctx, entry["state"], Path(entry["spec"]["dest"]))
