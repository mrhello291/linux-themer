"""`themer icons`: which pack an icon comes from, exceptions, and the packs' order.

    themer icons which firefox                    who has it, in order; who wins
    themer icons prefer firefox Numix-Circle      take it from that pack (your overlay's [prefer])
    themer icons prefer firefox --reset           drop that exception
    themer icons order                            the packs, first first
    themer icons order Numix-Circle Graphite-Colloid   put them in this order (your overlay's [order])

The rule everywhere: for each icon, the first that has it wins: the profile's own
icons, then the packs in order. Exceptions are for the few icons where you'd
rather have another pack's.
"""
from __future__ import annotations

from themer.commands import apply as apply_cmd
from themer.commands.common import App
from themer.commands.inspect import apply_args, load, quiet_console
from themer.core.errors import ThemerError
from themer.manifest import loader, overlay
from themer.modules import icons


def add_parsers(sub):
    p = sub.add_parser("icons", help="which pack an icon comes from; exceptions; the order of icon packs")
    s = p.add_subparsers(dest="icons_cmd", required=True)
    w = s.add_parser("which", help="which packs have an icon, and which one wins")
    w.add_argument("name", help="the icon name an app asks for: firefox, folder-symbolic …")
    w.add_argument("-p", "--profile", help="profile (default: the applied one)")
    w.set_defaults(func=run_which)
    f = s.add_parser("prefer", help="take one icon from a pack that wouldn't win it (or --reset)")
    f.add_argument("name", help="the icon name")
    f.add_argument("pack", nargs="?", help="the pack to take it from")
    f.add_argument("--reset", action="store_true", help="drop your exception for it")
    f.add_argument("-p", "--profile", help="profile (default: the applied one)")
    f.add_argument("--apply", action="store_true", help="apply the profile right away")
    f.add_argument("-y", "--yes", action="store_true", help="answer yes to questions")
    f.set_defaults(func=run_prefer)
    o = s.add_parser("order", help="list the icon packs in order, or put them in a new order")
    o.add_argument("packs", nargs="*", help="pack names, first first (packs left out keep their order, after)")
    o.add_argument("--reset", action="store_true", help="back to the profile's order")
    o.add_argument("-p", "--profile", help="profile (default: the applied one)")
    o.add_argument("--apply", action="store_true", help="apply the profile right away")
    o.add_argument("-y", "--yes", action="store_true", help="answer yes to questions")
    o.set_defaults(func=run_order)


def _lookup(app, ref, name) -> dict:
    profile = app.load_profile(load(app, ref).id)
    return icons.lookup(app.plan_context(profile, console=quiet_console()), name)


def run_which(args) -> int:
    app = App(args)
    c = app.console
    f = _lookup(app, args.profile, args.name)
    c.heading(f"{args.name}: " + ("the first that has it wins" if f["found"] else
                                  "none of the profile's icons or packs has it"))
    width = max(len(r["source"]) for r in f["rows"]) if f["rows"] else 10
    for r in f["rows"]:
        if not r["has"]:
            c.say(c.paint(f"    {r['source']:<{width}}  doesn't have it", "dim"))
            continue
        mark = c.paint("  ✓ ", "ok") if r["wins"] else "    "
        why = "  wins" + (" (an exception)" if r["exception"] else "") if r["wins"] else ""
        detail = r.get("sizes") or ", ".join(r["files"][:2])
        c.say(f"{mark}{r['source']:<{width}}  {detail}" + c.paint(why, "ok" if r["wins"] else "dim"))
    c.say(c.paint(f"    then {', '.join(f['fallbacks'])} (fallbacks)", "dim"))
    if f["found"]:
        c.say(c.paint(f"`themer icons prefer {args.name} <pack>` takes it from another pack.", "dim"))
    return 0


def _overlay(app, pid):
    return app.paths.overlay(pid) / loader.OVERLAY_MANIFEST


def run_prefer(args) -> int:
    app = App(args)
    profile = load(app, args.profile)
    f = _overlay(app, profile.id)
    prefer = dict(profile.prefer)
    if args.reset:
        if args.name not in prefer:
            app.console.ok(f"you have no exception for {args.name}")
            return 0
        prefer.pop(args.name)
        what = f"{args.name}: exception dropped"
    else:
        if not args.pack:
            raise ThemerError("name the pack to take it from (or --reset to drop your exception)")
        found = _lookup(app, profile.id, args.name)
        rows = {r["pack"].lower(): r for r in found["rows"] if r["pack"]}
        row = rows.get(args.pack.lower())
        if not row:
            raise ThemerError(f"no icon pack {args.pack!r} in {profile.id} "
                              f"(packs: {', '.join(r['pack'] for r in found['rows'] if r['pack'])})")
        if not row["has"]:
            raise ThemerError(f"{row['pack']} has no icon called {args.name} (`themer icons which {args.name}`)")
        prefer[args.name] = row["pack"]
        what = f"{args.name}: taken from {row['pack']}"
    f.parent.mkdir(parents=True, exist_ok=True)
    overlay.update(f, prefer=prefer)
    app.console.ok(f"{what} · saved in {app.paths.show(f)}")
    if args.apply:
        return apply_cmd.run(apply_args(args, profile.id))
    app.console.say(f"Run `themer apply {profile.id}` to put it into effect.")
    return 0


def run_order(args) -> int:
    app = App(args)
    c = app.console
    profile = load(app, args.profile)
    found = icons.packs(profile, app.paths)
    now = icons.icon_order(profile, found)
    if not args.packs and not args.reset:
        c.heading(f"Icon packs in {profile.name}, first first: for each icon, the first that has it wins")
        for n, name in enumerate(now, 1):
            pack = next(p for p in found if p.name == name)
            c.say(f"  {n}. {name}" + c.paint("  (yours)" if pack.added else "", "dim"))
        if not now:
            c.say("  (none)")
        c.say(c.paint("`themer icons order <pack> …` puts them in a new order.", "dim"))
        return 0
    order = dict(profile.order)
    if args.reset:
        order.pop("icons", None)
    else:
        names = {n.lower(): n for n in now}
        unknown = [p for p in args.packs if p.lower() not in names]
        if unknown:
            raise ThemerError(f"no icon pack {', '.join(unknown)} in {profile.id} (packs: {', '.join(now)})")
        first = [names[p.lower()] for p in args.packs]
        order["icons"] = list(dict.fromkeys(first + [n for n in now if n not in first]))
    f = _overlay(app, profile.id)
    f.parent.mkdir(parents=True, exist_ok=True)
    overlay.update(f, order=order)
    c.ok("order: " + " → ".join(order.get("icons", icons.icon_order(load(app, profile.id), found)))
         + f" · saved in {app.paths.show(f)}")
    if args.apply:
        return apply_cmd.run(apply_args(args, profile.id))
    c.say(f"Run `themer apply {profile.id}` to put it into effect.")
    return 0
