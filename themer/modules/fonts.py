"""fonts: font files (downloaded or in the profile's fonts/) and font settings.

    [[font]]
    family = "JetBrains Mono"
    source = "https://…/JetBrainsMono-2.304.zip"
    files = ["fonts/variable/*.ttf"]          # default: every .ttf/.otf

    [fonts]
    interface = "Mona Sans 10.5"              # → org.gnome.desktop.interface font-name
    monospace = "JetBrains Mono 10.5"
    titlebar  = "Mona Sans Semi-Bold 10.5"

Files land in ~/.local/share/fonts/themer-<profile>/<family> (a link into the
store), so removing the profile removes exactly its fonts.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from themer.core.errors import ManifestError
from themer.modules.base import Finding, Module
from themer.modules.common import gstr, interface_key
from themer.modules.requires import has_font
from themer.ops.dconf import DconfKeyOp
from themer.ops.link import LinkOp
from themer.sources import resolve
from themer.sources.store import key_of

KEYS = {
    "interface": "/org/gnome/desktop/interface/font-name",
    "document": "/org/gnome/desktop/interface/document-font-name",
    "monospace": "/org/gnome/desktop/interface/monospace-font-name",
    "titlebar": "/org/gnome/desktop/wm/preferences/titlebar-font",
    "hinting": "/org/gnome/desktop/interface/font-hinting",
    "antialiasing": "/org/gnome/desktop/interface/font-antialiasing",
}
FONT_EXT = ("*.ttf", "*.otf", "*.ttc", "*.woff2")


def _slug(family: str) -> str:
    return "".join(c for c in family if c.isalnum() or c in "-_") or "font"


class Fonts(Module):
    name = "fonts"
    triggers = ("font", "fonts")

    def plan(self, pc):
        ops = []
        base = pc.paths.fonts / f"themer-{pc.profile.id}"
        for font in pc.profile.section("font", []):
            if "family" not in font or "source" not in font:
                raise ManifestError("[[font]] needs family and source")
            fam = font["family"]
            sources = font["source"] if isinstance(font["source"], list) else [font["source"]]
            shas = font.get("sha256") or [None] * len(sources)
            shas = shas if isinstance(shas, list) else [shas]
            if len(shas) != len(sources):
                raise ManifestError(f"font {fam}: one sha256 per source")
            raws, pins_used = [], []
            for src, sha in zip(sources, shas):
                raw, pin = resolve.unpack(pc.store, "fonts", _slug(fam), src, sha256=sha,
                                          strip=font.get("strip", 0), pins=pc.facts["pins"],
                                          profile_root=pc.profile.root, console=pc.console)
                raws.append(raw)
                pins_used.append(pin)
            patterns = font.get("files") or [f"**/{e}" for e in FONT_EXT]

            def build(out: Path, raws=raws, patterns=patterns, fam=fam):
                n = 0
                for raw in raws:
                    for pat in patterns:
                        for f in sorted(raw.glob(pat)):
                            if f.is_file():
                                shutil.copy2(f, out / f.name)
                                n += 1
                if not n:
                    raise ManifestError(f"font {fam}: no files match {patterns}")

            built = pc.store.ensure("fonts", _slug(fam), key_of(pins_used, patterns), build)
            ops.append(LinkOp(built, base / _slug(fam), effects=("fonts",)))
        local = pc.profile.file("fonts")
        if local and local.is_dir():
            ops.append(LinkOp(local, base / "profile", effects=("fonts",)))
        sec = pc.profile.section("fonts")
        for k, v in sec.items():
            if k == "scaling":
                ops.append(interface_key("text-scaling-factor", repr(float(v))))
            else:
                ops.append(DconfKeyOp(KEYS[k], gstr(v)))
        return ops

    def checks(self, pc):
        out = []
        for font in pc.profile.section("font", []):
            ok = has_font(font["family"])
            out.append(Finding(self.name, "ok" if ok else "warn", f"font {font['family']}",
                               "installed" if ok else "not visible to fontconfig", "fc-cache -f"))
        return out
