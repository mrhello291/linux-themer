"""`themer fonts`: what each role ends up with, and the fallbacks' order.

    themer fonts which                 every role: the pick, and the font fontconfig gives for it
    themer fonts order                 the fallback fonts, first first
    themer fonts order "Symbols Nerd Font"     put them in this order (your overlay's [order])

Picking a role's font is `themer pick fonts/monospace "JetBrains Mono 10.5"` (or `yours`).
"""
from __future__ import annotations

from themer.commands import apply as apply_cmd
from themer.commands.common import App
from themer.commands.inspect import apply_args, load
from themer.core.errors import ThemerError
from themer.manifest import loader, overlay
from themer.modules import fonts


def add_parsers(sub):
    p = sub.add_parser("fonts", help="the font each role ends up with; the fallbacks' order")
    s = p.add_subparsers(dest="fonts_cmd", required=True)
    w = s.add_parser("which", help="each role's font, and what fontconfig gives for it")
    w.add_argument("role", nargs="?", choices=list(fonts.ROLES), help="just this role")
    w.add_argument("-p", "--profile", help="profile (default: the applied one)")
    w.set_defaults(func=run_which)
    o = s.add_parser("order", help="list the fallback fonts in order, or put them in a new order")
    o.add_argument("names", nargs="*", help="fallback fonts, first first (ones left out keep their order, after)")
    o.add_argument("--reset", action="store_true", help="back to the profile's order")
    o.add_argument("-p", "--profile", help="profile (default: the applied one)")
    o.add_argument("--apply", action="store_true", help="apply the profile right away")
    o.add_argument("-y", "--yes", action="store_true", help="answer yes to questions")
    o.set_defaults(func=run_order)


def run_which(args) -> int:
    app = App(args)
    c = app.console
    profile = app.load_profile(load(app, args.profile).id)
    rows = [r for r in fonts.report(profile) if not args.role or r["role"] == args.role]
    if not rows:
        c.say(f"{profile.name} sets no fonts" + (f" for {args.role}" if args.role else ""))
        return 0
    c.heading(f"Fonts in {profile.name}: the pick, and what fontconfig gives for it")
    generic = fonts.generic_map(profile) if not args.role else {}
    width = max([len(r["title"]) for r in rows] + [len(f"apps asking for {g}") for g in generic
                                                    if g != "system-ui"])
    for r in rows:
        if not r["font"]:
            c.say(f"  {r['title']:<{width}}  " + c.paint("left as you have it", "dim"))
            continue
        same = " (same as interface)" if r["pick"] == fonts.SAME else ""
        ok = r["gets"] is None or r["gets"].lower() == r["family"].lower()
        got = "" if ok else c.paint(f"  ! fontconfig gives {r['gets']}: {r['family']} isn't installed", "warn")
        c.say(f"  {r['title']:<{width}}  {r['font']}{same}" + got)
    if not args.role:
        on = profile.section("fonts").get("every-app", True) is not False
        for g in ("sans-serif", "monospace"):
            if g in generic:
                got = fonts.matched(g)
                note = "" if not got or got.lower() == generic[g].lower() else \
                    c.paint(f"  (fontconfig gives {got} now" + ("; the next apply changes it)" if on else ")"), "dim")
                c.say(f"  {'apps asking for ' + g:<{width}}  {generic[g] if on else 'left as fontconfig has it'}"
                      + note)
        fb = fonts.fallbacks(profile)
        if fb:
            c.say(f"  {'fallbacks':<{width}}  " + " → ".join(fb))
    c.say(c.paint("`themer pick fonts/<role> <font>` picks another; `yours` leaves the setting alone.", "dim"))
    return 0


def run_order(args) -> int:
    app = App(args)
    c = app.console
    profile = load(app, args.profile)
    now = fonts.fallbacks(profile)
    if not args.names and not args.reset:
        c.heading(f"Fallback fonts in {profile.name}, first first: for a character the fonts don't have, "
                  "the first that has it wins")
        for n, name in enumerate(now, 1):
            c.say(f"  {n}. {name}")
        if not now:
            c.say("  (none)")
        c.say(c.paint("`themer fonts order <font> …` puts them in a new order.", "dim"))
        return 0
    order = dict(profile.order)
    if args.reset:
        order.pop(fonts.AREA, None)
    else:
        names = {n.lower(): n for n in now}
        unknown = [n for n in args.names if n.lower() not in names]
        if unknown:
            raise ThemerError(f"no fallback font {', '.join(unknown)} in {profile.id} "
                              f"(fallbacks: {', '.join(now) or 'none'})")
        first = [names[n.lower()] for n in args.names]
        order[fonts.AREA] = list(dict.fromkeys(first + [n for n in now if n not in first]))
    f = app.paths.overlay(profile.id) / loader.OVERLAY_MANIFEST
    f.parent.mkdir(parents=True, exist_ok=True)
    overlay.update(f, order=order)
    c.ok("fallbacks: " + " → ".join(order.get(fonts.AREA) or fonts.fallbacks(load(app, profile.id)))
         + f" · saved in {app.paths.show(f)}")
    if args.apply:
        return apply_cmd.run(apply_args(args, profile.id))
    c.say(f"Run `themer apply {profile.id}` to put it into effect.")
    return 0
