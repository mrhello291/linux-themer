"""Drawing the state onto a screen.

A screen is anything with size() -> (rows, cols) and put(y, x, text, style);
styles are names ("title", "dim", "sel", "ok", "warn", "error", "info", "bar"),
which the curses screen maps to colours and the text screen ignores. Nothing
here reads keys or touches the terminal.

    ┌ Areas ─────────┐┌ Extensions · GNOME Shell extensions … ───────────┐
    │>Extensions    6││ [x] Blur my Shell          applied               │
    │ Shell         1││ [ ] Dash to Dock           off, still applied    │
    │ …              │└──────────────────────────────────────────────────┘
    │                │┌ Blur my Shell ───────────────────────────────────┐
    │                ││ Adds blur to GNOME Shell …                        │
    └────────────────┘└──────────────────────────────────────────────────┘
"""
from __future__ import annotations

import textwrap

from themer.engine import waiting
from themer.modules import widgets
from themer.platform import accelerators
from themer.ui.state import ADD_CITY, ADD_KEY, AREAS, DETAILS, ITEMS, PROFILES, State

MIN_ROWS, MIN_COLS = 16, 64
STATE_STYLE = {"applied": "ok", "changed by you": "warn", "needs repair": "error", "unknown": "warn",
               "fails to start": "error", "kept off": "dim", "can't run here": "dim",
               "off, still applied": "warn", "partly applied": "warn", "not applied": "info",
               "out of date": "info", "undone at the next apply": "warn", "in use": "ok", "in use, set outside themer": "warn",
               "in use until the next apply": "info", "at your next login": "info",
               "off at your next login": "info", "in use until you log in next": "info",
               "kept off at your next login": "info", "kept off until you log in next": "info",
               "can't be read": "error", "off at the next apply": "info", "needs a city": "warn",
               "the theme reaches them": "ok", "partly reaches them": "warn", "not installed here": "dim"}
STATUS_STYLE = {"ok": "ok", "to apply": "info", "to update": "info", "to undo": "warn", "yours": "warn",
                "unknown": "dim", "at login": "info", "out at login": "info"}

HELP = [
    ("↑ ↓  j k", "move"),
    ("→ ← Tab", "areas · items · details"),
    ("Enter", "show what the item changes"),
    ("Space  x", "switch the area or item off / on, or pick it; in Profiles, show that profile here"),
    ("e", "type other keys for a shortcut (Shortcuts)"),
    ("[  ]", "move an icon pack, a fallback font or a city up / down"),
    ("/", "find an icon: which packs have it, which wins; 1-9 takes it from one"),
    ("p", "play a sound (Sounds), without picking it"),
    ("s", "save the switches to your overlay"),
    ("a", "save, then apply the profile shown (switching to it; asks first)"),
    ("u", "drop unsaved switches"),
    ("r", "re-read the profile and its state"),
    ("q  Esc", "quit"),
]

LEGEND = [
    ("[x]  [ ]", "switched on · switched off by you"),
    ("(•)  ( )", "in use · Space picks it (one per area)"),
    (" - ", "part of its area: can't be switched alone"),
    ("●  ○", "area on · area switched off"),
    ("bold row", "what's selected in a pane that isn't focused"),
    (" ·   [+]", "installed, not in the profile · added (Space)"),
    (" ✗ ", "kept off (a clash), or can't run on this GNOME"),
    (" i ", "a check: shows how far the theme reaches, changes nothing"),
    (" ? ", "a conflict to decide: 1 / 2 (or Space) chooses"),
    ("applied", "everything it changes is in place"),
    ("out of date", "in place; the next apply updates it"),
    ("partly", "some of its changes are in place, some aren't"),
    ("ok", "this change is in place"),
    ("to apply", "the next apply makes this change"),
    ("to undo", "the next apply reverts this change"),
    ("at login", "applied; it takes effect when you log in next"),
    ("yours", "you changed it since; themer leaves it alone"),
]


class TextScreen:
    """An in-memory screen: for --snapshot and tests."""

    def __init__(self, rows: int, cols: int):
        self.rows, self.cols = rows, cols
        self.grid = [[" "] * cols for _ in range(rows)]

    def size(self) -> tuple[int, int]:
        return self.rows, self.cols

    def put(self, y: int, x: int, text: str, style: str = "") -> None:
        if not 0 <= y < self.rows:
            return
        for i, ch in enumerate(text):
            if 0 <= x + i < self.cols:
                self.grid[y][x + i] = ch

    def text(self) -> str:
        return "\n".join("".join(row).rstrip() for row in self.grid)


def clip(text: str, width: int) -> str:
    if width <= 0:
        return ""
    return text if len(text) <= width else text[:max(width - 1, 0)] + "…"


def box(scr, y: int, x: int, h: int, w: int, title: str = "", focused: bool = False) -> None:
    style = "title" if focused else "dim"
    scr.put(y, x, "┌" + "─" * (w - 2) + "┐", style)
    for r in range(y + 1, y + h - 1):
        scr.put(r, x, "│", style)
        scr.put(r, x + w - 1, "│", style)
    scr.put(y + h - 1, x, "└" + "─" * (w - 2) + "┘", style)
    if title:
        scr.put(y, x + 2, " " + clip(title, w - 6) + " ", "title" if focused else "")


GROUP_TITLES = {"conflicts": "Conflicts · 1 / 2 to choose, s to save",
                "installed": "Installed here · Space adds one to the profile",
                "incompatible": "Known incompatibilities",
                "other": "Not part of any row above"}


def item_state(st: State, item) -> tuple[str, str]:
    """The state column, with switches that aren't saved yet shown as what they'll do."""
    if item.pick is not None:
        on = st.item_on(item)
        if on != item.on:
            return ("→ in use (unsaved)" if on else "→ not in use (unsaved)"), "warn"
        return item.state, STATE_STYLE.get(item.state, "dim")
    if item.listed:
        on = st.item_on(item)
        if on != item.on:
            return ("→ added (unsaved)" if on else "→ taken out (unsaved)"), "warn"
        return item.state, "dim"
    if item.value is not None and st.item_on(item) and st.shortcut_id(item) in st.shortcuts_changed():
        return f"→ {accelerators.label(st.keys_of(item))} (unsaved)", "warn"
    if item.choices:
        mine = st.choice_of(item)
        if mine and mine != item.choice:
            return f"→ {label_of(item, mine)} (unsaved)", "warn"
        if item.group == "conflicts":
            rec = next(k for v, k, _ in item.choices if v == item.recommended)
            return f"choose 1-{len(item.choices)} ({rec} recommended)", "warn"
    on = st.item_on(item)
    if item.addable and on != item.on:
        return ("→ added (unsaved)" if on else "→ taken out (unsaved)"), "warn"
    if on != item.on and not item.locked:
        return ("→ on (unsaved)" if on else "→ off (unsaved)"), "warn"
    return item.state, STATE_STYLE.get(item.state, "dim")


def label_of(item, value: str) -> str:
    return next((lbl for v, _, lbl in item.choices if v == value), value)


def item_mark(st: State, item, area=None) -> str:
    on = st.item_on(item, area)
    if item.pick is not None:
        return "(•)" if on else "( )"
    if item.group == "conflicts":
        return " ? "
    if item.group == "incompatible" and item.choices:
        return " · " if (st.choice_of(item) or item.recommended) == "keep" else " ✗ "
    if item.group == "incompatible":
        return " ✗ " if on or item.locked else " · "
    if item.group == "installed":
        return "[+]" if on else " · "
    if item.check:
        return " i "
    if item.key in (ADD_KEY, ADD_CITY):
        return " + "
    return " - " if item.locked else ("[x]" if on else "[ ]")


def draw(scr, st: State) -> None:
    rows, cols = scr.size()
    if rows < MIN_ROWS or cols < MIN_COLS:
        scr.put(0, 0, clip(f"themer ui needs at least {MIN_COLS}×{MIN_ROWS} (now {cols}×{rows})", cols))
        return
    cat = st.catalog
    # title bar
    where = "applied" if cat.applied else (f"not applied · {cat.active_id} is" if cat.active_id
                                           else "not applied")
    if cat.applied and cat.waits:       # login.note()'s line, shortened
        where += " · some at your next login" if "log in next" in cat.waits else \
                 " · incomplete since the last login: `themer status`"
    top = f" themer · {cat.profile_name} ({cat.profile_id}) · {where}"
    scr.put(0, 0, clip(top.ljust(cols), cols), "bar")
    hint = " ? help "
    if len(top) + len(hint) < cols:
        scr.put(0, cols - len(hint), hint, "bar")

    body_top, body_h = 1, rows - 2
    left_w = min(max([len(a.title) for a in st.areas] + [10]) + 9, max(cols // 3, 20))
    right_x, right_w = left_w, cols - left_w
    _areas(scr, st, body_top, 0, body_h, left_w)
    groups = len({i.group for i in st.items})
    list_h = min(max(len(st.items) + groups + 3, 6), max(body_h // 2, 6))
    _items(scr, st, body_top, right_x, list_h, right_w)
    _details(scr, st, body_top + list_h, right_x, body_h - list_h, right_w)
    _status(scr, st, rows - 1, cols)
    if st.help:
        _help(scr, rows, cols)


def area_tag(st: State, area) -> str:
    """What the sidebar shows after an area's name: how many parts the profile (and you) have
    in it, not everything installed, the clashes it keeps off, its checks, or what themer builds.
    A group of picks of its own (the pointer, a font role) is one part, whatever it offers."""
    if area.name == PROFILES:
        return str(sum(1 for i in area.items if i.pick is not None))
    n, groups = 0, set()
    for i in area.items:
        if (i.group in ("installed", "incompatible") or i.check or i.locked
                or i.listed or i.key.startswith("extensions/off:") or i.group.startswith("variants:")):
            continue                     # a pack's variants: the pack is counted
        if i.pick is not None and i.pick_group and i.pick_group != area.name:
            groups.add(i.pick_group)
        elif i.pick != "yours":
            n += 1
    return str(n + len(groups))


def _areas(scr, st, y, x, h, w):
    box(scr, y, x, h, w, "Areas", st.focus == AREAS)
    inner = w - 2
    start = max(0, st.area_index - (h - 3))
    for n, area in enumerate(st.areas[start:start + h - 2]):
        i = start + n
        on = st.area_on(area)
        mark = "●" if on else "○"
        count = area_tag(st, area)
        label = clip(f" {mark} {area.title}", inner - len(count) - 1).ljust(inner - len(count) - 1) + count + " "
        selected = i == st.area_index
        style = "sel" if selected and st.focus == AREAS else ("title" if selected else ("" if on else "dim"))
        scr.put(y + 1 + n, x + 1, label, style)


def _items(scr, st, y, x, h, w):
    area = st.area
    title = f"{area.title} · {area.summary}" if area else "Items"
    box(scr, y, x, h, w, title, st.focus == ITEMS)
    if not area:
        return
    inner = w - 2
    if area.error:
        scr.put(y + h - 2, x + 2, clip(f"! couldn't work out its changes: {area.error}", inner - 2), "warn")
    rows = h - 2 - (1 if area.error else 0)
    state_w = 20
    items = st.items
    title_w = max(min(max(len(i.title) for i in items) + 2, inner - state_w - 6), 8)
    lines: list[tuple[str, int]] = []          # ("group", -1) headings and ("item", index) rows
    grouped = any(i.group for i in items) or "" in area.groups
    group = None if grouped else ""
    for i, item in enumerate(items):
        if item.group != group:
            group = item.group
            lines.append((area.groups.get(group) or GROUP_TITLES.get(group) or
                          f"In {st.catalog.profile_name}" + (" · Space picks one" if item.pick is not None
                                                             else ""), -1))
        lines.append(("", i))
    at = next((n for n, (_, i) in enumerate(lines) if i == st.item_index), 0)
    start = max(0, at - (rows - 1))
    if start and lines[start - 1][1] == -1 and at - start + 1 < rows:
        start -= 1                             # keep the selected item's heading in view
    for n, (heading, i) in enumerate(lines[start:start + rows]):
        if i < 0:
            scr.put(y + 1 + n, x + 2, clip(heading, inner - 2), "title")
            continue
        item = items[i]
        on = st.item_on(item, area)
        text, style = item_state(st, item)
        line = f" {item_mark(st, item, area)} {clip(item.title, title_w).ljust(title_w)} "
        selected = i == st.item_index
        row_style = "sel" if selected and st.focus == ITEMS else ("title" if selected else ("" if on else "dim"))
        scr.put(y + 1 + n, x + 1, line.ljust(inner)[:inner], row_style)
        scr.put(y + 1 + n, x + 1 + len(line), clip(text, inner - len(line) - 1),
                row_style if row_style == "sel" else style)
        if item.summary and "(unsaved)" not in text and len(line) + max(len(text), state_w) + 3 < inner:
            at = len(line) + max(len(text), state_w) + 2
            clash = item.value is not None and any(note.startswith("! ") for note in item.notes)
            scr.put(y + 1 + n, x + 1 + at, clip(item.summary, inner - at - 1),
                    row_style if row_style == "sel" else "warn" if clash else "dim")


def _details(scr, st, y, x, h, w):
    if st.search is not None or (st.found and st.focus == DETAILS):
        return _lookup(scr, st, y, x, h, w)
    if st.entry is not None:
        return (_entry if st.in_profiles else _entry_keys if st.item.value is not None else _entry_city)(
            scr, st, y, x, h, w)
    if st.city_rows:
        return _city_rows(scr, st, y, x, h, w)
    item = st.item
    box(scr, y, x, h, w, item.title if item else "Details", st.focus == DETAILS)
    if not item:
        return
    inner = w - 4
    lines: list[tuple[str, str]] = [(item.key, "dim")]
    for para in (item.description,):
        for ln in textwrap.wrap(para, inner) if para else []:
            lines.append((ln, ""))
    if item.source:
        for ln in textwrap.wrap(f"from {item.source}", inner):
            lines.append((ln, "dim"))
    for note in item.notes:
        warn = note.startswith("! ")
        for n, ln in enumerate(textwrap.wrap(note.removeprefix("! "), inner - 2)):
            lines.append((("! " if warn else "· ") + ln if n == 0 else "  " + ln, "warn" if warn else ""))
    text, style = item_state(st, item)
    if item.summary and "(unsaved)" not in text:
        lines.append((item.summary, ""))
    if item.key != ADD_CITY:
        lines.append((f"state: {text}" + ("   (a check: it changes nothing)" if item.check else
                                       "   (always part of its area)" if item.locked else ""), style))
    if item.value is not None:
        if "(unsaved)" in text and st.keys_of(item):
            lines += [(f"! also {o}: only one of them gets it", "warn") for o in st.clashes(item, st.keys_of(item))]
        lines.append((f"e types other keys" + (f"; as it comes: {accelerators.label(item.comes)}" if item.comes
                                               else ""), "info"))
    lines.append(("", ""))
    if item.choices:
        if item.question:
            for ln in textwrap.wrap(f"{item.question}. {item.why}.", inner):
                lines.append((ln, "warn" if item.group == "conflicts" else ""))
        now = st.choice_of(item)
        for v, k, label in item.choices:
            tags = (["recommended"] if v == item.recommended else []) + (["chosen"] if v == now else [])
            lines.append((f"  {k}  {label}" + (f"  ({', '.join(tags)})" if tags else ""),
                          "title" if v == now else ""))
        lines.append(("", ""))
    if st.in_profiles:
        lines += _profile_lines(st, item)
    elif item.pick is not None and st.area and not st.item_on(item):
        when = waiting.when(st.area.name)
        lines.append((f"Space picks it{f'; it changes {when}, once applied' if when else ''}.", "info"))
        lines.append(("", ""))
    if item.preview:
        lines.append(("p plays it" + (f" ({len(item.preview)} sounds, one after the other)"
                                      if len(item.preview) > 1 else "") + ".", "info"))
        lines.append(("", ""))
    if st.in_profiles:
        pass
    elif item.changes:
        lines.append((f"What it changes ({len(item.changes)}):", "title"))
        for ch in item.changes:
            lines.append((f"{ch.status:<10} {ch.text}", STATUS_STYLE.get(ch.status, "error")))
    elif item.key == ADD_CITY:
        lines.append(("Space or Enter: type a city.", "info"))
    elif item.listed:
        lines.append(("Space takes it out or puts it back · [ ] moves it.", "info"))
    elif not item.check:
        lines.append(("Changes nothing right now" + ("" if st.item_on(item) else
                      " (not the one picked)" if item.pick is not None else " (switched off)"), "dim"))
    rows = h - 2
    st.scroll = max(0, min(st.scroll, len(lines) - rows))
    for n, (ln, style) in enumerate(lines[st.scroll:st.scroll + rows]):
        scr.put(y + 1 + n, x + 2, clip(ln, inner), style)
    if len(lines) > rows:
        more = f" {st.scroll + 1}-{min(st.scroll + rows, len(lines))}/{len(lines)} "
        scr.put(y + h - 1, x + w - len(more) - 2, more, "dim")


def _profile_lines(st, item) -> list[tuple[str, str]]:
    if item.key == ADD_KEY:
        return [("Space or Enter: type a folder, an archive or a URL.", "info")]
    shown = item.pick == st.catalog.profile_id
    if shown and item.on:
        return [("Shown in the other areas, and applied.", "info")]
    if shown:
        return [(f"Shown in the other areas · a switches to it"
                 + (f" (undoing {st.catalog.active_id} first)" if st.catalog.active_id else "")
                 + ", after showing what changes.", "info")]
    return [("Space shows it in the other areas; nothing changes until you apply it with a.", "info")]


def _entry(scr, st, y, x, h, w):
    box(scr, y, x, h, w, "Add a profile", True)
    lines = [(f"Folder, archive or URL: {st.entry}▏", "title"), ("", ""),
             ("Enter gets it and shows it · Esc cancels", "dim"),
             ("~/themes/my-look              a profile folder, used where it is (edits show up live)", "dim"),
             ("~/themes                      a folder of profiles: themer searches it from now on", "dim"),
             ("~/Downloads/look.tar.gz       an archive, unpacked into themer's profiles folder", "dim"),
             ("https://github.com/you/look   a git repository (…@tag for one release), cloned there", "dim")]
    for n, (ln, style) in enumerate(lines[:h - 2]):
        scr.put(y + 1 + n, x + 2, clip(ln, w - 4), style)


def _put_lines(scr, lines, y, x, h, w):
    for n, (ln, style) in enumerate(lines[:h - 2]):
        scr.put(y + 1 + n, x + 2, clip(ln, w - 4), style)


def _entry_keys(scr, st, y, x, h, w):
    """Typing a shortcut: what it comes to, and what else those keys do, on every key."""
    item = st.item
    box(scr, y, x, h, w, f"Keys for {item.title}", True)
    comes = accelerators.label(item.comes) if item.comes else "none"
    now = st.keys_of(item)
    lines = [(f"Keys: {st.entry}▏", "title")]
    if not st.entry.strip():
        lines += [(f"now {accelerators.label(now) if now else 'off'}", "dim"), ("", "")]
    else:
        try:
            accel = accelerators.typed(st.entry)
            other = st.clashes(item, accel)
            lines.append((f"{accelerators.label(accel)}: " + (f"also {' and '.join(other)}. Only one of them gets it"
                                                              if other else "free"), "warn" if other else "ok"))
        except ValueError as e:
            lines += [(ln, "dim") for ln in textwrap.wrap(str(e), w - 4)]
        lines.append(("", ""))
    lines += [(f"Enter takes it, and on an empty line goes back to {comes} · Esc cancels", "dim"),
              ("Write it out, like super+shift+e or ctrl+alt+space: a terminal can't see the Super key", "dim")]
    _put_lines(scr, lines, y, x, h, w)


def _entry_city(scr, st, y, x, h, w):
    box(scr, y, x, h, w, "Add a city", True)
    _put_lines(scr, [(f"City: {st.entry}▏", "title"), ("", ""), ("Enter looks it up · Esc cancels", "dim"),
                     ("Oslo                  Open-Meteo is asked where it is", "dim"),
                     ("Oslo, 59.91, 10.75    its latitude and longitude: nobody is asked", "dim")], y, x, h, w)


def _city_rows(scr, st, y, x, h, w):
    box(scr, y, x, h, w, f"Which {st.opening}?", True)
    names = [r["name"] + (f", {r['where']}" if r["where"] else "") for r in st.city_rows]
    wide = min(max(map(len, names)), w - 34)
    lines = [(f"  {n}  {clip(name, wide):<{wide}}   {widgets.coordinates(r['at'])}", "")
             for n, (name, r) in enumerate(zip(names, st.city_rows), 1)]
    _put_lines(scr, lines + [("", ""), ("A number adds that one · Esc goes back", "dim")], y, x, h, w)


def _lookup(scr, st, y, x, h, w):
    """Typing an icon name after /, or what the lookup found: who has it, who wins."""
    box(scr, y, x, h, w, "Find an icon", True)
    inner = w - 4
    if st.search is not None:
        lines = [(f"Icon name: {st.search}▏", "title"), ("", ""),
                 ("Enter looks it up · Esc cancels", "dim"),
                 ("Names are what apps ask for: firefox, org.gnome.Nautilus, folder-symbolic …", "dim")]
    else:
        f = st.found
        name = f["name"]
        lines = [(f"{name}: the first that has it wins" if f["found"] else
                  f"{name}: none of the profile's icons or packs has it", "title"), ("", "")]
        mine = st.wanted_prefer.get(name)
        n = 0
        for r in f["rows"]:
            if not r["has"]:
                lines.append((f"     {r['source']:<26} doesn't have it", "dim"))
                continue
            n += 1
            wins = (r["pack"] == mine) if name in st.wanted_prefer else r["wins"]
            note = []
            if wins:
                note.append("wins" + (" (your exception)" if name in st.wanted_prefer or r["exception"] else ""))
            if mine is not None and mine != st.saved_prefer.get(name) and r["pack"] == mine:
                note.append("not saved yet")
            sizes = r.get("sizes") or ", ".join(r["files"][:1])
            lines.append((f"  {n}  {'✓' if wins else ' '} {r['source']:<24} {sizes:<20} {' · '.join(note)}",
                          "ok" if wins else ""))
        lines.append((f"     then {', '.join(f['fallbacks'])} (fallbacks)", "dim"))
        lines += [("", ""), ("1-9 takes it from that one (an exception) · 0 drops your exception · "
                             "/ finds another · ← back", "dim")]
        if st.wanted_prefer != st.saved_prefer:
            lines.append(("Shown as saved, with your unsaved exception marked", "dim"))
    for n, (ln, style) in enumerate(lines[:h - 2]):
        scr.put(y + 1 + n, x + 2, clip(ln, inner), style)


def _status(scr, st, y, cols):
    off, on = st.pending()
    if st.message:
        text, style = st.message, "warn" if st.confirm_quit else "info"
    elif st.dirty:
        parts = ([f"{len(off)} off"] if off else []) + ([f"{len(on)} back on"] if on else []) + \
                ([f"{len(st.decided())} decided"] if st.decided() else []) + \
                ([f"{len(st.picks_changed())} picked"] if st.picks_changed() else []) + \
                (["order changed"] if st.orders_changed() else []) + \
                ([f"{len(st.prefers_changed())} exception{'s' if len(st.prefers_changed()) != 1 else ''}"]
                 if st.prefers_changed() else []) + \
                ([f"{len(st.shortcuts_changed())} shortcut{'s' if len(st.shortcuts_changed()) != 1 else ''}"]
                 if st.shortcuts_changed() else []) + (["cities"] if st.cities_changed() else [])
        text, style = f"Unsaved: {', '.join(parts)} · s save · a save & apply · u undo", "warn"
    elif st.in_profiles:
        text, style = "Space show a profile here · a switch to the one shown · ? keys and marks · q quit", "dim"
    elif st.focus == ITEMS and st.item and st.item.value is not None:
        text, style = "Space switch · e change the keys · Enter details · a apply · ? keys and marks", "dim"
    else:
        text, style = "Space switch · Enter details · a apply · ? keys and marks · q quit", "dim"
    scr.put(y, 0, clip(" " + text, cols).ljust(cols)[:cols - 1], style)


def _help(scr, rows, cols):
    lines = HELP + [("", "")] + LEGEND
    w = min(66, cols - 4)
    h = min(len(lines) + 4, rows - 2)
    y, x = max((rows - h) // 2, 1), (cols - w) // 2
    for r in range(h):
        scr.put(y + r, x, " " * w, "")
    box(scr, y, x, h, w, "Keys and marks", True)
    for n, (k, what) in enumerate(lines[:h - 4]):
        scr.put(y + 2 + n, x + 2, f"{k:<12}", "title")
        scr.put(y + 2 + n, x + 15, clip(what, w - 17), "")
