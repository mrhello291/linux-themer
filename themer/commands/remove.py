"""themer remove — undo everything the applied profile changed.

Works from the ledger alone, so it also works after the profile folder is gone.
"""
from __future__ import annotations

import os

from themer.commands.common import App, summary
from themer.engine import effects
from themer.platform import shell


def add_parser(sub):
    p = sub.add_parser("remove", help="remove the applied profile and restore what was there before")
    p.add_argument("profile", nargs="?", help="optional: the applied profile's id, name or folder, to make "
                   "sure it's the one removed (only one profile is applied at a time)")
    p.add_argument("-n", "--dry-run", action="store_true", help="show what would be undone")
    p.set_defaults(func=run)


def run(args) -> int:
    app = App(args)
    with app.locked() as ledger:
        active = ledger.profile
        if ledger.empty and not active:
            app.console.ok("nothing is applied" + (f", so not {args.profile} either" if args.profile else ""))
            return 0
        if args.profile and not names_it(args.profile, active):
            app.console.error(f"{args.profile} isn't applied: "
                              f"{active['name']} ({active['id']}) is. " if active else
                              f"{args.profile} isn't applied: only leftover changes are. ")
            app.console.say("Only one profile is applied at a time; `themer remove` removes it.")
            return 1
        app.console.heading(f"{'would remove' if args.dry_run else 'removing'} "
                            f"{active['id'] if active else 'leftover changes'}")
        live = shell.list_extensions() if not args.dry_run and shell.running() else None
        result = app.executor(app.ctx(dry_run=args.dry_run)).remove_all(live)
        if not args.dry_run and effects.EXTENSIONS_NOTICE in result.notices and shell.running():
            # switched off while the shell runs: they stop at once, nothing waits for a login
            result.notices = [n for n in result.notices if n != effects.EXTENSIONS_NOTICE]
            result.notices.append("Its extensions are switched off already; no need to log out for them.")
        if not args.dry_run and result.ok:
            u = app.paths.state / "uninstall.sh"
            if u.exists():
                u.unlink()
        summary(app.console, result, "removed")
        return 0 if result.ok else 1


def names_it(ref: str, active: dict | None) -> bool:
    """Does ref (an id, a name, or a folder) name the applied profile?"""
    if not active:
        return False
    if ref in (active.get("id"), active.get("name")) or ref.lower() == str(active.get("name", "")).lower():
        return True
    root = active.get("root")
    return bool(root) and os.path.realpath(os.path.expanduser(ref)) == os.path.realpath(root)
