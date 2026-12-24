"""themer show / enable / disable / ui: see what a profile is made of, and switch parts off.

    themer show                        every area and item of the applied profile
    themer show extensions             one area, with descriptions
    themer show extensions/blur-my-shell@aunetx    one item and everything it changes
    themer disable dconf/ptyxis.ini    switch an item (or a whole area) off in your overlay
    themer enable  dconf/ptyxis.ini    and back on
    themer pick shell Graphite-Solid   where the profile has several and one is used, pick it
    themer pick wallpaper yours        or leave yours (the wallpaper, the sounds, the pointer, fonts)
    themer ui                          all of the above, browsable (and `themer shortcuts`, `themer cities`)

Switching only edits ~/.config/themer/overlay/<profile>/overlay.toml; the next
`themer apply` (or --apply) puts it into effect.
"""
from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path

from themer.commands import apply as apply_cmd
from themer.commands import locate, login
from themer.commands.common import App
from themer.core.console import Console
from themer.core.errors import ThemerError
from themer.engine import waiting
from themer.inspect import view
from themer.manifest import loader, overlay
from themer.modules import BY_NAME
from themer.state import extensions as records
from themer.state.ledger import Ledger
from themer.ui.state import ADD_KEY, PROFILES

MARK = {True: "[x]", False: "[ ]"}
GROUP_TITLES = {"conflicts": "Conflicts · needs your choice (`themer resolve`)",
                "installed": "Installed here, not part of the profile (`themer enable <key>` adds one)",
                "incompatible": "Known incompatibilities",
                "other": "Not part of any row above"}


STATE_WIDTH = 26     # the state column is at least this wide


def state_cell(c, state: str, width: int) -> str:
    """A state padded to its column, with a gap after it even when it fills the column."""
    return c.paint(f"{state:<{width}}", STATE_STYLE.get(state, "dim")) + "  "


def state_width(items) -> int:
    return max([STATE_WIDTH] + [len(i.state or "") for i in items])


def item_mark(it) -> str:
    """[x] on · [ ] off · ' - ' part of its area · ' ✗ ' kept off / can't run · ' · ' a clash left alone
    · (•) the one in use · ( ) one that could be picked."""
    if it.pick is not None:
        return "(•)" if it.on else "( )"
    if it.listed:
        return " · "
    if it.group == "conflicts":
        return " ? "
    if it.group == "incompatible":
        return " ✗ " if it.on or it.locked else " · "
    if it.group == "installed":
        return " · "
    if it.check:
        return " i "
    return " - " if it.locked else MARK[it.on]
STATE_STYLE = {"applied": "ok", "changed by you": "warn", "needs repair": "error", "unknown": "warn",
               "can't be read": "error",
               "fails to start": "error", "can't run here": "dim", "kept off": "dim",
               "off, still applied": "warn", "partly applied": "warn",
               "out of date": "info", "in use": "ok", "in use, set outside themer": "warn",
               "off at the next apply": "info", "set outside themer": "warn", "needs a city": "warn",
               "at your next login": "info", "off at your next login": "info",
               "in use until you log in next": "info", "kept off at your next login": "info",
               "kept off until you log in next": "info",
               "the theme reaches them": "ok", "partly reaches them": "warn", "not installed here": "dim"}
STATUS_STYLE = {"ok": "ok", view.TO_APPLY: "info", view.TO_UPDATE: "info", view.TO_UNDO: "warn",
                view.YOURS: "warn", view.AT_LOGIN: "info", view.OUT_AT_LOGIN: "info"}


def add_parsers(sub):
    p = sub.add_parser("show", help="list a profile's areas and items, what each does, and their state")
    p.add_argument("what", nargs="?", help="an area (extensions) or an item key (extensions/<uuid>)")
    p.add_argument("-p", "--profile", help="profile (default: the applied one)")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(func=run_show)
    for name, on in (("enable", True), ("disable", False)):
        p = sub.add_parser(name, help=f"switch profile items {'back on' if on else 'off'} (in your overlay)")
        p.add_argument("keys", nargs="+", metavar="key", help="item keys or areas, as `themer show` lists them")
        p.add_argument("-p", "--profile", help="profile (default: the applied one)")
        p.add_argument("--apply", action="store_true", help="apply the profile right away")
        p.add_argument("-y", "--yes", action="store_true", help="answer yes to questions")
        p.set_defaults(func=run_switch, on=on)
    p = sub.add_parser("pick", help="pick the one in use where the profile has several (a shell theme, "
                                    "the pointer, a pack's variant, the wallpaper, the sound for each event)")
    p.add_argument("area", help="what to pick: shell, cursor, icons/<pack>, wallpaper, sounds, sounds/<event>, or an area "
                                     "to list its picks")
    p.add_argument("name", nargs="?", help="what to pick; leave out to list the choices")
    p.add_argument("-p", "--profile", help="profile (default: the applied one)")
    p.add_argument("--apply", action="store_true", help="apply the profile right away")
    p.add_argument("-y", "--yes", action="store_true", help="answer yes to questions")
    p.set_defaults(func=run_pick)
    p = sub.add_parser("ui", help="browse and switch a profile's parts in a full-screen terminal view")
    p.add_argument("profile", nargs="?", help="profile (default: the applied one)")
    p.add_argument("--snapshot", metavar="COLSxROWS", help="draw the view once as plain text and exit")
    p.add_argument("--keys", help="with --snapshot: keys to press first, comma-separated (down,space,s)")
    p.set_defaults(func=run_ui)


def load(app: App, ref: str | None):
    return app.load_profile(ref, switched=False)


def build(app: App, profile) -> view.Catalog:
    cat = view.build(app, profile)
    cat.waits = login.note(app) or ""
    return cat


def put_into_effect(profile_id: str, area: str) -> str:
    """The line after a change was saved, not applied."""
    when = waiting.when(area)
    return f"Run `themer apply {profile_id}` to put it into effect" + (f" ({when})." if when else ".")


# --- show ----------------------------------------------------------------------
def run_show(args) -> int:
    app = App(args)
    if args.what and not args.profile and "/" not in args.what and args.what not in BY_NAME:
        args.profile, args.what = args.what, None      # `themer show graphite`
    cat = build(app, load(app, args.profile))
    if args.json:
        print(json.dumps(cat.to_json(), indent=1, ensure_ascii=False))
        return 0
    c = app.console
    status = "applied" if cat.applied else (f"not applied (applied: {cat.active_id})" if cat.active_id
                                            else "not applied")
    off = f" · {len(cat.disabled)} switched off" if cat.disabled else ""
    c.heading(f"{cat.profile_name} ({cat.profile_id}) · {status}{off}")
    if cat.waits:
        c.say(f"• {cat.waits}")
    if args.what and "/" in args.what:
        return _show_item(app, cat, args.what)
    if args.what and not cat.area(args.what):
        raise ThemerError(f"no area {args.what!r} (areas: {', '.join(a.name for a in cat.areas)})")
    for area in cat.areas:
        if args.what and area.name != args.what:
            continue
        c.say()
        c.say(c.paint(f"{area.title}", "bold") + c.paint(f"  {area.name}" + ("" if area.on else "  (off)"), "dim")
              + c.paint(f" · {area.summary}", "dim"))
        if area.error:
            c.say(c.paint(f"  ! couldn't work out its changes: {area.error}", "warn"))
        width = max(len(i.title) for i in area.items)
        sw = state_width(area.items)
        group = None if "" in area.groups else ""      # areas that name their first group show it too
        for it in area.items:
            if it.group != group:
                group = it.group
                c.say(c.paint(f"  {area.groups.get(group) or GROUP_TITLES.get(group, group)}", "bold"))
            mark = item_mark(it)
            if it.group == "conflicts":
                c.say(f"  {mark} {it.title:<{width}}  " + c.paint(it.question, "warn"))
                for v, key, label in it.choices:
                    rec = "  (recommended)" if v == it.recommended else ""
                    c.say(f"        `themer resolve {it.key.split('/', 1)[1].removeprefix('off:')} {v}`  "
                          f"{label}{rec}")
                continue
            c.say(f"  {mark} {it.title:<{width}}  {state_cell(c, it.state, sw)}" + c.paint(it.key, "dim")
                  + (c.paint(f"  · {it.summary}", "dim") if it.summary else ""))
            if args.what:
                if it.description:
                    c.say(f"      {it.description}")
                if it.source:
                    c.say(c.paint(f"      from {it.source}", "dim"))
                for note in it.notes:
                    c.say(c.paint(f"      ! {note[2:]}", "warn") if note.startswith("! ") else f"      · {note}")
    for key in cat.unknown:
        c.warn(f"switched off, but not in the profile any more: {key} (`themer enable {key}` forgets it)")
    for note in cat.notes:
        c.say(c.paint(f"note: {note}", "dim"))
    if not args.what:
        c.say(c.paint("\n`themer show <area>` for descriptions, `themer show <key>` for what an item changes, "
                      "`themer ui` to browse.", "dim"))
    return 0


def _show_item(app, cat, key: str) -> int:
    c = app.console
    it = cat.item(key)
    if not it:
        raise ThemerError(f"no item {key!r} (see `themer show`)")
    c.say()
    c.say(f"{c.paint(it.title, 'bold')}  {c.paint(it.key, 'dim')}")
    if it.description:
        c.say(f"  {it.description}")
    if it.source:
        c.say(c.paint(f"  from {it.source}", "dim"))
    for note in it.notes:
        c.say(c.paint(f"  ! {note[2:]}", "warn") if note.startswith("! ") else f"  · {note}")
    if it.summary:
        c.say(f"  {it.summary}")
    c.say(f"  state: {c.paint(it.state, STATE_STYLE.get(it.state, 'dim'))}"
          + ("  (a check: it changes nothing)" if it.check else "  (always part of its area)" if it.locked else ""))
    if it.changes:
        c.say(f"  changes ({len(it.changes)}):")
        for ch in it.changes:
            c.say(f"    {c.paint(f'{ch.status:<10}', STATUS_STYLE.get(ch.status, 'error'))} {ch.text}")
    elif not it.check:
        c.say("  changes: none" + ("" if it.on else " (not the one picked)" if it.pick is not None
                                   else " (switched off)"))
    return 0


def quiet_console() -> Console:
    return Console(stream=io.StringIO(), color=False)


# --- enable / disable ------------------------------------------------------------
def switch(app: App, ref: str | None, keys: list[str], on: bool) -> tuple[str, list[str], list[str]]:
    """Switch keys on/off in the profile's overlay. Returns (profile id, changed keys, now-disabled keys).

    An installed extension that isn't part of the profile is switched on by adding
    it to the overlay's [add] (and off by taking it out again)."""
    profile = load(app, ref)
    from themer.inspect import catalog
    areas = catalog.areas(profile, app.paths)
    items = catalog.by_key(areas)
    disabled, added = list(profile.disabled), list(profile.added)
    keys = loader.renamed(keys)                 # an old name ("fontconfig/emoji.conf") still works
    for key in keys:
        it = items.get(key)
        if it and it.group == "incompatible" and it.locked:
            raise ThemerError(f"{it.title} can't be switched on: {it.description.split('. ')[0]}")
        clash = f"extensions/off:{key.split('/', 1)[-1]}"
        if not it and clash in items:
            raise ThemerError(f"{profile.name} keeps {items[clash].title} off; "
                              f"`themer resolve {clash.split(':', 1)[1]} keep` leaves it as you have it")
        if it and it.locked and not on:
            raise ThemerError(f"{key} is part of its area and can't be switched off alone; "
                              f"switch the area off instead: themer disable {key.split('/', 1)[0]}")
        if it and it.listed:
            raise ThemerError(f"{it.title} is in a list, not a switch: `themer cities remove {it.title}` takes it out")
        if it and it.pick is not None:
            raise ThemerError(f"{it.title} is one of several, of which one is used: "
                              f"`themer pick {it.choose_key} {it.pick}` picks it")
        if it and it.group == "installed" and not on:
            raise ThemerError(f"{it.title} isn't part of {profile.name}, so themer leaves it as you have it")
        if not it and key not in BY_NAME and not catalog.under(key, items) and not (on and key in disabled):
            raise ThemerError(f"no item or area {key!r} in {profile.id} (see `themer show`)")
    changed = []
    for key in keys:
        it = items.get(key)
        if it and it.addable:
            uuid = key.split("/", 1)[1]
            if on and uuid not in added:
                added.append(uuid)
                records.forget_failure(app.paths, uuid)     # a fresh try; the apply checks it again
                changed.append(key)
            elif not on and uuid in added:
                added.remove(uuid)
                changed.append(key)
        elif on and key in disabled:
            disabled.remove(key)
            changed.append(key)
        elif not on and key not in disabled:
            disabled.append(key)
            changed.append(key)
    if changed:
        folder = app.paths.overlay(profile.id)
        folder.mkdir(parents=True, exist_ok=True)
        overlay.write(folder / loader.OVERLAY_MANIFEST, disabled, added)
    return profile.id, changed, disabled


def run_switch(args) -> int:
    app = App(args)
    pid, changed, _ = switch(app, args.profile, args.keys, args.on)
    word = "on" if args.on else "off"
    for key in loader.renamed(args.keys):
        app.console.step(f"switched" if key in changed else "already", f"{key} {word}")
    target = app.paths.show(app.paths.overlay(pid) / loader.OVERLAY_MANIFEST)
    if not changed:
        app.console.ok("nothing to change")
        return 0
    app.console.ok(f"saved in {target}")
    if args.apply:
        return apply_cmd.run(apply_args(args, pid))
    app.console.say(put_into_effect(pid, args.keys[0].split("/", 1)[0] if len(args.keys) == 1 else ""))
    return 0


def apply_args(args, profile: str) -> argparse.Namespace:
    return argparse.Namespace(profile=profile, dry_run=False, allow_hooks=False,
                              yes=getattr(args, "yes", False), offline=False,
                              verbose=getattr(args, "verbose", 0), quiet=getattr(args, "quiet", False))


# --- pick ----------------------------------------------------------------------------
def pick_groups(app: App, profile) -> dict[str, tuple]:
    """{[choose] key: (module, [items])} for every group of picks the profile has."""
    out: dict[str, tuple] = {}
    for module in BY_NAME.values():
        for it in module.items(profile, app.paths):
            if it.pick is not None:
                out.setdefault(it.choose_key, (module, []))[1].append(it)
    return out


def _group_of(groups: dict, what: str) -> str:
    """The group `what` names: its [choose] key, or an area with exactly one group."""
    if what in groups:
        return what
    in_area = [g for g, (m, _) in groups.items() if m.name == what]
    if len(in_area) == 1:
        return in_area[0]
    if in_area:
        raise ThemerError(f"{what} has several things to pick: {', '.join(in_area)} (`themer pick <one> <name>`)")
    raise ThemerError(f"nothing to pick called {what!r} (there is: {', '.join(groups) or 'nothing'})")


def pick(app: App, ref: str | None, area: str, name: str) -> tuple[str, bool]:
    """Pick name in a group of picks, named by its [choose] key or its area (the overlay's
    [choose]). Returns (profile id, whether it changed)."""
    profile = load(app, ref)
    groups = pick_groups(app, profile)
    group = _group_of(groups, area)
    module, items = groups[group]
    names = [i.pick for i in items]
    match = name if name in names else next((n for n in names if n.lower() == name.lower()), None)
    if match is None:
        raise ThemerError(f"no {name!r} to pick for {group} in {profile.id} (choices: {', '.join(names)})")
    chosen = dict(profile.chosen)
    if match == module.picks(profile, app.paths).get(group, (None, None))[1]:
        chosen.pop(group, None)         # the default: nothing to keep in the overlay
    else:
        chosen[group] = match
    if chosen == profile.chosen:
        return profile.id, False
    f = app.paths.overlay(profile.id) / loader.OVERLAY_MANIFEST
    overlay.update(f, chosen=chosen)
    return profile.id, True


def run_pick(args) -> int:
    app = App(args)
    c = app.console
    if not args.name:
        profile = load(app, args.profile)
        groups = pick_groups(app, profile)
        wanted = [args.area] if args.area in groups else [g for g, (m, _) in groups.items() if m.name == args.area]
        if not wanted:
            raise ThemerError(f"nothing to pick called {args.area!r} (there is: {', '.join(groups) or 'nothing'})")
        cat = view.build(app, profile)
        for group in wanted:
            area = cat.area(groups[group][0].name)
            picks = [i for i in area.items if i.pick is not None and i.pick_group == group]
            default = (area.picks.get(group) or (None, None))[1]
            c.heading(f"{area.title} · {group} · {cat.profile_name}: one is used")
            width, sw = max(len(i.title) for i in picks), state_width(picks)
            for it in picks:
                tag = "  (the profile's default)" if it.pick == default else ""
                c.say(f"  {item_mark(it)} {it.title:<{width}}  " + state_cell(c, it.state, sw)
                      + c.paint(("in your overlay" if it.group == "added" else "") + tag, "dim"))
            c.say(c.paint(f"`themer pick {group} <name>` picks one.", "dim"))
        return 0
    pid, changed = pick(app, args.profile, args.area, args.name)
    if not changed:
        c.ok(f"{args.name} is already the one in use")
        return 0
    c.ok(f"picked {args.name} · saved in "
         f"{app.paths.show(app.paths.overlay(pid) / loader.OVERLAY_MANIFEST)}")
    if args.apply:
        return apply_cmd.run(apply_args(args, pid))
    c.say(put_into_effect(pid, args.area.split("/", 1)[0]))
    return 0


# --- ui ------------------------------------------------------------------------------
class Session:
    """Loading, saving and applying for `themer ui` (ui/app.py only draws and reads keys).
    The catalog it hands the ui starts with the Profiles area: every profile themer can
    find, one of them shown in the other areas."""

    def __init__(self, args):
        self.args = args
        app = App(args)
        self.extra: list[Path] = []          # folders opened by path in this session
        self.start = ""                      # nothing named, nothing applied: start on Profiles
        ref = args.profile
        if not ref and not Ledger.load(app.paths.ledger).profile:
            first = next((k for k in locate.known(app) if not k.error), None)
            if first is None:
                raise ThemerError("no profile is applied and none was found: `themer ui <folder | archive | "
                                  "git-url>` opens one")
            ref, self.start = str(first.folder), PROFILES
        self.profile_id = load(app, ref or app.active_ref()).id
        self.ref = ref or self.profile_id
        if getattr(args, "found", None) and args.found.folder and args.found.loose:
            self.extra.append(args.found.folder)

    def catalog(self) -> view.Catalog:
        app = App(self.args)            # fresh ledger and config every time
        cat = build(app, load(app, self.ref))
        cat.areas.insert(0, self.profiles_area(app, cat))
        return cat

    def profiles_area(self, app: App, cat: view.Catalog) -> view.AreaView:
        active = Ledger.load(app.paths.ledger).profile
        self.known = {k.id: k for k in locate.known(app, active, self.extra)}
        items = []
        for k in self.known.values():
            notes = ([f"fetched from {k.source}; getting it again (Add) updates it"] if k.source else []) + \
                    ([f"! can't be read: {k.error}"] if k.error else []) + \
                    ([] if k.applied or not locate.is_loose(app, k.folder) else
                     ["outside the folders themer searches: listed while it's open here"])
            items.append(view.ItemView(
                key=f"{PROFILES}/{k.id}", title=k.name, description=k.description, source=app.paths.show(k.folder),
                locked=False, on=k.applied, state="applied" if k.applied else "can't be read" if k.error
                else "not applied", pick=k.id, pick_group=PROFILES, notes=notes,
                summary="shown here" if k.id == cat.profile_id else ""))
        items.append(view.ItemView(
            key=ADD_KEY, title="Add a folder, archive or URL…", group="add", locked=False, on=True, state="",
            source="", description="A profile folder (used where it is), a folder of profiles (added to the "
            "folders themer searches), an archive (.zip, .tar.*) or a git or download URL (copied into "
            f"{app.paths.show(app.paths.profiles)})."))
        return view.AreaView(PROFILES, "Profiles", "the looks themer can find · Space shows one, a switches to it",
                             True, items, picks={PROFILES: [(active or {}).get("id"), None]},
                             groups={"": "Profiles themer can find", "add": "Get another"})

    def open(self, key: str) -> view.Catalog:
        """Show another profile in the other areas (nothing is applied)."""
        k = self.known[key.split("/", 1)[1]]
        self.ref, self.profile_id = str(k.folder), k.id
        return self.catalog()

    def add(self, text: str) -> tuple[view.Catalog, str]:
        """Get a profile from what was typed, list it, and show it. Returns the message to show."""
        app = App(self.args)
        app.console = quiet_console()
        os.environ.setdefault("GIT_TERMINAL_PROMPT", "0")         # never ask for a password under curses
        text = text.strip()
        kind = locate.kind_of(text)
        if kind == "id":
            raise ThemerError(f"{text!r} isn't a folder, an archive or a URL")
        if kind == "profiles":
            folder = Path(text).expanduser().resolve()
            found = locate.profiles_in(folder)
            if not found:
                raise ThemerError(f"{app.paths.show(folder)} has no profile in it")
            locate.add_paths(app, sorted({p.parent for p in found}))
            first, msg = found[0], (f"{len(found)} profiles from {app.paths.show(folder)} listed; "
                                    "themer searches there from now on")
        else:
            f = locate.resolve(app, text, ask=False, choose=False)
            inside = [f.folder] if (f.folder / loader.MANIFEST).is_file() else locate.profiles_in(f.folder)
            first = inside[0]
            if f.loose:
                self.extra.append(f.folder)
            msg = "; ".join(f.notes) or f"opened {app.paths.show(f.folder)}"
        self.ref, self.profile_id = str(first), locate.profile_id(first)
        return self.catalog(), f"{msg} · showing {self.profile_id} · a switches to it"

    def save(self, st) -> str:
        app = App(self.args)
        f = app.paths.overlay(self.profile_id) / loader.OVERLAY_MANIFEST
        f.parent.mkdir(parents=True, exist_ok=True)
        overlay.write(f, st.wanted, st.wanted_added, st.wanted_resolve, st.wanted_chosen,
                      st.wanted_order, st.wanted_prefer, st.wanted_shortcuts,
                      st.wanted_cities if st.cities_changed() else None)
        for uuid in st.wanted_added:
            if uuid not in st.saved_added:
                records.forget_failure(app.paths, uuid)
        return app.paths.show(f)

    def city(self, text: str) -> list[dict]:
        from themer.commands import cities
        return cities.lookup(text)

    def find(self, name: str) -> dict:
        from themer.modules import icons
        app = App(self.args)
        app.offline = True                  # a lookup never downloads; packs not built yet are skipped
        profile = app.load_profile(self.ref)
        return icons.lookup(app.plan_context(profile, console=quiet_console()), name)

    def apply(self) -> int:
        a = apply_args(self.args, self.ref)
        a.dry_run, a.yes = True, False
        print()
        apply_cmd.run(a)
        print()
        if not App(self.args).console.confirm("Apply these changes?"):
            print("Nothing applied.")
            return 0
        a.dry_run = False
        return apply_cmd.run(a)


def run_ui(args) -> int:
    from themer.ui import app as ui_app
    return ui_app.run(Session(args), args.snapshot, args.keys or "")
