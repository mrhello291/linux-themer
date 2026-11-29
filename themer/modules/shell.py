"""shell: the profile's GNOME Shell themes. A profile can have several; one is used.

Every theme is its own folder under shell/, laid out as a GNOME theme folder:

    shell/
      Graphite/gnome-shell/gnome-shell.css   (+ the files it uses)
      Graphite-Solid/gnome-shell/gnome-shell.css

    [shell]
    default = "Graphite"       # used until you pick another; default: the first theme

Applying links each one, ~/.themes/<Name> → shell/<Name>, so edits are live and
a ~/.themes/<Name> that was already there is backed up untouched and restored on
removal. Then it sets GNOME's user-theme extension to the picked one. All of
them are linked, not just the one in use, so switching between them is
instant (user-theme reloads; no logout).

The person picks with the overlay's [choose] shell = "<Name>". Themes they add
for the profile go in shell/<Name>/ of the profile, or of their overlay to keep
them apart from the profile's folder; those are listed as added. When layers
both have files for one theme, its link points at a folder of links instead.
Only these themes are listed: themes elsewhere on the computer aren't the
profile's.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from themer.core.errors import ManifestError
from themer.core.paths import Paths
from themer.modules.base import Finding, Item, Module
from themer.modules.common import enable_extension, file_summary, fingerprint, gstr, link_farm, tag
from themer.ops.dconf import DconfKeyOp
from themer.ops.generated import GeneratedOp
from themer.ops.link import LinkOp
from themer.platform import gvariant as gv

USER_THEME = "user-theme@gnome-shell-extensions.gcampax.github.com"
NAME_KEY = "/org/gnome/shell/extensions/user-theme/name"
AREA = "shell"
CSS = "gnome-shell/gnome-shell.css"
ADDED = "added"                 # the item group of themes from the person's overlay


@dataclass
class Theme:
    name: str
    rel: str                    # "shell/<Name>"
    added: bool                 # only in the person's overlay, not in the profile


def themes(profile, paths: Paths) -> list[Theme]:
    """The profile's shell themes: the profile's own first, then the ones added in the overlay."""
    if profile.file("shell/gnome-shell.css"):
        raise ManifestError(f"{profile.file('shell/gnome-shell.css')}: each shell theme has a folder of its "
                            "own now; move shell/* to shell/<Name>/gnome-shell/")
    overlay = str(paths.overlay(profile.id)) + os.sep
    out = []
    for name in profile.dirs("shell"):
        rel = f"shell/{name}"
        if profile.file(f"{rel}/{CSS}"):
            added = all(str(p).startswith(overlay) for p in profile.providers(rel))
            out.append(Theme(name, rel, added))
    return sorted(out, key=lambda t: t.added)       # stable: by name within each


def default_of(profile, found: list[Theme]) -> str | None:
    """[shell] default when it names a theme; else the profile's first."""
    names = [t.name for t in found]
    want = profile.section("shell").get("default")
    if want in names:
        return want
    own = [t.name for t in found if not t.added]
    return (own or names or [None])[0]


def pick_of(profile, found: list[Theme]) -> str | None:
    want = profile.chosen.get(AREA)
    return want if want in [t.name for t in found] else default_of(profile, found)


class Shell(Module):
    name = AREA
    title = "Shell"
    summary = "GNOME Shell's own look: top bar, menus, quick settings, overview"
    triggers = ("shell",)
    groups = {ADDED: "Added by you · in your overlay"}

    def items(self, profile, paths):
        found = themes(profile, paths)
        default = default_of(profile, found)
        out = []
        for t in found:
            files = profile.files(t.rel)
            desc = file_summary(profile.file(f"{t.rel}/{CSS}")) or \
                "Styles the top bar, menus, quick settings, calendar, notifications and overview"
            where = paths.show(profile.file(t.rel)) if t.added else f"{t.rel}/"
            source = f"{where} ({len(files)} file{'s' if len(files) != 1 else ''})" + (" · the profile's default" if t.name == default else "")
            out.append(Item(f"shell/{t.name}", t.name, desc, source, group=ADDED if t.added else "",
                            pick=t.name))
        return out

    def picks(self, profile, paths):
        found = themes(profile, paths)
        return {AREA: (pick_of(profile, found), default_of(profile, found))}

    def pick_default(self, profile, paths):
        return default_of(profile, themes(profile, paths))

    def running(self, dconf, group):
        text = dconf.effective(NAME_KEY)
        try:
            return gv.parse(text).get_string() if text else ""
        except Exception:
            return None

    def plan(self, pc):
        found = themes(pc.profile, pc.paths)
        if not found:
            pc.notice("The profile has a [shell] section but no shell themes (shell/<Name>/gnome-shell/).")
            return []
        ops = []
        for t in found:
            ops += tag(self._link(pc, t), f"shell/{t.name}")
        want = pc.profile.chosen.get(AREA)
        pick = pick_of(pc.profile, found)
        if want and want != pick:
            pc.notice(f"The shell theme you picked, {want}, isn't in the profile any more: "
                      f"using {pick} (`themer pick shell` to choose another).")
        # no reload effect on the name: user-theme reloads by itself when it changes, and the
        # effect's off-and-on would flash GNOME's default theme in between
        return ops + tag([*enable_extension(USER_THEME), DconfKeyOp(NAME_KEY, gstr(pick))], f"shell/{pick}")

    def _link(self, pc, t: Theme) -> list:
        dest = pc.paths.themes / t.name
        providers = pc.profile.providers(t.rel)
        if len(providers) == 1:
            return [LinkOp(providers[0], dest, effects=("shell-theme",))]
        # several layers have files for this theme: link a folder of links to the winning copies
        files = pc.profile.files(t.rel)
        gen = pc.paths.generated / pc.profile.id / "themes" / t.name
        fp = fingerprint(t.name, sorted((k, str(v)) for k, v in files.items()))
        return [GeneratedOp(gen, fp, lambda out: link_farm(out, files)),
                LinkOp(gen, dest, effects=("shell-theme",))]

    def checks(self, pc):
        sys_dir = Path("/usr/share/gnome-shell/extensions") / USER_THEME
        if not (sys_dir.is_dir() or (pc.paths.extensions / USER_THEME).is_dir()):
            return [Finding(self.name, "error", "user-theme extension", "not installed",
                            "sudo apt install gnome-shell-extensions")]
        found = themes(pc.profile, pc.paths)
        if not found:
            return [Finding(self.name, "warn", "shell theme", "the profile has none")]
        out = []
        want = pc.profile.chosen.get(AREA)
        pick = pick_of(pc.profile, found)
        if want and want != pick:
            out.append(Finding(self.name, "warn", "shell theme", f"you picked {want}, which isn't in the "
                               f"profile any more; {pick} is used", "themer pick shell"))
        default = pc.profile.section("shell").get("default")
        if default and default not in [t.name for t in found]:
            out.append(Finding(self.name, "warn", "shell theme", f"[shell] default = {default!r} names no "
                               "theme in shell/"))
        css = pc.paths.themes / pick / CSS
        if not css.exists():
            out.append(Finding(self.name, "warn", "shell theme", f"{pc.paths.show(css)} not found"))
        else:
            out.append(Finding(self.name, "ok", "shell theme", pick))
        return out
