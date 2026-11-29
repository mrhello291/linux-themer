"""sounds: the profile's sound themes (alerts and event sounds). One is used.

Every sound theme is its own folder under sounds/, laid out as a freedesktop
sound theme folder (a downloaded one can be dropped in as it is):

    sounds/
      Graphite/index.theme                [Sound Theme] Name=…, Directories=stereo
      Graphite/stereo/bell.oga …

    [sounds]
    default = "Graphite"       # used until you pick another; default: the first theme

Applying links each one, ~/.local/share/sounds/<Name> → sounds/<Name>, and sets
GNOME's sound theme (org.gnome.desktop.sound theme-name) to the picked one.
Sounds a theme doesn't have come from the one it Inherits=, then freedesktop.

The person picks with the overlay's [choose] sounds = "<Name>", or "yours" to leave
the sound theme as they have it. That matters for an alert sound chosen in GNOME
Settings: Settings makes a theme of its own for it (__custom) and selects it, so
picking the profile's replaces that alert sound while the profile is applied.
Themes the person adds for the profile go in sounds/<Name>/ of the profile or
of their overlay; those are listed as added.
"""
from __future__ import annotations

import configparser
import os
from dataclasses import dataclass

from themer.modules.base import Finding, Item, Module
from themer.modules.common import fingerprint, gstr, link_farm, tag
from themer.ops.dconf import DconfKeyOp
from themer.ops.generated import GeneratedOp
from themer.ops.link import LinkOp
from themer.platform import gvariant as gv

AREA = "sounds"
NAME_KEY = "/org/gnome/desktop/sound/theme-name"
YOURS = "yours"
CUSTOM = "__custom"                 # the theme GNOME Settings makes for an alert sound you pick
ADDED, MINE = "added", "yours"
INDEX = "index.theme"


@dataclass
class SoundTheme:
    name: str
    rel: str                        # "sounds/<Name>"
    added: bool
    title: str                      # its index.theme Name=
    comment: str
    inherits: str

    @property
    def key(self) -> str:
        return f"{AREA}/{self.name}"


def _index(path) -> dict | None:
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    try:
        cp.read(path, encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError, OSError):
        return None
    return dict(cp["Sound Theme"]) if cp.has_section("Sound Theme") else None


def themes(profile, paths) -> list[SoundTheme]:
    """The profile's sound themes: its own first, then the ones added in the overlay."""
    overlay = str(paths.overlay(profile.id)) + os.sep
    out = []
    for name in profile.dirs(AREA):
        rel = f"{AREA}/{name}"
        index = profile.file(f"{rel}/{INDEX}")
        info = _index(index) if index else None
        if info is None or name in (YOURS, CUSTOM):
            continue
        added = all(str(p).startswith(overlay) for p in profile.providers(rel))
        out.append(SoundTheme(name, rel, added, info.get("Name", name), info.get("Comment", ""),
                              info.get("Inherits", "")))
    return sorted(out, key=lambda t: t.added)


def unusable(profile) -> list[str]:
    out = []
    for name in profile.dirs(AREA):
        rel = f"{AREA}/{name}"
        if name in (YOURS, CUSTOM):
            out.append(f"{rel}: {name!r} is taken (themer's \"leave yours\", or GNOME Settings' own alert-sound "
                       "theme); give the folder another name")
            continue
        index = profile.file(f"{rel}/{INDEX}")
        if not index:
            out.append(f"{rel}: no {INDEX}, so it isn't a sound theme")
        elif _index(index) is None:
            out.append(f"{rel}/{INDEX}: no [Sound Theme] section")
    return out


def default_of(profile, found: list[SoundTheme]) -> str | None:
    names = [t.name for t in found]
    want = profile.section(AREA).get("default")
    if want in names:
        return want
    own = [t.name for t in found if not t.added]
    return (own or names or [None])[0]


def pick_of(profile, found: list[SoundTheme]) -> str | None:
    want = profile.chosen.get(AREA)
    return want if want == YOURS or want in [t.name for t in found] else default_of(profile, found)


class Sounds(Module):
    name = AREA
    title = "Sounds"
    summary = "The sound theme: the alert sound and event sounds"
    triggers = (AREA,)
    groups = {ADDED: "Added by you · in your overlay", MINE: "Or keep your own"}

    def items(self, profile, paths):
        found = themes(profile, paths)
        if not found:
            return []
        default = default_of(profile, found)
        out = []
        for t in found:
            n = len(profile.files(t.rel)) - 1
            where = paths.show(profile.file(t.rel)) if t.added else f"{t.rel}/"
            desc = t.comment or "Alerts and event sounds" + (f"; the rest from {t.inherits}" if t.inherits else "")
            out.append(Item(t.key, t.name, desc,
                            f"{where} ({n} sound{'s' if n != 1 else ''})"
                            + (" · the profile's default" if t.name == default else ""),
                            group=ADDED if t.added else "", pick=t.name))
        out.append(Item(f"{AREA}/{YOURS}", "Leave the sounds as you have them",
                        "themer doesn't set the sound theme, so an alert sound you chose in Settings stays",
                        "", group=MINE, pick=YOURS))
        return out

    def picks(self, profile, paths):
        found = themes(profile, paths)
        return {AREA: (pick_of(profile, found), default_of(profile, found))} if found else {}

    def running(self, dconf, group):
        text = dconf.effective(NAME_KEY)
        try:
            return gv.parse(text).get_string() if text else ""
        except Exception:
            return None

    def plan(self, pc):
        found = themes(pc.profile, pc.paths)
        if not found:
            bad = unusable(pc.profile)
            pc.notice("The profile has a [sounds] section but no sound themes (sounds/<Name>/index.theme)"
                      + (f": {bad[0]}" if bad else "."))
            return []
        ops = []
        for t in found:
            ops += tag(self._link(pc, t), t.key)
        want = pc.profile.chosen.get(AREA)
        pick = pick_of(pc.profile, found)
        if want and want != pick:
            pc.notice(f"The sound theme you picked, {want}, isn't in the profile any more: "
                      f"using {pick} (`themer pick sounds` to choose another).")
        if pick == YOURS:
            return ops
        return ops + tag([DconfKeyOp(NAME_KEY, gstr(pick))], f"{AREA}/{pick}")

    def _link(self, pc, t: SoundTheme) -> list:
        dest = pc.paths.sounds / t.name
        providers = pc.profile.providers(t.rel)
        if len(providers) == 1:
            return [LinkOp(providers[0], dest)]
        files = pc.profile.files(t.rel)
        gen = pc.paths.generated / pc.profile.id / "sounds" / t.name
        fp = fingerprint(t.name, sorted((k, str(v)) for k, v in files.items()))
        return [GeneratedOp(gen, fp, lambda out: link_farm(out, files)), LinkOp(gen, dest)]

    def checks(self, pc):
        out = [Finding(self.name, "warn", "sound theme", bad) for bad in unusable(pc.profile)]
        found = themes(pc.profile, pc.paths)
        want = pc.profile.chosen.get(AREA)
        pick = pick_of(pc.profile, found)
        if want and want != pick:
            out.append(Finding(self.name, "warn", "sound theme", f"you picked {want}, which isn't in the profile "
                               f"any more; {pick} is used", "themer pick sounds"))
        default = pc.profile.section(AREA).get("default")
        if default and default not in [t.name for t in found]:
            out.append(Finding(self.name, "warn", "sound theme", f"[sounds] default = {default!r} names no "
                               f"theme in {AREA}/"))
        return out
