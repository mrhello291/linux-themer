"""What a module is, and what it gets to work with.

A module turns one area of a profile (GTK, icons, extensions …) into a list of
operations. It also describes that area's *items*, the parts a person can see
and switch off one by one (an extension, an icon pack, a settings file), and
tags every op it makes with the item it belongs to. It never changes the machine itself: everything it wants goes
through ops, so it's recorded and undoable. Modules may prepare *sources*
(downloads, builds into themer's store) while planning, since the store is a
cache, not desktop state.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

from themer.core.config import module_enabled
from themer.core.console import Console
from themer.core.paths import Paths
from themer.manifest.profile import Profile
from themer.manifest.toggles import Switch
from themer.ops.base import Op
from themer.platform.dconf import DconfBackend
from themer.platform.placeholders import Resolver
from themer.state.ledger import Ledger


@dataclass
class Finding:
    """One line of `themer doctor` output that isn't about a ledger entry."""
    module: str
    status: str          # ok / warn / error / info
    subject: str
    detail: str = ""
    fix: str = ""        # a command that would fix it, shown to the person


@dataclass
class Item:
    """One part of a profile, as `themer show` / `themer ui` list it.

    key        stable id, "<module>/<name>"; what [disable] in overlay.toml lists
    switches   what switching it off means (manifest/toggles.py)
    locked     can't be switched off on its own (switch the whole area off instead)
    group      where it's listed in its area: "" (the profile's), "installed" (on this
               machine, not part of the profile: switching it on adds it to the
               overlay's [add]), "incompatible" (clashes, can't run here)
    addable    switching it on/off adds it to / takes it out of the overlay's [add]
    """
    key: str
    title: str
    description: str = ""
    source: str = ""                  # where it comes from: "extensions.gnome.org", "dconf/desktop.ini" …
    switches: tuple[Switch, ...] = ()
    locked: bool = False
    group: str = ""
    addable: bool = False

    @property
    def module(self) -> str:
        return self.key.split("/", 1)[0]


@dataclass
class PlanContext:
    profile: Profile
    paths: Paths
    dconf: DconfBackend
    console: Console
    config: dict
    ledger: Ledger
    store: object                     # sources.store.Store
    resolver: Resolver
    shell_major: str | None
    offline: bool = False
    facts: dict = field(default_factory=dict)      # shared between modules (icon names …)
    notices: list[str] = field(default_factory=list)

    def notice(self, text: str) -> None:
        if text not in self.notices:
            self.notices.append(text)


class Module:
    name: ClassVar[str] = ""
    title: ClassVar[str] = ""          # "Extensions"
    summary: ClassVar[str] = ""        # one line: what this area of the desktop is
    # The section(s)/folders that switch this module on; empty = always runs.
    triggers: ClassVar[tuple[str, ...]] = ()

    def active(self, pc: PlanContext) -> bool:
        if not module_enabled(pc.config, self.name):            # the user turned it off
            return False
        if pc.profile.section("modules").get(self.name) is False:  # the profile turned it off
            return False
        if not self.triggers:
            return True
        p = pc.profile
        return any(t in p.manifest or p.providers(t) for t in self.triggers)

    def plan(self, pc: PlanContext) -> list[Op]:
        return []

    def items(self, profile: Profile, paths: Paths) -> list[Item]:
        """The parts of this area the profile has. Reads the profile only: no downloads,
        no desktop state, so it's cheap and works offline."""
        return []

    def checks(self, pc: PlanContext) -> list[Finding]:
        """Extra health checks for doctor (ledger entries are checked separately)."""
        return []
