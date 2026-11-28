"""flatpak: let sandboxed apps see the theme.

Inside a flatpak sandbox a symlink only works if its target is visible there
too. Read-only access to the GTK config folders, icons, themes, themer's data
folder and every profile layer is added to the global override file
(~/.local/share/flatpak/overrides/global), one list item each, so the user's
own overrides stay untouched.

    [flatpak]
    enable = "auto"                 # auto (if flatpak is installed) / true / false
    expose = ["~/Pictures:ro"]      # more paths
    env = { GTK_THEME = "…" }       # [Environment] for every app
"""
from __future__ import annotations

from themer.core import proc
from themer.manifest.toggles import Switch
from themer.modules.base import Item, Module
from themer.modules.common import tag
from themer.ops.keyfile import KeyfileOp

DEFAULT = ["xdg-config/gtk-3.0:ro", "xdg-config/gtk-4.0:ro", "xdg-data/icons:ro",
           "xdg-data/themes:ro", "~/.themes:ro", "~/.icons:ro", "xdg-data/themer:ro"]


class Flatpak(Module):
    name = "flatpak"
    title = "Flatpak apps"
    summary = "Let sandboxed Flatpak apps see the theme's files"

    def items(self, profile, paths):
        enable = profile.section("flatpak").get("enable", "auto")
        if enable is False or (enable == "auto" and proc.which("flatpak") is None):
            return []
        return [Item("flatpak/access", "Theme access for Flatpak apps",
                     "Read-only access to the GTK config, icons, themes and the profile's folders, "
                     "added to Flatpak's global overrides", "~/.local/share/flatpak/overrides/global",
                     (Switch("module", "flatpak"),))]

    def active(self, pc):
        if not super().active(pc):
            return False
        enable = pc.profile.section("flatpak").get("enable", "auto")
        return enable is True or (enable == "auto" and proc.which("flatpak") is not None)

    def plan(self, pc):
        sec = pc.profile.section("flatpak")
        f = pc.paths.data_home / "flatpak" / "overrides" / "global"
        # links point into the profile folders themselves, so those must be visible too
        exposed = DEFAULT + [pc.paths.show(layer) + ":ro" for layer in pc.profile.layers]
        exposed += sec.get("expose", [])
        ops = [KeyfileOp(f, "Context", "filesystems", item, mode="list-add")
               for item in dict.fromkeys(exposed)]
        for k, v in sec.get("env", {}).items():
            ops.append(KeyfileOp(f, "Environment", k, v))
        return tag(ops, "flatpak/access")
