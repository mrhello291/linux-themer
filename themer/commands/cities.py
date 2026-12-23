"""`themer cities`: the cities a profile's weather shows.

    themer cities                      the list, in the order a click goes through them
    themer cities add Oslo             look it up and add it (Open-Meteo is asked for the name)
    themer cities add "Oslo, 59.91, 10.75"     with its position: nobody is asked
    themer cities remove Oslo
    themer cities order Lisbon Oslo    first first; ones left out follow
"""
from __future__ import annotations

from themer.commands import apply as apply_cmd
from themer.commands.common import App
from themer.commands.inspect import apply_args, load
from themer.core.errors import ThemerError
from themer.manifest import loader, overlay
from themer.modules import widgets
from themer.sources import cities as places


def add_parsers(sub):
    p = sub.add_parser("cities", help="the cities a profile's weather shows: add, remove, order")
    p.add_argument("-p", "--profile", help="profile (default: the applied one)")
    p.set_defaults(func=run_list)
    s = p.add_subparsers(dest="cities_cmd")
    for name, what, n in (("add", "look a city up and add it", 1), ("remove", "take cities out", "+"),
                          ("order", "put them in another order", "+")):
        q = s.add_parser(name, help=what)
        q.add_argument("names", nargs=n, metavar="city",
                       help='a name, or "Oslo, 59.91, 10.75"' if name == "add" else "its name in the list")
        q.add_argument("-p", "--profile", help="profile (default: the applied one)")
        q.add_argument("--apply", action="store_true", help="apply the profile right away")
        q.add_argument("-y", "--yes", action="store_true", help="answer yes to questions, take the best match")
        q.set_defaults(func=run_change)


def _have(profile) -> dict:
    have = widgets.cities(profile)
    if have is None:
        raise ThemerError(f"nothing in {profile.name} shows a city")
    return have


def run_list(args) -> int:
    app = App(args)
    c = app.console
    profile = load(app, args.profile)
    have = _have(profile)
    c.heading(f"Cities for the weather in {profile.name}")
    for n, (name, at) in enumerate(have.items(), 1):
        c.say(f"  {n}. {name}  " + c.paint(widgets.coordinates(at), "dim"))
    if not have:
        c.say("  (none, so there's no weather)")
    c.say(c.paint("`themer cities add <name>` adds one.", "dim"))
    return 0


def lookup(text: str) -> list[dict]:
    """The places what was typed can mean; one with its position in it is only itself."""
    typed = widgets.typed_city(text)
    if typed:
        return [{"name": typed[0], "where": "", "at": typed[1]}]
    return places.search(text.strip())


def choose(app: App, text: str) -> dict:
    rows = lookup(text)
    if not rows:
        raise ThemerError(f"no city called {text!r} found; \"{text}, <latitude>, <longitude>\" adds it all the same")
    label = [r["name"] + (f", {r['where']}" if r["where"] else "") + f"  ({widgets.coordinates(r['at'])})" for r in rows]
    if len(rows) == 1 or getattr(app.args, "yes", False):
        return rows[0]
    import sys
    if not sys.stdin.isatty():
        raise ThemerError(f"{text} can be: {'; '.join(label)}. Add it with its position, or -y for the first")
    for n, l in enumerate(label, 1):
        app.console.say(f"  {n}  {l}")
    answer = input("Which one? [1] ").strip() or "1"
    if not answer.isdigit() or not 1 <= int(answer) <= len(rows):
        raise ThemerError("nothing added")
    return rows[int(answer) - 1]


def run_change(args) -> int:
    app = App(args)
    c = app.console
    profile = load(app, args.profile)
    have = _have(profile)
    new = dict(have)
    if args.cities_cmd == "add":
        row = choose(app, args.names[0])
        name = widgets.free_name(row["name"], row["where"], row["at"], have)
        new[name] = row["at"]
    else:
        known = {n.lower(): n for n in have}
        unknown = [n for n in args.names if n.lower() not in known]
        if unknown:
            raise ThemerError(f"{', '.join(unknown)} isn't in the list (it has: {', '.join(have) or 'none'})")
        names = list(dict.fromkeys(known[n.lower()] for n in args.names))
        if args.cities_cmd == "remove":
            new = {n: at for n, at in have.items() if n not in names}
        else:
            new = {n: have[n] for n in names + [n for n in have if n not in names]}
    if list(new.items()) == list(have.items()):
        c.ok("nothing to change")
        return 0
    f = app.paths.overlay(profile.id) / loader.OVERLAY_MANIFEST
    overlay.update(f, cities=new)
    c.ok(f"cities: {', '.join(new) or 'none'} · saved in {app.paths.show(f)}")
    if args.apply:
        return apply_cmd.run(apply_args(args, profile.id))
    c.say(f"Run `themer apply {profile.id}` to put it into effect (it shows straight away, no logout).")
    return 0
