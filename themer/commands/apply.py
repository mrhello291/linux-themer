"""themer apply [profile] — put a profile in place (or switch to it, or refresh it).

While GNOME runs, changes to fonts, extensions and the shell theme wait for the next
login (engine/waiting.py); commands/login.py puts them in place then. The rest changes
at once. `themer ui`, `--apply` and the commands that re-apply all come through here.
"""
from __future__ import annotations

from themer.commands import login
from themer.commands.common import App, summary, tell_unreadable
from themer.engine import planner, waiting
from themer.modules import requires
from themer.modules.common import ENABLED
from themer.modules.extensions import display_name, installed_folder, load_problem
from themer.platform import gvariant as gv
from themer.platform import shell
from themer.state import extensions as records

DISCLAIMER = ("Extensions you add are other people's code. themer switches them on and off for you but "
              "can't vouch for them: check they support your GNOME version and don't overlap with what you "
              "already run. If one fails to start, `themer status` and `themer ui` say so; themer can't spot "
              "visual clashes or undo changes an extension makes itself.")


def add_parser(sub):
    p = sub.add_parser("apply", help="apply a profile (switching from the active one if needed)")
    p.add_argument("profile", nargs="?", help="profile id, folder, folder of profiles, archive, or a git or "
                                              "download URL (default: the active one)")
    p.add_argument("-n", "--dry-run", action="store_true", help="show what would change")
    p.add_argument("--allow-scripts", "--allow-hooks", dest="allow_hooks", action="store_true",
                   help="run the profile's scripts without asking")
    p.add_argument("-y", "--yes", action="store_true", help="answer yes to questions")
    p.add_argument("--offline", action="store_true", help="only use downloads already in the cache")
    p.set_defaults(func=run)


def run(args) -> int:
    app = App(args)
    with app.locked() as ledger:
        profile = app.load_profile(args.profile)
        profile = decide_first(app, args, profile, args.profile)
        active = ledger.profile
        switching = active and active["id"] != profile.id
        was_root = (active or {}).get("root")
        verb = "would apply" if args.dry_run else "applying"
        app.console.heading(f"{verb} {profile.name} ({profile.id})"
                            + (f", replacing {active['id']}" if switching else ""))
        pc = app.plan_context(profile)
        ops = planner.plan(pc)
        added_now = [u for u in switched_on(app, ops) if u in profile.added]
        if added_now:
            names = ", ".join(display_name(u, app.paths) for u in added_now)
            app.console.say(app.console.paint(f"Adding {names}. {DISCLAIMER}", "dim"))
        for uuid in added_now:
            problem = load_problem(installed_folder(uuid, app.paths), shell.major())
            if problem:
                app.console.warn(f"{display_name(uuid, app.paths)} won't start: {problem} "
                                 f"(`themer disable extensions/{uuid}` takes it out)")
        if not args.dry_run and not switching:
            remember_failures(app, ops)
        result = app.executor(app.ctx(dry_run=args.dry_run)).apply(ops, app.profile_info(profile))
        result.notices = pc.notices + result.notices
        if result.waiting:
            result.notices.append(waiting.text(result.waiting))
        if not args.dry_run:
            app.write_uninstaller()
            login.follow(app)
        summary(app.console, result, profile.id)
        tell_unreadable(app, [chk for _, chk in result.unreadable])
        found = getattr(args, "found", None)
        if found and found.loose and not args.dry_run and was_root != str(found.folder):
            app.console.say(app.console.paint(
                f"• {profile.name} is used where it is, in {app.paths.show(found.folder)}: moving or deleting "
                "that folder takes it away (`themer watch enable` then removes it cleanly). `themer path add "
                f"{app.paths.show(found.folder.parent)}` lists it in `themer list` and `themer ui`.", "dim"))
        for rid, key, why in requires.changed_needs(profile.info(), ledger.released):
            app.console.warn(requires.changed_need_text(profile.info(), key, why)
                             + f" (`themer reclaim '{rid}'` puts it back)")
        return 0 if result.ok else 1


# --- extensions ------------------------------------------------------------------------
def enabled(app) -> list[str]:
    return gv.str_list(app.dconf.effective(ENABLED))


def switched_on(app, ops) -> list[str]:
    """Extensions this plan switches on that aren't on yet."""
    now = set(enabled(app))
    return [op.spec["item"] for op in ops if op.kind == "dconf-list" and op.spec["key"] == ENABLED
            and op.spec["action"] == "add" and op.spec["item"] not in now]


def remember_failures(app, ops) -> None:
    """An extension that failed to start and is being switched off now: `themer show` and `ui`
    list it as one that failed here, with its error."""
    wanted = {op.id for op in ops}
    states = app.extension_states() or {}
    for e in app.ledger.entries.values():
        if e["kind"] == "dconf-list" and e["spec"]["key"] == ENABLED and e["id"] not in wanted:
            info = states.get(e["spec"]["item"], {})
            if info.get("state_name") == "error":
                records.record_failure(app.paths, e["spec"]["item"], info.get("error") or "it failed to start")


def decide_first(app, args, profile, ref):
    """Ask the extension conflicts nobody has answered yet, before anything changes.
    Returns the profile as it is after saving the answers."""
    from themer.commands import resolve
    pending = [d for d in resolve.decisions(app, profile) if d.pending]
    if not pending:
        return profile
    c = app.console
    if args.dry_run:
        for d in pending:
            c.say(c.paint(f"would ask: {d.question} (recommended: {d.label(d.recommended)})", "dim"))
        return profile
    c.heading(f"{profile.name} needs {'a decision' if len(pending) == 1 else 'some decisions'} first")
    answers = resolve.ask(app, profile, pending, bool(args.yes))
    if not answers:
        return profile
    resolve.save(app, profile.id, answers)
    return app.load_profile(ref)
