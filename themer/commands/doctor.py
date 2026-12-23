"""themer doctor — a full health report, with --fix to repair what can be repaired."""
from __future__ import annotations

import dataclasses
import json

from themer.commands import apply as apply_cmd
from themer.commands import login
from themer.commands.common import App
from themer.core.errors import ThemerError
from themer.doctor import checks

ICON = {"ok": "✓", "info": "·", "warn": "!", "error": "✗"}
ORDER = {"error": 0, "warn": 1, "info": 2, "ok": 3}


def add_parser(sub):
    p = sub.add_parser("doctor", help="check everything the profile installed, and what needs attention")
    p.add_argument("--fix", action="store_true", help="re-apply the profile to repair what's broken")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--online", action="store_true", help="also look for extension updates")
    p.add_argument("-a", "--all", action="store_true", help="also list everything that's fine")
    p.set_defaults(func=run)


def collect(app, online: bool) -> list:
    ctx = app.ctx()
    ex = app.executor(ctx)
    findings = checks.system_findings(app)
    ex.recover()
    ex.reconcile()                      # the user-wins rule: changed values are released here
    findings += checks.ledger_findings(app, ctx)
    findings += checks.released_findings(app)
    note = login.note(app)
    if note:
        findings.append(checks.Finding("system", "info" if login.armed(app) else "warn", "next login" if
                                       login.armed(app) else "last login", note))
    prof = app.ledger.profile
    if prof:
        try:
            profile = app.load_profile(None)
        except ThemerError as e:
            findings.append(checks.Finding("profile", "error", prof["id"], f"can't load: {e}",
                                           "restore the folder, or `themer remove`"))
            return findings
        app.offline = True              # doctor never downloads
        pc = app.plan_context(profile)
        pc.facts["checking"] = True
        findings += checks.drift_findings(app, pc)
        findings += checks.waiting_findings(checks.module_findings(pc), app.ledger.waiting)
        if online:
            findings += checks.update_findings(app, pc)
    return findings


def run(args) -> int:
    app = App(args)
    with app.locked():
        findings = collect(app, args.online)
    findings.sort(key=lambda f: (ORDER.get(f.status, 9), f.module, f.subject))
    if args.json:
        print(json.dumps([dataclasses.asdict(f) for f in findings], indent=1))
    else:
        shown = [f for f in findings if args.all or f.status != "ok"]
        if not shown:
            app.console.ok(f"all good ({len(findings)} checks)")
        for f in shown:
            line = f"{ICON.get(f.status, '?')} {f.module:<11} {f.subject}"
            app.console.say(line + (f" — {f.detail}" if f.detail else ""))
            if f.fix:
                app.console.say(app.console.paint(f"{'':14}fix: {f.fix}", "dim"))
        bad = sum(f.status in ("warn", "error") for f in findings)
        if bad and not args.fix:
            app.console.say(f"\n{bad} item(s) need attention.")
    if args.fix:
        args.profile, args.dry_run, args.allow_hooks, args.yes, args.offline = None, False, False, False, False
        return apply_cmd.run(args)
    return 1 if any(f.status == "error" for f in findings) else 0
