"""desktop: give launchers that hard-code an image (or have no icon) the theme's icon.

Snap and some vendor launchers say Icon=/snap/…/icon.png, which no icon theme
can override, so those apps keep off-theme artwork. For each such launcher
whose app the active icon theme knows:

  * a system launcher gets a copy in ~/.local/share/applications with the
    themed icon name (marked X-Themer-Shadow=true); removing the profile
    deletes the copy and the system one shows again
  * the user's own launcher gets its Icon= key changed (and restored later)
"""
from __future__ import annotations

import configparser
import os
import re
import shlex
from pathlib import Path

from themer.manifest.toggles import Switch
from themer.modules.base import Item, Module
from themer.modules.common import fingerprint, tag
from themer.ops.generated import GeneratedOp
from themer.ops.keyfile import KeyfileOp

MARK = "X-Themer-Shadow"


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


def original_icon(pc, path: Path, icon: str) -> str:
    """The user's launcher's Icon= from before themer changed it.

    Once themer has set Icon=arduino, the file no longer shows the fixed image
    path that made it a candidate; deciding from the file alone would plan
    nothing, and the next apply would undo the change (and the one after redo it)."""
    ledger = getattr(pc, "ledger", None)
    prev = ledger.get(KeyfileOp(path, "Desktop Entry", "Icon", "").id) if ledger else None
    if prev and prev["spec"]["value"] == icon:
        return (prev["state"].get("baseline") or "").strip()
    return icon


class Desktop(Module):
    name = "desktop"
    title = "App launchers"
    summary = "Launchers that hard-code their icon (snaps …) get the theme's icon instead"
    triggers = ("desktop-entries",)

    def items(self, profile, paths):
        if not profile.section("desktop-entries").get("fix-icons", False):
            return []
        return [Item("desktop/fix-icons", "Themed launcher icons",
                     "Copies of launchers with a fixed image path get the theme's icon; your own "
                     "launchers get their Icon= key changed (and restored later)",
                     "[desktop-entries] in theme.toml", (Switch("key", "desktop-entries"),))]

    def plan(self, pc):
        if not pc.profile.section("desktop-entries").get("fix-icons", False):
            return []
        names = pc.facts.get("icon_names") or set()
        if not names:
            return []
        user_dir = pc.paths.applications
        ops, seen = [], set()
        for d in app_dirs(pc.paths):
            if not d.is_dir():
                continue
            for path in sorted(d.glob("*.desktop")):
                did = path.name
                entry = read_entry(path)
                if not entry:
                    continue
                ours = MARK in entry
                if d == user_dir and ours:
                    continue  # our own copy: decide from the original
                if did in seen:
                    continue
                seen.add(did)
                if entry.get("NoDisplay", "").lower() == "true":
                    continue
                icon = entry.get("Icon", "").strip()
                if d == user_dir:
                    icon = original_icon(pc, path, icon)
                if icon and not icon.startswith("/"):
                    continue
                name = next((n for n in guesses(did, entry, icon) if n in names), None)
                if not name:
                    continue
                if d == user_dir:
                    ops.append(KeyfileOp(path, "Desktop Entry", "Icon", name, effects=("desktop",)))
                else:
                    ops.append(self._shadow(path, user_dir / did, name))
        return tag(ops, "desktop/fix-icons")

    def _shadow(self, src: Path, dest: Path, icon: str) -> GeneratedOp:
        text = src.read_text(encoding="utf-8", errors="ignore")

        def build(out: Path):
            t = text
            if not re.search(r"(?m)^Icon=", t):
                t = t.replace("[Desktop Entry]\n", "[Desktop Entry]\nIcon=\n", 1)
            t = re.sub(r"(?m)^Icon=.*$", f"Icon={icon}", t, count=1)
            t = t.replace("[Desktop Entry]\n", f"[Desktop Entry]\n{MARK}=true\n", 1)
            out.write_text(t)

        return GeneratedOp(dest, fingerprint(text, icon), build, owned=False, effects=("desktop",))
