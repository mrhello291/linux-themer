"""`themer shortcuts`: the keys that open what a profile brings.

    themer shortcuts                              each one, its keys, and what else uses them
    themer shortcuts set toggle-power super+p     other keys (your overlay's [shortcuts])
    themer shortcuts reset toggle-power           back to the profile's

A shortcut goes by its title ("power screen"), its setting (toggle-power) or its whole key.
Switching one off is `themer disable shortcuts/<key>`.
"""
from __future__ import annotations

from themer.commands import apply as apply_cmd
from themer.commands.common import App
from themer.commands.inspect import apply_args, load
from themer.core.errors import ThemerError
from themer.inspect import catalog
from themer.manifest import loader, overlay
from themer.modules import shortcuts as area
from themer.platform import accelerators


def add_parsers(sub):
    p = sub.add_parser("shortcuts", help="the keys that open what a profile brings; change them")
    p.add_argument("-p", "--profile", help="profile (default: the applied one)")
    p.set_defaults(func=run_list)
    s = p.add_subparsers(dest="shortcuts_cmd")
    for name, what in (("set", "give a shortcut other keys"), ("reset", "back to the profile's keys")):
        q = s.add_parser(name, help=what)
        q.add_argument("shortcut", help="its title, its setting (toggle-power) or its key, as `themer shortcuts` lists it")
        if name == "set":
            q.add_argument("keys", nargs="+", help="like super+shift+e")
        q.add_argument("-p", "--profile", help="profile (default: the applied one)")
        q.add_argument("--apply", action="store_true", help="apply the profile right away")
        q.add_argument("-y", "--yes", action="store_true", help="answer yes to questions")
        q.set_defaults(func=run_change)


def run_list(args) -> int:
    app = App(args)
    c = app.console
    full = load(app, args.profile)
    pc = app.plan_context(catalog.restrict(full, app.paths))
    now = {s.id: s for s in area.shortcuts(pc.profile)}
    everything = area.shortcuts(full)
    if not everything:
        c.say(f"{full.name} has no shortcuts of its own")
        return 0
    c.heading(f"Shortcuts in {full.name}")
    title, keys = max(len(s.title) for s in everything), max([8] + [len(area.shown(s.value)) for s in everything])
    for s in everything:
        live = now.get(s.id)
        text = area.shown(live.value) or "off" if live else "off"
        other = area.clashes(pc, live, list(now.values())) if live else []
        note = c.paint(f"  ! also {' and '.join(other)}", "warn") if other else \
            c.paint(f"  (as it comes: {area.shown(s.comes) or 'off'})", "dim") if s.value != s.comes else ""
        c.say(f"  {s.title:<{title}}  {text:<{keys}}  " + c.paint(s.name, "dim") + note)
    c.say(c.paint("`themer shortcuts set <shortcut> <keys>` changes one, like super+shift+e.", "dim"))
    return 0


def find(profile, what: str) -> area.Shortcut:
    found = area.shortcuts(profile)
    low = what.lower().removeprefix(f"{area.AREA}/")
    for same in (lambda s: low in (s.id.lower(), s.name.lower(), s.title.lower()),
                 lambda s: low in s.name.lower() or low in s.title.lower()):
        hits = [s for s in found if same(s)]
        if len(hits) == 1:
            return hits[0]
        if hits:
            raise ThemerError(f"{what!r} can be {', '.join(s.id for s in hits)}: name one")
    raise ThemerError(f"no shortcut {what!r} in {profile.id} (there is: "
                      f"{', '.join(s.name for s in found) or 'none'})")


def run_change(args) -> int:
    app = App(args)
    c = app.console
    profile = load(app, args.profile)
    s = find(profile, args.shortcut)
    mine, disabled = dict(profile.section(area.AREA)), list(profile.disabled)
    before = dict(mine), list(disabled)
    keys = None
    if args.shortcuts_cmd == "set":
        try:
            keys = accelerators.typed(" ".join(args.keys))
        except ValueError as e:
            raise ThemerError(str(e)) from None
    if keys is None or accelerators.canon(keys) == accelerators.canon(s.comes[0] if s.comes else ""):
        mine.pop(s.id, None)
    else:
        mine[s.id] = keys
    if area.AREA in disabled:
        raise ThemerError("Shortcuts is switched off as a whole: `themer enable shortcuts` first")
    if f"{area.AREA}/{s.id}" in disabled:
        disabled.remove(f"{area.AREA}/{s.id}")
    shown = area.shown([mine[s.id]] if s.id in mine else s.comes)
    if (mine, disabled) == before:
        c.ok(f"{s.title} is on {shown} already")
        return 0
    f = app.paths.overlay(profile.id) / loader.OVERLAY_MANIFEST
    overlay.update(f, disabled=disabled, shortcuts=mine)
    c.ok(f"{s.title}: {shown} · saved in {app.paths.show(f)}")
    pc = app.plan_context(app.load_profile(profile.root))
    now = area.shortcuts(pc.profile)
    for other in area.clashes(pc, s, now, [mine[s.id]] if s.id in mine else s.comes):
        c.warn(f"{shown} is also {other}: only one of them gets it")
    if args.apply:
        return apply_cmd.run(apply_args(args, profile.id))
    c.say(f"Run `themer apply {profile.id}` to put it into effect (it works straight away, no logout).")
    return 0
