"""Font files kept until you log out.

GNOME Shell loads fontconfig once per session and never reloads it (mutter and St
have no code for it; gsd-xsettings only tells GTK and X11 apps). So when themer
deletes the fonts a profile installed, the shell keeps picking them, can't open
their files, and draws nothing or boxes where the text was, until you log out.
Apps already running that weren't told to reload do the same.

So while a shell runs, undoing a font link doesn't delete it:

  1. the link stays, and is recorded in leaving-fonts.json with the shell's pid
  2. a fontconfig rule (conf.d/99-themer-leaving.conf) hides it from every
     program started from now on: for them the fonts are gone
  3. a login entry (autostart) runs a script that deletes the links, the rule
     and itself at the next login; the next themer command after a login, or
     once the shell is gone, does the same (sweep)

Applying a profile that links the same fonts again takes them back at once.
"""
from __future__ import annotations

import json
import os
import shlex
from pathlib import Path
from xml.sax.saxutils import escape

from themer.core.fs import atomic_write, remove_empty_dirs
from themer.core.paths import Paths

AUTOSTART_NAME = "themer-leaving-fonts.desktop"


def record_file(paths: Paths) -> Path:
    return paths.state / "leaving-fonts.json"


def rule_file(paths: Paths) -> Path:
    return paths.config_home / "fontconfig" / "conf.d" / "99-themer-leaving.conf"


def script_file(paths: Paths) -> Path:
    return paths.state / "remove-leaving-fonts.sh"


def autostart_file(paths: Paths) -> Path:
    return paths.config_home / "autostart" / AUTOSTART_NAME


def is_font_link(paths: Paths, entry: dict) -> bool:
    if entry.get("kind") != "link":
        return False
    dest = Path(entry["spec"]["dest"])
    return paths.fonts in dest.parents


def load(paths: Paths) -> dict:
    try:
        data = json.loads(record_file(paths).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and isinstance(data.get("links"), dict) else {}


def pending(paths: Paths) -> list[str]:
    """The font links kept until you log out."""
    return sorted(load(paths).get("links", {}))


def keep(paths: Paths, entry: dict, shell_pid: int) -> None:
    """Instead of deleting a font link: leave it, hide it from new programs, delete it after logout."""
    data = load(paths)
    if data.get("shell") not in (None, shell_pid):
        sweep(paths, shell_pid)                     # an earlier session's: theirs can go now
        data = load(paths)
    links = data.get("links", {})
    links[entry["spec"]["dest"]] = {"src": entry["spec"]["src"], "dirs": entry["state"].get("created", [])}
    _write(paths, {"shell": shell_pid, "links": links})


def take_back(paths: Paths, dests: set[str]) -> None:
    """The plan links these again: stop treating them as leaving (the link op makes them anew)."""
    data = load(paths)
    links = data.get("links", {})
    mine = [d for d in links if d in dests]
    if not mine:
        return
    for d in mine:
        _unlink(d, links.pop(d)["src"])
    _write(paths, {**data, "links": links})


def sweep(paths: Paths, shell_pid: int | None, force: bool = False) -> bool:
    """Delete the kept links once the shell that loaded them is gone (another pid, or none).
    True when something was deleted (fontconfig's cache wants refreshing)."""
    data = load(paths)
    if not data:
        _clear(paths)
        return False
    if not force and shell_pid is not None and data.get("shell") == shell_pid:
        return False
    for dest, info in data.get("links", {}).items():
        _unlink(dest, info.get("src"))
        remove_empty_dirs(info.get("dirs", []))
    _clear(paths)
    return True


# --- files ----------------------------------------------------------------------------------
def _unlink(dest: str, src: str | None) -> None:
    p = Path(dest)
    if p.is_symlink() and (src is None or os.readlink(p) == src):
        p.unlink()


def _clear(paths: Paths) -> None:
    for f in (record_file(paths), rule_file(paths), script_file(paths), autostart_file(paths)):
        if f.is_file() or f.is_symlink():
            f.unlink()


def _write(paths: Paths, data: dict) -> None:
    links = data.get("links", {})
    if not links:
        _clear(paths)
        return
    atomic_write(record_file(paths), json.dumps(data, indent=1))
    # a leading *: fontconfig canonicalizes a glob that starts with / and then it matches nothing
    # (seen with 2.17); with * the whole path still has to match, so only these folders are hidden
    globs = "".join(f"      <glob>*{escape(d)}/*</glob>\n" for d in sorted(links))
    rule_file(paths).parent.mkdir(parents=True, exist_ok=True)
    atomic_write(rule_file(paths),
                 '<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
                 "<!-- linux-themer: fonts of a removed profile, kept until you log out because programs\n"
                 "     already running still draw with them; hidden from every program started since.\n"
                 "     Deleted at the next login, with the fonts. -->\n"
                 "<fontconfig>\n  <selectfont>\n    <rejectfont>\n" + globs +
                 "    </rejectfont>\n  </selectfont>\n</fontconfig>\n")
    lines = ["#!/bin/sh", "# Written by linux-themer: deletes the fonts of a removed profile, kept until",
             "# this login because the last session's programs still drew with them; then itself."]
    for dest, info in sorted(links.items()):
        d, s = shlex.quote(dest), shlex.quote(info.get("src", ""))
        lines.append(f'[ -L {d} ] && [ "$(readlink {d})" = {s} ] && rm -f {d}')
        for folder in sorted(info.get("dirs", []), key=len, reverse=True):
            lines.append(f"rmdir {shlex.quote(folder)} 2>/dev/null")
    lines += [f"rm -f {shlex.quote(str(f))}" for f in (rule_file(paths), record_file(paths),
                                                       autostart_file(paths), script_file(paths))]
    lines.append("command -v fc-cache >/dev/null && fc-cache -f >/dev/null 2>&1")
    atomic_write(script_file(paths), "\n".join(lines) + "\n", mode=0o755)
    autostart_file(paths).parent.mkdir(parents=True, exist_ok=True)
    atomic_write(autostart_file(paths),
                 "[Desktop Entry]\nType=Application\nName=linux-themer: delete a removed profile's fonts\n"
                 "Comment=Kept until this login because the last session's programs still drew with them\n"
                 f"Exec=sh {shlex.quote(str(script_file(paths)))}\nNoDisplay=true\nX-GNOME-Autostart-enabled=true\n")
