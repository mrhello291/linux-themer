"""launchers: the profile's own launchers, ones that start at login, ones hidden from the
app grid, the dock's pinned apps, and the theme's icon for launchers that hard-code one.

    [launchers]
    fix-icons = true                    # launchers with a fixed image path get the theme's icon
    hide = ["fortune", "snap-store_snap-store"]      # hidden from the app grid (by launcher name)
    dock = ["org.gnome.Nautilus", "firefox_firefox", "org.gnome.Ptyxis"]   # pinned, in this order

    launchers/<name>.desktop            your own launchers → ~/.local/share/applications
    launchers/autostart/<name>.desktop  started when you log in → ~/.config/autostart

A launcher of the profile's own may say {profile} in a path (Exec={profile}/bin/notes):
that's the folder it's in, so it can start a script shipped next to it.

Hiding and the icon fix never touch a system launcher: it gets a copy in
~/.local/share/applications (marked X-Themer-Shadow=true) that wins over it, and
removing the profile deletes the copy. Your own launchers there get the one key
changed instead (and restored later). A launcher both hidden and fixed is only hidden.
"""
from __future__ import annotations

import configparser
import os
import re
import shlex
from pathlib import Path

from themer.core.errors import ManifestError
from themer.manifest.toggles import Switch
from themer.modules.base import Item, Module, Status
from themer.modules.common import file_summary, fingerprint, tag
from themer.ops.dconf import DconfKeyOp
from themer.ops.generated import GeneratedOp
from themer.ops.keyfile import KeyfileOp
from themer.ops.link import LinkOp
from themer.platform import gvariant as gv

AREA = "launchers"
MARK = "X-Themer-Shadow"
FIX_KEY, DOCK_KEY = f"{AREA}/fix-icons", f"{AREA}/dock"
FOLDER, AUTOSTART = "launchers", "autostart"
FAVORITES = "/org/gnome/shell/favorite-apps"


def app_dirs(paths) -> list[Path]:
    """Every folder launchers are installed in: yours, the system's, Flatpak's and snapd's."""
    data_dirs = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
    dirs = [paths.applications] + [Path(d) / "applications" for d in data_dirs if d]
    dirs += [Path("/var/lib/flatpak/exports/share/applications"),
             paths.data_home / "flatpak/exports/share/applications",
             Path("/var/lib/snapd/desktop/applications")]
    seen, out = set(), []
    for d in dirs:
        if str(d) not in seen:
            seen.add(str(d))
            out.append(d)
    return out


def read_entry(path: Path) -> dict | None:
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    try:
        cp.read(path, encoding="utf-8")
        return dict(cp["Desktop Entry"])
    except (configparser.Error, KeyError, UnicodeDecodeError):
        return None


def desktop_id(name: str) -> str:
    """"fortune" or "fortune.desktop" → "fortune.desktop"."""
    name = str(name).strip()
    return name if name.endswith(".desktop") else f"{name}.desktop"


def find(paths, did: str, skip_ours: bool = True) -> Path | None:
    """The launcher that's in effect for a desktop id: the first folder that has it
    (yours first). With skip_ours, themer's own copies don't count."""
    for d in app_dirs(paths):
        p = d / did
        if p.is_file():
            entry = read_entry(p)
            if entry is None or (skip_ours and d == paths.applications and MARK in entry):
                continue
            return p
    return None


def guesses(did: str, entry: dict, icon: str) -> list[str]:
    base = did[:-8]
    out = [base]
    if "_" in base:  # snap ids: firefox_firefox
        out += [base.split("_", 1)[1], base.split("_", 1)[0]]
    if icon.startswith("/"):
        out.append(os.path.splitext(os.path.basename(icon))[0])
    wm = entry.get("StartupWMClass")
    if wm:
        out += [wm, wm.lower()]
    try:
        exe = shlex.split(entry.get("Exec") or "")
    except ValueError:
        exe = (entry.get("Exec") or "").split()
    if exe:
        out.append(os.path.basename(exe[0]))
    return list(dict.fromkeys(n for n in out if n))


def original(pc, path: Path, key: str, value: str) -> str:
    """The user's launcher's key from before themer changed it.

    Once themer has set Icon=arduino, the file no longer shows the fixed image
    path that made it a candidate; deciding from the file alone would plan
    nothing, and the next apply would undo the change (and the one after redo it)."""
    ledger = getattr(pc, "ledger", None)
    prev = ledger.get(KeyfileOp(path, "Desktop Entry", key, "").id) if ledger else None
    if prev and prev["spec"]["value"] == value:
        return (prev["state"].get("baseline") or "").strip()
    return value


def own(profile, autostart: bool = False) -> dict[str, Path]:
    """{name.desktop: file} of the profile's own launchers (or the ones that start at login)."""
    sub = f"{FOLDER}/{AUTOSTART}" if autostart else FOLDER
    return {rel: p for rel, p in profile.files(sub, "*.desktop", recursive=autostart).items()
            if "/" not in rel}


def own_ids(profile) -> set[str]:
    return set(own(profile))


def _layer_of(path: Path, rel: str) -> Path:
    return Path(str(path)[: -len(rel)].rstrip("/"))


def hidden_ids(profile) -> list[str]:
    return list(dict.fromkeys(desktop_id(n) for n in profile.section("launchers").get("hide", [])))


def dock_ids(profile) -> list[str]:
    return list(dict.fromkeys(desktop_id(n) for n in profile.section("launchers").get("dock", [])))


class Launchers(Module):
    name = AREA
    title = "Launchers"
    summary = "Your own launchers, ones that start at login or are hidden, the dock, and themed icons"
    triggers = ("launchers",)
    groups = {"": "", "added": "Added by you · in your overlay", AUTOSTART: "Start at login", "hidden": "Hidden from the app grid · Space shows one again"}

    def group_titles(self, profile, paths):
        return {"": f"In {profile.name}", **{k: v for k, v in self.groups.items() if k}}

    def items(self, profile, paths):
        sec = profile.section("launchers")
        out = []
        for did, p in own(profile).items():
            entry = read_entry(p) or {}
            out.append(Item(f"{AREA}/{did}", entry.get("Name") or did[:-8],
                            entry.get("Comment") or file_summary(p) or "A launcher of the profile's own",
                            self._source(paths, profile, p, f"{FOLDER}/{did}"),
                            (Switch("file", f"{FOLDER}/{did}"),),
                            group="added" if self._yours(paths, profile, p, f"{FOLDER}/{did}") else ""))
        if sec.get("dock"):
            ids = dock_ids(profile)
            out.append(Item(DOCK_KEY, "Pinned in the dock",
                            "The apps pinned in the dock and the overview's dash, in this order: "
                            + ", ".join(i[:-8] for i in ids), "[launchers] dock in theme.toml",
                            (Switch("key", "launchers.dock"),)))
        if sec.get("fix-icons", False):
            out.append(Item(FIX_KEY, "Themed launcher icons",
                            "Launchers with a fixed image path get the theme's icon: system ones through a "
                            "copy in ~/.local/share/applications, your own by changing their Icon= key "
                            "(restored later)", "[launchers] in theme.toml", (Switch("key", "launchers.fix-icons"),)))
        for did, p in own(profile, autostart=True).items():
            entry = read_entry(p) or {}
            rel = f"{FOLDER}/{AUTOSTART}/{did}"
            out.append(Item(f"{AREA}/{AUTOSTART}/{did}", entry.get("Name") or did[:-8],
                            entry.get("Comment") or file_summary(p) or "Started when you log in",
                            self._source(paths, profile, p, rel), (Switch("file", rel),), group=AUTOSTART))
        for did in hidden_ids(profile):
            name = next((n for n in sec.get("hide", []) if desktop_id(n) == did), did)
            out.append(Item(f"{AREA}/hidden/{did}", did[:-8],
                            f"{did} isn't shown in the app grid or search; it stays installed",
                            "[launchers] hide in theme.toml", (Switch("value", "launchers.hide", name),),
                            group="hidden"))
        return out

    def _source(self, paths, profile, p: Path, rel: str) -> str:
        return paths.show(p) if self._yours(paths, profile, p, rel) else rel

    def _yours(self, paths, profile, p: Path, rel: str) -> bool:
        return _layer_of(p, rel) == paths.overlay(profile.id)

    # --- planning ---------------------------------------------------------------------------
    def plan(self, pc):
        profile, user_dir = pc.profile, pc.paths.applications
        ops = []
        for did, p in own(profile).items():
            ops += tag([self._place(p, f"{FOLDER}/{did}", user_dir / did)], f"{AREA}/{did}")
        for did, p in own(profile, autostart=True).items():
            rel = f"{FOLDER}/{AUTOSTART}/{did}"
            ops += tag([self._place(p, rel, pc.paths.config_home / "autostart" / did)],
                       f"{AREA}/{AUTOSTART}/{did}")
        mine = own_ids(profile)
        hidden = set()
        for did in hidden_ids(profile):
            if did in mine:
                pc.notice(f"{did} is one of the profile's own launchers: switch it off instead of hiding it")
                continue
            src = find(pc.paths, did)
            if not src:
                continue                                     # not installed here: nothing to hide
            hidden.add(did)
            if src.parent == user_dir:
                ops += tag([KeyfileOp(src, "Desktop Entry", "NoDisplay", "true", effects=("desktop",))],
                           f"{AREA}/hidden/{did}")
            else:
                ops += tag([self._shadow(src, user_dir / did, {"NoDisplay": "true"})], f"{AREA}/hidden/{did}")
        ids = dock_ids(profile)
        if ids:
            ops += tag([DconfKeyOp(FAVORITES, gv.format_str_list(ids))], DOCK_KEY)
        if profile.section("launchers").get("fix-icons", False):
            ops += tag(self._fix_icons(pc, skip=mine | hidden), FIX_KEY)
        return ops

    def _place(self, src: Path, rel: str, dest: Path):
        if read_entry(src) is None:
            raise ManifestError(f"{rel}: not a launcher (no [Desktop Entry] section)")
        text = src.read_text(encoding="utf-8", errors="replace")
        if "{profile}" not in text:
            return LinkOp(src, dest, effects=("desktop",))
        folder = str(src.parent)
        filled = text.replace("{profile}", folder)
        return GeneratedOp(dest, fingerprint(filled), lambda out: out.write_text(filled), owned=False,
                           effects=("desktop",))

    def _fix_icons(self, pc, skip: set[str]) -> list:
        names = pc.facts.get("icon_names") or set()
        if not names:
            return []
        user_dir = pc.paths.applications
        ops, seen = [], set(skip)
        for d in app_dirs(pc.paths):
            if not d.is_dir():
                continue
            for path in sorted(d.glob("*.desktop")):
                did = path.name
                entry = read_entry(path)
                if not entry:
                    continue
                if d == user_dir and (MARK in entry or path.is_symlink()):
                    continue  # our own copy (decide from the original), or a link to a profile's launcher
                if did in seen:
                    continue
                seen.add(did)
                if entry.get("NoDisplay", "").lower() == "true":
                    continue
                if entry.get("Hidden", "").lower() == "true":
                    continue  # deleted, by the spec: yours (in your folder) hides the system's too
                icon = entry.get("Icon", "").strip()
                if d == user_dir:
                    icon = original(pc, path, "Icon", icon)
                if icon and not icon.startswith("/"):
                    continue
                name = next((n for n in guesses(did, entry, icon) if n in names), None)
                if not name:
                    continue
                if d == user_dir:
                    ops.append(KeyfileOp(path, "Desktop Entry", "Icon", name, effects=("desktop",)))
                else:
                    ops.append(self._shadow(path, user_dir / did, {"Icon": name}))
        return ops

    def _shadow(self, src: Path, dest: Path, keys: dict[str, str]) -> GeneratedOp:
        """A copy of a system launcher with some keys changed, which wins over it."""
        text = src.read_text(encoding="utf-8", errors="ignore")

        def build(out: Path):
            t = text
            for k, v in keys.items():
                if not re.search(rf"(?m)^{k}=", t.split("\n[", 1)[0]):
                    t = t.replace("[Desktop Entry]\n", f"[Desktop Entry]\n{k}=\n", 1)
                t = re.sub(rf"(?m)^{k}=.*$", f"{k}={v}", t, count=1)
            t = t.replace("[Desktop Entry]\n", f"[Desktop Entry]\n{MARK}=true\n", 1)
            out.write_text(t)

        fp = fingerprint(text, keys["Icon"]) if list(keys) == ["Icon"] else fingerprint(text, sorted(keys.items()))
        return GeneratedOp(dest, fp, build, owned=False, effects=("desktop",))

    # --- facts for show / ui ---------------------------------------------------------------------
    def status(self, pc, item, profile):
        if item.key.startswith(f"{AREA}/hidden/"):
            did = item.key.split("/", 2)[2]
            if did in own_ids(profile):
                return Status("one of the profile's own", ["! It's one of the profile's own launchers: "
                                                           "switch it off instead of hiding it"])
            src = find(pc.paths, did)
            if not src:
                return Status("not installed here")
            return Status(None, [f"Hides {pc.paths.show(src)}"])
        if item.key == DOCK_KEY:
            ids = dock_ids(profile)
            missing = [i for i in ids if i not in own_ids(profile) and not find(pc.paths, i, skip_ours=False)]
            notes = [f"Not installed here (the dock skips them until they are): {', '.join(missing)}"] \
                if missing else []
            return Status(None, notes, f"{len(ids)} app{'s' if len(ids) != 1 else ''}")
        return None
