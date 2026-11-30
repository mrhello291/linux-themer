#!/usr/bin/env python3
"""Make the profile's generated files from Catppuccin Mocha (dev/palette.py).

    dev/build.py                         all four below
    dev/build.py shell|gtk3|gtk4|editor  one of them

  shell   shell/Catppuccin-Mocha/gnome-shell/gnome-shell.css: GNOME Shell's own
          stylesheet sources, at the release this profile is made for, compiled with
          sassc after only their colours are swapped for Mocha's. Every widget keeps
          GNOME's shapes and spacing, so nothing breaks when the shell changes a
          widget; a new GNOME release is a new tarball here and a rebuild.
  gtk3    shell/Catppuccin-Mocha/gtk-3.0/: adw-gtk3's dark theme (libadwaita's look
          for GTK 3 apps), with its named colours set to Mocha's. It sits in the
          shell theme's folder because a GNOME theme folder holds both, and that
          folder is what's linked to ~/.themes/Catppuccin-Mocha.
  gtk4    gtk-4.0/gtk.css: libadwaita's colour variables, set to Mocha's.
  editor  home/.local/share/gtksourceview-5/styles/catppuccin-mocha.xml: a
          syntax scheme for Text Editor (and other GtkSourceView 5 apps), which
          apps/text-editor/ selects.

Downloads are pinned by sha256 and kept in build/ at the top of the repo (git
ignores it). Needs sassc (sudo apt install sassc).
"""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from palette import ACCENT, APP_COLORS, c, gnome_palette  # noqa: E402

HERE = Path(__file__).resolve().parent.parent
CACHE = HERE.parent.parent / "build" / "catppuccin-mocha"
THEME = HERE / "shell" / "Catppuccin-Mocha"

GNOME_SHELL = ("https://download.gnome.org/sources/gnome-shell/50/gnome-shell-50.1.tar.xz",
               "1b47760172c14f3f4edd1c9aff365f4de45583517bf0f80df4d3acbd4e4cb294")
ADW_GTK3 = ("https://github.com/lassekongo83/adw-gtk3/releases/download/v6.5/adw-gtk3v6.5.tar.xz",
            "a81780fadfc432be0fc3d89c4ebb41aa28e4f032d42c36f9789c57dd10cfa41c")
ADW_GTK3_LICENSE = ("https://raw.githubusercontent.com/lassekongo83/adw-gtk3/v6.5/LICENSE",
                    "20c17d8b8c48a600800dfd14f95d5cb9ff47066a9641ddeab48dc54aec96e331")


def fetch(url: str, sha256: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / url.rsplit("/", 1)[1]
    if not dest.exists():
        print(f"downloading {url}")
        with urllib.request.urlopen(url) as r, open(dest.with_suffix(".part"), "wb") as f:
            shutil.copyfileobj(r, f)
        dest.with_suffix(".part").rename(dest)
    got = hashlib.sha256(dest.read_bytes()).hexdigest()
    if got != sha256:
        dest.unlink()
        sys.exit(f"{dest.name}: sha256 is {got}, expected {sha256}")
    return dest


def untar(archive: Path, member_prefix: str, out: Path) -> None:
    with tarfile.open(archive) as t:
        members = [m for m in t.getmembers() if m.name.startswith(member_prefix)]
        if not members:
            sys.exit(f"{archive.name}: nothing under {member_prefix}")
        t.extractall(out, members=members, filter="data")


def swap(path: Path, old: str, new: str, count: int = 1) -> None:
    """Replace a line's text, insisting it's there: a new upstream release fails loudly."""
    text = path.read_text()
    found = text.count(old)
    if found != count:
        sys.exit(f"{path.name}: expected {count}× {old!r}, found {found}: update dev/build.py for this release")
    path.write_text(text.replace(old, new))


# ---- shell ----------------------------------------------------------------

def build_shell() -> None:
    if not shutil.which("sassc"):
        sys.exit("needs sassc: sudo apt install sassc")
    tarball = fetch(*GNOME_SHELL)
    version = re.search(r"gnome-shell-([\d.]+)\.tar", tarball.name)[1]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        untar(tarball, f"gnome-shell-{version}/data/theme/", root)
        untar(tarball, f"gnome-shell-{version}/COPYING", root)
        src = root / f"gnome-shell-{version}" / "data" / "theme"
        sass = src / "gnome-shell-sass"

        # GNOME's palette names, with Mocha's values
        (sass / "_palette.scss").write_text(
            "// GNOME's palette names, with Catppuccin Mocha's values (dev/build.py)\n"
            + "".join(f"${k}: {v};\n" for k, v in gnome_palette().items()))

        d = sass / "_default-colors.scss"
        swap(d, "$_base_color_dark: #222226;", f"$_base_color_dark: {c('mantle')};")
        swap(d, "$_base_color_light: #fafafb;", f"$_base_color_light: {c('text')};")
        swap(d, "$accent_color: if($variant== 'light', -st-accent-color, st-mix(-st-accent-color, $light_1, 60%));",
             f"$accent_color: {c(ACCENT)};")
        for role in ("destructive", "success", "error"):
            swap(d, f"${role}_fg_color: $light_1;", f"${role}_fg_color: {c('crust')};")
        swap(d, "$warning_bg_color: if($variant == 'light', $yellow_5, #cd9309); // uses darker off-palette yellow",
             f"$warning_bg_color: {c('yellow')};")
        swap(d, "$warning_fg_color: transparentize(black, .2);", f"$warning_fg_color: {c('crust')};")
        swap(d, "$link_color: if($variant == 'light', st-darken(-st-accent-color, 10%), st-lighten(-st-accent-color, 20%));",
             f"$link_color: {c('blue')};")

        k = sass / "_colors.scss"
        swap(k, "$bg_color: if($variant == 'light', $_base_color_light, #36363a);", f"$bg_color: {c('base')};")
        swap(k, "$system_base_color: $_base_color_dark;", f"$system_base_color: {c('crust')};")
        swap(k, "$card_bg_color: if($variant == 'light', $light_1, lighten($bg_color, 7%));",
             f"$card_bg_color: {c('surface0')};")
        for state, bg in (("checked", "surface1"), ("hover", "surface1"), ("active", "surface2")):
            old = re.search(rf"^\${state}_bg_color: .*;$", k.read_text(), re.M)[0]
            swap(k, old, f"${state}_bg_color: {c(bg)};")
            old = re.search(rf"^\${state}_fg_color: .*;$", k.read_text(), re.M)[0]
            swap(k, old, f"${state}_fg_color: {c('text')};")

        # the system accent: the shell would follow GNOME's accent setting; Mocha's is fixed
        for f in sass.rglob("*.scss"):
            text = f.read_text()
            text = text.replace("-st-accent-fg-color", c("crust")).replace("-st-accent-color", c(ACCENT))
            f.write_text(text)

        css = subprocess.run(["sassc", "-a", "-t", "expanded", str(src / "gnome-shell-dark.scss")],
                             check=True, capture_output=True, text=True).stdout
        out = THEME / "gnome-shell"
        out.mkdir(parents=True, exist_ok=True)
        header = (f"/* Catppuccin Mocha for GNOME Shell {version}: GNOME's own stylesheet with only its\n"
                  f"   colours swapped for Mocha's ({ACCENT} accent). Made by dev/build.py from\n"
                  f"   gnome-shell-{version}/data/theme (GPL-2.0-or-later); don't edit by hand. */\n\n")
        (out / "gnome-shell.css").write_text(header + css + ubuntu_dock_css())
        shutil.copy(src / "pad-osd.css", out / "pad-osd.css")
        shutil.copy(root / f"gnome-shell-{version}" / "COPYING", out / "COPYING")
    print(f"{(out / 'gnome-shell.css').relative_to(HERE)} ({len(css) // 1024} KB, from gnome-shell {version})")


def ubuntu_dock_css() -> str:
    """The one addition to GNOME's stylesheet. Its dash draws a tile behind every icon,
    made for the overview; on Ubuntu Dock, always on screen in crust, those tiles read as
    a row of grey squares. Tiles show on hover and for the focused app only."""
    dock = "#dashtodockContainer #dash .dash-item-container"
    tiles = (".overview-tile", ".show-apps")
    rest = ",\n".join(f"{dock} {t} .overview-icon" for t in tiles)
    lit = ",\n".join(f"{dock} {t}{s} .overview-icon" for t in tiles for s in (":hover", ".focused"))
    return (f"\n\n/* Ubuntu Dock (dev/build.py): no tile behind each icon, one on hover and for the\n"
            f"   focused app */\n{rest} {{\n  background-color: transparent;\n}}\n\n"
            f"{lit} {{\n  background-color: {c('surface0')};\n}}\n")


# ---- gtk3 -----------------------------------------------------------------

def build_gtk3() -> None:
    tarball = fetch(*ADW_GTK3)
    want = {**gnome_palette(), **APP_COLORS}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        untar(tarball, "adw-gtk3-dark/gtk-3.0", root)
        src = root / "adw-gtk3-dark" / "gtk-3.0"
        css = (src / "gtk.css").read_text()
        seen = set()

        def recolour(m):
            name = m[1]
            if name in want:
                seen.add(name)
                return f"@define-color {name} {want[name]};"
            return m[0]
        css = re.sub(r"^@define-color (\w+) [^;]+;", recolour, css, flags=re.M)

        # adw-gtk3 writes plain white on suggested and destructive buttons, where libadwaita
        # uses the accent's own text colour; Mocha's accents are light, so white disappears
        def own_fg(m):
            sel, body = m[1], m[2]
            for cls, fg in (("suggested-action", "@accent_fg_color"), ("destructive-action", "@destructive_fg_color")):
                if cls in sel and ".osd" not in sel:
                    body = body.replace("color: white;", f"color: {fg};")
                    body = body.replace("mix(white,@accent_bg_color", "mix(@accent_fg_color,@accent_bg_color")
                    body = body.replace("mix(white,@destructive_bg_color", "mix(@destructive_fg_color,@destructive_bg_color")
            return sel + "{" + body + "}"
        before = css
        css = re.sub(r"([^{}]+)\{([^{}]*)\}", own_fg, css)
        if css == before:
            sys.exit("adw-gtk3: no white text on suggested/destructive buttons any more: update dev/build.py")
        missing = sorted(n for n in want if n not in seen and not n.startswith(("secondary_", "thumbnail_")))
        if missing:
            sys.exit(f"adw-gtk3: no @define-color for {', '.join(missing)}: update dev/build.py")
        out = THEME / "gtk-3.0"
        if out.exists():
            shutil.rmtree(out)
        shutil.copytree(src, out, ignore=shutil.ignore_patterns("thumbnail.png", "gtk-dark.css"))
        header = ("/* Catppuccin Mocha for GTK 3: adw-gtk3's dark theme (LGPL-2.1,\n"
                  f"   {ADW_GTK3[0].rsplit('/', 1)[1]}) with its named colours set to Mocha's.\n"
                  "   Made by dev/build.py; don't edit by hand. */\n\n")
        (out / "gtk.css").write_text(header + css)
        (out / "gtk-dark.css").symlink_to("gtk.css")
        shutil.copy(fetch(*ADW_GTK3_LICENSE), out / "COPYING")
    (THEME / "index.theme").write_text(
        "[X-GNOME-Metatheme]\nName=Catppuccin-Mocha\nType=X-GNOME-Metatheme\n"
        "Comment=Catppuccin Mocha (unofficial), made by linux-themer\nEncoding=UTF-8\n"
        "GtkTheme=Catppuccin-Mocha\n")
    print(f"{out.relative_to(HERE)}/ (adw-gtk3 {ADW_GTK3[0].split('/')[-2]}, {len(seen)} colours set)")


# ---- gtk4 -----------------------------------------------------------------

def build_gtk4() -> None:
    var = lambda name: "--" + name.removesuffix("_color").replace("_", "-") + "-color"  # noqa: E731
    lines = [
        "/* Catppuccin Mocha for libadwaita and GTK 4 apps: the colour variables libadwaita",
        f"   draws with, set to Mocha's ({ACCENT} accent). Made by dev/build.py from",
        "   dev/palette.py; don't edit by hand. */",
        "",
        "/* libadwaita 1.6 and later read CSS variables */",
        ":root {",
        *(f"  {var(k)}: {v};" for k, v in APP_COLORS.items()),
        *(f"  --{k.replace('_', '-')}: {v};" for k, v in gnome_palette().items()),
        "}",
        "",
        "/* older libadwaita, and apps' own CSS, use the named colours */",
        *(f"@define-color {k} {v};" for k, v in APP_COLORS.items()),
        "",
    ]
    out = HERE / "gtk-4.0" / "gtk.css"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines))
    print(f"{out.relative_to(HERE)} ({len(APP_COLORS)} colours)")


# ---- editor ---------------------------------------------------------------

# GtkSourceView style → (foreground, background, extra attributes); colours are Mocha names
EDITOR_STYLES = {
    "text": ("text", "base", ""),
    "selection": (None, "surface2", ""),
    "selection-unfocused": (None, "surface1", ""),
    "cursor": ("rosewater", None, ""),
    "current-line": (None, "mantle", ""),
    "line-numbers": ("overlay1", "base", ""),
    "current-line-number": ("lavender", "mantle", 'bold="true"'),
    "bracket-match": ("text", "surface2", 'bold="true"'),
    "bracket-mismatch": ("crust", "red", ""),
    "search-match": ("crust", "yellow", ""),
    "right-margin": ("surface1", "mantle", ""),
    "draw-spaces": ("surface2", None, ""),
    "background-pattern": (None, "mantle", ""),
    "map-overlay": (None, "surface0", ""),
    "def:comment": ("overlay2", None, 'italic="true"'),
    "def:shebang": ("overlay2", None, 'bold="true"'),
    "def:doc-comment-element": ("subtext0", None, 'italic="true"'),
    "def:keyword": ("mauve", None, ""),
    "def:statement": ("mauve", None, ""),
    "def:type": ("yellow", None, ""),
    "def:string": ("green", None, ""),
    "def:special-char": ("pink", None, ""),
    "def:character": ("teal", None, ""),
    "def:number": ("peach", None, ""),
    "def:floating-point": ("peach", None, ""),
    "def:decimal": ("peach", None, ""),
    "def:base-n-integer": ("peach", None, ""),
    "def:boolean": ("peach", None, ""),
    "def:constant": ("peach", None, ""),
    "def:special-constant": ("peach", None, ""),
    "def:function": ("blue", None, ""),
    "def:builtin": ("red", None, ""),
    "def:identifier": ("flamingo", None, ""),
    "def:preprocessor": ("pink", None, ""),
    "def:operator": ("sky", None, ""),
    "def:note": ("crust", "yellow", 'bold="true"'),
    "def:warning": ("crust", "peach", 'bold="true"'),
    "def:error": ("red", None, 'underline="error"'),
    "def:net-address": ("blue", None, 'underline="single"'),
    "def:link-text": ("blue", None, ""),
    "def:link-destination": ("lavender", None, 'underline="single"'),
    "def:heading": ("mauve", None, 'bold="true"'),
    "def:emphasis": (None, None, 'italic="true"'),
    "def:strong-emphasis": (None, None, 'bold="true"'),
    "def:list-marker": ("teal", None, ""),
    "def:preformatted-section": ("green", None, ""),
    "def:insertion": ("green", None, ""),
    "def:deletion": ("red", None, ""),
    "diff:added-line": ("green", None, ""),
    "diff:removed-line": ("red", None, ""),
    "diff:changed-line": ("yellow", None, ""),
    "diff:location": ("blue", None, ""),
    "xml:element-name": ("mauve", None, ""),
    "xml:attribute-name": ("yellow", None, ""),
    "css:property-name": ("blue", None, ""),
    "python:builtin-function": ("red", None, ""),
}


def build_editor() -> None:
    from palette import MOCHA
    colours = "".join(f'  <color name="{k}" value="{v}"/>\n' for k, v in MOCHA.items())
    styles = []
    for name, (fg, bg, extra) in EDITOR_STYLES.items():
        attrs = (f' foreground="{fg}"' if fg else "") + (f' background="{bg}"' if bg else "") + \
            (f" {extra}" if extra else "")
        styles.append(f'  <style name="{name}"{attrs}/>\n')
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           "<!-- Catppuccin Mocha (unofficial) for GtkSourceView 5: Text Editor and other apps\n"
           "     that use it. Made by dev/build.py from dev/palette.py; don't edit by hand. -->\n"
           '<style-scheme id="catppuccin-mocha" name="Catppuccin Mocha" version="1.0">\n'
           "  <author>linux-themer</author>\n"
           "  <description>Catppuccin Mocha, mauve accent (unofficial)</description>\n"
           '  <metadata>\n    <property name="variant">dark</property>\n  </metadata>\n\n'
           + colours + "\n" + "".join(styles) + "</style-scheme>\n")
    out = HERE / "home" / ".local" / "share" / "gtksourceview-5" / "styles" / "catppuccin-mocha.xml"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(xml)
    print(f"{out.relative_to(HERE)} ({len(EDITOR_STYLES)} styles)")


def main() -> None:
    which = sys.argv[1:] or ["shell", "gtk3", "gtk4", "editor"]
    steps = {"shell": build_shell, "gtk3": build_gtk3, "gtk4": build_gtk4, "editor": build_editor}
    for w in which:
        if w not in steps:
            sys.exit(__doc__)
        steps[w]()


if __name__ == "__main__":
    main()
