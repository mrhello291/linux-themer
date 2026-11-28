"""run: a profile hook script, the escape hatch for anything the other ops can't do.

Hooks are code from the profile, so they only run with --allow-hooks or after
the person confirms. The undo script is copied into themer's state folder at
apply time, so removal still works after the profile folder is gone.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from themer.core.errors import OpError
from themer.core.fs import sha256_file
from themer.ops.base import UNKNOWN, Check, Op, register


@register
class RunOp(Op):
    kind = "run"

    def __init__(self, name, script, undo_script=None, cwd=None, **kw):
        super().__init__(name=name, script=str(script),
                         undo_script=str(undo_script) if undo_script else None,
                         sha256=sha256_file(script), cwd=str(cwd) if cwd else None, **kw)

    def ident(self):
        return self.spec["name"]

    def describe(self):
        return f"hook {self.spec['name']} ({self.spec['script']})"

    def apply(self, ctx, state, prev):
        s = self.spec
        if not ctx.allow_hooks:
            text = Path(s["script"]).read_text(errors="replace")
            ctx.console.say(f"--- hook {s['name']}: {s['script']} ---\n{text}\n---")
            if not ctx.console.confirm("Run this hook?", ctx.assume_yes):
                raise OpError(f"hook {s['name']} not approved (use --allow-hooks)")
        if sha256_file(s["script"]) != s["sha256"]:
            raise OpError(f"hook {s['name']} changed while themer was running")
        if s["undo_script"]:
            keep = ctx.paths.state / "hooks" / f"{s['name']}.undo"
            keep.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s["undo_script"], keep)
            os.chmod(keep, 0o755)
            state["undo_copy"] = str(keep)
        _run(ctx, s["script"], s["cwd"])
        return state

    @classmethod
    def check(cls, ctx, entry):
        return Check(UNKNOWN, "hooks can't be checked")

    @classmethod
    def undo(cls, ctx, entry):
        copy = entry["state"].get("undo_copy")
        if copy and Path(copy).exists():
            _run(ctx, copy, entry["spec"]["cwd"] if entry["spec"]["cwd"] and Path(entry["spec"]["cwd"]).exists() else None)
            Path(copy).unlink()

    @classmethod
    def recover(cls, ctx, entry):
        return False  # unknown outcome: not recorded, the person is told by the executor


def _run(ctx, script, cwd):
    env = dict(os.environ, THEMER_HOME=str(ctx.paths.home), THEMER_DATA=str(ctx.paths.data))
    res = subprocess.run([script], cwd=cwd, env=env, capture_output=True, text=True)
    out = (res.stdout + res.stderr).strip()
    if out:
        ctx.console.debug(out)
    if res.returncode != 0:
        raise OpError(f"hook {script} failed ({res.returncode}): {out[-400:]}")
