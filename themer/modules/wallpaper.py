"""wallpaper: the profile's wallpapers. A profile can have several; one is used.

A picture straight in wallpapers/ is a wallpaper named after its file; a folder
is for a light/dark pair or a wallpaper.toml:

    wallpapers/
      comet-night.jpg                    one picture, named comet-night
      Graphite/graphite.svg              a folder with one picture: named Graphite
      Dusk/light.jpg + dark.jpg          a pair: GNOME shows the one for the style in use
      Dusk/wallpaper.toml                optional: description, options, color, light, dark

    [wallpaper]
    default = "Graphite"       # used until you pick another; default: the first wallpaper
    options = "zoom"           # how pictures are fitted, unless a wallpaper says otherwise

Applying sets GNOME's background to the picked one's files where they are, in the
profile (or the overlay), so editing a picture shows at once. The lock screen
draws the same background, blurred: GNOME 50 doesn't use the screensaver's
picture-uri, so there's nothing separate to set for it.

The profile's wallpapers are also listed in GNOME Settings → Appearance
(~/.local/share/gnome-background-properties/themer-<id>.xml), so you can switch
there as well. Picking one there counts as changing the setting yourself.

The person picks with the overlay's [choose] wallpaper = "<Name>", or "yours" to
leave the background as they have it. Wallpapers they add for the profile go in
wallpapers/ of the profile or of their overlay; those are listed as added.
Pictures elsewhere on the computer aren't the profile's and aren't listed.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse
from xml.sax.saxutils import escape

from themer.core.errors import ManifestError
from themer.manifest.loader import read_toml
from themer.manifest.toggles import Switch
from themer.modules.base import Finding, Item, Module
from themer.modules.common import fingerprint, gstr, tag
from themer.ops.dconf import DconfKeyOp
from themer.ops.generated import GeneratedOp
from themer.platform import gvariant as gv

AREA = "wallpaper"
DIR = "wallpapers"
BG = "/org/gnome/desktop/background/"
YOURS = "yours"                     # the pick that leaves the background alone
ADDED, MINE, LISTED = "added", "yours", "settings"      # item groups
LIST_KEY = f"{AREA}/in-settings"
RESERVED = (YOURS, "in-settings")          # folder names that would clash with item keys
ABOUT = "wallpaper.toml"
PICTURES = (".jpg", ".jpeg", ".png", ".webp", ".svg", ".jxl", ".avif", ".heic", ".tif", ".tiff")
OPTIONS = ("none", "wallpaper", "centered", "scaled", "stretched", "zoom", "spanned")
ABOUT_KEYS = {"description": str, "options": str, "color": str, "light": str, "dark": str}
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


@dataclass
class Wallpaper:
    name: str
    rel: str                        # "wallpapers/<Name>", or "wallpapers" for a picture straight in it
    light: str                      # file names inside rel
    dark: str
    added: bool
    about: dict

    @property
    def key(self) -> str:
        return f"{AREA}/{self.name}"


def _old_layout(profile) -> None:
    sec = profile.section(AREA)
    old = [k for k in ("file", "dark") if k in sec]
    if old:
        raise ManifestError(f"[wallpaper] {', '.join(old)}: each wallpaper has a folder of its own now. Move "
                            "the picture(s) to wallpapers/<Name>/ (one picture, or light.<ext> and dark.<ext>) "
                            "and drop those keys; [wallpaper] default = \"<Name>\" picks the one used")


def _read_about(profile, rel: str) -> dict:
    f = profile.file(f"{rel}/{ABOUT}")
    if not f:
        return {}
    data = read_toml(f)
    for k, v in data.items():
        if k not in ABOUT_KEYS:
            raise ManifestError(f"{f}: unknown key {k!r} (known: {', '.join(sorted(ABOUT_KEYS))})")
        if not isinstance(v, ABOUT_KEYS[k]):
            raise ManifestError(f"{f}: {k} should be a string")
    if data.get("options") and data["options"] not in OPTIONS:
        raise ManifestError(f"{f}: options = {data['options']!r}: one of {', '.join(OPTIONS)}")
    if data.get("color") and not COLOR.match(data["color"]):
        raise ManifestError(f"{f}: color = {data['color']!r}: write it as #rrggbb")
    return data


def _pictures(profile, rel: str, about: dict) -> tuple[str, str] | None:
    """(light, dark) file names in a wallpaper folder; None when it has no usable picture."""
    names = sorted(n for n in profile.files(rel, recursive=False) if n.lower().endswith(PICTURES))
    stems = {Path(n).stem.lower(): n for n in names}
    light = about.get("light") or stems.get("light")
    dark = about.get("dark") or stems.get("dark")
    if any(f and not profile.file(f"{rel}/{f}") for f in (about.get("light"), about.get("dark"))):
        return None                                 # wallpaper.toml names a file that isn't there
    if light and dark:
        return light, dark
    if light or dark:
        return (light or dark), (light or dark)
    return (names[0], names[0]) if len(names) == 1 else None


def wallpapers(profile, paths) -> list[Wallpaper]:
    """The profile's wallpapers: its own first, then the ones added in the overlay."""
    _old_layout(profile)
    overlay = str(paths.overlay(profile.id)) + os.sep
    out = []
    for name in profile.dirs(DIR):
        if name in RESERVED:
            continue
        rel = f"{DIR}/{name}"
        about = _read_about(profile, rel)
        pics = _pictures(profile, rel, about)
        if not pics:
            continue
        added = all(str(p).startswith(overlay) for p in profile.providers(rel))
        out.append(Wallpaper(name, rel, pics[0], pics[1], added, about))
    taken = {w.name for w in out}
    for f in profile.files(DIR, recursive=False):
        name = Path(f).stem
        if not f.lower().endswith(PICTURES) or name in RESERVED or name in taken:
            continue                                # a folder of the same name wins
        taken.add(name)
        added = all(str(p).startswith(overlay) for p in profile.providers(f"{DIR}/{f}"))
        out.append(Wallpaper(name, DIR, f, f, added, {}))
    return sorted(out, key=lambda w: w.added)


def unusable(profile) -> list[str]:
    """Folders under wallpapers/ that aren't listed, with why (for doctor)."""
    out = []
    for name in profile.dirs(DIR):
        rel = f"{DIR}/{name}"
        if name in RESERVED:
            out.append(f"{rel}: {name!r} is a word themer uses for this area; give the folder another name")
            continue
        try:
            about = _read_about(profile, rel)
        except ManifestError as e:
            out.append(f"{rel}: {e}")
            continue
        missing = [f"{rel}/{ABOUT}: {k} = {about[k]!r} isn't in the folder"
                   for k in ("light", "dark") if about.get(k) and not profile.file(f"{rel}/{about[k]}")]
        out += missing
        if not missing and _pictures(profile, rel, about) is None:
            out.append(f"{rel}: no picture, or several without light/dark names "
                       f"(name them light.<ext> and dark.<ext>, or say which in {ABOUT})")
    return out


def default_of(profile, found: list[Wallpaper]) -> str | None:
    names = [w.name for w in found]
    want = profile.section(AREA).get("default")
    if want in names:
        return want
    own = [w.name for w in found if not w.added]
    return (own or names or [None])[0]


def pick_of(profile, found: list[Wallpaper]) -> str | None:
    want = profile.chosen.get(AREA)
    return want if want == YOURS or want in [w.name for w in found] else default_of(profile, found)


def options_of(profile, w: Wallpaper) -> str:
    return w.about.get("options") or profile.section(AREA).get("options") or "zoom"


def settings_list(profile, found: list[Wallpaper]) -> str:
    """GNOME Settings' list of the profile's wallpapers (gnome-wp-list)."""
    rows = []
    for w in found:
        light, dark = (profile.file(f"{w.rel}/{f}") for f in (w.light, w.dark))
        rows.append("  <wallpaper deleted=\"false\">\n"
                    f"    <name>{escape(w.name)}</name>\n"
                    f"    <filename>{escape(str(light.resolve()))}</filename>\n"
                    + (f"    <filename-dark>{escape(str(dark.resolve()))}</filename-dark>\n" if dark != light else "")
                    + f"    <options>{escape(options_of(profile, w))}</options>\n"
                    + (f"    <pcolor>{w.about['color']}</pcolor>\n" if w.about.get("color") else "")
                    + "  </wallpaper>\n")
    return ("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<!DOCTYPE wallpapers SYSTEM \"gnome-wp-list.dtd\">\n"
            f"<!-- {profile.name}'s wallpapers, listed by linux-themer; removed with the profile -->\n"
            "<wallpapers>\n" + "".join(rows) + "</wallpapers>\n")


class Wallpapers(Module):
    name = AREA
    title = "Wallpaper"
    summary = "The desktop background, which the lock screen shows blurred"
    triggers = (AREA, DIR)
    groups = {ADDED: "Added by you · in your overlay", MINE: "Or keep your own",
              LISTED: "GNOME Settings"}

    def items(self, profile, paths):
        found = wallpapers(profile, paths)
        if not found:
            return []
        default = default_of(profile, found)
        out = []
        for w in found:
            files = w.light if w.light == w.dark else f"{w.light} · {w.dark}"
            loose = w.rel == DIR
            where = (paths.show(profile.file(w.rel)) if w.added else w.rel) + ("" if loose else "/")
            desc = w.about.get("description") or (
                "For light and dark style" if w.light == w.dark else
                "A picture for light style and one for dark; GNOME shows the one for the style in use")
            out.append(Item(w.key, w.name, desc,
                            (f"{where}/{w.light}" if loose else f"{where} ({files})") + (" · the profile's default" if w.name == default else ""),
                            group=ADDED if w.added else "", pick=w.name))
        out.append(Item(f"{AREA}/{YOURS}", "Leave the wallpaper as you have it",
                        "themer doesn't set the background at all", "", group=MINE, pick=YOURS))
        out.append(Item(LIST_KEY, "Listed in Settings → Appearance",
                        "The profile's wallpapers are offered in GNOME Settings, so you can switch there too",
                        f"{paths.show(self._list_file(paths, profile))}", (Switch("flag", f"{AREA}.in-settings"),),
                        group=LISTED))
        return out

    def picks(self, profile, paths):
        found = wallpapers(profile, paths)
        return {AREA: (pick_of(profile, found), default_of(profile, found))} if found else {}

    def running(self, dconf, group):
        """The wallpaper the background's picture is ("" for a picture elsewhere)."""
        text = dconf.effective(BG + "picture-uri")
        try:
            uri = gv.parse(text).get_string() if text else ""
        except Exception:
            return None
        p = Path(unquote(urlparse(uri).path)) if uri.startswith("file://") else None
        if p and p.parent.name == DIR:
            return p.stem                               # a picture straight in wallpapers/
        return p.parent.name if p and p.parent.parent.name == DIR else ""

    def _list_file(self, paths, profile) -> Path:
        return paths.wallpaper_lists / f"themer-{profile.id}.xml"

    def plan(self, pc):
        profile = pc.profile
        found = wallpapers(profile, pc.paths)
        if not found:
            bad = unusable(profile)
            pc.notice("The profile has a [wallpaper] section but no wallpapers (pictures in wallpapers/)"
                      + (f": {bad[0]}" if bad else "."))
            return []
        ops = []
        if profile.section(AREA).get("in-settings", True) is not False:
            text = settings_list(profile, found)
            ops += tag([GeneratedOp(self._list_file(pc.paths, profile), fingerprint(text),
                                    lambda out: out.write_text(text), owned=False)], LIST_KEY)
        want = profile.chosen.get(AREA)
        pick = pick_of(profile, found)
        if want and want != pick:
            pc.notice(f"The wallpaper you picked, {want}, isn't in the profile any more: "
                      f"using {pick} (`themer pick wallpaper` to choose another).")
        if pick == YOURS:
            return ops
        w = next(w for w in found if w.name == pick)
        light, dark = (profile.file(f"{w.rel}/{f}").resolve().as_uri() for f in (w.light, w.dark))
        sets = [DconfKeyOp(BG + "picture-uri", gstr(light)), DconfKeyOp(BG + "picture-uri-dark", gstr(dark)),
                DconfKeyOp(BG + "picture-options", gstr(options_of(profile, w)))]
        if w.about.get("color"):
            sets.append(DconfKeyOp(BG + "primary-color", gstr(w.about["color"])))
        return ops + tag(sets, w.key)

    def checks(self, pc):
        out = [Finding(self.name, "warn", "wallpaper", bad) for bad in unusable(pc.profile)]
        found = wallpapers(pc.profile, pc.paths)
        want = pc.profile.chosen.get(AREA)
        pick = pick_of(pc.profile, found)
        if want and want != pick:
            out.append(Finding(self.name, "warn", "wallpaper", f"you picked {want}, which isn't in the profile "
                               f"any more; {pick} is used", "themer pick wallpaper"))
        default = pc.profile.section(AREA).get("default")
        if default and default not in [w.name for w in found]:
            out.append(Finding(self.name, "warn", "wallpaper", f"[wallpaper] default = {default!r} names no "
                               f"wallpaper in {DIR}/"))
        return out
