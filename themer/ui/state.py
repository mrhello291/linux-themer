"""What the screen shows and how keys change it, without any curses.

The state holds the catalog (inspect/view.py), where the cursor is, and the
switches the person has flipped but not saved yet. Keys are plain names
("up", "space", "a" …); key() returns an action for the caller to carry out
("quit", "save", "apply") or None. Drawing is render.py's job.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from themer.inspect.view import AreaView, Catalog, ItemView

AREAS, ITEMS, DETAILS = "areas", "items", "details"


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
    focus: str = AREAS
    area_index: int = 0
    item_index: int = 0
    scroll: int = 0                        # details pane
    help: bool = False
    message: str = ""
    confirm_quit: bool = False

    @classmethod
    def new(cls, catalog: Catalog) -> "State":
        return cls(catalog, list(catalog.disabled), list(catalog.disabled),
                   list(catalog.added), list(catalog.added), dict(catalog.resolve), dict(catalog.resolve),
                   dict(catalog.chosen), dict(catalog.chosen))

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
        return self.area.items if self.area else []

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
            return area is not None and item.pick == self.pick_of(area)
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

    def pick_of(self, area: AreaView) -> str | None:
        """The one in use in an area of picks, with the pick made here (unsaved) counted."""
        want, saved = self.wanted_chosen.get(area.name), self.saved_chosen.get(area.name)
        if want == saved:
            return area.picked
        return want or area.pick_default

    def picks_changed(self) -> list[str]:
        """Areas whose pick changed here and isn't saved."""
        keys = set(self.wanted_chosen) | set(self.saved_chosen)
        return sorted(a for a in keys if self.wanted_chosen.get(a) != self.saved_chosen.get(a))

    def pick(self, item: ItemView) -> None:
        area = self.area
        if not area:
            return
        if not self.area_on(area):
            self.message = f"{area.title} is switched off as a whole: switch it on first"
            return
        if item.pick == self.pick_of(area):
            self.message = f"{item.title} is the one in use"
            return
        if item.pick == area.pick_default:
            self.wanted_chosen.pop(area.name, None)     # back to the default: nothing to keep
        else:
            self.wanted_chosen[area.name] = item.pick
        if self.picks_changed():
            self.message = f"{item.title}: picked (not saved yet) · a applies it, straight away, no logout"
        else:
            self.message = f"{item.title}: back to what's saved"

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
        return bool(off or on or self.decided() or self.picks_changed())

    def toggle(self) -> None:
        if self.focus == AREAS and self.area:
            key, what = self.area.name, self.area.title
        elif self.focus in (ITEMS, DETAILS) and self.item:
            if self.item.pick is not None:
                self.pick(self.item)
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
            self.message = f"{what}: on (not saved yet)" if key in self.saved else ""
        else:
            self.wanted.append(key)
            self.message = f"{what}: off (not saved yet)" if key not in self.saved else ""

    def _toggle_added(self, item: ItemView) -> None:
        uuid = uuid_of(item)
        if uuid in self.wanted_added:
            self.wanted_added.remove(uuid)
            self.message = f"{item.title}: taken out of {self.catalog.profile_name} (not saved yet)"
        else:
            self.wanted_added.append(uuid)
            self.message = (f"{item.title}: added (not saved yet) · its code isn't checked by themer; "
                            "if it fails when switched on, themer offers to switch it back off")

    # --- keys ---------------------------------------------------------------
    def key(self, k: str) -> str | None:
        if self.help:
            self.help = False
            return None
        if self.confirm_quit:
            self.confirm_quit = False
            if k in ("y", "q"):
                return "quit"
            if k == "s":
                return "save-quit"
            self.message = ""
            return None
        self.message = ""
        if k == "?":
            self.help = True
        elif k in ("q", "esc") and not (k == "esc" and self.focus != AREAS):
            if self.dirty:
                self.confirm_quit = True
                self.message = "Unsaved switches: s save and quit · y quit without saving · any other key stays"
                return None
            return "quit"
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
        elif k in ("right", "l", "tab", "enter"):
            self._right(k)
        elif k in ("left", "h", "btab", "esc", "backspace"):
            self._left()
        elif k in (" ", "space", "x"):
            self.toggle()
        elif k in ("1", "2", "3") and self.focus in (ITEMS, DETAILS) and self.item and self.item.choices:
            if int(k) <= len(self.item.choices):
                self.choose(self.item, self.item.choices[int(k) - 1][0])
        elif k == "u":
            self.wanted = list(self.saved)
            self.wanted_added = list(self.saved_added)
            self.wanted_resolve = dict(self.saved_resolve)
            self.wanted_chosen = dict(self.saved_chosen)
            self.message = "Unsaved switches dropped"
        elif k == "s":
            return "save" if self.dirty else self._nothing()
        elif k == "a":
            return "apply"
        elif k == "r":
            return "refresh"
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
            self.focus, self.scroll = ITEMS, 0
        elif self.focus == ITEMS:
            self.focus = AREAS
