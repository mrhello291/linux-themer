"""themer status — what's applied, and is it still all in place?"""
from __future__ import annotations

import time
from collections import Counter

from themer.commands.common import App
from themer.modules import requires
from themer.ops.base import op_class


def add_parser(sub):
    p = sub.add_parser("status", help="show the applied profile and a quick health count")
    p.set_defaults(func=run)


def run(args) -> int:
    app = App(args)
    with app.locked() as ledger:
        ctx = app.ctx()
        ex = app.executor(ctx)
        ex.recover()
        released = ex.reconcile()
        prof = ledger.profile
        if not prof:
            app.console.say("No profile applied." + (f" ({len(ledger.entries)} leftover entries: "
                                                       "`themer remove` cleans them up)" if ledger.entries else ""))
            return 0
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(prof.get("applied_at", 0)))
        app.console.heading(f"{prof['name']} ({prof['id']}) applied {when}")
        app.console.say(f"  from   {app.paths.show(prof['root'])}")
        if prof.get("gnome_shell"):
            app.console.say(f"  shell  GNOME {prof['gnome_shell']}")
        by_module = Counter(e.get("module") or "?" for e in ledger.entries.values())
        app.console.say("  owns   " + ", ".join(f"{m} {n}" for m, n in sorted(by_module.items())))
        health = Counter(op_class(e["kind"]).check(ctx, e).status for e in ledger.entries.values())
        app.console.say("  health " + ", ".join(f"{n} {s}" for s, n in sorted(health.items())))
        if released:
            app.console.say(f"  {len(released)} item(s) you changed were just released")
        if ledger.released:
            app.console.say(f"  {len(ledger.released)} released item(s) (yours now; `themer reclaim`)")
        for rid, key, why in requires.changed_needs(prof, ledger.released):
            app.console.warn(requires.changed_need_text(prof, key, why) + f" (`themer reclaim '{rid}'`)")
        return 0
