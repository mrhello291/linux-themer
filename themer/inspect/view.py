"""What a profile does, item by item: the model behind `themer show` and `themer ui`.

For every item it combines three things:

  - what the item would change now (its ops, planned offline and quietly)
  - what themer has actually changed for it (ledger entries, checked live)
  - whether the user switched it off (overlay [disable])

into a list of changes with a status each, and one state for the item:

    applied · out of date · partly applied · not applied · needs repair · changed by you
    off · off, still applied (until the next apply) · nothing to do · unknown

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
from themer.manifest.profile import Profile
from themer.modules import MODULES
from themer.modules.base import Item
from themer.ops.base import OK, REPAIRABLE, TAKEN_OVER, UNKNOWN, op_class
from themer.state.ledger import Ledger

KIND_VERBS = {"link": "link", "copy": "copy", "block": "add to", "keyfile": "set", "json": "set",
              "dconf-key": "set", "dconf-list": "list", "dconf-dict": "set", "generated": "build",
              "run": "run"}

# change statuses besides the op check statuses (ok, missing, released …)
TO_APPLY = "to apply"       # wanted, not applied yet
TO_UPDATE = "to update"     # applied, but the profile now wants something different
TO_UNDO = "to undo"         # applied, but no longer wanted (switched off or gone from the profile)
YOURS = "yours"             # the user changed it; themer leaves it alone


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


@dataclass
class Catalog:
    profile_id: str
    profile_name: str
    applied: bool              # this profile is the one applied right now
    active_id: str | None      # the applied profile, whichever it is
    disabled: list[str]
    unknown: list[str]         # [disable] keys that match nothing in the profile
    areas: list[AreaView]
    notes: list[str] = field(default_factory=list)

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
    return f"{KIND_VERBS.get(kind, kind)} {paths.show(description)}"


def _state(on: bool, changes: list[Change], error: str) -> str:
    statuses = [c.status for c in changes]
    if not on:
        return "off, still applied" if TO_UNDO in statuses else "off"
    if error and not changes:
        return "unknown"
    live = [s for s in statuses if s != TO_UNDO]
    if not live:
        return "nothing to do"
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
                leftovers[e.get("item") or e.get("module") or "?"].append(e)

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
                status = op_class(e["kind"]).check(ctx, e).status
            out.append(Change(_text(paths, op.kind, op.describe()), status))
        for e in leftovers.pop(key, []):
            out.append(Change(_text(paths, e["kind"], op_class(e["kind"]).label(e)),
                              UNKNOWN if unsure else TO_UNDO))
        return out

    disabled = set(full.disabled)
    areas_out = []
    for area in area_list:
        name = area.name
        area_on = (name not in disabled and module_enabled(app.config, name)
                   and full.section("modules").get(name) is not False)
        views = []
        for item in area.items:
            on = area_on and item.key not in disabled and area.module.active(pc)
            ch = changes_for(item.key, on)
            views.append(_view(item, on, _state(on, ch, errors.get(name, "")), ch))
        # ops tagged with the area only, and leftovers from items that no longer exist
        rest = changes_for(name, area_on)
        for key in [k for k in leftovers if k.split("/", 1)[0] == name]:
            rest += [Change(_text(paths, e["kind"], op_class(e["kind"]).label(e)), TO_UNDO)
                     for e in leftovers.pop(key)]
        if rest:
            other = Item(f"{name}/(other)", "Other changes", "Changes that belong to the area as a whole",
                         locked=True)
            views.append(_view(other, area_on, _state(area_on, rest, ""), rest))
        areas_out.append(AreaView(name, area.module.title or name, area.module.summary, area_on, views,
                                  errors.get(name, "")))
    stray = [e for entries in leftovers.values() for e in entries]
    if stray:
        ch = [Change(_text(paths, e["kind"], op_class(e["kind"]).label(e)), TO_UNDO) for e in stray]
        other = Item("(earlier)/changes", "Left from earlier", "Applied before, no longer part of the profile",
                     locked=True)
        areas_out.append(AreaView("(earlier)", "Earlier changes", "Removed at the next apply", True,
                                  [_view(other, True, _state(True, ch, ""), ch)]))
    return Catalog(full.id, full.name, applied, active["id"] if active else None, sorted(disabled),
                   catalog.unknown(full.disabled, area_list), areas_out, list(dict.fromkeys(quiet.warnings + pc.notices)))


def _view(item: Item, on: bool, state: str, changes: list[Change]) -> ItemView:
    return ItemView(item.key, item.title, item.description, item.source, item.locked, on, state, changes)
