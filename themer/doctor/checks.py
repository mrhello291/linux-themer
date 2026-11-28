"""All of doctor's checks. Each returns Findings; commands/doctor.py prints them.

Sources of findings:
  ledger    every owned entry checked (missing, dangling, stale …)
  released  values the user changed (released by the "user wins" rule)
  drift     the profile as it is now vs what's applied (edited since? not applied yet?)
  modules   each module's own checks (extension state, fonts visible, requirements …)
  system    GNOME upgraded since apply, interrupted runs, snap apps
  updates   newer extension releases (--online only)
"""
from __future__ import annotations

from themer.core import proc
from themer.core.errors import ThemerError
from themer.engine import planner
from themer.modules import MODULES
from themer.modules.base import Finding
from themer.ops.base import OK, REPAIRABLE, UNKNOWN, op_class
from themer.platform import shell
from themer.sources import ego


def ledger_findings(app, ctx) -> list[Finding]:
    out = []
    for e in app.ledger.ordered():
        chk = op_class(e["kind"]).check(ctx, e)
        if chk.status in (OK, UNKNOWN):
            continue
        sev = "warn" if chk.status in REPAIRABLE else "info"
        out.append(Finding(e.get("module") or "?", sev, app.paths.show(e["id"].split(":", 1)[1]),
                           f"{chk.status}{': ' + chk.detail if chk.detail else ''}",
                           "themer doctor --fix" if chk.status in REPAIRABLE else ""))
    return out


def released_findings(app) -> list[Finding]:
    return [Finding(r.get("module") or "?", "info", app.paths.show(rid.split(":", 1)[1]),
                    f"yours now ({r.get('reason', 'changed')})", f"themer reclaim '{rid}'")
            for rid, r in app.ledger.released.items()]


def drift_findings(app, pc) -> list[Finding]:
    try:
        ops = planner.plan(pc)
    except ThemerError as e:
        return [Finding("profile", "error", "plan", str(e))]
    wanted = {op.id: op for op in ops}
    out = []
    for oid, op in wanted.items():
        if oid in app.ledger.released:
            continue
        have = app.ledger.get(oid)
        if have is None:
            out.append(Finding(op.module, "warn", app.paths.show(op.describe()), "not applied yet", "themer apply"))
        elif have["spec"] != op.spec:
            out.append(Finding(op.module, "warn", app.paths.show(op.describe()), "profile changed since applied",
                               "themer apply"))
    for e in app.ledger.ordered():
        if e["id"] not in wanted:
            out.append(Finding(e.get("module") or "?", "warn", app.paths.show(e["id"].split(":", 1)[1]),
                               "no longer in the profile", "themer apply"))
    return out


def module_findings(pc) -> list[Finding]:
    out = []
    for m in MODULES:
        if m.active(pc):
            try:
                out += m.checks(pc)
            except Exception as e:  # a broken check must not hide the others
                out.append(Finding(m.name, "error", "check failed", str(e)))
    return out


def system_findings(app) -> list[Finding]:
    out = []
    prof = app.ledger.profile or {}
    now = shell.version()
    if prof.get("gnome_shell") and now and prof["gnome_shell"].split(".")[0] != now.split(".")[0]:
        out.append(Finding("system", "warn", "GNOME Shell", f"upgraded {prof['gnome_shell']} → {now} since apply; "
                           "extensions and shell CSS may need updates", "themer update && themer doctor"))
    if app.paths.journal.exists():
        out.append(Finding("system", "warn", "interrupted run", "an earlier run stopped mid-change",
                           "themer status (repairs it)"))
    if proc.which("snap"):
        res = proc.run(["snap", "list"], check=False)
        apps = [line.split()[0] for line in res.stdout.splitlines()[1:]
                if line and not line.split()[0].startswith(("core", "snapd", "bare", "gnome-", "gtk-",
                                                             "mesa-", "kf5-", "kf6-", "firmware"))]
        if apps:
            out.append(Finding("snap", "info", f"{len(apps)} snap app(s)",
                               "snaps only see GTK themes shipped as snaps; their look follows the theme "
                               "only partly (" + ", ".join(apps[:6]) + ("…" if len(apps) > 6 else "") + ")"))
    return out


def update_findings(app, pc) -> list[Finding]:
    out = []
    locked = pc.profile.lock.get("extensions", {})
    for ext in pc.profile.section("extension", []):
        uuid = ext["uuid"]
        src = ext.get("source") or "ego"
        if src != "ego":
            continue
        newest = ego.newest(uuid, pc.shell_major or "50")
        have = locked.get(uuid, {}).get("version")
        if newest and have and newest > have:
            out.append(Finding("extensions", "info", uuid, f"v{newest} available (pinned v{have})",
                               f"themer update {uuid}"))
    return out
