"""themer apply [profile] — put a profile in place (or switch to it, or refresh it)."""
from __future__ import annotations

from themer.commands.common import App, summary
from themer.engine import planner


def add_parser(sub):
    p = sub.add_parser("apply", help="apply a profile (switching from the active one if needed)")
    p.add_argument("profile", nargs="?", help="profile id or folder (default: the active one)")
    p.add_argument("-n", "--dry-run", action="store_true", help="show what would change")
    p.add_argument("--allow-hooks", action="store_true", help="run the profile's hook scripts without asking")
    p.add_argument("-y", "--yes", action="store_true", help="answer yes to questions")
    p.add_argument("--offline", action="store_true", help="only use downloads already in the cache")
    p.set_defaults(func=run)


def run(args) -> int:
    app = App(args)
    with app.locked() as ledger:
        profile = app.load_profile(args.profile)
        active = ledger.profile
        switching = active and active["id"] != profile.id
        verb = "would apply" if args.dry_run else "applying"
        app.console.heading(f"{verb} {profile.name} ({profile.id})"
                            + (f", replacing {active['id']}" if switching else ""))
        pc = app.plan_context(profile)
        ops = planner.plan(pc)
        ctx = app.ctx(dry_run=args.dry_run)
        result = app.executor(ctx).apply(ops, app.profile_info(profile))
        result.notices = pc.notices + result.notices
        if not args.dry_run:
            app.write_uninstaller()
        summary(app.console, result, profile.id)
        return 0 if result.ok else 1
