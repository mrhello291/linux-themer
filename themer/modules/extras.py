"""Small modules: the wallpaper.

    [wallpaper]
    file = "wallpapers/day.jpg"     # inside the profile
    dark = "wallpapers/night.jpg"   # optional, for dark mode
    options = "zoom"
"""
from __future__ import annotations

from themer.core.errors import ManifestError
from themer.manifest.toggles import Switch
from themer.modules.base import Item, Module
from themer.modules.common import gstr, tag
from themer.ops.dconf import DconfKeyOp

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
