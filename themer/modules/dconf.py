"""dconf: GNOME settings from dconf/*.ini, extensions.d/*.ini and theme.toml.

    dconf/*.ini, extensions.d/*.ini     `dconf dump` format: [org/gnome/desktop/interface] key=value
    dconf/*.toml                        [dict] / [list-add] / [list-remove] tables, as below
    [settings]                          "/org/gnome/desktop/interface/accent-color" = "'slate'"
    [dconf.dict."/org/…/pipelines"]     entry = "GVariant value"    (one dictionary entry)
    [dconf.list-add]                    "/org/…/key" = ["item", …]  (items of a string list)
    [dconf.list-remove]                 same, removed

Keys and values may use {placeholders} (see platform/placeholders.py). Every
key is owned on its own; nothing else in dconf is touched.
"""
from __future__ import annotations

import configparser
from pathlib import Path

from themer.core.errors import ManifestError
from themer.manifest.loader import read_toml
from themer.manifest.merge import merge
from themer.modules.base import Module
from themer.ops.dconf import DconfDictOp, DconfKeyOp, DconfListOp
from themer.platform.placeholders import Unresolved

# keys whose change needs the shell theme reloaded or titlebars redrawn
EFFECTS = {"/org/gnome/shell/extensions/user-theme/name": ("shell-theme",),
           "/org/gnome/desktop/interface/gtk-theme": ("frames",),
           "/org/gnome/desktop/wm/preferences/button-layout": ("frames",),
           "/org/gnome/desktop/wm/preferences/titlebar-font": ("frames",)}


def read_ini(path: Path) -> dict[str, str]:
    """{full key: GVariant text} from a dconf-dump style file."""
    cp = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",),
                                   comment_prefixes=("#", ";"), empty_lines_in_values=False)
    cp.optionxform = str
    try:
        cp.read(path, encoding="utf-8")
    except configparser.Error as e:
        raise ManifestError(f"{path}: {e}") from None
    out = {}
    for section in cp.sections():
        base = "/" + section.strip("/") + "/"
        for k, v in cp[section].items():
            out[base + k] = v.strip()
    return out


class Dconf(Module):
    name = "dconf"
    triggers = ("dconf", "extensions.d", "settings")

    def plan(self, pc):
        keys: dict[str, tuple[str, str]] = {}      # key -> (value, where)
        for sub in ("dconf", "extensions.d"):
            for rel, f in pc.profile.files(sub, "*.ini").items():
                for k, v in read_ini(f).items():
                    keys[k] = (v, str(f))
        for k, v in pc.profile.section("settings").items():
            keys[k if k.startswith("/") else "/" + k] = (str(v), "[settings]")
        ops = []
        for k, (v, where) in keys.items():
            op = self._op(pc, where, lambda k=k, v=v: DconfKeyOp(pc.resolver.fill(k), pc.resolver.fill(v),
                                                                 effects=EFFECTS.get(k, ())))
            if op:
                ops.append(op)
        sec = dict(pc.profile.section("dconf"))
        for rel, f in pc.profile.files("dconf", "*.toml").items():
            data = read_toml(f)
            unknown = set(data) - {"dict", "list-add", "list-remove"}
            if unknown:
                raise ManifestError(f"{f}: only [dict], [list-add] and [list-remove] tables belong here, "
                                    f"not {', '.join(sorted(unknown))}")
            sec = merge(sec, data)
        for key, entries in sec.get("dict", {}).items():
            for entry, value in entries.items():
                op = self._op(pc, f"[dconf.dict] {key}", lambda key=key, entry=entry, value=value:
                              DconfDictOp(pc.resolver.fill(key), entry, value))
                if op:
                    ops.append(op)
        for action in ("add", "remove"):
            for key, items in sec.get(f"list-{action}", {}).items():
                for item in items:
                    ops.append(DconfListOp(pc.resolver.fill(key), item, action))
        return ops

    def _op(self, pc, where: str, make):
        try:
            return make()
        except Unresolved as u:
            pc.notice(f"skipped settings using {{{u.name}}}: {u.hint}")
        except ValueError as e:
            raise ManifestError(f"{where}: {e}") from None
        return None
