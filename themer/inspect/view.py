"""What a profile does, item by item: the model behind `themer show` and `themer ui`.

For every item it combines three things:

  - what the item would change now (its ops, planned offline and quietly)
  - what themer has actually changed for it (ledger entries, checked live)
  - whether the user switched it off (overlay [disable])

into a list of changes with a status each, and one state for the item:

    applied · out of date · partly applied · not applied · needs repair · changed by you
    off · off, still applied (until the next apply) · nothing to do · unknown
    at your next login · off at your next login (applied, but waiting: engine/waiting.py)

Building a view never changes anything: planning only fills themer's own
download/build cache (offline, so nothing is fetched), and checks only read.
"""
from __future__ import annotations

import io
from collections import defaultdict
from dataclasses import asdict, dataclass, field

from themer.core.config import module_enabled
from themer.core.console import Console
from themer.inspect import catalog
from themer.manifest.loader import renamed_key
from themer.manifest.profile import Profile
from themer.modules import BY_NAME, MODULES
from themer.modules import choices
from themer.modules.base import Item
from themer.ops.base import OK, RELEASED, REPAIRABLE, TAKEN_OVER, UNKNOWN, UNREADABLE, check, op_class
from themer.state import extensions as records
from themer.state.ledger import Ledger

KIND_VERBS = {"link": "link", "copy": "copy", "block": "add to", "keyfile": "set", "json": "set",
              "dconf-key": "set", "dconf-list": "list", "dconf-dict": "set", "generated": "build",
              "run": "run"}

# change statuses besides the op check statuses (ok, missing, released …)
TO_APPLY = "to apply"       # wanted, not applied yet
TO_UPDATE = "to update"     # applied, but the profile now wants something different
TO_UNDO = "to undo"         # applied, but no longer wanted (switched off or gone from the profile)
YOURS = "yours"             # the user changed it; themer leaves it alone
AT_LOGIN = "at login"       # applied, but it waits for the next login
OUT_AT_LOGIN = "out at login"       # … and so does undoing this one


@dataclass
class Change:
    text: str
    status: str


@dataclass
class ItemView:
    key: str
    title: str
    description: str
    source: str
    locked: bool
    on: bool
    state: str
    changes: list[Change] = field(default_factory=list)
    group: str = ""            # "conflicts", "", "installed", "incompatible" (see modules/base.py Item)
    addable: bool = False
    choices: list = field(default_factory=list)     # [(value, key, label)] when there's something to decide
    choice: str = ""           # the saved answer ([resolve] in overlay.toml), "" if not answered yet
    recommended: str = ""
    question: str = ""
    why: str = ""
    pick: str | None = None    # one of several of which one is used: the name it's picked by
    pick_group: str = ""       # … and its group's [choose] key ("shell", "cursor" …)
    check: bool = False        # a row that reports how far the theme reaches something; changes nothing
    notes: list = field(default_factory=list)       # facts from its module ("found as a Flatpak"); "! …" warns
    summary: str = ""          # a short fact shown after its state ("supplies 11,679 of 16,328")
    preview: tuple = ()        # sound files `p` plays (modules/base.py Item)
    value: str | None = None   # what it's set to, when `e` types that in (a shortcut's keys)
    comes: str | None = None   # … and what it is as the profile comes
    listed: bool = False       # a row of a list you keep (the weather's cities)

    @property
    def area(self) -> str:
        return self.key.split("/", 1)[0]


@dataclass
class AreaView:
    name: str
    title: str
    summary: str
    on: bool
    items: list[ItemView]
    error: str = ""
    picks: dict = field(default_factory=dict)      # {[choose] key: [the one in use, the default]}
    groups: dict = field(default_factory=dict)     # headings for groups only this area has
    order: list = field(default_factory=list)      # keys of the items that can be moved, in order
    order_prefix: str = ""                         # what [order] leaves off those keys ("icons/")
    facts: dict = field(default_factory=dict)      # modules/base.py Module.facts

    @property
    def picked(self) -> str | None:
        """The pick in use in the group named after the area (the shell theme)."""
        return (self.picks.get(self.name) or (None, None))[0]

    @property
    def pick_default(self) -> str | None:
        return (self.picks.get(self.name) or (None, None))[1]


@dataclass
class Catalog:
    profile_id: str
    profile_name: str
    applied: bool              # this profile is the one applied right now
    waits: str = field(default="", kw_only=True)       # what the next login puts in place, or what went wrong at the last
    active_id: str | None      # the applied profile, whichever it is
    disabled: list[str]
    unknown: list[str]         # [disable] keys that match nothing in the profile
    areas: list[AreaView]
    notes: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)     # the overlay's [add] extensions
    resolve: dict = field(default_factory=dict)        # the overlay's [resolve] answers
    chosen: dict = field(default_factory=dict)         # the overlay's [choose] picks
    order: dict = field(default_factory=dict)          # the overlay's [order]: {area: [names]}
    prefer: dict = field(default_factory=dict)         # the overlay's [prefer]: {icon: pack}
    shortcuts: dict = field(default_factory=dict)      # the overlay's [shortcuts]: {id: keys}
    cities: dict | None = None      # the weather's cities in effect (None: the profile shows none)

    def item(self, key: str) -> ItemView | None:
        for area in self.areas:
            for it in area.items:
                if it.key == key:
                    return it
        return None

    def area(self, name: str) -> AreaView | None:
        return next((a for a in self.areas if a.name == name), None)

    def to_json(self) -> dict:
        return asdict(self)


def _text(paths, kind: str, description: str) -> str:
    return f"{KIND_VERBS.get(kind, kind)} {paths.show_text(description)}"


def _state(on: bool, changes: list[Change], error: str) -> str:
    now = [c for c in changes if c.status not in (AT_LOGIN, OUT_AT_LOGIN)]
    state = _state_now(on, now, error)
    if len(now) < len(changes) and state in ("applied", "nothing to do", "off", "unknown"):
        return "at your next login" if on else "off at your next login"
    return state


def _state_now(on: bool, changes: list[Change], error: str) -> str:
    statuses = [c.status for c in changes]
    if not on:          # off can be something themer sets (a shortcut without keys, a hidden widget)
        if TO_APPLY in statuses or TO_UPDATE in statuses:
            return "off at the next apply"
        return "off, still applied" if TO_UNDO in statuses else "off"
    if error and not changes:
        return "unknown"
    live = [s for s in statuses if s != TO_UNDO]
    if not live:
        return "undone at the next apply" if statuses else "nothing to do"
    if UNREADABLE in live:
        return "can't be read"
    if YOURS in live:
        return "changed by you"
    if any(s in REPAIRABLE or s in TAKEN_OVER for s in live):
        return "needs repair"
    done = [s for s in live if s in (OK, UNKNOWN)]
    if len(done) == len(live) and TO_UNDO not in statuses:
        return "applied"
    if TO_UPDATE in live and all(s in (OK, UNKNOWN, TO_UPDATE) for s in live):
        return "out of date"        # applied; the profile now wants something a little different
    if not done:
        return "not applied"
    return "partly applied"


def build(app, profile: Profile | None = None) -> Catalog:
    """profile: the whole profile (switched=False); default the applied one."""
    paths = app.paths
    full = profile or app.load_profile(None, switched=False)
    area_list = catalog.areas(full, paths)
    restricted = catalog.restrict(full, paths)
    if app.ledger is None:          # read-only: the ledger file is always written atomically
        app.ledger = Ledger.load(paths.ledger)
    ledger = app.ledger
    active = ledger.profile
    applied = bool(active and active["id"] == full.id)
    waiting = ledger.waiting if applied else {}
    ctx = app.ctx()

    # what each item would change: plan the switched profile, module by module
    quiet = Console(stream=io.StringIO(), color=False)
    saved_offline, app.offline = app.offline, True
    try:
        pc = app.plan_context(restricted, console=quiet)
    finally:
        app.offline = saved_offline
    pc.facts["checking"] = True
    planned: dict[str, list] = defaultdict(list)
    item_of: dict[str, str] = {}
    errors: dict[str, str] = {}
    incomplete: set[str] = set()
    for module in MODULES:
        if not module.active(pc):
            continue
        warned = len(quiet.warnings)
        try:
            ops = module.plan(pc)
        except Exception as e:      # one area failing (say, a download not cached yet) mustn't hide the rest
            errors[module.name] = str(e).splitlines()[0] if str(e) else type(e).__name__
            continue
        if len(quiet.warnings) > warned:
            incomplete.add(module.name)   # it skipped something: its plan may be missing ops
        for op in ops:
            op.module = op.module or module.name
            op.item_key = op.item_key or module.name
            if op.id in item_of:
                continue
            item_of[op.id] = op.item_key
            planned[op.item_key].append(op)

    # what has been changed for each item (only meaningful for the applied profile)
    leftovers: dict[str, list[dict]] = defaultdict(list)
    if applied:
        for e in ledger.entries.values():
            if e["id"] not in item_of:
                key = renamed_key(e.get("item") or e.get("module") or "?")    # under the area's name now
                leftovers[key if isinstance(key, str) else key[0]].append(e)

    def changes_for(key: str, on: bool = True) -> list[Change]:
        # an area whose plan failed or skipped something can't tell what an apply would undo
        unsure = on and (key.split("/", 1)[0] in errors or key.split("/", 1)[0] in incomplete)
        out = []
        for op in planned.get(key, []):
            e = ledger.get(op.id) if applied else None
            if op.id in ledger.released and applied:
                status = YOURS
            elif e is None:
                status = TO_APPLY
            elif e["spec"] != op.spec:
                status = TO_UPDATE
            else:
                status = check(ctx, e).status
            if op.id in waiting and status not in (OK, UNKNOWN, YOURS):
                status = AT_LOGIN
            out.append(Change(_text(paths, op.kind, op.describe()), status))
        return out + [undo(e, unsure) for e in leftovers.pop(key, [])]

    def undo(e: dict, unsure: bool = False) -> Change:
        return Change(_text(paths, e["kind"], op_class(e["kind"]).label(e)),
                      OUT_AT_LOGIN if e["id"] in waiting else UNKNOWN if unsure else TO_UNDO)

    items_by_key = catalog.by_key(area_list)
    disabled = set()
    for k in full.disabled:          # a part of an area ("fonts/rules") stands for each item in it
        disabled.update([k] if k in items_by_key or k in BY_NAME else catalog.under(k, items_by_key) or [k])
    decided = {}
    live = extension_states(app)
    # from the profile as switched: an extension you switched off has nothing to decide
    for d in choices.decisions(restricted, paths, ledger, ctx.dconf, pc.shell_major, pc.store.path, live):
        decided["extensions/" + ("off:" if d.kind == "clash" else "") + d.uuid] = d
    failed = records.failures(paths)
    areas_out = []
    for area in area_list:
        name = area.name
        area_on = (name not in disabled and module_enabled(app.config, name)
                   and full.section("modules").get(name) is not False)
        views = []
        picks = area.module.picks(full, paths)
        running = {g: area.module.running(ctx.dconf, g) for g in picks} if applied else {}
        moving = {i.choose_key for i in area.items if i.pick is not None      # groups whose new pick waits
                  and i.pick == (picks.get(i.choose_key) or (None, None))[0]
                  and any(op.id in waiting and op.kind == "dconf-key" for op in planned.get(i.key, []))}
        for item in area.items:
            status = area.module.status(pc, item, full)
            if item.pick is not None:
                group = item.choose_key
                picked = (picks.get(group) or (None, None))[0]
                on = area_on and item.pick == picked
                ch = changes_for(item.key, area_on)
                v = _pick_view(item, area_on, on, ch, errors.get(name, ""), running.get(group), picked,
                               group in moving)
                v.notes = list(status.notes) if status else []
                v.summary = status.summary if status and on else ""
                views.append(v)
                continue
            if item.group in ("installed", "incompatible") or item.addable:
                # extensions: added ones (group "") are part of the profile; merely installed ones aren't on
                on = area_on and item.key not in disabled and item.group != "installed"
                views.append(_extension_view(item, on, changes_for, live, failed, ctx, full.resolve))
                continue
            on = area_on and item.key not in disabled and area.module.active(pc)
            ch = changes_for(item.key, on)
            state = _state(on, ch, errors.get(name, ""))
            failing = live.get(item.key.split("/", 1)[-1], {}) if name == "extensions" and on else {}
            if failing.get("state_name") == "error" and state == "applied":
                state = "fails to start"
            if status and status.state and (on or item.listed) and state == "nothing to do":
                state = status.state            # not installed here; what a check found
            v = _view(item, on, state, ch)
            v.check, v.notes = item.check, list(status.notes) if status else []
            if state == "fails to start":
                v.notes.append(f"! {failing.get('error') or 'GNOME gives no reason'}")
            v.summary = status.summary if status and on else ""
            views.append(v)
        for v in views:
            if v.key.startswith("extensions/off:") and v.key not in decided:
                uuid = v.key.split(":", 1)[1]
                v.choices = [(choices.OFF, "1", f"keep {v.title} off while {full.name} is applied"),
                             (choices.KEEP, "2", f"leave {v.title} as you have it")]
                v.choice, v.recommended = full.resolve.get(uuid, ""), choices.OFF
            d = decided.get(v.key)
            if d:
                v.choices, v.choice, v.recommended = d.choices, d.chosen or "", d.recommended
                v.question, v.why = d.question, d.why
                if d.pending:
                    v.group = "conflicts"
                elif d.kind == "version":
                    v.source += f" · {d.label(d.answer).removeprefix('use ')} runs (your choice)"
            gaps = pc.facts.get("settings_gaps", {}).get(v.key.split("/", 1)[-1])
            if gaps:
                v.description += (f" Its installed version ignores {len(gaps)} of the profile's settings "
                                  f"for it: {', '.join(k.rsplit('/', 1)[1] for k, _ in gaps[:6])}.")
        views.sort(key=lambda v: GROUP_ORDER.get(v.group, 0))
        # ops tagged with the area only, and leftovers from items that no longer exist
        rest = changes_for(name, area_on)
        for key in [k for k in leftovers if k.split("/", 1)[0] == name]:
            rest += [undo(e) for e in leftovers.pop(key)]
        if rest:
            other = Item(f"{name}/(other)", "Other changes", "Changes that belong to the area as a whole, "
                         "or to a part it no longer has", locked=True, group="other")
            views.append(_view(other, area_on, _state(area_on, rest, ""), rest))
        areas_out.append(AreaView(name, area.module.title or name, area.module.summary, area_on, views,
                                  errors.get(name, ""), {g: list(p) for g, p in picks.items()},
                                  area.module.group_titles(full, paths), area.module.movable(full, paths),
                                  area.module.order_prefix(full, paths),
                                  area.module.facts(pc, full) if name not in errors else {}))
    stray = [e for entries in leftovers.values() for e in entries]
    if stray:
        ch = [undo(e) for e in stray]
        other = Item("(earlier)/changes", "Left from earlier", "Applied before, no longer part of the profile",
                     locked=True)
        areas_out.append(AreaView("(earlier)", "Earlier changes", "Removed at the next apply", True,
                                  [_view(other, True, _state(True, ch, ""), ch)]))
    return Catalog(full.id, full.name, applied, active["id"] if active else None, sorted(disabled),
                   catalog.unknown(full.disabled, area_list), areas_out,
                   list(dict.fromkeys(quiet.warnings + pc.notices)), list(full.added), dict(full.resolve),
                   dict(full.chosen), dict(full.order), dict(full.prefer), dict(full.section("shortcuts")),
                   next((a.facts["cities"] for a in areas_out if "cities" in a.facts), None))


GROUP_ORDER = {"conflicts": -1, "other": 3, "": 0, "sandboxed": 0.4, "single": 0.6, "added": 1, "installed": 1,
               "yours": 1.5, "settings": 2.5, "cities": 0.5,
               "incompatible": 2}
PICK_STATES = {"applied": "ready", "not applied": "ready at the next apply"}   # linked, but not the one in use


def _pick_view(item: Item, area_on: bool, on: bool, ch: list[Change], error: str, running: str | None,
               picked: str | None, moving: bool = False) -> ItemView:
    """One of several, of which one is used (a shell theme). moving: another one takes over at the
    next login."""
    state = _state(area_on, ch, error)
    outside = area_on and not on and running is not None and running == item.pick and running != picked
    if state == "nothing to do":            # a pick that changes nothing until it's picked (a wallpaper)
        state = "picked" if area_on and on else ("in use, set outside themer" if outside else "")
    elif area_on and on:
        if any(c.status == RELEASED for c in ch):      # switched in Tweaks, say: not themer's to repair
            state = "changed by you"
        state = "in use" if state == "applied" else state
    elif area_on:
        state = PICK_STATES.get(state, state)
        if any(c.status == TO_UNDO for c in ch):
            state = "in use until the next apply"           # themer set it; another is picked now
        elif outside and moving:
            state = "in use until you log in next"
        elif outside:
            state = "in use, set outside themer"
    v = _view(item, on, state, ch)
    v.pick, v.pick_group = item.pick, item.choose_key
    return v
CLASH_STATES = {"applied": "kept off", "not applied": "kept off at the next apply",
                "nothing to do": "kept off", "off": "left as you have it",
                "off, still applied": "kept off until the next apply",
                "at your next login": "kept off at your next login",
                "off at your next login": "kept off until you log in next"}


def extension_states(app) -> dict[str, dict]:
    """The running shell's view of every extension ({} without a shell, or an app
    that can't ask one)."""
    ask = getattr(app, "extension_states", None)
    return (ask() if ask else None) or {}


def _extension_view(item: Item, on: bool, changes_for, live: dict, failed: dict, ctx,
                    resolve: dict) -> ItemView:
    """Extension items that aren't plain profile parts: added, installed, incompatible."""
    uuid = item.key.split("/", 1)[1].removeprefix("off:")
    info = live.get(uuid, {})
    group, state, description = item.group, "", item.description
    if item.group == "incompatible" and item.key.endswith(f"off:{uuid}"):     # kept off: a clash, or chosen
        on = on and resolve.get(uuid) != "keep"
        ch = changes_for(item.key, on)
        state = CLASH_STATES.get(_state(on, ch, ""), _state(on, ch, ""))
        return ItemView(item.key, item.title, description, item.source, False, on, state, ch, group)
    if item.group == "incompatible":                                       # can't run on this GNOME
        return ItemView(item.key, item.title, description, item.source, True, False,
                        "can't run here", [], group)
    ch = changes_for(item.key, on)
    if item.key in failed or info.get("state_name") == "error":
        why = info.get("error") or failed.get(item.key, {}).get("error", "")
        when = failed.get(item.key, {}).get("when", "")
        if info.get("state_name") == "error":
            state = "fails to start"
        else:
            state = "failed when switched on" + (f" ({when})" if when else "")
        if why:
            description = f"{state[0].upper() + state[1:]}: {why}. " + description
        if not on:
            group = "incompatible"
    if not state:
        running = info.get("state_name") == "active" if info else uuid in _enabled(ctx)
        if on:
            state = _state(True, ch, "")
        elif any(c.status == OUT_AT_LOGIN for c in ch):
            state = "off at your next login"
        else:
            state = "on" if running else "off"
    return ItemView(item.key, item.title, description, item.source, item.locked, on, state, ch, group,
                    item.addable)


def _enabled(ctx) -> list[str]:
    from themer.platform import gvariant as gv
    return gv.str_list(ctx.dconf.effective("/org/gnome/shell/enabled-extensions"))


def _view(item: Item, on: bool, state: str, changes: list[Change]) -> ItemView:
    v = ItemView(item.key, item.title, item.description, item.source, item.locked, on, state, changes,
                 item.group, item.addable)
    v.preview, v.value, v.comes, v.listed = item.preview, item.value, item.comes, item.listed
    return v
