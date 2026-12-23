"""widgets: what a profile puts on the desktop, each with a switch, and the weather's cities.

    [[widget]]
    name = "Weather"
    extension = "nova-widgets@linux-themer"                            the extension that draws it
    key = "/org/gnome/shell/extensions/nova-widgets/show-weather"      its on/off setting
    cities = "/org/gnome/shell/extensions/nova-widgets/cities"         for one that shows places
    description = "…"

A cities setting is a list of (name, latitude, longitude), GVariant a(sdd). Yours are kept in
the overlay, in the order they're shown:

    [cities]
    Oslo = [59.91, 10.75]

Without a [cities] table the ones a settings file has count (dconf/, extensions.d/). A widget
that's on is never written unless a settings file switches it off.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from gi.repository import GLib

from themer.core.errors import ManifestError
from themer.manifest.toggles import Switch
from themer.modules.base import Item, Module, Status
from themer.modules.common import tag
from themer.modules.dconf import claim, profile_settings
from themer.ops.dconf import DconfKeyOp
from themer.platform import gvariant as gv

AREA = "widgets"
CITY = f"{AREA}/city/"
CITIES = "cities"           # the item group, and the overlay's table


@dataclass
class Widget:
    slug: str
    name: str
    extension: str
    key: str
    cities: str
    description: str
    on: bool


def widgets(profile) -> list[Widget]:
    out = []
    for w in profile.section("widget", []):
        missing = [k for k in ("name", "extension", "key") if not w.get(k)]
        if missing:
            raise ManifestError(f"[[widget]] {w.get('name', '')} needs {', '.join(missing)}".replace("  ", " "))
        for k in ("key", "cities"):
            if w.get(k) and not str(w[k]).startswith("/"):
                raise ManifestError(f"[[widget]] {w['name']}: {k} is a full settings path, like "
                                    "/org/gnome/shell/extensions/…")
        slug = re.sub(r"[^a-z0-9]+", "-", w["name"].lower()).strip("-")
        out.append(Widget(slug, w["name"], w["extension"], w["key"], w.get("cities", ""), w.get("description", ""),
                          profile.section(AREA).get(slug) is not False))
    return out


def cities(profile) -> dict[str, list[float]] | None:
    """{name: [latitude, longitude]} in order: yours, else a settings file's. None: nothing
    in the profile shows cities."""
    keys = [w.cities for w in widgets(profile) if w.cities]
    if not keys:
        return None
    if CITIES in profile.manifest:
        return {str(n): place(n, at) for n, at in profile.section(CITIES).items()}
    settings = profile_settings(profile)
    for k in keys:
        if k in settings:
            try:
                return {n: [lat, lon] for n, lat, lon in gv.parse(settings[k][0], "a(sdd)").unpack()}
            except GLib.Error as e:
                raise ManifestError(f"{settings[k][1]}: {k} isn't a list of cities ({e.message})") from None
    return {}


def place(name, at) -> list[float]:
    ok = isinstance(at, (list, tuple)) and len(at) == 2 and \
        all(isinstance(n, (int, float)) and not isinstance(n, bool) for n in at) and abs(at[0]) <= 90 and abs(at[1]) <= 180
    if not ok or not str(name).strip():
        raise ManifestError(f"[cities] {name}: write it as name = [latitude, longitude], like Oslo = [59.91, 10.75]")
    return [float(at[0]), float(at[1])]


def typed_city(text: str) -> tuple[str, list[float]] | None:
    """"Oslo, 59.91, 10.75" → ("Oslo", [59.91, 10.75]); None when it's only a name."""
    m = re.fullmatch(r"\s*(.+?)[\s,]+(-?\d+(?:\.\d+)?)\s*[,\s]\s*(-?\d+(?:\.\d+)?)\s*", text)
    return (m[1].strip(" ,"), place(m[1], [float(m[2]), float(m[3])])) if m else None


def free_name(name: str, where: str, at: list[float], have: dict) -> str:
    """The name to list a city under: a second Springfield says which one it is."""
    if name not in have or have[name] == at:
        return name
    longer = f"{name}, {where.split(', ')[0]}" if where else name
    n, out = 2, longer
    while out in have and have[out] != at:
        out, n = f"{longer} {n}", n + 1
    return out


def coordinates(at) -> str:
    return f"{abs(at[0]):.2f}° {'N' if at[0] >= 0 else 'S'}, {abs(at[1]):.2f}° {'E' if at[1] >= 0 else 'W'}"


class Widgets(Module):
    name = AREA
    title = "Widgets"
    summary = "What's on the desktop, behind the windows"
    triggers = ("widget",)
    spread = True              # switching the area off switches each widget off

    def group_titles(self, profile, paths):
        shows = next((w.name for w in widgets(profile) if w.cities), "")
        return {"": "On the desktop", CITIES: f"{shows}: cities · [ ] moves one, Space takes it out"}

    def items(self, profile, paths):
        out = [Item(f"{AREA}/{w.slug}", w.name, w.description, f"extensions/{w.extension}",
                    (Switch("flag", AREA, w.slug),)) for w in widgets(profile)]
        source = "your overlay.toml" if CITIES in profile.manifest else "the profile's settings"
        out += [Item(CITY + name, name, coordinates(at), source, group=CITIES, listed=True)
                for name, at in (cities(profile) or {}).items()]
        return out

    def plan(self, pc):
        ops, settings = [], profile_settings(pc.profile)
        on = {e.get("uuid") for e in pc.profile.section("extension", []) if e.get("enable", True)}
        for w in widgets(pc.profile):
            if w.extension not in on:
                continue
            comes = gv.parse(settings[w.key][0]).unpack() if w.key in settings else True
            if w.on != comes:
                claim(pc, w.key, self.title)
                ops.append(DconfKeyOp(w.key, "true" if w.on else "false"))
                tag(ops[-1:], f"{AREA}/{w.slug}")
            if w.cities and CITIES in pc.profile.manifest:
                claim(pc, w.cities, self.title)
                places = [(n, *at) for n, at in cities(pc.profile).items()]
                if places:
                    ops.append(DconfKeyOp(w.cities, GLib.Variant("a(sdd)", places).print_(False)))
                    tag(ops[-1:], f"{AREA}/{w.slug}")
        return ops

    def facts(self, pc, profile):
        return {CITIES: cities(profile)}

    def status(self, pc, item, profile):
        if item.listed:
            return Status("in the list")
        w = next(w for w in widgets(profile) if f"{AREA}/{w.slug}" == item.key)
        if w.extension not in {e.get("uuid") for e in pc.profile.section("extension", [])}:
            return Status("its extension is off", [f"{w.extension} is switched off in Extensions"])
        if w.cities and not cities(profile):
            return Status("needs a city", ["It shows nothing until it has a city: add one below"])
        return Status("shown")
