"""icons: icon packs, the profile's own icons on top, and the cursor theme.

    [icons]
    theme = "Graphite"                      # name of the combined theme (icon-theme key)
    inherits = ["Adwaita", "hicolor"]       # fallbacks after the packs
    cursor = "Bibata-Modern-Ice"

    [[icons.pack]]
    name = "Graphite-Colloid"
    source = "https://…/tarball/<commit>"
    strip = 1
    steps = [ … ]                           # see sources/steps.py

Packs are built once into the store and linked into ~/.local/share/icons. The
combined theme is generated: its own folders hold the profile's
`icons/overrides/` (laid out like an icon theme: scalable/apps/foo.svg) and the
`icons/aliases.txt` entries (`app-id  existing-icon-name`), and it `Inherits=`
the packs in order, so several packs work together without conflicts: the
first one that has an icon wins.
"""
from __future__ import annotations

import os
from pathlib import Path

from themer.core import proc
from themer.core.errors import ManifestError
from themer.manifest.toggles import Switch
from themer.modules.base import Item, Module
from themer.modules.common import file_summary, fingerprint, gstr, interface_key, source_label, tag
from themer.ops.generated import GeneratedOp
from themer.ops.link import LinkOp
from themer.sources import resolve, steps
from themer.sources.store import key_of

CONTEXTS = {"apps": "Applications", "places": "Places", "devices": "Devices", "status": "Status",
            "actions": "Actions", "mimetypes": "MimeTypes", "categories": "Categories",
            "emblems": "Emblems", "panel": "Status"}


def icon_cache(folder: Path) -> None:
    if (folder / "index.theme").exists() and proc.which("gtk-update-icon-cache"):
        proc.run(["gtk-update-icon-cache", "-q", "-f", "-t", str(folder)], check=False, timeout=300)


def names_in(folder: Path) -> set[str]:
    out = set()
    for root, _, files in os.walk(folder, followlinks=True):
        for f in files:
            stem, ext = os.path.splitext(f)
            if ext in (".svg", ".png", ".xpm"):
                out.add(stem)
    return out


def find_icon(folders: list[Path], name: str) -> Path | None:
    for folder in folders:
        for sub in ("scalable/apps", "apps/scalable", "48x48/apps", "apps/48"):
            for ext in (".svg", ".png"):
                p = folder / sub / (name + ext)
                if os.path.exists(p):
                    return p
    return None


def _dir_entry(rel: str) -> str:
    parts = rel.split("/")
    size_part = next((p for p in parts if p == "scalable" or p[:1].isdigit()), "scalable")
    ctx = next((CONTEXTS[p] for p in parts if p in CONTEXTS), "Applications")
    if size_part == "scalable":
        return f"[{rel}]\nSize=48\nMinSize=8\nMaxSize=512\nType=Scalable\nContext={ctx}\n"
    size = size_part.split("x")[0].split("@")[0]
    return f"[{rel}]\nSize={size}\nType=Fixed\nContext={ctx}\n"


class Icons(Module):
    name = "icons"
    title = "Icons & cursor"
    summary = "Icon packs, the profile's own icons, and the mouse cursor"
    triggers = ("icons",)

    def items(self, profile, paths):
        sec = profile.section("icons")
        out = []
        cursor = sec.get("cursor")
        cursor_pack = next((p for p in sec.get("pack", []) if p.get("name") == cursor), None) if cursor else None
        packs = [p for p in sec.get("pack", []) if "name" in p and p is not cursor_pack]
        theme = sec.get("theme")
        overrides = profile.files("icons/overrides")
        aliases = profile.file("icons/aliases.txt")
        if theme or overrides or aliases:
            names = [p["name"] for p in packs]
            out.append(Item("icons/theme", f"Icon theme {theme or profile.name}",
                            "The one icon theme your desktop is set to. themer builds it: the profile's "
                            "own icons first, then the packs below in order (the first that has an icon "
                            "wins). It goes with the area; switch the packs or the area off instead",
                            ", ".join(names + (["the profile's own icons"] if overrides or aliases else []))
                            + ", combined by themer",
                            locked=True))
        for pack in packs:
            name = pack["name"]
            desc = pack.get("description") or "Icon pack"
            out.append(Item(f"icons/{name}", name, desc, source_label(pack.get("source", "")),
                            (Switch("entry", "icons.pack", ("name", name)),)))
        if overrides or aliases:
            n = len(overrides)
            desc = file_summary(aliases) if not n else \
                f"{n} icon{'s' if n != 1 else ''} for apps the packs don't cover" + \
                (", plus aliases" if aliases else "")
            out.append(Item("icons/own", "The profile's own icons", desc,
                            "icons/overrides" + (", icons/aliases.txt" if aliases else ""),
                            (Switch("file", "icons/overrides"), Switch("file", "icons/aliases.txt"))))
        if cursor:
            switches = [Switch("key", "icons.cursor"), Switch("key", "icons.cursor-size")]
            where = "[icons] in theme.toml"
            if cursor_pack:     # its files: installed with the setting, switched off with it
                switches.append(Switch("entry", "icons.pack", ("name", cursor)))
                where = f"{source_label(cursor_pack.get('source', ''))} · {where}"
            out.append(Item("icons/cursor", f"Cursor {cursor}",
                            "The mouse pointer (cursor-theme), for X11 apps too", where, tuple(switches)))
        return out

    def plan(self, pc):
        sec = pc.profile.section("icons")
        ops, pack_dirs = [], []
        pins = pc.facts["pins"]
        for pack in sec.get("pack", []):
            if "name" not in pack or "source" not in pack:
                raise ManifestError("[[icons.pack]] needs name and source")
            name = pack["name"]
            raw, pin = resolve.unpack(pc.store, "icons", name, pack["source"], sha256=pack.get("sha256"),
                                      strip=pack.get("strip", 0), pins=pins,
                                      profile_root=pc.profile.root, console=pc.console)
            key = key_of(pin, pack.get("steps", []))

            def build(out, raw=raw, pack=pack):
                steps.run(raw, out, pack.get("steps", []))
                icon_cache(out)

            built = pc.store.ensure("icons", name, key, build)
            if name == sec.get("cursor"):   # a cursor theme: not one of the icon packs the theme combines
                ops += tag([LinkOp(built, pc.paths.icons / name)], "icons/cursor")
                continue
            pack_dirs.append((name, built))
            ops += tag([LinkOp(built, pc.paths.icons / name)], f"icons/{name}")
        overrides = pc.profile.files("icons/overrides")
        aliases = self._aliases(pc, [d for _, d in pack_dirs])
        theme = sec.get("theme")
        built_names = [n for n, _ in pack_dirs]
        if overrides or aliases or theme:
            theme = theme or pc.profile.name
            if theme in built_names:
                raise ManifestError(f"[icons] theme {theme!r} has the same name as a pack")
            inherits = built_names + [i for i in sec.get("inherits", ["Adwaita", "hicolor"])
                                      if i not in built_names]
            gen = pc.paths.generated / pc.profile.id / "icons" / theme
            # the generated folder is made of the profile's own icons (when it has any)
            ops += tag([self._combined(gen, theme, inherits, overrides, aliases)],
                       "icons/own" if overrides or aliases else "icons/theme")
            ops += tag([LinkOp(gen, pc.paths.icons / theme)], "icons/theme")
            built_names.append(theme)
        active = theme or (built_names[0] if built_names else None)
        if active:
            ops += tag([interface_key("icon-theme", gstr(active))],
                       "icons/theme" if theme else f"icons/{active}")
        if sec.get("cursor"):
            ops += tag(self._cursor(pc, sec["cursor"], sec.get("cursor-size")), "icons/cursor")
        # facts for other modules (desktop entries, requires)
        names = {Path(r).stem for r in overrides} | set(aliases)
        for _, d in pack_dirs:
            names |= names_in(d)
        pc.facts["icon_theme"] = active
        pc.facts["icon_names"] = names
        pc.facts["icon_themes_built"] = built_names
        return ops

    def _aliases(self, pc, pack_dirs: list[Path]) -> dict[str, Path]:
        f = pc.profile.file("icons/aliases.txt")
        if not f:
            return {}
        out = {}
        own = [layer / "icons" / "overrides" for layer in reversed(pc.profile.layers)]
        for n, line in enumerate(f.read_text().splitlines(), 1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) != 2:
                raise ManifestError(f"{f}:{n}: expected 'app-id existing-icon'")
            target = find_icon(own + pack_dirs, parts[1])
            if not target:
                pc.console.warn(f"icon alias {parts[0]}: no icon named {parts[1]} in the packs")
                continue
            out[parts[0]] = target
        return out

    def _combined(self, gen: Path, theme: str, inherits: list[str], overrides: dict[str, Path],
                  aliases: dict[str, Path]) -> GeneratedOp:
        def build(out: Path):
            out.mkdir(parents=True, exist_ok=True)     # a theme of packs only has no folders of its own
            dirs = set()
            for rel, src in overrides.items():
                p = out / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(src, p)
                dirs.add(str(Path(rel).parent))
            for name, target in aliases.items():
                sub = "scalable/apps" if target.suffix == ".svg" else "48x48/apps"
                p = out / sub / (name + target.suffix)
                p.parent.mkdir(parents=True, exist_ok=True)
                if not os.path.lexists(p):
                    os.symlink(target, p)
                dirs.add(sub)
            dirs = sorted(dirs)
            index = (f"[Icon Theme]\nName={theme}\nComment=Combined by linux-themer\n"
                     f"Inherits={','.join(inherits)}\nDirectories={','.join(dirs)}\n\n"
                     + "\n".join(_dir_entry(d) for d in dirs))
            (out / "index.theme").write_text(index)
            icon_cache(out)

        fp = fingerprint(theme, inherits, sorted((k, str(v)) for k, v in overrides.items()),
                         sorted((k, str(v)) for k, v in aliases.items()))
        return GeneratedOp(gen, fp, build)

    def _cursor(self, pc, cursor: str, size) -> list:
        ops = [interface_key("cursor-theme", gstr(cursor))]
        if size:
            ops.append(interface_key("cursor-size", f"int32 {int(size)}"))
        # X11 apps read the default cursor from ~/.icons/default/index.theme
        dest = pc.paths.home / ".icons" / "default" / "index.theme"
        text = f"[Icon Theme]\nName=Default\nComment=Set by linux-themer\nInherits={cursor}\n"
        ops.append(GeneratedOp(dest, fingerprint(cursor), lambda out: out.write_text(text), owned=False))
        return ops
