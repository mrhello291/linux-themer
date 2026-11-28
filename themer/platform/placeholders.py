"""{placeholders} in dconf paths and values that differ per machine.

    [settings]
    "/org/gnome/Ptyxis/Profiles/{ptyxis.default_profile}/opacity" = "0.90"

Each resolver returns the value or None. When a placeholder can't be resolved
(Ptyxis never opened, say), the module skips that setting and tells the person
why, instead of writing to a wrong path.
"""
from __future__ import annotations

import re

from themer.platform.dconf import DconfBackend

PATTERN = re.compile(r"\{([a-z0-9_.-]+)\}")


class Unresolved(Exception):
    def __init__(self, name: str, hint: str):
        super().__init__(name)
        self.name = name
        self.hint = hint


def _unquote(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    return v[1:-1] if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"" else v or None


class Resolver:
    def __init__(self, dconf: DconfBackend, values: dict[str, str] | None = None):
        self.dconf = dconf
        self.values = dict(values or {})

    def _lookup(self, name: str) -> str:
        if name in self.values:
            return self.values[name]
        if name == "ptyxis.default_profile":
            v = _unquote(self.dconf.read("/org/gnome/Ptyxis/default-profile-uuid"))
            if not v:
                ids = self.dconf.read("/org/gnome/Ptyxis/profile-uuids")
                v = _unquote(ids.strip("[]").split(",")[0]) if ids and ids.strip("[]@as ") else None
            if v:
                return v
            raise Unresolved(name, "Ptyxis has no profile yet: open Ptyxis once, then apply again")
        if name == "gnome-terminal.default_profile":
            v = _unquote(self.dconf.read("/org/gnome/terminal/legacy/profiles:/default"))
            if v:
                return ":" + v
            raise Unresolved(name, "GNOME Terminal has no default profile yet")
        raise Unresolved(name, f"unknown placeholder {{{name}}}")

    def fill(self, text: str) -> str:
        return PATTERN.sub(lambda m: self._lookup(m.group(1)), text)
