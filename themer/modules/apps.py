"""apps: how apps look, in one area of three groups.

  Every app        GTK 3 and GTK 4 (gtk.py, from gtk-3.0/ and gtk-4.0/); Qt (qt/); app folders
                   that say every-app (vertical tabs)
  Sandboxed apps   Flatpak apps can see the theme (flatpak.py); how far it reaches
                   snap apps (a check: there's nothing to set for snaps)
  Single apps      one folder per app, apps/<name>/; ones from your overlay are listed
                   as added by you

An app folder (apps/<name>/, and qt/ for every Qt app) holds any of:

    app.toml        name = "Ptyxis"
                    description = "…"
                    id = ["org.gnome.Ptyxis"]   its launcher's name, without .desktop
                    every-app = true            instead of an id: it's for all of them, listed there
    dconf.ini       its settings, in `dconf dump` format ({placeholders} allowed)
    env.conf        session environment variables, environment.d format (read at login)
    config/**       files for ~/.config, put where each installed copy reads them:
                      installed with the system   ~/.config/…                    linked
                      a Flatpak                   ~/.var/app/<id>/config/…       copied
                      a snap                      ~/snap/<name>/current/.config/… copied
                    (sandboxes can't follow a link into the profile, so those get copies;
                    a snap gets them once it has been run, when snapd has made that folder)
    home/**         files for elsewhere in your home folder, linked at the same path
    apply, remove, check    its script (scripts.py), run after its files and settings

The id is found whether the app came with the system, as a Flatpak (the same id)
or as a snap (the snap's name, or its launcher's). An app with an id that isn't
installed here changes nothing until it is; the next apply then sets it up. An
app folder without an id is set up as if installed with the system.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from themer.core.config import module_enabled
from themer.core.errors import ManifestError
from themer.manifest.loader import read_toml
from themer.manifest.toggles import Switch
from themer.modules import flatpak, gtk
from themer.modules.base import Finding, Item, Module, Status
from themer.modules.common import file_summary, tag
from themer.modules.dconf import key_ops, read_ini
from themer.modules.launchers import MARK, app_dirs, read_entry
from themer.modules.scripts import script_ops, script_parts, script_source
from themer.ops.copy import CopyOp
from themer.ops.link import LinkOp

AREA = "apps"
SANDBOXED, SINGLE, ADDED = "sandboxed", "single", "added"
QT = "qt"
SNAP = "apps/snap"
RESERVED = {"gtk-3.0", "gtk-4.0", "gtk-settings", QT, "flatpak", "snap"}     # keys of the other parts
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
APP_KEYS = {"name": str, "description": str, "id": (str, list), "every-app": bool}
SNAP_LAUNCHERS = Path("/var/lib/snapd/desktop/applications")
SNAP_THEMES = Path("/snap/gtk-common-themes/current/share")


# --- app folders ---------------------------------------------------------------
@dataclass
class AppFolder:
    name: str              # the folder's name: "ptyxis"
    rel: str               # "apps/ptyxis", or "qt"
    title: str
    description: str
    ids: list[str]
    added: bool            # only in the person's overlay
    every: bool = False    # for every app, not one

    @property
    def key(self) -> str:
        return f"{AREA}/{self.name}"


def _read_app_toml(path: Path | None) -> dict:
    if not path:
        return {}
    data = read_toml(path)
    for k, v in data.items():
        if k not in APP_KEYS:
            raise ManifestError(f"{path}: unknown key {k!r} (an app.toml has name, description, id, every-app)")
        if not isinstance(v, APP_KEYS[k]):
            raise ManifestError(f"{path}: {k} has the wrong type")
    ids = data.get("id", [])
    ids = [ids] if isinstance(ids, str) else ids
    if not all(isinstance(i, str) and i for i in ids):
        raise ManifestError(f"{path}: id is a launcher name or a list of them")
    if ids and data.get("every-app"):
        raise ManifestError(f"{path}: every-app is for a folder that isn't about one app, so it has no id")
    data["id"] = [i.removesuffix(".desktop") for i in ids]
    return data


def _folder(profile, paths, rel: str, name: str, title: str) -> AppFolder:
    meta = _read_app_toml(profile.file(f"{rel}/app.toml"))
    overlay = str(paths.overlay(profile.id)) + "/"
    added = all(str(p).startswith(overlay) for p in profile.providers(rel))
    desc = meta.get("description") or next(
        (s for f in ("dconf.ini", "env.conf", "apply") if (s := file_summary(profile.file(f"{rel}/{f}")))),
        f"Settings for {meta.get('name', title)}")
    return AppFolder(name, rel, meta.get("name", title), desc, meta["id"] if "id" in meta else [], added,
                     meta.get("every-app", False))


def _has_parts(profile, rel: str) -> bool:
    return any(profile.file(f"{rel}/{p}") for p in ("dconf.ini", "env.conf", "apply")) or \
        bool(profile.files(f"{rel}/config") or profile.files(f"{rel}/home"))


def qt_folder(profile, paths) -> AppFolder | None:
    return _folder(profile, paths, QT, QT, "Qt apps") if _has_parts(profile, QT) else None


def app_folders(profile, paths) -> list[AppFolder]:
    """apps/<name>/ folders: the profile's first, then the ones added in the overlay."""
    out = []
    for name in profile.dirs("apps"):
        if name in RESERVED or not NAME_RE.match(name):
            raise ManifestError(f"apps/{name}: an app folder can't be called that "
                                f"({', '.join(sorted(RESERVED))} are taken; letters, digits, . _ -)")
        rel = f"apps/{name}"
        if _has_parts(profile, rel) or profile.file(f"{rel}/app.toml"):
            out.append(_folder(profile, paths, rel, name, name))
    return sorted(out, key=lambda a: a.added)


def parts_summary(profile, app: AppFolder) -> str:
    out = []
    ini = profile.file(f"{app.rel}/dconf.ini")
    if ini:
        n = len(read_ini(ini))
        out.append(f"settings ({n} key{'s' if n != 1 else ''})")
    files = profile.files(f"{app.rel}/config")
    if files:
        out.append(f"{len(files)} config file{'s' if len(files) != 1 else ''}")
    files = profile.files(f"{app.rel}/home")
    if files:
        out.append(f"{len(files)} file{'s' if len(files) != 1 else ''} in your home folder")
    if profile.file(f"{app.rel}/env.conf"):
        out.append("environment")
    script = script_source(script_parts(profile, app.rel))
    if script:
        out.append(script)
    return ", ".join(out)


# --- installed copies ------------------------------------------------------------
@dataclass(frozen=True)
class Copy:
    kind: str              # "system" / "flatpak" / "snap"
    id: str                # launcher id / Flatpak app id / snap name

    def label(self) -> str:
        return {"system": f"installed with the system ({self.id})", "flatpak": f"a Flatpak ({self.id})",
                "snap": f"a snap ({self.id})"}[self.kind]


def _kind(folder: Path) -> str:
    s = str(folder)
    if "/flatpak/exports/" in s:
        return "flatpak"
    if s.startswith(str(SNAP_LAUNCHERS)):
        return "snap"
    return "system"


def copies(ids: list[str], paths) -> list[Copy]:
    """Every installed copy of an app, from the launchers on this machine."""
    found = []
    for d in app_dirs(paths):
        if not d.is_dir():
            continue
        kind = _kind(d)
        for i in ids:
            if kind == "snap":
                for f in sorted(d.glob("*_*.desktop")):
                    snap, _, launcher = f.stem.partition("_")
                    if i in (snap, launcher, f.stem):
                        found.append(Copy("snap", snap))
                continue
            f = d / f"{i}.desktop"
            if f.is_file() and not (kind == "system" and MARK in (read_entry(f) or {})):
                found.append(Copy(kind, i))
    return list(dict.fromkeys(found))


def config_home(copy: Copy, paths) -> Path | None:
    """Where that copy of the app reads ~/.config from (None: a snap that never ran)."""
    if copy.kind == "flatpak":
        return paths.home / ".var" / "app" / copy.id / "config"
    if copy.kind == "snap":
        current = paths.home / "snap" / copy.id / "current"
        return current / ".config" if current.is_dir() else None
    return paths.config_home


# --- snaps: a check ----------------------------------------------------------------
def snap_apps() -> list[str]:
    """Confined snaps that have a launcher (classic ones see everything)."""
    if not SNAP_LAUNCHERS.is_dir():
        return []
    names = sorted({f.stem.split("_", 1)[0] for f in SNAP_LAUNCHERS.glob("*_*.desktop")})
    out = []
    for n in names:
        meta = Path("/snap") / n / "current" / "meta" / "snap.yaml"
        try:
            if re.search(r"(?m)^confinement:\s*classic", meta.read_text(errors="replace")):
                continue
        except OSError:
            pass
        out.append(n)
    return out


def snap_status(profile) -> Status:
    snaps = snap_apps()
    notes = [f"{len(snaps)} snap app{'s' if len(snaps) != 1 else ''}: {', '.join(snaps[:8])}"
             + ("…" if len(snaps) > 8 else "")]
    theme, _ = gtk.theme_name(profile)
    if theme:
        if (SNAP_THEMES / "themes" / theme).is_dir():
            notes.append(f"GTK 3 theme {theme}: it's in the gtk-common-themes snap, so snap apps use it too")
        else:
            notes.append(f"! GTK 3 theme {theme}: not in the gtk-common-themes snap, so snap apps can't use it")
    icons = profile.section("icons")
    for what, name, effect in (("Icon theme", icons.get("theme"), "show other icons inside their windows"),
                               ("Cursor", icons.get("cursor"), "may show another cursor over their windows")):
        if not name:
            continue
        if (SNAP_THEMES / "icons" / name).is_dir():
            notes.append(f"{what} {name}: it's in the gtk-common-themes snap, so snap apps use it too")
        else:
            notes.append(f"! {what} {name}: snaps can't read ~/.local/share/icons or ~/.icons, so snap apps "
                         f"{effect}")
    if any(n.startswith("! Icon") for n in notes):
        notes.append("Their launchers in the dock and app grid still get the theme's icons: GNOME Shell draws those")
    warned = any(n.startswith("!") for n in notes)
    return Status("partly reaches them" if warned else "the theme reaches them", notes)


# --- the module ------------------------------------------------------------------------
def part_on(pc, name: str) -> bool:
    """A part switched off in themer's config or the profile's [modules] (gtk, flatpak, qt)."""
    return module_enabled(pc.config, name) and pc.profile.section("modules").get(name) is not False


class Apps(Module):
    name = AREA
    title = "Apps"
    summary = "How apps look: every app, sandboxed apps, and single apps"
    groups = {"": "Every app", SANDBOXED: "Sandboxed apps", SINGLE: "Single apps",
              ADDED: "Added by you · in your overlay"}

    def items(self, profile, paths):
        out = gtk.items(profile)
        qt = qt_folder(profile, paths)
        if qt:
            out.append(Item(f"{AREA}/{QT}", "Qt apps", qt.description, f"qt/ · {parts_summary(profile, qt)}",
                            (Switch("file", QT),)))
        folders = app_folders(profile, paths)
        out += [self._folder_item(profile, paths, a) for a in folders if a.every and not a.added]
        out += flatpak.items(profile, SANDBOXED)
        if snap_apps():
            out.append(Item(SNAP, "Snap apps", "How far the theme reaches apps installed as snaps. Snaps "
                            "have nothing themer can set, so this only shows what they can see",
                            "the snaps installed here, and the gtk-common-themes snap", locked=True,
                            group=SANDBOXED, check=True))
        return out + [self._folder_item(profile, paths, a) for a in folders if a.added or not a.every]

    @staticmethod
    def _folder_item(profile, paths, app: AppFolder) -> Item:
        where = paths.show(profile.file(app.rel)) + "/" if app.added else f"{app.rel}/"
        return Item(app.key, app.title, app.description, f"{where} · {parts_summary(profile, app)}",
                    (Switch("file", app.rel),), group=ADDED if app.added else "" if app.every else SINGLE)

    def plan(self, pc):
        ops, scripts = [], []
        if part_on(pc, "gtk"):
            ops += gtk.plan(pc)
        qt = qt_folder(pc.profile, pc.paths)
        if qt and part_on(pc, QT):
            ops += self._folder_ops(pc, qt, "qt", scripts)
        if module_enabled(pc.config, "flatpak"):
            ops += flatpak.plan(pc)
        for app in app_folders(pc.profile, pc.paths):
            ops += self._folder_ops(pc, app, f"app-{app.name}", scripts)
        return ops + scripts         # scripts last: after every file and setting they might use

    def _folder_ops(self, pc, app: AppFolder, slug: str, scripts: list) -> list:
        found = copies(app.ids, pc.paths) if app.ids else [Copy("system", "")]
        if not found:
            return []
        ops = []
        ini = pc.profile.file(f"{app.rel}/dconf.ini")
        if ini:
            ops += key_ops(pc, ini, app.key)
        env = pc.profile.file(f"{app.rel}/env.conf")
        if env:
            dest = pc.paths.config_home / "environment.d" / f"60-themer-{slug}.conf"
            ops += tag([LinkOp(env, dest, effects=("env",))], app.key)
        files = pc.profile.files(f"{app.rel}/config")
        homes = []
        for c in found:
            base = config_home(c, pc.paths)
            if base is None:
                if files:
                    pc.notice(f"{app.title}: the {c.id} snap hasn't been opened yet, so it has no folder for "
                              "its settings; open it once, then apply again")
                continue
            if base in [b for b, _ in homes]:
                continue
            homes.append((base, c))
            for rel, src in files.items():
                op = LinkOp(src, base / rel) if c.kind == "system" else CopyOp(src, base / rel)
                ops += tag([op], app.key)
        ops += tag([LinkOp(src, pc.paths.home / rel)
                    for rel, src in pc.profile.files(f"{app.rel}/home").items()], app.key)
        env_vars = {"THEMER_APP": app.title,
                    "THEMER_APP_COPIES": " ".join(f"{c.kind}:{c.id}" if c.id else c.kind for c in found),
                    "THEMER_APP_CONFIG": ":".join(str(b) for b, _ in homes)}
        scripts += script_ops(pc, app.rel, slug, app.key, env_vars)
        return ops

    def status(self, pc, item, profile):
        if item.key == SNAP:
            return snap_status(profile)
        name = item.key.split("/", 1)[1]
        app = next((a for a in app_folders(profile, pc.paths) if a.name == name), None)
        if not app or not app.ids:
            return None
        found = copies(app.ids, pc.paths)
        if not found:
            return Status("not installed here", [f"Not installed here (looked for {', '.join(app.ids)}). "
                                                 "It's set up at the next apply after it's installed"])
        return Status(None, ["Found as " + ", ".join(c.label() for c in found)])

    def checks(self, pc):
        out = []
        if snap_apps():
            for note in snap_status(pc.profile).notes:
                if note.startswith("! "):
                    out.append(Finding(self.name, "info", "snap apps", note[2:]))
        return out
