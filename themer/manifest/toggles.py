"""Switching parts of a profile off.

A module describes each part of a profile it handles as an *item* (an
extension, an icon pack, a settings file …) and says what switching it off
means, as one or more switches:

    Switch("entry", "extension", ("uuid", "blur-my-shell@aunetx"))
                                        drop that [[extension]] table
    Switch("value", "conflicts.disable-extensions", "ubuntu-dock@ubuntu.com")
                                        drop one value from a list
    Switch("key", "icons.cursor")       drop a key (or a whole section: "fonts")
    Switch("file", "dconf/ptyxis.ini")  hide a file or folder in every layer
    Switch("module", "flatpak")         turn a whole module off
    Switch("flag", "fonts.every-app")   set a key to false (something that's on unless said otherwise)
    Switch("flag", "shortcuts", "nova-power@linux-themer/toggle-power")
                                        the same, for a key that has dots of its own

restrict() applies switches to a loaded profile and returns a new one; the
planner then simply never sees what was switched off. Nothing here knows what
the sections mean.
"""
from __future__ import annotations

import copy
import dataclasses
from dataclasses import dataclass

from themer.manifest.profile import Profile

KINDS = ("entry", "value", "key", "file", "module", "flag")


@dataclass(frozen=True)
class Switch:
    kind: str
    target: str
    value: object = None

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"unknown switch kind {self.kind!r}")


def _parent(manifest: dict, path: str) -> tuple[dict | None, str]:
    *parents, last = path.split(".")
    node = manifest
    for part in parents:
        nxt = node.get(part)
        if not isinstance(nxt, dict):
            return None, last
        node = nxt
    return node, last


def restrict(profile: Profile, switches: list[Switch]) -> Profile:
    """A copy of profile with every switch applied."""
    if not switches:
        return profile
    manifest = copy.deepcopy(profile.manifest)
    masked = set(profile.masked)
    for sw in switches:
        if sw.kind == "file":
            masked.add(sw.target.strip("/"))
        elif sw.kind == "module":
            manifest.setdefault("modules", {})[sw.target] = False
        elif sw.kind == "flag":
            node = manifest
            *parents, last = sw.target.split(".") + ([sw.value] if sw.value is not None else [])
            for part in parents:
                node = node.setdefault(part, {})
            node[last] = False
        else:
            parent, last = _parent(manifest, sw.target)
            if parent is None or last not in parent:
                continue
            if sw.kind == "key":
                del parent[last]
            elif sw.kind == "value" and isinstance(parent[last], list):
                parent[last] = [v for v in parent[last] if v != sw.value]
            elif sw.kind == "entry" and isinstance(parent[last], list):
                field, ident = sw.value
                parent[last] = [i for i in parent[last]
                                if not (isinstance(i, dict) and i.get(field) == ident)]
    return dataclasses.replace(profile, manifest=manifest, masked=frozenset(masked))
