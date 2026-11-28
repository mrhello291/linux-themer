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
from themer.manifest.toggles import Switch
from themer.modules.base import Item, Module
from themer.modules.common import file_summary, gstr, tag
from themer.ops.dconf import DconfKeyOp
from themer.ops.run import RunOp

BG = "/org/gnome/desktop/background/"


class Wallpaper(Module):
    name = "wallpaper"
    title = "Wallpaper"
    summary = "The desktop background (light and dark)"
    triggers = ("wallpaper",)

    def items(self, profile, paths):
        sec = profile.section("wallpaper")
        if not sec:
            return []
        files = [sec[k] for k in ("file", "dark") if sec.get(k)]
        return [Item("wallpaper/picture", "Wallpaper", " · ".join(files) or "Background options",
                     "[wallpaper] in theme.toml", (Switch("key", "wallpaper"),))]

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
        return tag(ops, "wallpaper/picture")


class Hooks(Module):
    name = "hooks"
    title = "Scripts"
    summary = "The profile's own scripts, for anything the other areas can't do (asked before running)"
    triggers = ("hooks",)

    def items(self, profile, paths):
        script = profile.file("hooks/apply")
        if not script:
            return []
        undo = profile.file("hooks/remove")
        return [Item("hooks/scripts", "Profile scripts",
                     file_summary(script) or "hooks/apply runs after everything else",
                     "hooks/apply" + (" + hooks/remove (its undo)" if undo else " (no undo script)"),
                     (Switch("file", "hooks/apply"), Switch("file", "hooks/remove")))]

    def plan(self, pc):
        if not pc.profile.section("hooks").get("enable", True):
            return []
        script = pc.profile.file("hooks/apply")
        if not script:
            return []
        if not os.access(script, os.X_OK):
            raise ManifestError(f"{script} must be executable")
        undo = pc.profile.file("hooks/remove")
        return tag([RunOp(f"{pc.profile.id}-apply", script, undo, cwd=pc.profile.root)], "hooks/scripts")
