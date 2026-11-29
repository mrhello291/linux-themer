"""requires: things a profile needs but doesn't ship (system GTK themes, cursors,
commands). Nothing is installed; missing pieces are reported with a hint.

    [requires.settings]
    "/org/gnome/desktop/interface/color-scheme" = "why the look depends on it"

names settings the profile sets (in dconf/ or [settings]) that its look depends
on. Changing one yourself works like changing any setting (it's yours now), but
apply, status and doctor then say what it breaks, and how to hand it back."""
from __future__ import annotations

from pathlib import Path

from themer.core import proc
from themer.modules.base import Finding, Module, PlanContext
from themer.platform import shell


def theme_dirs(pc: PlanContext, kind: str) -> list[Path]:
    p = pc.paths
    if kind == "gtk":
        return [p.themes, p.data_home / "themes", Path("/usr/local/share/themes"), Path("/usr/share/themes")]
    return [p.home / ".icons", p.icons, Path("/usr/local/share/icons"), Path("/usr/share/icons")]


def has_theme(pc, kind: str, name: str) -> bool:
    return any((d / name).is_dir() for d in theme_dirs(pc, kind))


def short(key: str) -> str:
    return key.rsplit("/", 1)[1]


def changed_needs(info: dict | None, released) -> list[tuple[str, str, str]]:
    """(ledger id, key, why) for each setting the applied profile depends on that you changed."""
    needs = (info or {}).get("needs") or {}
    return [(f"dconf-key:{k}", k, why) for k, why in needs.items() if f"dconf-key:{k}" in released]


def changed_need_text(info: dict, key: str, why: str) -> str:
    return f"you changed {short(key)}, which {info.get('name') or 'the profile'} depends on: {why}"


def has_font(family: str) -> bool:
    if not proc.which("fc-list"):
        return True
    out = proc.run(["fc-list", f":family={family}", "family"], check=False).stdout
    return bool(out.strip())


class Requires(Module):
    name = "requires"
    title = "Requirements"
    summary = "Things the profile needs but doesn't ship (checked, never installed)"

    def _missing(self, pc: PlanContext) -> list[Finding]:
        req = pc.profile.section("requires")
        hint = " ".join(req.get("packages", []))
        hint = f"install: sudo apt install {hint}" if hint else ""
        out = []
        for name in req.get("gtk-themes", []):
            if not has_theme(pc, "gtk", name):
                out.append(Finding(self.name, "warn", f"GTK theme {name}", "not installed", hint))
        built = set(pc.facts.get("icon_themes_built", []))
        for key, label in (("icon-themes", "icon theme"), ("cursor-themes", "cursor theme")):
            for name in req.get(key, []):
                if name not in built and not has_theme(pc, "icons", name):
                    out.append(Finding(self.name, "warn", f"{label} {name}", "not installed", hint))
        for cmd in req.get("commands", []):
            if not proc.which(cmd):
                out.append(Finding(self.name, "warn", f"command {cmd}", "not found", hint))
        for fam in req.get("fonts", []):
            if not has_font(fam):
                out.append(Finding(self.name, "warn", f"font {fam}", "not installed", hint))
        supported = pc.profile.theme.get("gnome-shell", [])
        if not shell.compatible(supported, pc.shell_major):
            out.append(Finding(self.name, "warn", f"GNOME Shell {pc.shell_major}",
                               f"profile is made for {', '.join(map(str, supported))}"))
        return out

    def plan(self, pc):
        if pc.facts.get("checking"):
            return []  # doctor reports these itself
        for f in self._missing(pc):
            pc.console.warn(f"needs {f.subject}: {f.detail}" + (f" ({f.fix})" if f.fix else ""))
        return []

    def checks(self, pc):
        found = self._missing(pc)
        return found or [Finding(self.name, "ok", "requirements", "all present")]
