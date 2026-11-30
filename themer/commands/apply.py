"""themer apply [profile] — put a profile in place (or switch to it, or refresh it).

When a GNOME Shell is running, extensions the apply switches on are checked
afterwards (engine/health.py, state/extensions.py): one that fails to start, or breaks another, is
named, and switched back off if you say so (taken out of your overlay's [add],
or switched off in its [disable]). Notices say exactly which extensions need a
logout instead of a blanket "log out".
"""
from __future__ import annotations

import os
import re
import sys
import time

from themer.commands.common import App, summary
from themer.engine import effects, health, planner
from themer.manifest import loader, overlay
from themer.modules.common import DISABLED, ENABLED
from themer.modules import requires
from themer.modules.extensions import installed_folder, load_problem, metadata
from themer.platform import gvariant as gv
from themer.platform import shell
from themer.state import extensions as records

DISCLAIMER = ("Extensions you add are other people's code. themer switches them on and off for you but "
              "can't vouch for them: check they support your GNOME version and don't overlap with what you "
              "already run. If one fails to start or breaks another, themer says so and offers to switch it "
              "back off; it can't spot visual clashes or undo changes an extension makes itself. If one "
              "doesn't look right, log out and back in once.")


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
        crashed_with(app)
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
        turning_on = switched_on(app, ops)
        added_now = [u for u in turning_on if u in profile.added]
        if added_now:
            names = ", ".join(name_of(app, u) for u in added_now)
            app.console.say(app.console.paint(f"Adding {names}. {DISCLAIMER}", "dim"))
        before = None
        if not args.dry_run and turning_on:
            before = health.snapshot()
            if before is not None:
                records.leave_note(app.paths, turning_on, shell.pid())
        started = time.time()
        ctx = app.ctx(dry_run=args.dry_run)
        live = shell.list_extensions() if not args.dry_run and shell.running() else None
        result = app.executor(ctx).apply(ops, app.profile_info(profile), live)
        result.notices = pc.notices + result.notices
        if not args.dry_run:
            app.write_uninstaller()
            if shell.running():
                result.notices = exact_notices(app, profile, ops, result.notices)
        summary(app.console, result, profile.id)
        found = getattr(args, "found", None)
        if found and found.loose and not args.dry_run and was_root != str(found.folder):
            app.console.say(app.console.paint(
                f"• {profile.name} is used where it is, in {app.paths.show(found.folder)}: moving or deleting "
                "that folder takes it away (`themer watch enable` then removes it cleanly). `themer path add "
                f"{app.paths.show(found.folder.parent)}` lists it in `themer list` and `themer ui`.", "dim"))
        for rid, key, why in requires.changed_needs(profile.info(), ledger.released):
            app.console.warn(requires.changed_need_text(profile.info(), key, why)
                             + f" (`themer reclaim '{rid}'` puts it back)")
        if before is not None:
            check(app, args, profile, before, [u for u in turning_on if u in enabled(app)], started)
            records.clear_note(app.paths)
        return 0 if result.ok else 1


# --- which extensions, and what happened to them ---------------------------------------
def enabled(app) -> list[str]:
    return gv.str_list(app.dconf.effective(ENABLED))


def switched_on(app, ops) -> list[str]:
    """Extensions this plan switches on that aren't on yet."""
    now = set(enabled(app))
    return [op.spec["item"] for op in ops if op.kind == "dconf-list" and op.spec["key"] == ENABLED
            and op.spec["action"] == "add" and op.spec["item"] not in now]


def name_of(app, uuid: str) -> str:
    folder = installed_folder(uuid, app.paths)
    return (metadata(folder).get("name") if folder else None) or uuid


def exact_notices(app, profile, ops, notices: list[str]) -> list[str]:
    """With a shell to ask, replace "log out for extension changes" by what's true:
    switching an installed extension on or off takes effect at once; only ones the
    shell hasn't seen since login (just installed) or a new version need a logout."""
    out = [n for n in notices if n != effects.EXTENSIONS_NOTICE]
    live = shell.list_extensions() or {}
    wanted = [op.spec["item"] for op in ops if op.kind == "dconf-list" and op.spec["key"] == ENABLED
              and op.spec["action"] == "add"]
    later = [u for u in wanted if u not in live and installed_folder(u, app.paths)
             and not load_problem(installed_folder(u, app.paths), shell.major())]
    if later:
        out.append(f"{', '.join(name_of(app, u) for u in later)} start{'s' if len(later) == 1 else ''} after you "
                   "log out and back in (GNOME loads newly installed extensions at login).")
        # kept off for the profile (a clash): those stop now, so until the login neither runs
        off = [op.spec["item"] for op in ops if op.kind == "dconf-list" and op.spec["key"] == DISABLED
               and op.spec["action"] == "add" and op.spec["item"] in live
               and live[op.spec["item"]].get("state_name") != "active"]
        if off:
            names = ", ".join(name_of(app, u) for u in off)
            one = len(off) == 1
            out.append(f"{names}, kept off while {profile.name} is applied, {'is' if one else 'are'} off "
                       f"already: until you log in again, neither {'it' if one else 'they'} nor those run.")
    for uuid in wanted:
        info, folder = live.get(uuid), installed_folder(uuid, app.paths)
        if info and folder and info.get("state_name") == "active":
            new, running = metadata(folder).get("version"), info.get("version")
            if new is not None and running is not None and not same_version(new, running):
                out.append(f"{name_of(app, uuid)} v{new} replaces v{running} after you log out and back in.")
    return out


def same_version(a, b) -> bool:
    """78 and 78.0 are the same release (the shell reports versions as doubles)."""
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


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


def check(app, args, profile, before: dict, turned_on: list[str], since: float) -> None:
    c = app.console
    after = health.settle(turned_on)
    on_disk = {u: metadata(f).get("version") for u in turned_on if (f := installed_folder(u, app.paths))}
    rep = health.compare(before, after, turned_on, on_disk)
    for uuid in list(rep.later):        # not loaded by the shell: is it waiting for a login, or can't it run?
        problem = load_problem(installed_folder(uuid, app.paths), shell.major())
        if problem:
            rep.later.remove(uuid)
            rep.failed[uuid] = problem
    # not listed at all: the notices already said "starts after you log out". Listed, but in another
    # version: the shell still runs the copy it loaded at login.
    stale = [u for u in rep.later if u in after]
    if stale:
        c.say(f"• {', '.join(name_of(app, u) for u in stale)}: the shell still has the copy it loaded at "
              "login; the new one starts, and can be checked, after you log out and back in.")
    if rep.again:
        c.say(f"• {', '.join(name_of(app, u) for u in rep.again)} ran earlier in this login and can't start "
              "a second time until you log out and back in (GNOME loads an extension's code once per login).")
    started = [u for u in turned_on if u not in rep.failed and u not in rep.later and u not in rep.again]
    rep.logged = health.journal_errors({u: installed_folder(u, app.paths) for u in started
                                        if installed_folder(u, app.paths)}, since)
    for uuid, msg in rep.logged.items():
        c.warn(f"{name_of(app, uuid)} started, but logged errors since: {msg} "
               f"(still on; `themer disable extensions/{uuid}` switches it off)")
    for uuid, gone in tripped_on_gone_files(app, rep.broken).items():
        del rep.broken[uuid]
        c.warn(f"{name_of(app, uuid)} is marked as failed: the shell reloaded the theme while the stylesheet "
               f"of {gone}, whose files are gone, was still loaded. GNOME can't reload one extension; "
               "the mark clears when you log out and back in")
    if not rep.bad:
        if started:
            c.ok(f"switched on and running: {', '.join(name_of(app, u) for u in started)}")
        return
    c.say()
    for uuid, msg in rep.failed.items():
        c.error(f"{name_of(app, uuid)} didn't start: {msg}")
    for uuid, msg in rep.broken.items():
        c.error(f"{name_of(app, uuid)} was working and isn't now: {msg}")
    assume = bool(args.yes) or not sys.stdin.isatty()
    off: list[str] = []          # switched on just now: to switch back off
    keep_off: list[str] = []     # were running before: you'd rather keep the new ones
    for uuid in rep.failed:
        if c.confirm(f"Switch {name_of(app, uuid)} back off?", True if assume else None):
            off.append(uuid)
    running = [u for u in started if u not in off]
    if rep.broken and running:
        new = ", ".join(name_of(app, u) for u in running)
        for n, uuid in enumerate(rep.broken):
            old = name_of(app, uuid)
            answer = c.choose(f"{old} stopped working when themer switched on {new}. Which should stay?",
                              [("old", f"keep {old}: switch {new} back off"),
                               ("new", f"keep {new}: switch {old} off while {profile.name} is applied"),
                               ("both", "keep both as they are (log out and back in: it may have been a "
                                        "hiccup while starting)")], "old", assume)
            if answer == "old":
                # the new ones go: that answers the others too
                off += [u for u in running if u not in off]
                rest = [name_of(app, u) for u in list(rep.broken)[n + 1:]]
                if keep_off or rest:
                    c.say(c.paint(f"  {new} going back off answers the others too"
                                  + (f" ({', '.join(rest)})" if rest else "") + "; nothing more to ask.", "dim"))
                keep_off.clear()
                break
            if answer == "new":
                keep_off.append(uuid)
    if not off and not keep_off:
        c.say("Left as it is.")
        return
    for uuid in off:
        records.record_failure(app.paths, uuid, rep.failed.get(uuid) or
                               "; ".join(f"broke {name_of(app, b)}: {m}" for b, m in rep.broken.items()))
    switch_back_off(app, profile, off, keep_off)
    now = shell.list_extensions() or {}
    for uuid in off + keep_off:
        if now.get(uuid, {}).get("state_name") == "active":
            c.warn(f"{name_of(app, uuid)} is still running: log out and back in")
        else:
            c.ok(f"{name_of(app, uuid)} switched {'back ' if uuid in off else ''}off")
    for uuid in rep.broken:
        if uuid in keep_off:
            continue
        if now.get(uuid, {}).get("state_name") == "active":
            c.ok(f"{name_of(app, uuid)} works again")
        else:
            c.warn(f"{name_of(app, uuid)} still isn't working: log out and back in")


GONE_FILE = re.compile(r"Error opening file (\S+?): No such file or directory")


def tripped_on_gone_files(app, broken: dict[str, str]) -> dict[str, str]:
    """{uuid: the extension whose missing file it tripped on} for errors that aren't about uuid at
    all: another extension's stylesheet, still loaded by the shell after its folder went away."""
    out = {}
    root = str(app.paths.extensions) + os.sep
    for uuid, msg in broken.items():
        m = GONE_FILE.search(msg or "")
        if not m or not m.group(1).startswith(root):
            continue
        other = m.group(1)[len(root):].split(os.sep, 1)[0]
        if other != uuid and not os.path.exists(app.paths.extensions / other):
            out[uuid] = other
    return out


def switch_back_off(app, profile, uuids: list[str], keep_off=()) -> None:
    """Take uuids out of the profile the overlay's way (out of [add], or into
    [disable]); keep the keep_off ones off while it's applied; apply that."""
    f = app.paths.overlay(profile.id) / loader.OVERLAY_MANIFEST
    added = [u for u in overlay.read_added(f) if u not in uuids]
    disabled = overlay.read(f) + [f"extensions/{u}" for u in uuids if u not in profile.added]
    resolve = overlay.read_resolve(f)
    listed = {e.get("uuid") for e in profile.section("extension", [])}
    for u in keep_off:
        if u in profile.added:
            added = [a for a in added if a != u]
        elif u in listed:
            disabled.append(f"extensions/{u}")
        else:
            resolve[u] = "off"           # yours: kept off while the profile is applied
    f.parent.mkdir(parents=True, exist_ok=True)
    overlay.write(f, list(dict.fromkeys(disabled)), added, resolve)
    again = app.load_profile(profile.id)
    ops = planner.plan(app.plan_context(again))
    app.executor(app.ctx()).apply(ops, app.profile_info(again))
    health.settle([])


def crashed_with(app) -> None:
    """Say so if the shell restarted while themer was switching extensions on."""
    uuids = records.interrupted(app.paths, shell.pid())
    if uuids:
        app.console.warn(f"Last time themer switched on {', '.join(uuids)}, your session ended before it "
                         "could check them. If GNOME crashed then, one of them may be why: "
                         + " · ".join(f"`themer disable extensions/{u}`" for u in uuids) + " switches it off.")
