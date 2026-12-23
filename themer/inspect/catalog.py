"""A profile's parts, grouped by area, and the user's switches applied to it.

    areas(profile, paths)     every area (module) with the items it describes
    restrict(profile, paths)  the profile with the overlay's [disable] keys switched off

Keys in [disable] are item keys ("extensions/blur-my-shell@aunetx") or a whole
area ("flatpak"). A key that names nothing (the profile changed) is ignored
here and reported by `themer show`, so a stale switch never breaks an apply.
"""
from __future__ import annotations

from dataclasses import dataclass

from themer.core.paths import Paths
from themer.manifest import toggles
from themer.manifest.profile import Profile
from themer.modules import AREAS, BY_NAME
from themer.modules.base import Item, Module


@dataclass
class Area:
    module: Module
    items: list[Item]

    @property
    def name(self) -> str:
        return self.module.name


def areas(profile: Profile, paths: Paths) -> list[Area]:
    """Areas that have at least one item, in the order they're listed."""
    described = profile.section("descriptions")
    out, seen = [], set()
    for module in AREAS:
        items = []
        for item in module.items(profile, paths):
            if item.key in seen:
                continue  # two items can't share a key; the first one describes it
            seen.add(item.key)
            if item.key in described:
                item.description = str(described[item.key])
            items.append(item)
        if items:
            out.append(Area(module, items))
    return out


def by_key(area_list: list[Area]) -> dict[str, Item]:
    return {item.key: item for area in area_list for item in area.items}


def switches_for(keys, area_list: list[Area]) -> list[toggles.Switch]:
    items = by_key(area_list)
    out: list[toggles.Switch] = []
    for key in keys:
        if key in BY_NAME and BY_NAME[key].spread:      # each part has to be switched off
            for k in under(key, items):
                out += items[k].switches
        elif key in BY_NAME:
            out.append(toggles.Switch("module", key))
        elif key in items and not items[key].locked:
            out += items[key].switches
        else:                       # a part of an area: "fonts/rules" switches every rule off
            for k in under(key, items):
                out += items[k].switches
    return out


def under(key: str, items: dict) -> list[str]:
    return [k for k, it in items.items() if k.startswith(key + "/") and not it.locked and it.pick is None]


def unknown(keys, area_list: list[Area]) -> list[str]:
    items = by_key(area_list)
    return [k for k in keys if k not in BY_NAME and k not in items and not under(k, items)]


def restrict(profile: Profile, paths: Paths) -> Profile:
    if not profile.disabled:
        return profile
    return toggles.restrict(profile, switches_for(profile.disabled, areas(profile, paths)))
