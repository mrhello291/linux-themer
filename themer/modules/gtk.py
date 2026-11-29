"""GTK apps, a part of the Apps area: GTK 3 and GTK 4 / libadwaita user CSS, assets
and settings.ini keys, from GTK's own folders in the profile.

    gtk-3.0/gtk.css, gtk-4.0/gtk.css    the CSS (+ any files it uses)
    gtk-3.0/settings.ini                [Settings] keys, merged into yours, one by one:
      gtk-theme-name=Yaru-sage-dark     the installed theme GTK 3 apps are drawn with
    [gtk]
    mode = "auto"                       auto / link / block (below)
    settings = { gtk-… = … }            more settings.ini keys, for both versions

gtk.css is linked when the user has none (edits stay live). If they already
have their own gtk.css, the profile's CSS goes into a managed block at the top
of it instead, inlined rather than @import-ed: snaps read gtk.css through
their confinement, where a relative @import doesn't resolve.

GNOME ignores gtk-theme-name in settings.ini and reads its own setting
(org.gnome.desktop.interface gtk-theme), so themer sets that one too, from the
same line. The CSS was made for that theme: they're one item, switched together.
"""
from __future__ import annotations

import configparser
from pathlib import Path

from themer.core.errors import ManifestError
from themer.manifest.toggles import Switch
from themer.modules.base import Item
from themer.modules.common import file_summary, gstr, interface_key, tag
from themer.ops.block import BlockOp
from themer.ops.keyfile import KeyfileOp
from themer.ops.link import LinkOp

VERSIONS = ("gtk-3.0", "gtk-4.0")
TITLES = {"gtk-3.0": "GTK 3 apps", "gtk-4.0": "GTK 4 / libadwaita apps"}
THEME_KEY = "gtk-theme-name"
SETTINGS = "apps/gtk-settings"          # the item of [gtk] settings in theme.toml


def key(ver: str) -> str:
    return f"apps/{ver}"


def _users_own_css(pc, dest: Path) -> bool:
    if pc.ledger.get(f"block:{dest}#{pc.profile.id}"):
        return True
    if dest.is_symlink() or not dest.is_file():
        return False
    return bool(dest.read_text(errors="replace").strip())


def _settings_ini(path: Path | None) -> dict[str, str]:
    if not path:
        return {}
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    try:
        cp.read(path)
    except configparser.Error as e:
        raise ManifestError(f"{path}: {e}") from None
    return dict(cp["Settings"]) if cp.has_section("Settings") else {}


def _no_theme_key(profile):
    if "theme" in profile.section("gtk"):
        raise ManifestError(f"[gtk] theme = {profile.section('gtk')['theme']!r} moved: put "
                            f"{THEME_KEY}={profile.section('gtk')['theme']} in gtk-3.0/settings.ini")


def theme_name(profile) -> tuple[str | None, str]:
    """The GTK 3 theme the profile uses, and the item that sets it."""
    _no_theme_key(profile)
    inline = profile.section("gtk").get("settings", {})
    if THEME_KEY in inline:
        return str(inline[THEME_KEY]), SETTINGS
    name = _settings_ini(profile.file("gtk-3.0/settings.ini")).get(THEME_KEY)
    return (name, key("gtk-3.0")) if name else (None, "")


def items(profile) -> list[Item]:
    out = []
    sec = profile.section("gtk")
    theme, owner = theme_name(profile)
    for ver in VERSIONS:
        files = profile.files(ver)
        if not files:
            continue
        desc = file_summary(profile.file(f"{ver}/gtk.css")) or \
            f"Custom CSS for {TITLES[ver]}" + (", plus settings.ini" if "settings.ini" in files else "")
        base = f" · on {theme}" if theme and owner == key(ver) else ""
        out.append(Item(key(ver), TITLES[ver], desc, f"{ver}/ ({', '.join(files)}){base}",
                        (Switch("file", ver),)))
    if sec.get("settings"):
        out.append(Item(SETTINGS, "GTK settings",
                        ", ".join(f"{k} = {v}" for k, v in sec["settings"].items()),
                        "[gtk.settings] in theme.toml", (Switch("key", "gtk.settings"),)))
    return out


def plan(pc) -> list:
    sec = pc.profile.section("gtk")
    mode = sec.get("mode", "auto")
    if mode not in ("auto", "link", "block"):
        raise ManifestError(f"[gtk] mode must be auto, link or block (not {mode!r})")
    ops = []
    for ver in VERSIONS:
        effects = ("frames",) if ver == "gtk-4.0" else ()
        target = pc.paths.config_home / ver
        settings = dict(sec.get("settings", {}))
        own = key(ver)
        for rel, src in pc.profile.files(ver).items():
            dest = target / rel
            if rel == "settings.ini":
                settings = {**_settings_ini(src), **settings}
            elif rel == "gtk.css" and (mode == "block" or (mode == "auto" and _users_own_css(pc, dest))):
                ops += tag([BlockOp(dest, pc.profile.id, src.read_text(), style="css",
                                    position="top", effects=effects)], own)
            else:
                ops += tag([LinkOp(src, dest, effects=effects)], own)
        for k, value in settings.items():
            op = KeyfileOp(target / "settings.ini", "Settings", k, str(value).lower()
                           if isinstance(value, bool) else value)
            ops += tag([op], SETTINGS if k in sec.get("settings", {}) else own)
    theme, owner = theme_name(pc.profile)
    if theme:
        # GNOME reads its own setting, not settings.ini: set it from the same line
        ops += tag([interface_key("gtk-theme", gstr(theme), effects=("frames",))], owner)
    return ops
