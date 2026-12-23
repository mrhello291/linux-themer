"""Finding and loading profiles."""
from __future__ import annotations

import json
import os
import re
import tomllib
from pathlib import Path

from themer.core.errors import ManifestError
from themer.core.paths import Paths
from themer.manifest import schema
from themer.manifest.merge import merge
from themer.manifest.profile import Profile

MANIFEST = "theme.toml"
OVERLAY_MANIFEST = "overlay.toml"
LOCKFILE = "themer.lock"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
# item keys that were renamed: an overlay written before keeps meaning the same thing
RENAMED_KEYS = {
    "shell/theme": "shell",          # the one shell theme item became the area (one theme per folder)
    # GTK and Flatpak became parts of the Apps area
    "gtk": ("apps/gtk-3.0", "apps/gtk-4.0", "apps/gtk-settings"),
    "gtk/gtk-3.0": "apps/gtk-3.0", "gtk/gtk-4.0": "apps/gtk-4.0", "gtk/settings": "apps/gtk-settings",
    "flatpak": "apps/flatpak", "flatpak/access": "apps/flatpak",
    "desktop": "launchers",          # App launchers became Launchers
    "fontconfig": "fonts/rules",     # Font rendering became part of Fonts
    "wallpaper/picture": "wallpaper",   # the one wallpaper item became the area (one wallpaper per folder)
}
RENAMED_PREFIXES = {"desktop/": "launchers/", "fontconfig/": "fonts/rules/"}
RENAMED_MODULES = {"desktop": "launchers"}      # [modules] names


# switches that became picks: the [disable] key, and the [choose] picks it means now
SWITCHES_NOW_PICKS = {
    "icons/cursor": (("cursor", "yours"),),                     # the pointer off = leave yours alone
    "fonts/choices": tuple((f"fonts/{g}", "yours")               # all font settings off = leave yours
                           for g in ("interface", "document", "monospace", "titlebar", "size", "smoothing")),
}


def renamed_key(k: str) -> str | tuple:
    k = str(k)
    if k in RENAMED_KEYS:
        return RENAMED_KEYS[k]
    old = next((p for p in RENAMED_PREFIXES if k.startswith(p)), None)
    return RENAMED_PREFIXES[old] + k[len(old):] if old else k


def renamed(keys) -> list[str]:
    out = []
    for k in keys:
        new = renamed_key(k)
        out += [new] if isinstance(new, str) else list(new)
    return out


def search_path(paths: Paths, config: dict) -> list[Path]:
    """Folders that contain profiles, highest priority first."""
    out = []
    env = os.environ.get("THEMER_PROFILE_PATH", "")
    out += [Path(p) for p in env.split(":") if p]
    out += [paths.expand(p) for p in config.get("profile_paths", [])]
    out.append(paths.profiles)
    seen, uniq = set(), []
    for p in out:
        if str(p) not in seen:
            seen.add(str(p))
            uniq.append(p)
    return uniq


def available(paths: Paths, config: dict) -> dict[str, Path]:
    """{profile id: folder} for every profile on the search path (first one wins)."""
    found: dict[str, Path] = {}
    for base in search_path(paths, config):
        if not base.is_dir():
            continue
        for d in sorted(base.iterdir()):
            if (d / MANIFEST).is_file() and d.name not in found:
                found[d.name] = d
    return found


def locate(ref: str, paths: Paths, config: dict) -> Path:
    p = Path(ref).expanduser()
    if (p / MANIFEST).is_file():
        return p.resolve()
    profiles = available(paths, config)
    if ref in profiles:
        return profiles[ref].resolve()
    names = ", ".join(sorted(profiles)) or "none found"
    raise ManifestError(f"no profile {ref!r} (available: {names})")


def read_toml(path: Path) -> dict:
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ManifestError(f"{path}: {e}") from None


def read_lock(folder: Path) -> dict:
    f = folder / LOCKFILE
    if not f.is_file():
        return {}
    try:
        return json.loads(f.read_text())
    except ValueError as e:
        raise ManifestError(f"{f}: {e}") from None


def load(ref: str, paths: Paths, config: dict, with_overlay: bool = True) -> Profile:
    root = locate(ref, paths, config)
    manifest, layers, lock = _load_chain(root, paths, config, [])
    pid = manifest.get("theme", {}).get("id", root.name)
    if not ID_RE.match(pid):
        raise ManifestError(f"{root}: profile id {pid!r} must be lowercase letters, digits, . _ -")
    disabled: list[str] = []
    added: list[str] = []
    resolve: dict[str, str] = {}
    chosen: dict[str, str] = {}
    order: dict[str, list[str]] = {}
    prefer: dict[str, str] = {}
    added_packs: list[str] = []
    if with_overlay:
        ov = paths.overlay(pid)
        if ov.is_dir():
            layers.append(ov)
            if (ov / OVERLAY_MANIFEST).is_file():
                top = read_toml(ov / OVERLAY_MANIFEST)
                top.pop("theme", None)
                schema.validate(top, ov / OVERLAY_MANIFEST, overlay=True)
                disabled = renamed(top.pop("disable", {}).get("items", []))
                added = [str(u) for u in top.pop("add", {}).get("extensions", [])]
                resolve = {str(k): str(v) for k, v in top.pop("resolve", {}).items()}
                chosen = {str(k): str(v) for k, v in top.pop("choose", {}).items()}
                order = {str(k): [str(n) for n in v] for k, v in top.pop("order", {}).items()}
                prefer = {str(k): str(v) for k, v in top.pop("prefer", {}).items()}
                for k in [k for k in disabled if k in SWITCHES_NOW_PICKS]:
                    disabled.remove(k)
                    for group, value in SWITCHES_NOW_PICKS[k]:
                        chosen.setdefault(group, value)
                had = {p.get("name") for p in manifest.get("icons", {}).get("pack", [])}
                added_packs = [p["name"] for p in top.get("icons", {}).get("pack", [])
                               if p.get("name") and p["name"] not in had and not p.get("remove")]
                manifest = merge(manifest, top)
    mods = manifest.get("modules")
    if mods:
        if "fontconfig" in mods:
            raise ManifestError(f"{root}: [modules] fontconfig: the rules are part of Fonts now "
                                "(switch off fonts/rules in `themer ui`, or [modules] fonts)")
        manifest = {**manifest, "modules": {RENAMED_MODULES.get(k, k): v for k, v in mods.items()}}
    manifest = add_folder_extensions(manifest, layers)
    added = list(dict.fromkeys(added))
    if added:
        manifest = add_extensions(manifest, added)
    return Profile(id=pid, root=root, manifest=manifest, layers=layers, lock=lock,
                   disabled=tuple(dict.fromkeys(disabled)), added=tuple(added), resolve=resolve,
                   chosen=chosen, order=order, prefer=prefer, added_packs=tuple(added_packs))


def add_folder_extensions(manifest: dict, layers: list[Path]) -> dict:
    """An extensions/<uuid>/ folder (with a metadata.json) in any layer is part of the profile, as if
    theme.toml listed it: dropping one in is enough. An [[extension]] for it still sets it up
    (enable = false, settings, a description)."""
    exts = list(manifest.get("extension", []))
    have = {e.get("uuid") for e in exts}
    for layer in layers:
        base = layer / "extensions"
        if not base.is_dir():
            continue
        for p in sorted(base.iterdir()):
            if p.is_dir() and (p / "metadata.json").is_file() and p.name not in have:
                have.add(p.name)
                exts.append({"uuid": p.name})
    return {**manifest, "extension": exts} if exts else manifest


def add_extensions(manifest: dict, uuids: list[str]) -> dict:
    """[add] extensions → [[extension]] tables that only switch on what's installed."""
    exts = list(manifest.get("extension", []))
    have = {e.get("uuid") for e in exts}
    exts += [{"uuid": u, "source": "installed", "added": True} for u in uuids if u not in have]
    return {**manifest, "extension": exts}


def _base(root: Path, parent: str, paths: Paths, config: dict) -> Path:
    """The folder of a profile that root extends: the one next to it, or on the search path."""
    if (root.parent / parent / MANIFEST).is_file():
        return (root.parent / parent).resolve()
    try:
        return locate(parent, paths, config)
    except ManifestError:
        raise ManifestError(f"{root.name} builds on the profile {parent!r}, which isn't here: get that one too "
                            f"(`themer add <its git URL>`), or put it next to {root.name}") from None


def _load_chain(root: Path, paths: Paths, config: dict, stack: list[str]):
    if str(root) in stack:
        raise ManifestError("profiles extend each other in a loop: " + " → ".join(stack + [str(root)]))
    data = read_toml(root / MANIFEST)
    schema.validate(data, root / MANIFEST)
    manifest, layers, lock = {}, [], {}
    for parent in data.get("theme", {}).get("extends", []):
        base_root = _base(root, parent, paths, config)
        m, l, k = _load_chain(base_root, paths, config, stack + [str(root)])
        base_theme = m.pop("theme", {})
        manifest = merge(manifest, m)
        manifest.setdefault("_bases", []).append(base_theme.get("id", base_root.name))
        layers += [x for x in l if x not in layers]
        lock = merge(lock, k)
    manifest = merge(manifest, data)
    layers.append(root)
    lock = merge(lock, read_lock(root))
    return manifest, layers, lock
