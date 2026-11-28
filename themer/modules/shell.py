"""shell: the GNOME Shell theme (profile `shell/` = the gnome-shell folder).

~/.themes/<Name> is linked to a small generated theme folder whose
`gnome-shell` entry links back into the profile, so CSS edits are live. Linking
the theme folder as a whole (rather than writing inside it) means an existing
~/.themes/<Name>, even a symlink into another repo, is backed up untouched and
restored on removal.
"""
from __future__ import annotations

import os
from pathlib import Path

from themer.manifest.toggles import Switch
from themer.modules.base import Finding, Item, Module
from themer.modules.common import enable_extension, file_summary, fingerprint, gstr, link_farm, tag
from themer.ops.dconf import DconfKeyOp
from themer.ops.generated import GeneratedOp
from themer.ops.link import LinkOp

USER_THEME = "user-theme@gnome-shell-extensions.gcampax.github.com"
NAME_KEY = "/org/gnome/shell/extensions/user-theme/name"


class Shell(Module):
    name = "shell"
    title = "Shell theme"
    summary = "GNOME Shell's own look: top bar, menus, quick settings, calendar, overview"
    triggers = ("shell",)

    def items(self, profile, paths):
        files = profile.files("shell")
        if not files:
            return []
        name = profile.section("shell").get("name", profile.name)
        desc = file_summary(profile.file("shell/gnome-shell.css")) or \
            "Styles the top bar, menus, quick settings, calendar, notifications and overview"
        return [Item("shell/theme", f"Shell theme {name}", desc,
                     f"shell/ ({len(files)} files) · needs the user-theme extension",
                     (Switch("file", "shell"),))]

    def theme_name(self, pc) -> str:
        return pc.profile.section("shell").get("name", pc.profile.name)

    def plan(self, pc):
        name = self.theme_name(pc)
        providers = pc.profile.providers("shell")
        files = pc.profile.files("shell")
        if not files:
            return []
        gen = pc.paths.generated / pc.profile.id / "themes" / name

        def build(out: Path):
            out.mkdir()
            if len(providers) == 1:
                os.symlink(providers[0], out / "gnome-shell")
            else:
                link_farm(out / "gnome-shell", files)
            (out / "index.theme").write_text(
                f"[Desktop Entry]\nName={name}\nType=X-GNOME-Metatheme\n"
                f"Comment=Installed by linux-themer from profile {pc.profile.id}\n")

        fp = fingerprint(name, [str(p) for p in providers], sorted(files) if len(providers) > 1 else [])
        return tag([
            GeneratedOp(gen, fp, build),
            LinkOp(gen, pc.paths.themes / name, effects=("shell-theme",)),
            *enable_extension(USER_THEME),
            DconfKeyOp(NAME_KEY, gstr(name), effects=("shell-theme",)),
        ], "shell/theme")

    def checks(self, pc):
        sys_dir = Path("/usr/share/gnome-shell/extensions") / USER_THEME
        if not (sys_dir.is_dir() or (pc.paths.extensions / USER_THEME).is_dir()):
            return [Finding(self.name, "error", "user-theme extension", "not installed",
                            "sudo apt install gnome-shell-extensions")]
        css = pc.paths.themes / self.theme_name(pc) / "gnome-shell" / "gnome-shell.css"
        if not css.exists():
            return [Finding(self.name, "warn", "shell theme", f"{pc.paths.show(css)} not found")]
        return [Finding(self.name, "ok", "shell theme", self.theme_name(pc))]
