"""gtk: GTK 3 and GTK 4 / libadwaita user CSS, assets, settings.ini keys and gtk-theme.

gtk.css is linked when the user has none (edits stay live). If they already
have their own gtk.css, the profile's CSS goes into a managed block at the top
of it instead, inlined rather than @import-ed: snaps read gtk.css through
their confinement, where a relative @import doesn't resolve.
"""
from __future__ import annotations

import configparser
from pathlib import Path

from themer.core.errors import ManifestError
from themer.modules.base import Module
from themer.modules.common import gstr, interface_key
from themer.ops.block import BlockOp
from themer.ops.keyfile import KeyfileOp
from themer.ops.link import LinkOp

VERSIONS = ("gtk-3.0", "gtk-4.0")


def _users_own_css(pc, dest: Path) -> bool:
    if pc.ledger.get(f"block:{dest}#{pc.profile.id}"):
        return True
    if dest.is_symlink() or not dest.is_file():
        return False
    return bool(dest.read_text(errors="replace").strip())


def _settings_ini(path: Path) -> dict[str, str]:
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    try:
        cp.read(path)
    except configparser.Error as e:
        raise ManifestError(f"{path}: {e}") from None
    return dict(cp["Settings"]) if cp.has_section("Settings") else {}


class Gtk(Module):
    name = "gtk"
    triggers = ("gtk", "gtk-3.0", "gtk-4.0")

    def plan(self, pc):
        sec = pc.profile.section("gtk")
        mode = sec.get("mode", "auto")
        if mode not in ("auto", "link", "block"):
            raise ManifestError(f"[gtk] mode must be auto, link or block (not {mode!r})")
        ops = []
        for ver in VERSIONS:
            effects = ("frames",) if ver == "gtk-4.0" else ()
            target = pc.paths.config_home / ver
            settings = dict(sec.get("settings", {}))
            for rel, src in pc.profile.files(ver).items():
                dest = target / rel
                if rel == "settings.ini":
                    settings = {**_settings_ini(src), **settings}
                elif rel == "gtk.css" and (mode == "block" or (mode == "auto" and _users_own_css(pc, dest))):
                    ops.append(BlockOp(dest, pc.profile.id, src.read_text(), style="css",
                                       position="top", effects=effects))
                else:
                    ops.append(LinkOp(src, dest, effects=effects))
            for key, value in settings.items():
                ops.append(KeyfileOp(target / "settings.ini", "Settings", key, str(value).lower()
                                     if isinstance(value, bool) else value))
        if "theme" in sec:
            ops.append(interface_key("gtk-theme", gstr(sec["theme"]), effects=("frames",)))
        return ops
