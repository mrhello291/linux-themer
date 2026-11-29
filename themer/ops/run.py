"""run: a profile's script, the escape hatch for anything the other ops can't do.

Scripts are code from the profile, so they only run with --allow-scripts or after
the person confirms, and again whenever the script changes. Its remove script
(the undo) and check script are copied into themer's state folder at apply
time, so removal still works after the profile folder is gone. Without a remove
script the change can't be undone, and the description says so.

themer can't see what a script changed. A check script, if there is one, says
whether it's still in place: exit 0 yes, 1 no (the next apply runs the script
again); anything else, or no check script, means "can't tell".
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from themer.core.errors import OpError
from themer.core.fs import sha256_file
from themer.ops.base import MISSING, OK, UNKNOWN, Check, Op, register

CHECK_TIMEOUT = 15


@register
class RunOp(Op):
    kind = "run"

    def __init__(self, name, script, undo_script=None, cwd=None, check_script=None, env=None, **kw):
        super().__init__(name=name, script=str(script),
                         undo_script=str(undo_script) if undo_script else None,
                         check_script=str(check_script) if check_script else None,
                         sha256=sha256_file(script), cwd=str(cwd) if cwd else None,
                         env=dict(env or {}), **kw)

    def ident(self):
        return self.spec["name"]

    def describe(self):
        return self.spec["script"] + ("" if self.spec.get("undo_script") else " (no remove script: can't be undone)")

    @classmethod
    def label(cls, entry):
        return entry["spec"]["script"]

    def apply(self, ctx, state, prev):
        s = self.spec
        if not ctx.allow_hooks:
            text = Path(s["script"]).read_text(errors="replace")
            ctx.console.say(f"--- script {s['name']}: {s['script']} ---\n{text}\n---")
            if not s.get("undo_script"):
                ctx.console.warn("it has no remove script: what it does can't be undone by themer")
            if not ctx.console.confirm("Run this script?", ctx.assume_yes):
                raise OpError(f"script {s['name']} not approved (use --allow-scripts)")
        if sha256_file(s["script"]) != s["sha256"]:
            raise OpError(f"script {s['name']} changed while themer was running")
        keep = ctx.paths.state / "hooks"
        for field, suffix in (("undo_script", "undo"), ("check_script", "check")):
            if s.get(field):
                copy = keep / f"{s['name']}.{suffix}"
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(s[field], copy)
                os.chmod(copy, 0o755)
                state[f"{suffix}_copy"] = str(copy)
            elif state.pop(f"{suffix}_copy", None):
                (keep / f"{s['name']}.{suffix}").unlink(missing_ok=True)
        _run(ctx, s["script"], s["cwd"], s.get("env"))
        return state

    @classmethod
    def check(cls, ctx, entry):
        copy = entry["state"].get("check_copy")
        if not copy or not Path(copy).exists():
            return Check(UNKNOWN, "a script without a check script can't be checked")
        try:
            res = subprocess.run([copy], cwd=_cwd(entry), env=_env(ctx, entry["spec"].get("env")),
                                 capture_output=True, text=True, timeout=CHECK_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as e:
            return Check(UNKNOWN, f"its check script didn't finish: {e}")
        if res.returncode == 0:
            return Check(OK)
        if res.returncode == 1:
            return Check(MISSING, (res.stdout + res.stderr).strip()[-200:] or "its check script says it isn't in place")
        return Check(UNKNOWN, f"its check script exited {res.returncode}")

    @classmethod
    def undo(cls, ctx, entry):
        copy = entry["state"].get("undo_copy")
        if copy and Path(copy).exists():
            _run(ctx, copy, _cwd(entry), entry["spec"].get("env"))
            Path(copy).unlink()
        check = entry["state"].get("check_copy")
        if check:
            Path(check).unlink(missing_ok=True)

    @classmethod
    def recover(cls, ctx, entry):
        return False  # unknown outcome: not recorded, the person is told by the executor


def _cwd(entry) -> str | None:
    cwd = entry["spec"]["cwd"]
    return cwd if cwd and Path(cwd).exists() else None


def _env(ctx, extra) -> dict:
    return dict(os.environ, THEMER_HOME=str(ctx.paths.home), THEMER_DATA=str(ctx.paths.data), **(extra or {}))


def _run(ctx, script, cwd, extra=None):
    res = subprocess.run([script], cwd=cwd, env=_env(ctx, extra), capture_output=True, text=True)
    out = (res.stdout + res.stderr).strip()
    if out:
        ctx.console.debug(out)
    if res.returncode != 0:
        raise OpError(f"script {script} failed ({res.returncode}): {out[-400:]}")
