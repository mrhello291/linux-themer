"""What waits for the next login.

Some changes are only safe while nothing is drawing the desktop:

  fonts    any change in the font folders or fontconfig's rules makes every open app
           reload its fonts, and a terminal that draws at that moment can crash (Ptyxis does)
  shell    switching extensions, their settings and the shell theme under a running GNOME
           Shell can freeze it, or leave an extension broken until the next login

So while a shell runs, the executor leaves these as they are. The ledger lists them under
"waiting" ({op id: module}), and commands/login.py puts exactly those in place at the next
login, before GNOME starts. Nothing else is stored: what's to be done is worked out again
from the profile and the ledger, as in every apply. So applying something else before the
login just changes what's left to do, and applying the old profile again leaves nothing.

Everything else (wallpaper, icons, app colours, sounds …) changes at once.
"""
from __future__ import annotations

from pathlib import Path

from themer.core.paths import Paths
from themer.modules import fonts
from themer.modules.requires import has_font
from themer.modules.shell import NAME_KEY
from themer.ops.base import Context
from themer.platform import gvariant as gv

SHELL = "/org/gnome/shell/"             # what's switched on, every extension's settings, the dock
FONT_NAMES = set(fonts.KEYS.values())

AREAS = {"fonts": "fonts", "extensions": "extensions", "shell": "the shell theme", "shortcuts": "shortcuts",
         "widgets": "desktop widgets", "dconf": "extension settings", "launchers": "the dock's apps"}
WHOLE = ("extensions", "shell", "shortcuts", "widgets")      # areas where every change waits


def when(area: str) -> str:
    """When a change made in an area takes effect, for `themer ui` and the commands."""
    return "at your next login" if area in WHOLE else "font files at your next login" if area == "fonts" else ""


def _dest(spec: dict) -> Path | None:
    dest = spec.get("dest") or spec.get("file")
    return Path(dest) if dest else None


def _font_file(paths: Paths, spec: dict) -> bool:
    dest = _dest(spec)
    return bool(dest) and (paths.fonts in dest.parents or paths.config_home / "fontconfig" in dest.parents)


def _theme_folder(paths: Paths, spec: dict) -> bool:
    """~/.themes/<Name>, or the folder themer builds for it when several layers have files."""
    dest = _dest(spec)
    return bool(dest) and (paths.themes in dest.parents
                           or (dest.parent.name == "themes" and paths.generated in dest.parents))


def _drawn_with(dconf, name: str) -> bool:
    """Is that the shell theme in use? The others can come and go (their GTK 3 part may be wanted)."""
    text = dconf.read(NAME_KEY)
    return bool(text) and gv.parse(text).unpack() == name


def risky(ctx: Context, kind: str, spec: dict) -> bool:
    """Does the running shell, or every open app, react to this being changed or undone?"""
    if kind.startswith("dconf-"):
        return spec["key"].startswith(SHELL)
    dest = _dest(spec)
    return bool(dest) and (ctx.paths.extensions in dest.parents or _font_file(ctx.paths, spec)
                           or (_theme_folder(ctx.paths, spec) and _drawn_with(ctx.dconf, dest.name)))


def find(ctx: Context, ops: list) -> set[str]:
    """The ids of the ops that wait if they have something to change."""
    out = {op.id for op in ops if risky(ctx, op.kind, op.spec)}
    font_files = any(_font_file(ctx.paths, op.spec) for op in ops if op.id in out)
    if font_files:                  # a font's name waits for its files, or apps would ask for one that isn't there
        names = {op.spec["key"]: op.id for op in ops if op.kind == "dconf-key" and op.spec["key"] in FONT_NAMES
                 and not has_font(fonts.family_of(gv.parse(op.spec["value"]).unpack()))}
        out |= set(names.values())
        if fonts.TITLEBAR in names:
            out |= {op.id for op in ops if op.kind == "dconf-key" and op.spec["key"] == fonts.SYSTEM_FONT}
    return out


def areas(waiting: dict[str, str]) -> str:
    """"fonts, extensions and the shell theme", for people."""
    names = [t for m, t in AREAS.items() if m in waiting.values()]
    names += sorted({m for m in waiting.values() if m not in AREAS})
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def text(waiting: dict[str, str]) -> str:
    what = areas(waiting)
    one = " and " not in what and not what.endswith("s")
    return f"{what[0].upper()}{what[1:]} change{'s' if one else ''} when you log in next."
