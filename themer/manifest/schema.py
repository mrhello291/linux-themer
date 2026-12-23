"""What theme.toml may contain. Unknown sections or keys are errors, so a typo
can't silently do nothing. The reference for authors is docs/profile-format.md.
"""
from __future__ import annotations

from pathlib import Path

from themer.core.errors import ManifestError

ANY = object()

# section -> {key: type}; a type of dict/list/str/bool/int, or ANY.
# Sections typed `list` are TOML arrays of tables ([[font]], [[extension]]).
SECTIONS: dict[str, dict | type] = {
    "theme": {"name": str, "id": str, "version": str, "description": str, "authors": list,
              "license": str, "homepage": str, "gnome-shell": list, "extends": list},
    "requires": {"gtk-themes": list, "icon-themes": list, "cursor-themes": list,
                 "commands": list, "fonts": list, "packages": list,
                 "settings": dict},   # settings the look depends on: {dconf key: why}
    "shell": {"default": str},   # shell/<Name>/ are the themes; default = the one used until you pick
    "gtk": {"theme": str, "mode": str, "settings": dict},   # theme: moved to gtk-3.0/settings.ini (an error says so)
    "icons": {"theme": str, "inherits": list, "pack": list, "cursor": str, "cursor-size": int,
              "prefer": dict},       # prefer: {icon name: pack} exceptions to "the first that has it wins"
    # a role: one font ("Mona Sans 10.5") or a list of options, the first the default;
    # document/titlebar may say "interface". hinting/antialiasing: the older form of smoothing
    "fonts": {"interface": ANY, "document": ANY, "monospace": ANY, "titlebar": ANY, "scaling": ANY,
              "smoothing": str, "fallbacks": list, "every-app": bool, "hinting": str, "antialiasing": str},
    "font": list,
    "extension": list,
    "widget": list,
    "conflicts": {"disable-extensions": list},
    "settings": dict,
    "dconf": {"dict": dict, "list-add": dict, "list-remove": dict},
    "env": dict,
    "launchers": {"fix-icons": bool, "hide": list, "dock": list},
    "flatpak": {"enable": ANY, "expose": list, "env": dict},
    # wallpapers/<Name>/ are the wallpapers; default = the one used until you pick; in-settings: list them
    # in GNOME Settings. file/dark: the older single-wallpaper form (an error says how to move it)
    "wallpaper": {"default": str, "options": str, "in-settings": bool, "file": str, "dark": str},
    # sounds/<Name>/ are the sound sets; default = the set for everything else; an event's key = its
    # default ("<set>" or "<set>/<variant>"), the events in themer/modules/sounds.py
    "sounds": {"default": str, "alert": str, "notification": str, "volume": str, "screenshot": str,
               "login": str, "drive": str, "charger": str, "battery": str, "done": str, "warning": str},
    "scripts": {"enable": bool},     # false: never run this profile's scripts (scripts/<name>/, apps' own)
    "modules": dict,
    "descriptions": dict,     # item key → one line shown by `themer show` / `themer ui`
    "disable": {"items": list},   # overlay.toml only: items the user switched off
    "add": {"extensions": list},  # overlay.toml only: installed extensions the user added
    "resolve": dict,              # overlay.toml only: {uuid: choice} answers to extension conflicts
    "choose": dict,               # overlay.toml only: {group: name}, the one picked where one of several is used
    "order": dict,                # overlay.toml only: {area: [names]}, your order (icon packs, first first)
    "prefer": dict,               # overlay.toml only: {icon name: pack}, an icon from a pack that wouldn't win
    "shortcuts": dict,            # overlay.toml only: {"<uuid>/<key>": "<Super>p"}, a shortcut's keys
    "cities": dict,               # overlay.toml only: {name: [latitude, longitude]}, the weather's, in order
}

OVERLAY_ONLY = ("disable", "add", "resolve", "choose", "order", "prefer", "shortcuts", "cities")
RENAMED_SECTIONS = {"hooks": "scripts",          # hooks/ became scripts/<name>/
                    "desktop-entries": "launchers"}
RESOLVE_CHOICES = ("mine", "profile", "off", "keep")

ITEM_KEYS = {
    "font": {"family": str, "source": ANY, "sha256": ANY, "files": list, "strip": int, "remove": bool,
             "description": str, "roles": list},
    "extension": {"uuid": str, "source": str, "version": ANY, "enable": bool, "build": str,
                  "subdir": str, "prefer": str, "remove": bool, "description": str},
    # something on the desktop: the extension that draws it, its on/off key, its key for a list of cities
    "widget": {"name": str, "extension": str, "key": str, "cities": str, "description": str, "remove": bool},
    "icons.pack": {"name": str, "source": str, "sha256": str, "strip": int, "steps": list,
                   "kind": str, "remove": bool, "description": str, "variants": list},
}


def _type_name(t) -> str:
    return "anything" if t is ANY else t.__name__


def _check_keys(where: str, data: dict, spec: dict, file: Path) -> None:
    for k, v in data.items():
        if k not in spec:
            raise ManifestError(f"{file}: unknown key {k!r} in [{where}] "
                                f"(known: {', '.join(sorted(spec))})")
        t = spec[k]
        if t is not ANY and not isinstance(v, t):
            raise ManifestError(f"{file}: [{where}] {k} should be a {_type_name(t)}")


def validate(data: dict, file: Path, overlay: bool = False) -> None:
    for section, value in data.items():
        if section.startswith("_"):
            continue
        if section in OVERLAY_ONLY and not overlay:
            raise ManifestError(f"{file}: [{section}] belongs in your overlay.toml, not in a profile")
        if section == "resolve":
            for uuid, choice in value.items():
                if choice not in RESOLVE_CHOICES:
                    raise ManifestError(f"{file}: [resolve] {uuid} = {choice!r}: choose one of "
                                        f"{', '.join(RESOLVE_CHOICES)}")
        if section == "choose":
            for area, picked in value.items():
                if not isinstance(picked, str):
                    raise ManifestError(f"{file}: [choose] {area} should be a name in quotes")
        if section == "order":
            for area, names in value.items():
                if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
                    raise ManifestError(f"{file}: [order] {area} should be a list of names in quotes")
        if section == "prefer":
            for icon, pack in value.items():
                if not isinstance(pack, str):
                    raise ManifestError(f"{file}: [prefer] {icon} should be a pack's name in quotes")
        if section == "shortcuts":
            for name, keys in value.items():
                if not isinstance(keys, str) or not keys:
                    raise ManifestError(f"{file}: [shortcuts] {name} should be keys in quotes, like \"<Super>p\" "
                                        "([disable] switches one off)")
        spec = SECTIONS.get(section)
        if section in RENAMED_SECTIONS:
            raise ManifestError(f"{file}: [{section}] is now [{RENAMED_SECTIONS[section]}]")
        if spec is None:
            raise ManifestError(f"{file}: unknown section [{section}] "
                                f"(known: {', '.join(sorted(SECTIONS))})")
        if spec is dict:
            if not isinstance(value, dict):
                raise ManifestError(f"{file}: [{section}] should be a table")
        elif spec is list:
            if not isinstance(value, list) or not all(isinstance(i, dict) for i in value):
                raise ManifestError(f"{file}: {section} should be written as [[{section}]] tables")
            for item in value:
                _check_keys(f"[{section}]", item, ITEM_KEYS[section], file)
        else:
            if not isinstance(value, dict):
                raise ManifestError(f"{file}: [{section}] should be a table")
            _check_keys(section, value, spec, file)
    if "icons" in data:
        for item in data["icons"].get("pack", []):
            _check_keys("[icons.pack]", item, ITEM_KEYS["icons.pack"], file)
    if not overlay:
        theme = data.get("theme")
        if not theme or "name" not in theme:
            raise ManifestError(f"{file}: [theme] needs at least a name")
