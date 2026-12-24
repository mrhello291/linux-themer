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

from dataclasses import replace

from themer.core.errors import ThemerError
from themer.engine import planner
from themer.modules import MODULES, requires
from themer.modules.base import Finding
from themer.ops.base import OK, REPAIRABLE, UNKNOWN, UNREADABLE, check
from themer.platform import shell
from themer.sources import ego


def waiting_findings(findings: list[Finding], waits: dict[str, str]) -> list[Finding]:
    """What a module warns about in an area that waits for the login isn't wrong yet: say when it's due."""
    return [replace(f, status="info", fix="", detail=f"{f.detail}; changes when you log in next".lstrip("; "))
            if f.status == "warn" and f.module in waits.values() else f for f in findings]


def ledger_findings(app, ctx) -> list[Finding]:
    out = []
    for e in app.ledger.ordered():
        if e["id"] in app.ledger.waiting:
            continue
        chk = check(ctx, e)
        if chk.status in (OK, UNKNOWN):
            continue
        if chk.status == UNREADABLE:
            out.append(Finding(e.get("module") or "?", "error", app.paths.show(e["id"].split(":", 1)[1]),
                               app.paths.show_text(chk.detail), "correct the file"))
            continue
        sev = "warn" if chk.status in REPAIRABLE else "info"
        out.append(Finding(e.get("module") or "?", sev, app.paths.show(e["id"].split(":", 1)[1]),
                           f"{chk.status}{': ' + chk.detail if chk.detail else ''}",
                           "themer doctor --fix" if chk.status in REPAIRABLE else ""))
    return out


def released_findings(app) -> list[Finding]:
    """Items you took over; a setting the profile depends on is a warning that says what it breaks."""
    prof = app.ledger.profile
    needed = {rid: (key, why) for rid, key, why in requires.changed_needs(prof, app.ledger.released)}
    out = []
    for rid, r in app.ledger.released.items():
        if rid in needed:
            out.append(Finding("requires", "warn", app.paths.show(rid.split(":", 1)[1]),
                               requires.changed_need_text(prof, *needed[rid]), f"themer reclaim '{rid}'"))
        else:
            out.append(Finding(r.get("module") or "?", "info", app.paths.show(rid.split(":", 1)[1]),
                               f"yours now ({r.get('reason', 'changed')})", f"themer reclaim '{rid}'"))
    return out


def drift_findings(app, pc) -> list[Finding]:
    try:
        ops = planner.plan(pc)
    except ThemerError as e:
        return [Finding("profile", "error", "plan", str(e))]
    wanted = {op.id: op for op in ops}
    out = []
    for oid, op in wanted.items():
        if oid in app.ledger.released or oid in app.ledger.waiting:
            continue
        have = app.ledger.get(oid)
        if have is None:
            out.append(Finding(op.module, "warn", app.paths.show_text(op.describe()), "not applied yet", "themer apply"))
        elif have["spec"] != op.spec:
            out.append(Finding(op.module, "warn", app.paths.show_text(op.describe()), "profile changed since applied",
                               "themer apply"))
    for e in app.ledger.ordered():
        if e["id"] not in wanted and e["id"] not in app.ledger.waiting:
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
    # what reaches snap apps is the Apps area's check (modules/apps.py)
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
