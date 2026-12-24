"""What the screen shows and how keys change it, without any curses.

The state holds the catalog (inspect/view.py), where the cursor is, and the
switches the person has flipped but not saved yet. Keys are plain names
("up", "space", "a" …); key() returns an action for the caller to carry out
("quit", "save", "apply") or None. Drawing is render.py's job.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from themer.engine import waiting
from themer.inspect.view import AreaView, Catalog, ItemView
from themer.modules import widgets
from themer.platform import accelerators

AREAS, ITEMS, DETAILS = "areas", "items", "details"
PROFILES = "profiles"                    # the area listing the profiles (commands/inspect.py Session)
ADD_KEY = "profiles/+add"                # its last row: get another one
ADD_CITY = "widgets/+city"               # the last row of the weather's cities


def _copy(d: dict) -> dict:
    return {k: list(v) for k, v in d.items()}


def uuid_of(item: ItemView) -> str:
    return item.key.split("/", 1)[1]


def resolve_uuid(item: ItemView) -> str:
    return uuid_of(item).removeprefix("off:")


@dataclass
class State:
    catalog: Catalog
    saved: list[str]                       # disabled keys, as in overlay.toml
    wanted: list[str] = field(default_factory=list)   # disabled keys, as switched here
    saved_added: list[str] = field(default_factory=list)    # [add] extension uuids, as saved
    wanted_added: list[str] = field(default_factory=list)   # … as switched here
    saved_resolve: dict = field(default_factory=dict)       # [resolve] answers, as saved
    wanted_resolve: dict = field(default_factory=dict)      # … as chosen here
    saved_chosen: dict = field(default_factory=dict)        # [choose] picks, as saved
    wanted_chosen: dict = field(default_factory=dict)       # … as picked here
    saved_order: dict = field(default_factory=dict)         # [order]: {area: [names]}, as saved
    wanted_order: dict = field(default_factory=dict)        # … as moved here
    saved_prefer: dict = field(default_factory=dict)        # [prefer]: {icon: pack}, as saved
    wanted_prefer: dict = field(default_factory=dict)       # … as taken here
    search: str | None = None              # what's typed after / (None: not typing)
    saved_shortcuts: dict = field(default_factory=dict)     # [shortcuts]: {id: keys}, as saved
    wanted_shortcuts: dict = field(default_factory=dict)    # … as typed here
    saved_cities: dict | None = None       # {name: [lat, lon]} in order, as saved (None: no widget has any)
    wanted_cities: dict | None = None      # … as changed here
    entry: str | None = None               # what's being typed for the selected row (None: not typing):
                                           # a folder, archive or URL; a shortcut; a city
    city_rows: list = field(default_factory=list)           # the places a typed name can mean
    opening: str = ""                      # the profile row to show ("open"), or what was typed ("add")
    query: str = ""                        # the icon name last looked up
    found: dict | None = None              # its lookup (modules/icons.py lookup), shown in details
    focus: str = AREAS
    area_index: int = 0
    item_index: int = 0
    scroll: int = 0                        # details pane
    help: bool = False
    message: str = ""
    confirm: str = ""       # "quit" or "refresh", while asking what to do with unsaved switches

    @classmethod
    def new(cls, catalog: Catalog) -> "State":
        st = cls(catalog, list(catalog.disabled), list(catalog.disabled),
                 list(catalog.added), list(catalog.added), dict(catalog.resolve), dict(catalog.resolve),
                 dict(catalog.chosen), dict(catalog.chosen), _copy(catalog.order), _copy(catalog.order),
                 dict(catalog.prefer), dict(catalog.prefer))
        st._read_choices()
        if catalog.areas and catalog.areas[0].name == PROFILES:
            st.area_index = min(1, len(catalog.areas) - 1)   # the profile's own areas first
        return st

    def _read_choices(self) -> None:
        cat = self.catalog
        self.saved_shortcuts, self.wanted_shortcuts = dict(cat.shortcuts), dict(cat.shortcuts)
        self.saved_cities = None if cat.cities is None else dict(cat.cities)
        self.wanted_cities = None if cat.cities is None else dict(cat.cities)
        self.city_rows = []

    @property
    def in_profiles(self) -> bool:
        return bool(self.area) and self.area.name == PROFILES

    def reload(self, catalog: Catalog) -> None:
        """A fresh catalog (after saving or applying); keeps the cursor where it was."""
        key = self.item.key if self.item else None
        area = self.area.name if self.area else None
        self.catalog = catalog
        self.saved = list(catalog.disabled)
        self.wanted = list(catalog.disabled)
        self.saved_added = list(catalog.added)
        self.wanted_added = list(catalog.added)
        self.saved_resolve = dict(catalog.resolve)
        self.wanted_resolve = dict(catalog.resolve)
        self.saved_chosen = dict(catalog.chosen)
        self.wanted_chosen = dict(catalog.chosen)
        self.saved_order, self.wanted_order = _copy(catalog.order), _copy(catalog.order)
        self.saved_prefer, self.wanted_prefer = dict(catalog.prefer), dict(catalog.prefer)
        self._read_choices()
        self.found = None
        names = [a.name for a in catalog.areas]
        self.area_index = names.index(area) if area in names else min(self.area_index, len(names) - 1)
        keys = [i.key for i in self.items]
        self.item_index = keys.index(key) if key in keys else min(self.item_index, max(len(keys) - 1, 0))
        self.scroll = 0

    # --- what's selected ----------------------------------------------------
    @property
    def areas(self) -> list[AreaView]:
        return self.catalog.areas

    @property
    def area(self) -> AreaView | None:
        return self.areas[self.area_index] if self.areas else None

    @property
    def items(self) -> list[ItemView]:
        """The area's items, with the ones that can be moved in the order as moved here."""
        area = self.area
        if not area:
            return []
        if "cities" in area.facts:
            return [i for i in area.items if not i.listed and i.group != "other"] + self._city_items(area) + \
                [i for i in area.items if i.group == "other"]
        if not area.order:
            return area.items
        order = self.order_of(area)
        movable = {i.key: i for i in area.items if i.key in order}
        seq = iter([movable[k] for k in order if k in movable])
        return [next(seq) if i.key in movable else i for i in area.items]

    def _city_items(self, area: AreaView) -> list[ItemView]:
        """The weather's cities as changed here (the ones taken out last), and the row that adds one."""
        have = {i.title: i for i in area.items if i.listed}
        names = list(self.wanted_cities) + [n for n in self.saved_cities if n not in self.wanted_cities]
        rows = [have.get(n) or ItemView(widgets.CITY + n, n, widgets.coordinates(self.wanted_cities[n]), "",
                                        False, False, "", group="cities", listed=True) for n in names]
        return rows + [ItemView(ADD_CITY, "Add a city…", "Type its name. Open-Meteo, where the weather comes from "
                                "too, is asked where it is; with \"Oslo, 59.91, 10.75\" nobody is asked.", "",
                                False, True, "", group="cities")]

    def order_of(self, area: AreaView) -> list[str]:
        """Keys of the area's movable items, in the order as moved here."""
        want = self.wanted_order.get(area.name)
        if want is None or want == self.saved_order.get(area.name):
            return list(area.order)
        keys = [k for k in (self._prefix(area) + n for n in want) if k in area.order]
        return keys + [k for k in area.order if k not in keys]

    @staticmethod
    def _prefix(area: AreaView) -> str:
        return area.order_prefix or f"{area.name}/"

    @property
    def item(self) -> ItemView | None:
        items = self.items
        return items[self.item_index] if items and self.item_index < len(items) else None

    # --- switches -----------------------------------------------------------
    def area_on(self, area: AreaView) -> bool:
        if area.name in self.wanted:
            return False
        return area.on or area.name in self.saved

    def item_on(self, item: ItemView, area: AreaView | None = None) -> bool:
        area = area or self.area
        if area and not self.area_on(area):
            return False
        if item.pick is not None:
            return area is not None and item.pick == self.pick_of(area, item.pick_group)
        if item.listed:
            return item.title in (self.wanted_cities or {})
        if item.addable:
            return uuid_of(item) in self.wanted_added
        if item.group == "incompatible" and item.locked:
            return False
        if item.locked:
            return True
        if item.key in self.wanted:
            return False
        return item.on or item.key in self.saved or (area is not None and area.name in self.saved)

    def pending(self) -> tuple[list[str], list[str]]:
        """(keys to switch off, keys to switch back on) compared with what's saved."""
        off = [k for k in self.wanted if k not in self.saved]
        on = [k for k in self.saved if k not in self.wanted]
        on += [f"extensions/{u}" for u in self.wanted_added if u not in self.saved_added]
        off += [f"extensions/{u}" for u in self.saved_added if u not in self.wanted_added]
        return off, on

    def pick_of(self, area: AreaView, group: str = "") -> str | None:
        """The one in use in a group of picks ("" = the area's own), with the pick made
        here (unsaved) counted."""
        group = group or area.name
        picked, default = area.picks.get(group) or (None, None)
        want, saved = self.wanted_chosen.get(group), self.saved_chosen.get(group)
        if want == saved:
            return picked
        return want or default

    def picks_changed(self) -> list[str]:
        """Groups whose pick changed here and isn't saved."""
        keys = set(self.wanted_chosen) | set(self.saved_chosen)
        return sorted(a for a in keys if self.wanted_chosen.get(a) != self.saved_chosen.get(a))

    def pick(self, item: ItemView) -> None:
        area = self.area
        if not area:
            return
        if not self.area_on(area):
            self.message = f"{area.title} is switched off as a whole: switch it on first"
            return
        group = item.pick_group or area.name
        if item.pick == self.pick_of(area, group):
            self.message = f"{item.title} is the one in use"
            return
        if item.pick == (area.picks.get(group) or (None, None))[1]:
            self.wanted_chosen.pop(group, None)     # back to the default: nothing to keep
        else:
            self.wanted_chosen[group] = item.pick
        if self.picks_changed():
            self.message = f"{item.title}: picked (not saved yet){self.when() or ' · a applies it'}"
        else:
            self.message = f"{item.title}: back to what's saved"

    def when(self) -> str:
        """For a message in an area whose changes wait for a login: what `a` does with them."""
        when = waiting.when(self.area.name) if self.area else ""
        return f" · a applies it, {when}" if when else ""

    def orders_changed(self) -> list[str]:
        keys = set(self.wanted_order) | set(self.saved_order)
        return sorted(a for a in keys if self.wanted_order.get(a) != self.saved_order.get(a))

    def prefers_changed(self) -> list[str]:
        keys = set(self.wanted_prefer) | set(self.saved_prefer)
        return sorted(i for i in keys if self.wanted_prefer.get(i) != self.saved_prefer.get(i))

    def move(self, d: int) -> None:
        """Move the selected item up (-1) or down (1) among the ones whose order counts."""
        area, item = self.area, self.item
        if not area or not item or self.focus == AREAS:
            return
        if item.listed:
            self._move_city(item, d)
            return
        order = self.order_of(area)
        if item.key not in order:
            self.message = ("Only the ones under an order move: [ ] on an icon pack or a fallback font"
                            if area.order else f"Nothing in {area.title} has an order")
            return
        i = order.index(item.key)
        j = i + d
        if not 0 <= j < len(order):
            self.message = f"{item.title} is already {'first' if d < 0 else 'last'}"
            return
        order[i], order[j] = order[j], order[i]
        if order == list(area.order):           # back to what's saved
            if area.name in self.saved_order:
                self.wanted_order[area.name] = list(self.saved_order[area.name])
            else:
                self.wanted_order.pop(area.name, None)
        else:
            self.wanted_order[area.name] = [k.removeprefix(self._prefix(area)) for k in order]
        self.item_index = [x.key for x in self.items].index(item.key)
        self.found = None
        self.message = f"{item.title}: moved {'up' if d < 0 else 'down'}" + \
            (" (not saved yet) · it wins over the ones below it" if area.name in self.orders_changed()
             else ", back to what's saved")

    # --- the weather's cities -------------------------------------------------
    def cities_changed(self) -> bool:
        return self.wanted_cities is not None and \
            list(self.wanted_cities.items()) != list(self.saved_cities.items())

    def _move_city(self, item: ItemView, d: int) -> None:
        names = list(self.wanted_cities)
        if item.title not in names:
            self.message = f"{item.title} is taken out: Space puts it back"
            return
        i, j = names.index(item.title), names.index(item.title) + d
        if not 0 <= j < len(names):
            self.message = f"{item.title} is already {'first' if d < 0 else 'last'}"
            return
        names[i], names[j] = names[j], names[i]
        self.wanted_cities = {n: self.wanted_cities[n] for n in names}
        self._select(item.key)
        self.message = f"{item.title}: moved {'up' if d < 0 else 'down'}" + \
            (" (not saved yet) · a click on the weather goes to the next one down" if self.cities_changed()
             else ", back to what's saved")

    def _toggle_city(self, item: ItemView) -> None:
        name = item.title
        if name in self.wanted_cities:
            del self.wanted_cities[name]
            self.message = f"{name}: taken out (not saved yet)"
        else:                                   # back where it was: after what came before it
            before = list(self.saved_cities)[:list(self.saved_cities).index(name)]
            names = list(self.wanted_cities)
            at = max((names.index(n) + 1 for n in before if n in names), default=0)
            names.insert(at, name)
            self.wanted_cities = {n: self.wanted_cities.get(n, self.saved_cities.get(n)) for n in names}
            self.message = f"{name}: put back"
        self._select(item.key)

    def add_city(self, row: dict) -> None:
        """Take one of the places a name can mean: {"name", "where", "at"}."""
        name = widgets.free_name(row["name"], row.get("where", ""), row["at"], self.wanted_cities)
        self.city_rows, self.focus = [], ITEMS
        if name in self.wanted_cities:
            self.message = f"{name} is in the list already"
        else:
            self.wanted_cities[name] = list(row["at"])
            self.message = f"{name}: added (not saved yet) · s saves{self.when()}"
        self._select(widgets.CITY + name)

    def _select(self, key: str) -> None:
        keys = [i.key for i in self.items]
        self.item_index = keys.index(key) if key in keys else min(self.item_index, len(keys) - 1)

    # --- shortcuts ------------------------------------------------------------
    @staticmethod
    def shortcut_id(item: ItemView) -> str:
        return item.key.split("/", 1)[1]

    def shortcuts_changed(self) -> list[str]:
        ids = set(self.wanted_shortcuts) | set(self.saved_shortcuts)
        return sorted(i for i in ids if self.wanted_shortcuts.get(i) != self.saved_shortcuts.get(i))

    def keys_of(self, item: ItemView) -> str:
        """The shortcut's keys as typed here, saved, or as it comes ("" when it's off)."""
        return (self.wanted_shortcuts.get(self.shortcut_id(item)) or item.comes or "") if self.item_on(item) else ""

    def clashes(self, item: ItemView, accel: str) -> list[str]:
        """What else those keys do, with what's changed here counted."""
        canon = accelerators.canon(accel)
        return list(self.area.facts.get("taken", {}).get(canon, [])) + \
            [f'"{i.title}"' for i in self.area.items if i.value is not None and i.key != item.key
             and accelerators.canon(self.keys_of(i)) == canon]

    def _set_keys(self, item: ItemView, text: str) -> None:
        sid = self.shortcut_id(item)
        if text.strip():
            accel = accelerators.typed(text)            # ValueError: stays in the prompt
            if accelerators.canon(accel) == accelerators.canon(item.comes or ""):
                self.wanted_shortcuts.pop(sid, None)
            elif accelerators.canon(accel) != accelerators.canon(self.wanted_shortcuts.get(sid, "")):
                self.wanted_shortcuts[sid] = accel
        else:
            self.wanted_shortcuts.pop(sid, None)
        if item.key in self.wanted:
            self.wanted.remove(item.key)                # typing keys for one that's off means wanting it
        keys = self.keys_of(item)
        other = self.clashes(item, keys)
        changed = sid in self.shortcuts_changed() or item.key in self.saved
        self.message = f"{item.title}: {accelerators.label(keys)}" + \
            (" (not saved yet)" if changed else ", as saved") + \
            (f" · also {other[0]}, and only one of them gets it" if other else
             self.when() if changed else "")

    def prefer(self, n: int) -> None:
        """With a lookup shown: take the icon from its n-th candidate (0: drop your exception)."""
        f = self.found
        if not f:
            return
        name = f["name"]
        rows = [r for r in f["rows"] if r["has"]]
        natural = next((r["pack"] for r in rows), None)
        if n == 0:
            if name in self.wanted_prefer:
                self.wanted_prefer.pop(name)
                self.message = f"{name}: your exception dropped (not saved yet)"
            else:
                self.message = f"{name}: you have no exception for it"
            return
        if n > len(rows):
            return
        row = rows[n - 1]
        if not row["pack"]:
            self.message = f"{name}: the profile's own icon wins anyway; 0 drops an exception"
            return
        if row["pack"] == natural and not any(r["exception"] for r in f["rows"]):
            self.wanted_prefer.pop(name, None)
            self.message = f"{name}: {row['pack']} has it first anyway, no exception needed"
        else:
            self.wanted_prefer[name] = row["pack"]
            self.message = f"{name}: taken from {row['pack']} (not saved yet) · s saves, a applies"

    def decided(self) -> list[str]:
        """uuids whose [resolve] answer changed here and isn't saved."""
        keys = set(self.wanted_resolve) | set(self.saved_resolve)
        return sorted(u for u in keys if self.wanted_resolve.get(u) != self.saved_resolve.get(u))

    def choice_of(self, item: ItemView) -> str:
        """The answer in effect for an item with choices: chosen here, saved, or ''."""
        return self.wanted_resolve.get(resolve_uuid(item), "")

    def choose(self, item: ItemView, value: str) -> None:
        label = next(lbl for v, _, lbl in item.choices if v == value)
        self.wanted_resolve[resolve_uuid(item)] = value
        saved = self.saved_resolve.get(resolve_uuid(item))
        self.message = f"{item.title}: {label}" + ("" if saved == value else " (not saved yet)")

    @property
    def dirty(self) -> bool:
        off, on = self.pending()
        return bool(off or on or self.decided() or self.picks_changed() or self.orders_changed()
                    or self.prefers_changed() or self.shortcuts_changed() or self.cities_changed())

    def toggle(self) -> str | None:
        if self.in_profiles:
            return self._profile()
        if self.focus == AREAS and self.area:
            key, what = self.area.name, self.area.title
        elif self.focus in (ITEMS, DETAILS) and self.item:
            if self.item.pick is not None:
                self.pick(self.item)
                return None
            if self.item.key == ADD_CITY:
                self.entry = ""
                return
            if self.item.listed:
                self._toggle_city(self.item)
                return
            if self.item.addable and not self.item.choices:
                self._toggle_added(self.item)
                return
            if self.item.choices and (self.item.group in ("conflicts", "incompatible")):
                # two answers: Space flips between them (1 / 2 pick one)
                values = [v for v, _, _ in self.item.choices]
                now = self.choice_of(self.item) or self.item.recommended
                self.choose(self.item, values[(values.index(now) + 1) % len(values)] if now in values
                            else values[0])
                return
            if self.item.group == "incompatible" and self.item.locked:
                self.message = f"{self.item.title} can't run here: {self.item.description.split('. ')[0]}"
                return
            if self.item.check:
                self.message = f"{self.item.title} is a check: it shows how far the theme reaches, and changes nothing"
                return
            if self.item.locked:
                self.message = f"{self.item.title} is part of its area: switch the whole area off instead"
                return
            if self.area and not self.area_on(self.area):
                self.message = f"{self.area.title} is switched off as a whole: switch it on first"
                return
            key, what = self.item.key, self.item.title
        else:
            return
        if key in self.wanted:
            self.wanted.remove(key)
            self.message = f"{what}: on (not saved yet){self.when()}" if key in self.saved else ""
        else:
            self.wanted.append(key)
            self.message = f"{what}: off (not saved yet){self.when()}" if key not in self.saved else ""

    def _profile(self) -> str | None:
        """Space in Profiles: show the profile in the other areas, or start typing one to add."""
        item = self.item
        if self.focus == AREAS or not item:
            self.message = "→ goes to the profiles; Space on one shows it here, a then switches to it"
            return None
        if item.key == ADD_KEY:
            self.entry = ""
            return None
        if item.pick == self.catalog.profile_id:
            self.message = (f"{item.title} is shown here" + ("" if item.on else " · a switches to it"))
            return None
        if self.dirty:
            self.message = (f"Unsaved switches for {self.catalog.profile_name}: s saves them, u drops them, "
                            "then Space shows another profile")
            return None
        self.opening = item.key
        return "open"

    def _entry_typing(self, k: str) -> str | None:
        """Keys while typing: a profile to add, a shortcut, or a city."""
        if k == "enter":
            if self.item and self.item.value is not None:
                try:
                    self._set_keys(self.item, self.entry)
                    self.entry = None
                except ValueError:                      # the prompt says what's wrong with it
                    pass
                return None
            text, self.entry = self.entry.strip(), None
            if text:
                self.opening = text
                return "add" if self.in_profiles else "city"
        elif k == "esc":
            self.entry = None
        elif k == "backspace":
            self.entry = self.entry[:-1]
        elif k == "space":
            self.entry += " "
        elif len(k) == 1 and k.isprintable():
            self.entry += k
        return None

    def _toggle_added(self, item: ItemView) -> None:
        uuid = uuid_of(item)
        if uuid in self.wanted_added:
            self.wanted_added.remove(uuid)
            self.message = f"{item.title}: taken out of {self.catalog.profile_name} (not saved yet){self.when()}"
        else:
            self.wanted_added.append(uuid)
            self.message = (f"{item.title}: added (not saved yet){self.when()} · its code isn't checked by "
                            "themer; if it fails to start, this list says so")

    # --- keys ---------------------------------------------------------------
    def key(self, k: str) -> str | None:
        if self.help:
            self.help = False
            return None
        if self.search is not None:
            return self._typing(k)
        if self.entry is not None:
            return self._entry_typing(k)
        if self.confirm:
            what, self.confirm = self.confirm, ""
            if k in ("y", {"quit": "q", "refresh": "r"}[what]):
                return what
            if k == "s":
                return "save-quit" if what == "quit" else "save"        # saving reads everything again too
            self.message = ""
            return None
        self.message = ""
        if self.city_rows:
            if k.isdigit() and 1 <= int(k) <= len(self.city_rows):
                self.add_city(self.city_rows[int(k) - 1])
            elif k in ("esc", "left", "backspace", "q", "h"):
                self.city_rows, self.focus = [], ITEMS
            else:
                self.message = "A number takes that one · Esc goes back"
            return None
        if k == "?":
            self.help = True
        elif k in ("q", "esc") and not (k == "esc" and self.focus != AREAS):
            return self._leave("quit", "s save and quit · y quit without saving")
        elif k in ("up", "k"):
            self._move(-1)
        elif k in ("down", "j"):
            self._move(1)
        elif k in ("pgup",):
            self._move(-10)
        elif k in ("pgdn",):
            self._move(10)
        elif k in ("home", "g"):
            self._move(-10_000)
        elif k in ("end", "G"):
            self._move(10_000)
        elif k == "enter" and self.focus == ITEMS and self.item and self.item.key in (ADD_KEY, ADD_CITY):
            self.entry = ""
        elif k == "e":
            if self.focus == AREAS or not self.item or self.item.value is None:
                self.message = "e changes a shortcut's keys: pick one in Shortcuts first"
            elif self.area.name in self.wanted:
                self.message = f"{self.area.title} is switched off as a whole: switch it on first"
            else:
                self.entry = ""
        elif k in ("right", "l", "tab", "enter"):
            self._right(k)
        elif k in ("left", "h", "btab", "esc", "backspace"):
            self._left()
        elif k in (" ", "space", "x"):
            return self.toggle()
        elif k in ("[", "]"):
            self.move(-1 if k == "[" else 1)
        elif k == "/":
            icons = next((n for n, a in enumerate(self.areas) if a.name == "icons"), None)
            if icons is None:
                self.message = "/ finds an icon, and this profile has no icons"
            else:
                self.area_index, self.focus, self.search, self.found = icons, DETAILS, "", None
        elif k.isdigit() and len(k) == 1 and self.found and self.focus == DETAILS:
            self.prefer(int(k))
        elif k in ("1", "2", "3") and self.focus in (ITEMS, DETAILS) and self.item and self.item.choices:
            if int(k) <= len(self.item.choices):
                self.choose(self.item, self.item.choices[int(k) - 1][0])
        elif k == "u":
            self.wanted = list(self.saved)
            self.wanted_added = list(self.saved_added)
            self.wanted_resolve = dict(self.saved_resolve)
            self.wanted_chosen = dict(self.saved_chosen)
            self.wanted_order = _copy(self.saved_order)
            self.wanted_prefer = dict(self.saved_prefer)
            self._read_choices()
            self.item_index = min(self.item_index, max(len(self.items) - 1, 0))
            self.message = "Unsaved switches dropped"
        elif k == "p":
            if self.item and self.item.preview:
                return "play"
            self.message = "p plays a sound, and this row has none"
        elif k == "s":
            return "save" if self.dirty else self._nothing()
        elif k == "a":
            return "apply"
        elif k == "r":
            return self._leave("refresh", "s save and refresh · y refresh without saving")
        return None

    def _leave(self, what: str, choices: str) -> str | None:
        """Quitting or refreshing drops what isn't saved: ask first."""
        if not self.dirty:
            return what
        self.confirm = what
        self.message = f"Unsaved switches: {choices} · any other key stays"
        return None

    def _typing(self, k: str) -> str | None:
        """Keys while typing an icon name after /."""
        if k == "enter":
            query, self.search = self.search.strip(), None
            if query:
                self.query = query
                return "find"
        elif k == "esc":
            self.search = None
        elif k == "backspace":
            self.search = self.search[:-1]
        elif k == "space":
            pass                                    # icon names have no spaces
        elif len(k) == 1 and k.isprintable():
            self.search += k
        return None

    def _nothing(self) -> None:
        self.message = "Nothing to save"
        return None

    def _move(self, d: int) -> None:
        if self.focus == AREAS:
            n = len(self.areas)
            new = max(0, min(n - 1, self.area_index + d))
            if new != self.area_index:
                self.area_index, self.item_index, self.scroll = new, 0, 0
        elif self.focus == ITEMS:
            n = len(self.items)
            new = max(0, min(n - 1, self.item_index + d))
            if new != self.item_index:
                self.item_index, self.scroll = new, 0
        else:
            self.scroll = max(0, self.scroll + d)

    def _right(self, k: str) -> None:
        if self.focus == AREAS and self.items:
            self.focus = ITEMS
        elif self.focus == ITEMS and k in ("enter", "right", "l", "tab"):
            self.focus = DETAILS
        elif self.focus == DETAILS and k == "tab":
            self.focus = AREAS

    def _left(self) -> None:
        if self.focus == DETAILS:
            self.focus, self.scroll, self.found = ITEMS, 0, None
        elif self.focus == ITEMS:
            self.focus = AREAS
