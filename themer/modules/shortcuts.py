"""shortcuts: the keys that open the parts a profile brings.

Nothing declares them. An extension in the profile (or your overlay) that has a shortcut
has a setting for it, a list of strings whose default is a shortcut:

    <key name="toggle-power" type="as">
      <default><![CDATA[['<Super>e']]]></default>
      <summary>Power screen</summary>              its title here
    </key>

Your choice is kept in the overlay, one shortcut each:

    [shortcuts]
    "nova-power@linux-themer/toggle-power" = "<Super>p"

Switched off, the setting becomes an empty list, so the keys do nothing (or what they did
before). A shortcut that's as the extension has it is never written. Extensions from
extensions.gnome.org aren't listed: Dash to Dock alone has thirty.
"""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from themer.core.errors import ManifestError
from themer.manifest.toggles import Switch
from themer.modules.base import Finding, Item, Module, Status
from themer.modules.common import ENABLED, DISABLED, tag
from themer.modules.dconf import claim, profile_settings
from themer.ops.dconf import DconfKeyOp
from themer.platform import accelerators as accel
from themer.platform import gvariant as gv
from themer.platform.keybindings import looks_like_one, session_extensions, words

AREA = "shortcuts"


@dataclass
class Shortcut:
    uuid: str
    extension: str         # "Nova power screen"
    name: str              # "toggle-power"
    title: str             # "Power screen"
    key: str               # its dconf key
    comes: list[str]       # as the profile has it: a settings file's value, else the extension's default
    value: list[str]       # as you want it ([] = off)

    @property
    def id(self) -> str:
        return f"{self.uuid}/{self.name}"


def _declared(folder: Path) -> list[tuple[str, list[str], str]]:
    """(dconf key, default, title) of each shortcut in an extension's schemas."""
    out = []
    for f in sorted((folder / "schemas").glob("*.gschema.xml")):
        try:
            root = ET.parse(f).getroot()
        except (ET.ParseError, OSError):
            continue
        for schema in root.iter("schema"):
            for key in schema.findall("key"):
                if key.get("type") != "as" or not schema.get("path"):
                    continue
                try:
                    default = gv.str_list((key.findtext("default") or "").strip())
                except Exception:              # not a list GVariant understands: GNOME would refuse it too
                    continue
                if default and all(looks_like_one(a) for a in default):
                    out.append((schema.get("path") + key.get("name"), default,
                                words(" ".join((key.findtext("summary") or "").split()), key.get("name"))))
    return out


def shortcuts(profile) -> list[Shortcut]:
    """Every shortcut of the extensions the profile (as given) switches on."""
    folders, mine, out = profile.dirs("extensions"), profile.section(AREA), []
    settings = None
    for ext in profile.section("extension", []):
        uuid = ext.get("uuid")
        folder = folders.get(uuid)
        if not folder or not ext.get("enable", True):
            continue
        for key, default, title in _declared(folder):
            settings = profile_settings(profile) if settings is None else settings
            comes = gv.str_list(settings[key][0]) if key in settings else default
            sc = Shortcut(uuid, _name(folder), key.rsplit("/", 1)[1], title, key, comes, comes)
            chosen = mine.get(sc.id)
            if chosen is False:
                sc.value = []
            elif chosen:
                if not looks_like_one(chosen):
                    raise ManifestError(f"overlay.toml: [shortcuts] {sc.id} = {chosen!r} isn't a shortcut; "
                                        "write it like \"<Super>p\"")
                sc.value = [chosen]
            out.append(sc)
    return out


def _name(folder: Path) -> str:
    try:
        return json.loads((folder / "metadata.json").read_text()).get("name") or folder.name
    except (OSError, ValueError):
        return folder.name


def shown(accels: list[str]) -> str:
    return " or ".join(accel.label(a) for a in accels)


def taken(pc, profile) -> dict[str, list[str]]:
    """{shortcut (accelerators.canon): what else uses it}, without the profile's own ones."""
    if "taken" in pc.facts:
        return pc.facts["taken"]
    from themer.modules import extensions as ext
    listed = set(gv.str_list(pc.dconf.effective(ENABLED))) | set(session_extensions())
    off = set(gv.str_list(pc.dconf.effective(DISABLED))) | set(ext.conflicts(profile))
    running = {u: (ext.metadata(f).get("name") or u, f) for u, f in ext.installed(pc.paths).items()
               if u in listed - off}
    own = {s.key for s in shortcuts(profile)}
    planned = profile_settings(profile)       # a key the profile is about to change counts as changed
    out: dict[str, list[str]] = {}
    for b in pc.dconf.bindings(running):
        if b.key in own:
            continue
        if b.key in planned and accel.canon(b.accel) not in _canons(planned[b.key][0]):
            continue
        out.setdefault(accel.canon(b.accel), []).append(str(b))
    pc.facts["taken"] = {k: list(dict.fromkeys(v)) for k, v in out.items()}
    return pc.facts["taken"]


def _canons(value: str) -> list[str]:
    try:
        v = gv.parse(value).unpack()
    except Exception:
        return []
    return [accel.canon(a) for a in ([v] if isinstance(v, str) else v) if isinstance(a, str)]


def clashes(pc, sc: Shortcut, all_of_them: list[Shortcut], accels: list[str] | None = None) -> list[str]:
    """What else the shortcut's keys do: ['"Power Off" (your own shortcut)']."""
    out = []
    for a in sc.value if accels is None else accels:
        out += taken(pc, pc.profile).get(accel.canon(a), [])
        out += [f'"{o.title}" ({o.extension})' for o in all_of_them
                if o.id != sc.id and accel.canon(a) in map(accel.canon, o.value)]
    return list(dict.fromkeys(out))


class Shortcuts(Module):
    name = AREA
    title = "Shortcuts"
    summary = "The keys that open what the profile brings"
    triggers = ("extension",)
    spread = True              # switching the area off switches each shortcut off

    def items(self, profile, paths):
        return [Item(f"{AREA}/{s.id}", s.title, f"Part of {s.extension}", f"extensions/{s.uuid} (its settings)",
                     (Switch("flag", AREA, s.id),), value=s.value[0] if s.value else "",
                     comes=s.comes[0] if s.comes else "")
                for s in shortcuts(profile)]

    def plan(self, pc):
        ops, found = [], shortcuts(pc.profile)
        for s in found:
            if s.value == s.comes:
                continue
            claim(pc, s.key, self.title)
            ops += tag([DconfKeyOp(s.key, gv.format_str_list(s.value))], f"{AREA}/{s.id}")
        if not pc.facts.get("checking"):
            for s in found:
                other = clashes(pc, s, found)
                if other:
                    pc.notice(f"{shown(s.value)} opens {s.title}, and is also {' and '.join(other)}: only one of "
                              f"them gets it. `themer shortcuts set {s.name} <keys>` changes {s.title}'s")
        return ops

    def facts(self, pc, profile):
        return {"taken": taken(pc, pc.profile)}

    def status(self, pc, item, profile):
        sid = item.key.split("/", 1)[1]
        found = shortcuts(pc.profile)
        s = next((s for s in found if s.id == sid), None)
        if s is None:
            uuid = sid.rsplit("/", 1)[0]
            whole = next((x for x in shortcuts(profile) if x.id == sid), None)
            return Status("its extension is off", [f"{whole.extension if whole else uuid} is switched off in Extensions"])
        now, notes, state = s.value, [], "as it comes"
        if pc.ledger.profile and pc.ledger.profile["id"] == profile.id:
            live = pc.dconf.read(s.key)
            if live is not None and gv.str_list(live) != s.value and s.value == s.comes:
                now, state = gv.str_list(live), "set outside themer"
                notes.append(f"! It's {shown(now) or 'off'} now, set outside themer (dconf {s.key})")
        other = clashes(pc, s, found, now)
        for o in other:
            notes.append(f"! {shown(now)} is also {o}: only one of them gets it")
        if s.value != s.comes and s.value:
            notes.append(f"As it comes: {shown(s.comes) or 'off'}")
        return Status(state, notes, shown(now) + (f" · also {other[0]}" if other else ""))

    def checks(self, pc):
        found = shortcuts(pc.profile)
        return [Finding(self.name, "warn", s.title, f"{shown(s.value)} is also {' and '.join(other)}: only one of "
                        "them gets it", f"themer shortcuts set {s.name} <other keys>")
                for s in found if (other := clashes(pc, s, found))]
