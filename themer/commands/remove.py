"""themer remove — undo everything the applied profile changed.

Works from the ledger alone, so it also works after the profile folder is gone.
"""
from __future__ import annotations

from themer.commands.common import App, summary
from themer.engine import effects
from themer.platform import shell


def add_parser(sub):
    p = sub.add_parser("remove", help="remove the applied profile and restore what was there before")
    p.add_argument("-n", "--dry-run", action="store_true", help="show what would be undone")
    p.set_defaults(func=run)


def run(args) -> int:
    app = App(args)
    with app.locked() as ledger:
        active = ledger.profile
        if ledger.empty and not active:
            app.console.ok("nothing is applied")
            return 0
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
