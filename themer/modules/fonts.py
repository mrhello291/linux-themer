"""fonts: font files, the font each role uses, the text size, smoothing, which fonts apps
get when they ask for a kind of font, fallbacks, and the profile's own fontconfig rules.

    [[font]]
    family = "JetBrains Mono"
    source = "https://…/JetBrainsMono-2.304.zip"
    files = ["fonts/variable/*.ttf"]          # default: every .ttf/.otf
    roles = ["monospace"]                     # optional: offered for these roles (at the role's size)

    [fonts]
    interface = "Mona Sans 10.5"              # one font, or a list of options (the first is the default)
    document  = "interface"                   # the interface's font, whichever is picked
    monospace = ["JetBrains Mono 10.5", "JetBrainsMono Nerd Font 10.5"]
    titlebar  = "Mona Sans Semi-Bold 10.5"
    scaling   = 1.1                           # text size; left as you have it when not given
    smoothing = "grayscale"                   # grayscale / subpixel / automatic
    fallbacks = ["Noto Color Emoji"]          # for characters the fonts don't have, first first
    every-app = true                          # apps asking for sans-serif / monospace get these too

    fonts/                  font files shipped in the profile
    fontconfig/*.conf       your own fontconfig rules → ~/.config/fontconfig/conf.d/60-themer-<name>.conf

**One font per role.** Each role is a pick, kept in the overlay as
[choose] "fonts/monospace" = "<font>"; "yours" leaves that setting as you have it.
The text size and smoothing are picks too ("fonts/size", "fonts/smoothing").

**Smoothing** sets font-rendering to "manual" along with hinting and antialiasing:
GNOME 47 and later ignore those two unless it is. The older `hinting` and
`antialiasing` keys still work and are read as the matching choice.

**Every app.** GNOME's settings only reach apps that read them. Browsers,
Electron apps and terminals left on their defaults ask fontconfig for
"sans-serif" or "monospace" instead; a rule written from the picks makes those
names mean the interface and monospace fonts (61-themer-fonts.conf, after the
profile's own rules, so those can still change it).

**Fallbacks**, one rule each, in order: for a character the fonts don't have, the
first in the list that has it wins. Where "every app" put the profile's font first
(sans-serif, monospace) they come right after it, before the system's own fonts,
some of which draw emoji in black and white; elsewhere (serif, or with "every app"
off) after everything, since an emoji font first would draw the digits too.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from xml.sax.saxutils import escape

from themer.core import proc
from themer.core.errors import ManifestError
from themer.manifest.toggles import Switch
from themer.modules.base import Finding, Item, Module, Status
from themer.modules.common import file_summary, fingerprint, gstr, interface_key, source_label, tag
from themer.modules.requires import has_font
from themer.ops.dconf import DconfKeyOp
from themer.ops.generated import GeneratedOp
from themer.ops.link import LinkOp
from themer.platform import gvariant as gv
from themer.sources import resolve
from themer.sources.store import key_of

AREA = "fonts"
WM = "/org/gnome/desktop/wm/preferences/"
TITLEBAR, SYSTEM_FONT = WM + "titlebar-font", WM + "titlebar-uses-system-font"
KEYS = {
    "interface": "/org/gnome/desktop/interface/font-name",
    "document": "/org/gnome/desktop/interface/document-font-name",
    "monospace": "/org/gnome/desktop/interface/monospace-font-name",
    "titlebar": TITLEBAR,
}
ROLES = {"interface": "Interface", "document": "Documents", "monospace": "Monospace", "titlebar": "Window titles"}
SAME = "interface"            # a role's pick that follows the interface's font
YOURS = "yours"               # a pick that leaves the setting as you have it
SIZES = ("1.0", "1.1", "1.25", "1.5")
SMOOTHING = {
    "grayscale": ("Grayscale, slight hinting", {"font-antialiasing": "grayscale", "font-hinting": "slight"}),
    "subpixel": ("Subpixel (RGB), slight hinting",
                 {"font-antialiasing": "rgba", "font-hinting": "slight", "font-rgba-order": "rgb"}),
    "automatic": ("Let GNOME decide", {}),
}
GENERICS = {"interface": ("sans-serif", "system-ui"), "monospace": ("monospace",)}
FALLBACK_FOR = ("sans-serif", "serif", "monospace")
FONT_EXT = ("*.ttf", "*.otf", "*.ttc", "*.woff2")
STYLES = {s.lower() for s in (
    "Thin Ultra-Light Extra-Light Light Semi-Light Demi-Light Book Regular Normal Medium Semi-Bold "
    "Demi-Bold Bold Ultra-Bold Extra-Bold Heavy Black Ultra-Black Extra-Black Ultra-Heavy Italic Oblique "
    "Small-Caps Ultra-Condensed Extra-Condensed Condensed Semi-Condensed Semi-Expanded Expanded "
    "Extra-Expanded Ultra-Expanded").split()}
GROUPS = {"size": "Text size · Space picks one", "smoothing": "Smoothing · Space picks one",
          "reach": "Beyond GNOME's own apps",
          "fallbacks": "Fallbacks · for characters the fonts don't have, the first that has one wins · [ ] moves one",
          "files": "Font files · installed for this profile only",
          "rules": "Your own rules (fontconfig)"}


def _slug(family: str) -> str:
    return "".join(c for c in family if c.isalnum() or c in "-_") or "font"


# --- reading a font description ----------------------------------------------------------------
def size_of(desc: str) -> str | None:
    m = re.search(r"\s(\d+(?:\.\d+)?)(px)?\s*$", desc or "")
    return m.group(1) if m else None


def family_of(desc: str) -> str:
    """"Mona Sans Semi-Bold 10.5" → "Mona Sans" (what Pango reads as the family)."""
    words = re.sub(r"\s\d+(?:\.\d+)?(px)?\s*$", "", desc.strip().rstrip(",")).split()
    while len(words) > 1 and words[-1].lower().rstrip(",") in STYLES:
        words.pop()
    return " ".join(words).rstrip(",")


def matched(family: str) -> str | None:
    """The family fontconfig gives for a name ("monospace", "Mona Sans"), or None without fc-match."""
    if not proc.which("fc-match"):
        return None
    out = proc.run(["fc-match", family, "family"], check=False).stdout.strip()
    return out.split(",")[0] if out else None


# --- what the profile offers, and what's picked ------------------------------------------------
def _listed(profile, role: str) -> list[str]:
    v = profile.section("fonts").get(role)
    vals = v if isinstance(v, list) else ([v] if v else [])
    for x in vals:
        if not isinstance(x, str):
            raise ManifestError(f"[fonts] {role}: give font names in quotes, e.g. \"Mona Sans 10.5\"")
    return vals


def _added(profile, role: str, listed: list[str]) -> list[str]:
    """Options from [[font]] tables that name the role, at the size of the role's own font."""
    size = next((size_of(v) for v in listed if size_of(v)), None) or "11"
    return [f"{f['family']} {size}" for f in profile.section("font", [])
            if f.get("family") and role in f.get("roles", [])]


def roles(profile) -> list[str]:
    """The roles the profile sets (or offers a font for), in display order."""
    sec = profile.section("fonts")
    return [r for r in ROLES if r in sec or any(r in f.get("roles", []) for f in profile.section("font", []))]


def options(profile, role: str) -> list[str]:
    listed = _listed(profile, role)
    out = listed + _added(profile, role, listed)
    if role in ("document", "titlebar"):
        out.append(SAME)
    return list(dict.fromkeys(out + [YOURS]))


def default(profile, role: str) -> str:
    return options(profile, role)[0]


def picked(profile, role: str) -> str:
    want = profile.chosen.get(f"{AREA}/{role}")
    return want if want in options(profile, role) else default(profile, role)


def font_of(profile, role: str) -> str | None:
    """The font a role ends up with (None: left as you have it)."""
    v = picked(profile, role)
    if v == YOURS or (v == SAME and role == "interface"):
        return None
    if v == SAME:
        return font_of(profile, "interface") if "interface" in roles(profile) else None
    return v


def _norm(v) -> str:
    try:
        return repr(float(v))
    except (TypeError, ValueError):
        raise ManifestError(f"[fonts] scaling should be a number, like 1.1 (not {v!r})") from None


def size_options(profile) -> list[str]:
    sec = profile.section("fonts")
    own = [_norm(sec["scaling"])] if "scaling" in sec else []
    return sorted(set(SIZES) | set(own), key=float) + [YOURS]


def size_default(profile) -> str:
    sec = profile.section("fonts")
    return _norm(sec["scaling"]) if "scaling" in sec else YOURS


def _profile_smoothing(sec) -> str:
    if "smoothing" in sec:
        if sec["smoothing"] not in SMOOTHING:
            raise ManifestError(f"[fonts] smoothing = {sec['smoothing']!r}: one of {', '.join(SMOOTHING)}")
        return sec["smoothing"]
    if "hinting" in sec or "antialiasing" in sec:
        aa, h = sec.get("antialiasing", "grayscale"), sec.get("hinting", "slight")
        return {("grayscale", "slight"): "grayscale", ("rgba", "slight"): "subpixel"}.get((aa, h), "profile")
    return YOURS


def smoothing_options(profile) -> list[str]:
    own = _profile_smoothing(profile.section("fonts"))
    return (["profile"] if own == "profile" else []) + list(SMOOTHING) + [YOURS]


def smoothing_default(profile) -> str:
    return _profile_smoothing(profile.section("fonts"))


def smoothing_label(sec, v: str) -> str:
    if v == "profile":
        return f"The profile's: {sec.get('antialiasing', 'grayscale')}, {sec.get('hinting', 'slight')} hinting"
    return SMOOTHING[v][0] if v in SMOOTHING else "Leave mine"


def smoothing_keys(sec, v: str) -> dict[str, str]:
    if v == "profile":
        keys = {"font-antialiasing": sec.get("antialiasing", "grayscale"), "font-hinting": sec.get("hinting", "slight")}
    else:
        keys = dict(SMOOTHING.get(v, (None, {}))[1])
    return {"font-rendering": "automatic" if v == "automatic" else "manual", **keys}


def _pick(profile, group: str, opts: list[str], default: str) -> str:
    want = profile.chosen.get(f"{AREA}/{group}")
    return want if want in opts else default


def size_pick(profile) -> str:
    return _pick(profile, "size", size_options(profile), size_default(profile))


def smoothing_pick(profile) -> str:
    return _pick(profile, "smoothing", smoothing_options(profile), smoothing_default(profile))


def fallbacks(profile) -> list[str]:
    """The fallback fonts in the order in effect, first first."""
    names = [str(n) for n in profile.section("fonts").get("fallbacks", [])]
    saved = [n for n in profile.order.get(AREA, []) if n in names]
    return saved + [n for n in names if n not in saved]


def generic_map(profile) -> dict[str, str]:
    """{"sans-serif": "Mona Sans", …}: what the generic names mean with "every app" on."""
    out = {}
    for role, generics in GENERICS.items():
        font = font_of(profile, role) if role in roles(profile) else None
        for g in generics if font else ():
            out[g] = family_of(font)
    return out


def declared(profile) -> set[str]:
    return {f["family"].lower() for f in profile.section("font", []) if f.get("family")}


def _title(v: str) -> str:
    return {SAME: "Same as interface", YOURS: "Leave mine"}.get(v, v)


def _size_title(v: str) -> str:
    return "Leave mine" if v == YOURS else f"{round(float(v) * 100)}%"


class Fonts(Module):
    name = AREA
    title = "Fonts"
    summary = "The font for each role, text size, smoothing, fallbacks, and the font files"
    triggers = ("font", "fonts", "fontconfig")

    def group_titles(self, profile, paths):
        return {**{f"role:{r}": f"{t} · Space picks one" for r, t in ROLES.items()}, **GROUPS}

    def movable(self, profile, paths):
        return [f"{AREA}/fallback/{n}" for n in fallbacks(profile)]

    def order_prefix(self, profile, paths):
        return f"{AREA}/fallback/"

    def picks(self, profile, paths):
        out = {f"{AREA}/{r}": (picked(profile, r), default(profile, r)) for r in roles(profile)}
        if profile.section("fonts"):
            out[f"{AREA}/size"] = (size_pick(profile), size_default(profile))
            out[f"{AREA}/smoothing"] = (smoothing_pick(profile), smoothing_default(profile))
        return out

    def running(self, dconf, group):
        role = group.removeprefix(f"{AREA}/")

        def read(key):
            text = dconf.effective(key)
            try:
                return gv.parse(text).unpack() if text else None
            except Exception:
                return None

        if role == "titlebar" and read(SYSTEM_FONT):
            return SAME
        if role in KEYS:
            v = read(KEYS[role])
            return v if isinstance(v, str) else None
        if role == "size":
            v = read("/org/gnome/desktop/interface/text-scaling-factor")
            return repr(float(v)) if isinstance(v, float) else None
        return None

    def items(self, profile, paths):
        sec = profile.section("fonts")
        out = []
        for role in roles(profile):
            group = f"{AREA}/{role}"
            for v in options(profile, role):
                desc = {SAME: f"The interface's font, whichever is picked, for {ROLES[role].lower()}",
                        YOURS: "themer leaves this setting as you have it"}.get(
                    v, f"{ROLES[role]}: {v}")
                source = "" if v in (SAME, YOURS) else (
                    "[fonts] in theme.toml" if v in _listed(profile, role) else "a [[font]] that offers it")
                out.append(Item(f"{AREA}/{role}/{v}", _title(v), desc, source, group=f"role:{role}",
                                pick=v, pick_group=group))
        if sec:
            for v in size_options(profile):
                out.append(Item(f"{AREA}/size/{v}", _size_title(v),
                                "Leaves the text size as you have it" if v == YOURS else
                                f"Every font {_size_title(v)} of its size (text-scaling-factor)",
                                "[fonts] scaling in theme.toml" if "scaling" in sec and v == _norm(sec["scaling"])
                                else "", group="size", pick=v, pick_group=f"{AREA}/size"))
            for v in smoothing_options(profile):
                keys = smoothing_keys(sec, v)
                out.append(Item(f"{AREA}/smoothing/{v}", smoothing_label(sec, v),
                                "themer leaves smoothing as you have it" if v == YOURS else
                                "GNOME picks smoothing and hinting for your screen" if v == "automatic" else
                                "Sets " + ", ".join(f"{k} {val}" for k, val in keys.items()),
                                "", group="smoothing", pick=v, pick_group=f"{AREA}/smoothing"))
        if any(r in roles(profile) for r in GENERICS):
            out.append(Item(f"{AREA}/every-app", "Every app uses these",
                            "Apps that ask for a kind of font instead of naming one (browsers, Electron apps, "
                            "terminals left on their defaults) get the interface and monospace fonts too: a "
                            "fontconfig rule makes sans-serif and monospace mean them",
                            "~/.config/fontconfig/conf.d/61-themer-fonts.conf",
                            (Switch("flag", "fonts.every-app"),), group="reach"))
        for name in fallbacks(profile):
            out.append(Item(f"{AREA}/fallback/{name}", name,
                            f"Used for characters the fonts before it don't have (emoji, symbols, other scripts)",
                            "[fonts] fallbacks in theme.toml", (Switch("value", "fonts.fallbacks", name),),
                            group="fallbacks"))
        for font in profile.section("font", []):
            fam = font.get("family")
            if not fam:
                continue
            files = font["source"] if isinstance(font.get("source"), list) else [font.get("source")]
            out.append(Item(f"{AREA}/{fam}", fam, font.get("description") or
                            f"Font files, installed for this profile only ({len(files)} download"
                            f"{'s' if len(files) != 1 else ''})", source_label(font.get("source", "")),
                            (Switch("entry", "font", ("family", fam)),), group="files"))
        local = profile.file("fonts")
        if local and local.is_dir():
            out.append(Item(f"{AREA}/files", "The profile's font files", "Fonts shipped in the profile's fonts/",
                            "fonts/", (Switch("file", "fonts"),), group="files"))
        for rel, src in profile.files("fontconfig", "*.conf").items():
            out.append(Item(f"{AREA}/rules/{rel}", rel, file_summary(src) or "Fontconfig rules",
                            f"fontconfig/{rel}", (Switch("file", f"fontconfig/{rel}"),), group="rules"))
        return out

    # --- planning ---------------------------------------------------------------------------
    def plan(self, pc):
        profile = pc.profile
        sec = profile.section("fonts")
        ops = self._files(pc)
        for role in roles(profile):
            v, font = picked(profile, role), font_of(profile, role)
            key = f"{AREA}/{role}/{v}"
            if role == "titlebar" and v == SAME:
                ops += tag([DconfKeyOp(SYSTEM_FONT, "true")], key)
            elif font and role == "titlebar":
                ops += tag([DconfKeyOp(SYSTEM_FONT, "false"), DconfKeyOp(TITLEBAR, gstr(font))], key)
            elif font:
                ops += tag([DconfKeyOp(KEYS[role], gstr(font))], key)
        if sec:
            size = size_pick(profile)
            if size != YOURS:
                ops += tag([interface_key("text-scaling-factor", size)], f"{AREA}/size/{size}")
            smooth = smoothing_pick(profile)
            if smooth != YOURS:
                ops += tag([interface_key(k, gstr(v)) for k, v in smoothing_keys(sec, smooth).items()],
                           f"{AREA}/smoothing/{smooth}")
        conf = pc.paths.config_home / "fontconfig" / "conf.d"
        every = sec.get("every-app", True) is not False
        generic = generic_map(profile) if every else {}
        if generic:
            text = _rules({g: [fam] for g, fam in generic.items()}, "prefer",
                          "Apps asking for a kind of font get the profile's")
            ops += tag([GeneratedOp(conf / "61-themer-fonts.conf", fingerprint(text),
                                    lambda out, t=text: out.write_text(t), owned=False, effects=("fonts",))],
                       f"{AREA}/every-app")
        for n, name in enumerate(fallbacks(profile), 1):
            # right after the profile's font where "every app" put one first; after everything
            # elsewhere (an emoji font first would draw the digits too)
            after = [g for g in ("sans-serif", "system-ui", "monospace") if g in generic]
            text = _rules({g: [name] for g in after}, "prefer",
                          f"Fallback {n}: {name}, for characters the fonts before it don't have")
            rest = [g for g in FALLBACK_FOR if g not in generic]
            text = _merge(text, _rules({g: [name] for g in rest}, "default", "")) if after else \
                _rules({g: [name] for g in rest}, "default",
                       f"Fallback {n}: {name}, for characters the fonts before it don't have")
            ops += tag([GeneratedOp(conf / f"62-themer-fallback-{n:02d}-{_slug(name)}.conf", fingerprint(text),
                                    lambda out, t=text: out.write_text(t), owned=False, effects=("fonts",))],
                       f"{AREA}/fallback/{name}")
        for rel, src in profile.files("fontconfig", "*.conf").items():
            ops += tag([LinkOp(src, conf / f"60-themer-{rel.replace('/', '-')}", effects=("fonts",))],
                       f"{AREA}/rules/{rel}")
        return ops

    def _files(self, pc) -> list:
        """A link per font, named after the font and its version, never after the profile: any
        change in the fonts folder makes every open GTK app reload its fonts, and a terminal
        that draws at that moment can crash (Ptyxis does). So profiles with the same fonts
        share the links, and one that's there already stays where it is, whatever its name."""
        ops = []
        base = pc.paths.fonts / "themer"
        there = {e["spec"]["src"]: Path(e["spec"]["dest"]) for e in pc.ledger.ordered()
                 if e["kind"] == "link" and pc.paths.fonts in Path(e["spec"]["dest"]).parents}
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
            dest = there.get(str(built)) or base / f"{_slug(fam)}-{built.name[:8]}"
            ops += tag([LinkOp(built, dest, effects=("fonts",))], f"{AREA}/{fam}")
        local = pc.profile.file("fonts")
        if local and local.is_dir():
            dest = there.get(str(local)) or base / f"files-{pc.profile.id}"
            ops += tag([LinkOp(local, dest, effects=("fonts",))], f"{AREA}/files")
        return ops

    # --- facts for show / ui / doctor ----------------------------------------------------------
    def status(self, pc, item, profile):
        rest = item.key.removeprefix(f"{AREA}/")
        role = item.pick_group.removeprefix(f"{AREA}/") if item.pick is not None else None
        if role in ROLES:
            if item.pick != picked(profile, role):
                return None
            font = font_of(profile, role)
            if item.pick == SAME:
                return Status(None, [] if font else ["Your interface font is left as you have it, so this is too"],
                              font or "")
            return Status(None, self._missing(profile, family_of(font)) if font else [])
        if item.key == f"{AREA}/every-app":
            generic = generic_map(profile)
            notes = []
            dest = pc.paths.config_home / "fontconfig" / "conf.d" / "61-themer-fonts.conf"
            if dest.exists():
                for g in ("sans-serif", "monospace"):
                    got = matched(g)
                    if g in generic and got and got.lower() != generic[g].lower():
                        notes.append(f"! fontconfig gives {got} for {g}, not {generic[g]}: "
                                     + ("it isn't installed" if not has_font(generic[g]) else "another rule wins"))
            return Status(None, notes, " · ".join(f"{g} → {f}" for g, f in generic.items() if g != "system-ui"))
        if item.group == "fallbacks":
            name = rest.removeprefix("fallback/")
            notes = self._missing(profile, name)
            return Status(None, notes, "not installed" if any(n.startswith("!") for n in notes) else "")
        if item.group == "files" and rest != "files":
            used = [ROLES[r].lower() for r in roles(profile)
                    if font_of(profile, r) and family_of(font_of(profile, r)).lower() == rest.lower()]
            used += ["a fallback"] if rest in fallbacks(profile) else []
            if not used:
                return Status(None, ["! No role or fallback uses it: it's installed for nothing"], "used by nothing")
            return Status(None, [], "used by " + ", ".join(used))
        return None

    def _missing(self, profile, family: str) -> list[str]:
        if has_font(family):
            return []
        if family.lower() in declared(profile):
            return ["Installed by the next apply"]
        got = matched(family)
        return [f"! {family} isn't installed: fontconfig gives {got or 'another font'} instead"]

    def checks(self, pc):
        out = []
        for font in pc.profile.section("font", []):
            ok = has_font(font["family"])
            out.append(Finding(self.name, "ok" if ok else "warn", f"font {font['family']}",
                               "installed" if ok else "not visible to fontconfig", "fc-cache -f"))
        for role in roles(pc.profile):
            font = font_of(pc.profile, role)
            if font and font.lower() not in declared(pc.profile) and not has_font(family_of(font)):
                out.append(Finding(self.name, "warn", f"{ROLES[role].lower()} font {family_of(font)}",
                                   f"not installed: fontconfig gives {matched(family_of(font)) or 'another font'}",
                                   f"themer pick fonts/{role} <another>"))
        return out


def _rules(families: dict[str, list[str]], how: str, comment: str) -> str:
    binding = ' binding="same"' if how == "prefer" else ""     # as strong as the name asked for
    comment = f"<!-- {escape(comment)}. Written by linux-themer; removed with the profile. -->\n" if comment else ""
    body = "".join(f"  <alias{binding}>\n    <family>{escape(g)}</family>\n    <{how}>"
                   + "".join(f"<family>{escape(f)}</family>" for f in fams) + f"</{how}>\n  </alias>\n"
                   for g, fams in families.items())
    return ("<?xml version=\"1.0\"?>\n<!DOCTYPE fontconfig SYSTEM \"urn:fontconfig:fonts.dtd\">\n"
            f"{comment}<fontconfig>\n{body}</fontconfig>\n")


def _merge(a: str, b: str) -> str:
    """Two rule files' aliases in one."""
    return a.replace("</fontconfig>\n", b.split("<fontconfig>\n", 1)[1])


def report(profile) -> list[dict]:
    """For `themer fonts which`: each role, what's picked, and what fontconfig gives."""
    rows = []
    for role in roles(profile):
        font = font_of(profile, role)
        fam = family_of(font) if font else None
        rows.append({"role": role, "title": ROLES[role], "pick": picked(profile, role), "font": font,
                     "family": fam, "gets": matched(fam) if fam else None})
    return rows
