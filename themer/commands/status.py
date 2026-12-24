"""themer status — what's applied, and is it still all in place?"""
from __future__ import annotations

import time
from collections import Counter

from themer.commands import login
from themer.commands.common import App, tell_unreadable
from themer.modules import requires
from themer.modules.extensions import display_name
from themer.ops.base import UNREADABLE, check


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
        prof, note = ledger.profile, login.note(app)
        if not prof:
            left = f" ({len(ledger.entries)} leftover entries: `themer remove` cleans them up)"
            app.console.say("No profile applied." + (left if ledger.entries and not note else ""))
            if note:
                app.console.say(f"• {note}")
            return 0
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(prof.get("applied_at", 0)))
        app.console.heading(f"{prof['name']} ({prof['id']}) applied {when}")
        app.console.say(f"  from   {app.paths.show(prof['root'])}")
        if prof.get("gnome_shell"):
            app.console.say(f"  shell  GNOME {prof['gnome_shell']}")
        by_module = Counter(e.get("module") or "?" for e in ledger.entries.values())
        app.console.say("  owns   " + ", ".join(f"{m} {n}" for m, n in sorted(by_module.items())))
        checks = [check(ctx, e) for e in ledger.entries.values()]
        health = Counter(chk.status for chk in checks)
        app.console.say("  health " + ", ".join(f"{n} {s}" for s, n in sorted(health.items())))
        tell_unreadable(app, [chk for chk in checks if chk.status == UNREADABLE])
        if note:
            app.console.say(f"  waits  {note}" if login.armed(app) else f"  ! {note}")
        for uuid, info in (app.extension_states() or {}).items():
            if info["state_name"] == "error" and any(e["kind"] == "dconf-list" and e["spec"]["item"] == uuid
                                                     for e in ledger.entries.values()):
                app.console.warn(f"{display_name(uuid, app.paths)} failed to start: {info.get('error')} "
                                 f"(`themer disable extensions/{uuid}` switches it off)")
        if app.dconf.read("/org/gnome/shell/disable-user-extensions") == "true":
            app.console.warn("GNOME has every extension switched off. It does that itself after crashing at a "
                             "login: `gsettings set org.gnome.shell disable-user-extensions false` switches "
                             "them back on")
        if released:
            app.console.say(f"  {len(released)} item(s) you changed were just released")
        if ledger.released:
            app.console.say(f"  {len(ledger.released)} released item(s) (yours now; `themer reclaim`)")
        for rid, key, why in requires.changed_needs(prof, ledger.released):
            app.console.warn(requires.changed_need_text(prof, key, why) + f" (`themer reclaim '{rid}'`)")
        return 0
