"""The shortcuts already in use on this desktop: GNOME's, your own, and other extensions'.

Read through GSettings in one go (about 230 keys in a tenth of a second), so distribution
defaults count too.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from themer.platform import accelerators

MEDIA = "org.gnome.settings-daemon.plugins.media-keys"
SCHEMAS = ("org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings", "org.gnome.mutter.keybindings",
           "org.gnome.mutter.wayland.keybindings", MEDIA)
MODES = Path("/usr/share/gnome-shell/modes")


@dataclass(frozen=True)
class Binding:
    key: str           # its dconf key
    accel: str         # '<Super>e'
    what: str          # "Power Off"
    whose: str = ""    # "your own shortcut", "Clipboard Indicator"; "" for GNOME's

    def __str__(self) -> str:
        return f'"{self.what}" ({self.whose or "GNOME"})'


def words(summary: str | None, key: str) -> str:
    """"Keybinding to toggle the quick settings menu" → "Toggle the quick settings menu"."""
    text = re.sub(r"^(Keybinding|Keyboard shortcut|Shortcut|Binding) (to|for) ", "", (summary or "").strip(), flags=re.I)
    text = text or key.replace("-", " ")
    return text[:1].upper() + text[1:]


def session_extensions() -> list[str]:
    """Extensions the session switches on by itself (Ubuntu's), which enabled-extensions doesn't list."""
    mode = os.environ.get("GNOME_SHELL_SESSION_MODE") or \
        ("ubuntu" if "ubuntu" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":") else "")
    try:
        return list(json.loads((MODES / f"{mode}.json").read_text()).get("enabledExtensions", [])) if mode else []
    except (OSError, ValueError):
        return []


def used(extensions: dict[str, tuple[str, Path]]) -> list[Binding]:
    """Every shortcut in use. extensions: {uuid: (name, folder)} of the ones switched on."""
    from gi.repository import Gio
    source = Gio.SettingsSchemaSource.get_default()
    out: list[Binding] = []
    for schema_id in SCHEMAS:
        schema = source.lookup(schema_id, True) if source else None
        if schema:
            out += _lists(Gio, schema, "")
    media = source.lookup(MEDIA, True) if source else None
    own = source.lookup(f"{MEDIA}.custom-keybinding", True) if source else None
    if media and own:
        for path in Gio.Settings.new_full(media, None, None).get_strv("custom-keybindings"):
            s = Gio.Settings.new_full(own, None, path)
            if s.get_string("binding"):
                out.append(Binding(f"{path}binding", s.get_string("binding"),
                                   s.get_string("name") or s.get_string("command"), "your own shortcut"))
    for name, folder in extensions.values():
        try:
            schema_id = json.loads((folder / "metadata.json").read_text()).get("settings-schema")
            compiled = folder / "schemas" / "gschemas.compiled"
            src = Gio.SettingsSchemaSource.new_from_directory(str(folder / "schemas"), source, False) \
                if compiled.exists() else source
            schema = src.lookup(schema_id, True) if schema_id and src else None
        except Exception:                       # one broken extension mustn't hide the rest
            continue
        if schema and schema.get_path():
            out += _lists(Gio, schema, name)
    return out


def _lists(Gio, schema, whose: str) -> list[Binding]:
    settings, out = Gio.Settings.new_full(schema, None, None), []
    for name in schema.list_keys():
        key = schema.get_key(name)
        if key.get_value_type().dup_string() != "as":
            continue
        for accel in settings.get_strv(name):
            if looks_like_one(accel):
                out.append(Binding(schema.get_path() + name, accel, words(key.get_summary(), name), whose))
    return out


def looks_like_one(text: str) -> bool:
    """A string list may hold anything (app names …): only ones with a modifier or a key that
    can stand alone count."""
    parts = accelerators.split(text)
    return bool(parts and (parts[0] or accelerators.ALONE.match(parts[1])))
