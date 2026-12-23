"""dconf: GNOME settings from dconf/, extensions.d/ and theme.toml.

    dconf/*.ini, extensions.d/*.ini     `dconf dump` format: [org/gnome/desktop/interface] key=value
    dconf/*.toml, extensions.d/*.toml   [dict] / [list-add] / [list-remove] tables, as below
    [settings]                          "/org/gnome/desktop/interface/accent-color" = "'slate'"
    [dconf.dict."/org/…/pipelines"]     entry = "GVariant value"    (one dictionary entry)
    [dconf.list-add]                    "/org/…/key" = ["item", …]  (items of a string list)
    [dconf.list-remove]                 same, removed

Keys and values may use {placeholders} (see platform/placeholders.py). Every
key is owned on its own; nothing else in dconf is touched.

`themer show` lists each file's keys with what they do: a # comment right above
a key says it in the profile's words, else GNOME's own summary of the key is used.
Keys named in [requires] settings say that the profile's look depends on them.

Shortcuts and Widgets keep your choice for some of these keys: they claim() a key they set
themselves, and it isn't set from here.
"""
from __future__ import annotations

import configparser
from pathlib import Path

from themer.core.errors import ManifestError
from themer.manifest.loader import read_toml
from themer.manifest.toggles import Switch
from themer.modules.base import Finding, Item, Module, Status
from themer.modules.common import file_summary, settings_owner, tag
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


def ini_comments(path: Path) -> dict[str, str]:
    """{full key: the # comment right above it} in a dconf-dump style file."""
    out, section, words = {}, "", []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if s.startswith(("#", ";")):
            words.append(s.lstrip("#; ").strip())
        elif s.startswith("[") and s.endswith("]"):
            section, words = "/" + s[1:-1].strip("/") + "/", []
        elif "=" in s and section:
            if words:
                out[section + s.split("=", 1)[0].strip()] = " ".join(w for w in words if w)
            words = []
        else:
            words = []
    return out


def key_ops(pc, f: Path, item: str) -> list:
    """A DconfKeyOp per key of a dconf-dump file (an app folder's dconf.ini), tagged with
    item. A key using a {placeholder} this machine can't fill is skipped, with a notice."""
    ops = []
    for k, v in read_ini(f).items():
        op = make_op(pc, str(f), lambda k=k, v=v: DconfKeyOp(pc.resolver.fill(k), pc.resolver.fill(v),
                                                             effects=EFFECTS.get(k, ())))
        if op:
            ops.append(op)
    return tag(ops, item)


def make_op(pc, where: str, make):
    try:
        return make()
    except Unresolved as u:
        pc.notice(f"skipped settings using {{{u.name}}}: {u.hint}")
    except ValueError as e:
        raise ManifestError(f"{where}: {e}") from None
    return None


def settings_files(profile) -> list[tuple[str, str, Path]]:
    """(item key, profile path, file) for every settings file; extensions.d files of
    listed extensions belong to that extension's item."""
    out = []
    for sub, pattern in (("dconf", "*.ini"), ("dconf", "*.toml"),
                         ("extensions.d", "*.ini"), ("extensions.d", "*.toml")):
        for rel, f in profile.files(sub, pattern).items():
            owner = settings_owner(profile, rel) if sub == "extensions.d" else None
            key = f"extensions/{owner}" if owner else \
                (f"dconf/{rel}" if sub == "dconf" else f"dconf/extensions.d/{rel}")
            out.append((key, f"{sub}/{rel}", f))
    return out


def profile_settings(profile) -> dict[str, tuple[str, str, str]]:
    """{key: (value, where, item)} for every single key the profile sets; a later file wins."""
    keys = {}
    for item, where, f in settings_files(profile):
        if f.suffix == ".ini":
            for k, v in read_ini(f).items():
                keys[k] = (v, str(f), item)
    for k, v in profile.section("settings").items():
        keys[k if k.startswith("/") else "/" + k] = (str(v), "[settings]", "dconf/settings")
    return keys


def claim(pc, key: str, area: str) -> None:
    """An area that sets key itself, from a choice of yours, takes it over from the settings
    files. Areas that do plan before this one."""
    pc.facts.setdefault("claimed", {})[key] = area


class Dconf(Module):
    name = "dconf"
    title = "Settings"
    summary = "Desktop settings (dconf); each key is restored when switched off"
    triggers = ("dconf", "extensions.d", "settings")

    def items(self, profile, paths):
        out = []
        for key, where, f in settings_files(profile):
            if key.startswith("dconf/"):
                n = len(read_ini(f)) if f.suffix == ".ini" else None
                desc = file_summary(f) or "Settings"
                out.append(Item(key, where.split("/", 1)[1], desc,
                                where + (f" ({n} key{'s' if n != 1 else ''})" if n is not None else ""),
                                (Switch("file", where),)))
        if profile.section("settings"):
            n = len(profile.section("settings"))
            out.append(Item("dconf/settings", "[settings] in theme.toml", f"{n} key{'s' if n != 1 else ''}",
                            "theme.toml", (Switch("key", "settings"),)))
        if profile.section("dconf"):
            out.append(Item("dconf/table", "[dconf] in theme.toml", "Dictionary entries and list items",
                            "theme.toml", (Switch("key", "dconf"),)))
        return out

    def status(self, pc, item, profile):
        """Each key the item sets, with what it does, and whether the look depends on it."""
        if not item.key.startswith("dconf/"):
            return None
        keys = {k: v for k, (v, _, owner) in profile_settings(profile).items() if owner == item.key}
        if not keys:
            return None
        comments = {}
        for key, where, f in settings_files(profile):
            if key == item.key and f.suffix == ".ini":
                comments.update(ini_comments(f))
        needs = profile.needs()
        notes = []
        for k, v in keys.items():
            why = comments.get(k) or pc.dconf.summary(k) or ""
            line = f"{k.rsplit('/', 1)[1]} = {v}" + (f": {why}" if why else "")
            if k in needs:
                line += f" · {profile.name} depends on it: {needs[k]}"
                if f"dconf-key:{k}" in pc.ledger.released:
                    line = f"! you changed it to {pc.dconf.effective(k)}. {line}"
            area = pc.facts.get("claimed", {}).get(k)
            if area:
                line += f" · not used: your choice in {area} is"
            notes.append(line)
        return Status(notes=notes)

    def checks(self, pc):
        keys = profile_settings(pc.profile)
        return [Finding(self.name, "warn", k.rsplit("/", 1)[1],
                        f"{pc.profile.name} depends on it ({why}), but nothing in the profile sets it now: a "
                        "settings file switched off, or a typo in [requires] settings")
                for k, why in pc.profile.needs().items() if k not in keys]

    def plan(self, pc):
        taken = pc.facts.get("claimed", {})
        keys = {k: v for k, v in profile_settings(pc.profile).items() if k not in taken}
        tomls = [(item, f) for item, _, f in settings_files(pc.profile) if f.suffix == ".toml"]
        ops = []
        for k, (v, where, item) in keys.items():
            op = make_op(pc, where, lambda k=k, v=v: DconfKeyOp(pc.resolver.fill(k), pc.resolver.fill(v),
                                                                 effects=EFFECTS.get(k, ())))
            if op:
                ops += tag([op], item)
        tables = [("dconf/table", "[dconf]", dict(pc.profile.section("dconf")))]
        for item, f in tomls:
            data = read_toml(f)
            unknown = set(data) - {"dict", "list-add", "list-remove"}
            if unknown:
                raise ManifestError(f"{f}: only [dict], [list-add] and [list-remove] tables belong here, "
                                    f"not {', '.join(sorted(unknown))}")
            tables.append((item, str(f), data))
        for item, where, sec in tables:
            for key, entries in sec.get("dict", {}).items():
                for entry, value in entries.items():
                    op = make_op(pc, f"{where} {key}", lambda key=key, entry=entry, value=value:
                                  DconfDictOp(pc.resolver.fill(key), entry, value))
                    if op:
                        ops += tag([op], item)
            for action in ("add", "remove"):
                for key, values in sec.get(f"list-{action}", {}).items():
                    for value in values:
                        ops += tag([DconfListOp(pc.resolver.fill(key), value, action)], item)
        # a later file wins for the same key or entry, as when they were one merged table
        last = {op.id: op for op in ops}
        return [last[i] for i in dict.fromkeys(op.id for op in ops)]
