#!/usr/bin/env python3
"""Write Yaru's sage accent, recoloured to the theme's slate, into gtk-3.0/gtk.css.

Yaru GTK3 is compiled Sass, so its accent (#637769 and ~40 derived shades) is
hard-coded in hundreds of declarations rather than read from a variable. This
script extracts every declaration that uses a sage-family colour from the
installed Yaru theme, hue-shifts those colours to slate, and inlines them in
gtk-3.0/gtk.css between the GENERATED markers (inline, not @import: snaps see
gtk.css through a symlink, so a relative import would not resolve). The block
sits before the handwritten rules so those still win. User CSS outranks the
theme in GTK, so this applies to every GTK3 app without replacing Yaru.

Usage: dev/gen-gtk3-accent.py   (re-run after a Yaru update)
"""
import colorsys
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
THEME = "Yaru-sage-dark"
GRESOURCE = f"/usr/share/themes/{THEME}/gtk-3.0/gtk.gresource"
TARGET_HUE = 211 / 360          # slate #5d7186
SAT_GAIN = 2.0                  # sage is greyer (s~0.09) than slate (s~0.18)

css = subprocess.run(
    ["gresource", "extract", GRESOURCE, f"/com/ubuntu/themes/{THEME}/3.0/gtk.css"],
    check=True, capture_output=True, text=True).stdout
css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def is_sage(r, g, b):
    h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    return 0.30 < h < 0.45 and 0.04 < s < 0.20  # sage family, not success green


def shift(r, g, b):
    h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    r, g, b = colorsys.hls_to_rgb(TARGET_HUE, l, min(1.0, s * SAT_GAIN))
    return round(r * 255), round(g * 255), round(b * 255)


def recolour(value):
    changed = False

    def hex_sub(m):
        nonlocal changed
        r, g, b = (int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4))
        if not is_sage(r, g, b):
            return m.group(0)
        changed = True
        return "#%02x%02x%02x" % shift(r, g, b)

    def rgba_sub(m):
        nonlocal changed
        fn, args = m.group(1), [a.strip() for a in m.group(2).split(",")]
        r, g, b = (float(a) for a in args[:3])
        if not is_sage(r, g, b):
            return m.group(0)
        changed = True
        return "%s(%s)" % (fn, ", ".join([str(c) for c in shift(r, g, b)] + args[3:]))

    value = re.sub(r"#([0-9a-fA-F]{6})\b", hex_sub, value)
    value = re.sub(r"\b(rgba?)\(([\d.\s]+,[\d.\s]+,[\d.\s]+(?:,[\d.\s]+)?)\)", rgba_sub, value)
    return value, changed


out = []
for m in re.finditer(r"([^{}@]+)\{([^{}]*)\}", css):
    selector, body = m.group(1).strip(), m.group(2)
    decls = []
    for decl in body.split(";"):
        if ":" not in decl:
            continue
        new, changed = recolour(decl.strip())
        if changed:
            decls.append(new)
    if decls:
        out.append("%s {\n  %s; }" % (selector, ";\n  ".join(decls)))

defines = []
for m in re.finditer(r"@define-color\s+(\S+)\s+([^;]+);", css):
    new, changed = recolour(m.group(2))
    if changed:
        defines.append("@define-color %s %s;" % (m.group(1), new))

BEGIN = "/* ==== BEGIN GENERATED ACCENT (dev/gen-gtk3-accent.py) ==== */"
END = "/* ==== END GENERATED ACCENT ==== */"
block = (BEGIN + "\n/* Yaru %s's sage accent, hue-shifted to slate. Do not edit by hand. */\n\n" % THEME
         + "\n".join(defines) + "\n\n" + "\n\n".join(out) + "\n" + END)

dest = REPO / "gtk-3.0" / "gtk.css"
text = dest.read_text()
if BEGIN in text:
    text = text[:text.index(BEGIN)] + block + text[text.index(END) + len(END):]
else:
    # after the file's header comment
    cut = text.index("*/") + 2
    text = text[:cut] + "\n\n\n" + block + text[cut:]
dest.write_text(text)
print("updated %s: %d rules, %d colour defines" % (dest.relative_to(REPO), len(out), len(defines)))
