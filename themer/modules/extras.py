"""Small modules: wallpaper and hooks.

    [wallpaper]
    file = "wallpapers/day.jpg"     # inside the profile
    dark = "wallpapers/night.jpg"   # optional, for dark mode
    options = "zoom"

    hooks/apply, hooks/remove       executable scripts (run only with consent)
"""
from __future__ import annotations

import os

from themer.core.errors import ManifestError
from themer.modules.base import Module
from themer.modules.common import gstr
from themer.ops.dconf import DconfKeyOp
from themer.ops.run import RunOp

BG = "/org/gnome/desktop/background/"


class Wallpaper(Module):
    name = "wallpaper"
    triggers = ("wallpaper",)

    def plan(self, pc):
        sec = pc.profile.section("wallpaper")
        ops = []
        for key, field in (("picture-uri", "file"), ("picture-uri-dark", "dark")):
            rel = sec.get(field) or (sec.get("file") if field == "dark" else None)
            if not rel:
                continue
            path = pc.profile.file(rel)
            if not path:
                raise ManifestError(f"[wallpaper] {field}: {rel} isn't in the profile")
            ops.append(DconfKeyOp(BG + key, gstr(path.resolve().as_uri())))
        if sec.get("options"):
            ops.append(DconfKeyOp(BG + "picture-options", gstr(sec["options"])))
        return ops


class Hooks(Module):
    name = "hooks"
    triggers = ("hooks",)

    def plan(self, pc):
        if not pc.profile.section("hooks").get("enable", True):
            return []
        script = pc.profile.file("hooks/apply")
        if not script:
            return []
        if not os.access(script, os.X_OK):
            raise ManifestError(f"{script} must be executable")
        undo = pc.profile.file("hooks/remove")
        return [RunOp(f"{pc.profile.id}-apply", script, undo, cwd=pc.profile.root)]
