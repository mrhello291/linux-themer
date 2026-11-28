"""Keeping a profile current: reclaim, lock, update."""
from __future__ import annotations

import json

from themer.commands import apply as apply_cmd
from themer.commands.common import App
from themer.core.errors import ThemerError
from themer.core.fs import atomic_write
from themer.engine import planner
from themer.manifest import loader
from themer.manifest.merge import merge


def add_parsers(sub):
    p = sub.add_parser("reclaim", help="hand values you changed back to the profile")
    p.add_argument("ids", nargs="*", help="entry ids from `themer doctor` (default: all)")
    p.add_argument("-y", "--yes", action="store_true")
    p.set_defaults(func=run_reclaim)

    p = sub.add_parser("lock", help="pin downloads and extension versions in the profile's themer.lock")
    p.add_argument("profile", nargs="?")
    p.add_argument("--update", action="store_true", help="re-resolve extensions to their newest releases")
    p.set_defaults(func=run_lock)

    p = sub.add_parser("update", help="move extensions to their newest releases, then re-apply")
    p.add_argument("uuids", nargs="*", help="only these extensions (default: all)")
    p.add_argument("-y", "--yes", action="store_true")
    p.set_defaults(func=run_update)


def _apply_args(args):
    for k, v in (("profile", None), ("dry_run", False), ("allow_hooks", False), ("offline", False)):
        if not hasattr(args, k):
            setattr(args, k, v)
    args.yes = getattr(args, "yes", False)
    return args


def run_reclaim(args) -> int:
    app = App(args)
    with app.locked() as ledger:
        ids = args.ids or list(ledger.released)
        missing = [i for i in ids if i not in ledger.released]
        if missing:
            raise ThemerError("not released: " + ", ".join(missing))
        reclaimed = ledger.data.setdefault("reclaimed", {})
        for i in ids:
            reclaimed[i] = ledger.unrelease(i)   # keeps its original baseline for the next apply
        ledger.save()
    app.console.ok(f"reclaimed {len(ids)} item(s); re-applying")
    args.profile = None
    return apply_cmd.run(_apply_args(args))


def lock_profile(app, ref: str | None, update: bool, only: set[str] | None = None) -> dict:
    profile = app.load_profile(ref, switched=False)   # pin everything, switched off or not
    old = dict(profile.lock)
    base = {k: v for k, v in old.items()}
    if update:  # forget pins of the extensions being updated, so they're re-resolved
        exts = dict(base.get("extensions", {}))
        for uuid in list(exts):
            if not only or uuid in only:
                exts.pop(uuid)
        base["extensions"] = exts
    pc = app.plan_context(profile, lock_override=base)
    pc.facts["pins"].quiet = True
    planner.plan(pc)
    learned = pc.facts["pins"].learned
    lock = merge(base, {k: v for k, v in learned.items() if v})
    lock["version"] = 1
    lock["gnome-shell"] = pc.shell_major
    target = profile.root / loader.LOCKFILE
    atomic_write(target, json.dumps(lock, indent=2, sort_keys=True) + "\n")
    changed = [u for u, v in lock.get("extensions", {}).items() if old.get("extensions", {}).get(u) != v]
    for u in changed:
        app.console.step("pinned", f"{u} v{lock['extensions'][u]['version']}")
    app.console.ok(f"wrote {app.paths.show(target)}")
    return lock


def run_lock(args) -> int:
    app = App(args)
    with app.locked():
        lock_profile(app, args.profile, args.update)
    return 0


def run_update(args) -> int:
    app = App(args)
    with app.locked():
        lock_profile(app, None, update=True, only=set(args.uuids) or None)
    return apply_cmd.run(_apply_args(args))
