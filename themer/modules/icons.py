"""icons: the icon theme themer builds from the profile's own icons and its icon packs,
the packs' variants, and the pointer.

    [icons]
    theme = "Graphite"                  # the theme's name (icon-theme); default: the profile's
    inherits = ["Adwaita", "hicolor"]   # fallbacks, after everything below
    cursor = "Bibata-Modern-Ice"        # the pointer used until the person picks another
    cursor-size = 24
    prefer = { firefox = "Numix-Circle" }   # exceptions; the person's go in the overlay's [prefer]

    [[icons.pack]]                      # an icon pack built from a download
    name = "Graphite-Colloid"
    source = "https://…/tarball/<commit>"
    steps = [ …, { replace = […], in = "…", variant = "Dark" } ]    # a step only one variant has
    variants = ["Dark", "Light"]        # optional: one is used, the first unless picked

    [[icons.pack]]                      # a pointer, built from a download
    name = "Bibata-Modern-Ice"
    kind = "cursor"

    icons/overrides/        the profile's own icons, laid out like a theme (scalable/apps/foo.svg)
    icons/aliases.txt       "app-icon-name  existing-icon-name" per line
    icons/packs/<Name>/     an icon pack as a folder (a downloaded theme dropped in as it is),
                            or one folder per variant in it, each with its index.theme
    icons/cursors/<Name>/   a pointer as a folder

**The order decides.** For every icon name, the first that has it wins: the
profile's own icons, then the packs in order. That's the order of [[icons.pack]],
then icons/packs/ folders; packs added in the overlay come first, and the
overlay's [order] icons = [...] changes it. An exception ([prefer]) takes one
icon from a pack that wouldn't win it, even over the profile's own icons.

**themer decides every icon itself.** It builds one theme holding a link to each
winner (in a folder per pack, with that pack's folder settings), so GTK 3,
GTK 4, GNOME Shell and Qt all show the same icon. Left to their own lookup, a
pack's own fallbacks (Adwaita) would come before the next pack, and a pack with
an icon only as a small bitmap would beat a later pack's scalable one. Packs
are also linked into ~/.local/share/icons as they are.

**The pointer** isn't combined with anything: one is used. The profile's pointers
(and [icons] cursor, which may name one the system has) are picks, kept in the
overlay as [choose] cursor = "<Name>"; "yours" leaves the pointer as it is.
"""
from __future__ import annotations

import configparser
import os
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from themer.core import proc
from themer.core.errors import ManifestError
from themer.manifest.toggles import Switch
from themer.modules.base import Finding, Item, Module, Status
from themer.modules.common import file_summary, fingerprint, gstr, interface_key, source_label, tag
from themer.ops.generated import GeneratedOp
from themer.ops.link import LinkOp
from themer.platform import gvariant as gv
from themer.sources import resolve, steps
from themer.sources.store import key_of

AREA = "icons"
THEME_KEY, OWN_KEY, PREFER_KEY = "icons/theme", "icons/own", "icons/prefer"
CURSOR = "cursor"                      # the [choose] key of the pointer
YOURS = "yours"                        # the pointer pick that leaves it alone
POINTER = "pointer"                    # the item group of the pointer
EXTS = (".svg", ".png", ".xpm")
SMALL = 24                             # an app icon only this big (or less) is "a small bitmap"
CONTEXTS = {"apps": "Applications", "places": "Places", "devices": "Devices", "status": "Status",
            "actions": "Actions", "mimetypes": "MimeTypes", "categories": "Categories",
            "emblems": "Emblems", "panel": "Status"}


def icon_cache(folder: Path) -> None:
    if (folder / "index.theme").exists() and proc.which("gtk-update-icon-cache"):
        proc.run(["gtk-update-icon-cache", "-q", "-f", "-t", str(folder)], check=False, timeout=300)


def _dir_entry(rel: str) -> str:
    """An index.theme section for one of the profile's own folders, from its path."""
    parts = rel.split("/")
    size_part = next((p for p in parts if p == "scalable" or p[:1].isdigit()), "scalable")
    ctx = next((CONTEXTS[p] for p in parts if p in CONTEXTS), "Applications")
    if size_part == "scalable":
        return f"[{rel}]\nSize=48\nMinSize=8\nMaxSize=512\nType=Scalable\nContext={ctx}\n"
    size = size_part.split("x")[0].split("@")[0]
    return f"[{rel}]\nSize={size}\nType=Fixed\nContext={ctx}\n"


def _n(n: int) -> str:
    return f"{n:,}"


# --- what the profile has ----------------------------------------------------------
@dataclass
class Pack:
    name: str
    kind: str                      # "icons" / "cursor"
    variants: list[str]
    added: bool                    # only in the person's overlay
    spec: dict | None = None       # its [[icons.pack]] table: built from a download
    rel: str = ""                  # or its folder: "icons/packs/<Name>"

    @property
    def key(self) -> str:
        return f"{AREA}/{self.name}" if self.kind == "icons" else f"{AREA}/cursor/{self.name}"

    @property
    def choose_key(self) -> str:   # [choose] key of its variant
        return f"{AREA}/{self.name}"


def _local_variants(folder: Path) -> list[str] | None:
    """[] for a theme folder, its variants for a folder of theme folders, None for neither."""
    if (folder / "index.theme").is_file():
        return []
    subs = sorted(p.name for p in folder.iterdir() if (p / "index.theme").is_file()) if folder.is_dir() else []
    return subs or None


def packs(profile, paths) -> list[Pack]:
    """Every icon pack and pointer the profile has, in the order they're written."""
    sec = profile.section("icons")
    overlay = str(paths.overlay(profile.id)) + os.sep
    out, seen = [], set()

    def add(pack: Pack):
        if pack.name in seen:
            raise ManifestError(f"two icon packs or pointers are called {pack.name!r}")
        seen.add(pack.name)
        out.append(pack)

    for spec in sec.get("pack", []):
        if "name" not in spec or "source" not in spec:
            raise ManifestError("[[icons.pack]] needs name and source")
        kind = spec.get("kind") or ("cursor" if spec["name"] == sec.get("cursor") else "icons")
        if kind not in ("icons", "cursor"):
            raise ManifestError(f"[[icons.pack]] {spec['name']}: kind is icons or cursor, not {kind!r}")
        variants = [str(v) for v in spec.get("variants", [])]
        for st in spec.get("steps", []):
            for v in _step_variants(st):
                if v not in variants:
                    raise ManifestError(f"[[icons.pack]] {spec['name']}: a step is for variant {v!r}, "
                                        f"which isn't in its variants ({', '.join(variants) or 'none'})")
        add(Pack(spec["name"], kind, variants, spec["name"] in profile.added_packs, spec=spec))
    for sub, kind in (("icons/packs", "icons"), ("icons/cursors", "cursor")):
        for name, folder in profile.dirs(sub).items():
            rel = f"{sub}/{name}"
            variants = _local_variants(folder)
            if variants is None:
                raise ManifestError(f"{folder}: not an icon theme (no index.theme, nor folders that have one)")
            added = all(str(p).startswith(overlay) for p in profile.providers(rel))
            add(Pack(name, kind, variants, added, rel=rel))
    return out


def _step_variants(step: dict) -> list[str]:
    v = step.get("variant")
    return [] if v is None else ([v] if isinstance(v, str) else list(v))


def steps_for(spec: dict, variant: str | None) -> list[dict]:
    """A pack's build steps for one variant: the shared ones and that variant's own."""
    out = []
    for st in spec.get("steps", []):
        vs = _step_variants(st)
        if vs and variant not in vs:
            continue
        out.append({k: v for k, v in st.items() if k != "variant"} if vs else st)
    return out


def icon_order(profile, found: list[Pack]) -> list[str]:
    """The icon packs' names in the order in effect, first first."""
    icon = [p for p in found if p.kind == "icons"]
    names = [p.name for p in icon]
    saved = [n for n in profile.order.get(AREA, []) if n in names]
    new_added = [p.name for p in icon if p.added and p.name not in saved]
    rest = [p.name for p in icon if not p.added and p.name not in saved]
    return new_added + saved + rest


def variant_of(profile, pack: Pack) -> str | None:
    if not pack.variants:
        return None
    want = profile.chosen.get(pack.choose_key)
    return want if want in pack.variants else pack.variants[0]


def cursor_names(profile, found: list[Pack]) -> list[str]:
    names = [p.name for p in found if p.kind == "cursor"]
    named = profile.section("icons").get("cursor")
    return names + ([named] if named and named not in names else [])


def cursor_default(profile, found: list[Pack]) -> str | None:
    names = cursor_names(profile, found)
    named = profile.section("icons").get("cursor")
    return named if named in names else (names[0] if names else None)


def cursor_pick(profile, found: list[Pack]) -> str | None:
    want = profile.chosen.get(CURSOR)
    return want if want == YOURS or want in cursor_names(profile, found) else cursor_default(profile, found)


def prefer_of(profile) -> dict[str, str]:
    """Exceptions: the profile's ([icons] prefer), then the person's ([prefer]) on top."""
    return {**{str(k): str(v) for k, v in profile.section("icons").get("prefer", {}).items()},
            **profile.prefer}


def theme_name(profile) -> str:
    return profile.section("icons").get("theme") or profile.name


# --- a theme folder's icons ----------------------------------------------------------------
@dataclass
class Index:
    folder: Path
    dirs: dict[str, dict[str, str]]            # folder → its index.theme settings
    icons: dict[str, list[str]]                # icon name → its files ("scalable/apps/x.svg")
    inherits: list[str]
    big: set[str] = field(default_factory=set)     # names it has scalable, or at 48px and up
    apps: set[str] = field(default_factory=set)    # names it has in an Applications folder


_INDEX: dict[tuple, Index] = {}


def read_index(folder: Path) -> Index:
    """The icons of a theme folder, as GTK sees them: in the folders index.theme lists."""
    f = folder / "index.theme"
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    try:
        cp.read(f, encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError) as e:
        raise ManifestError(f"{f}: {e}") from None
    if not cp.has_section("Icon Theme"):
        raise ManifestError(f"{f}: not an icon theme (no [Icon Theme] section)")
    head = cp["Icon Theme"]
    dirs = [d.strip() for key in ("Directories", "ScaledDirectories")
            for d in head.get(key, "").split(",") if d.strip()]
    stamp = (str(folder), *(_mtime(folder / d) for d in [""] + dirs))
    if stamp in _INDEX:
        return _INDEX[stamp]
    idx = Index(folder, {}, {}, [i.strip() for i in head.get("Inherits", "").split(",") if i.strip()])
    for d in dict.fromkeys(dirs):
        if not cp.has_section(d) or not (folder / d).is_dir():
            continue
        sec = dict(cp[d])
        idx.dirs[d] = sec
        big = sec.get("Type") == "Scalable" or _int(sec.get("Size")) >= 48
        app = sec.get("Context") == "Applications"
        for entry in os.listdir(folder / d):
            stem, ext = os.path.splitext(entry)
            if ext in EXTS:
                idx.icons.setdefault(stem, []).append(f"{d}/{entry}")
                if big:
                    idx.big.add(stem)
                if app:
                    idx.apps.add(stem)
    _INDEX[stamp] = idx
    return idx


def _mtime(p: Path) -> int:
    try:
        return p.stat().st_mtime_ns
    except OSError:
        return 0


def _int(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


# --- deciding every icon ---------------------------------------------------------------------
@dataclass
class Decision:
    winner: dict[str, str]                 # icon name → the pack that supplies it ("" = the profile's own)
    by_exception: set[str]                 # names an exception decided
    stats: dict[str, dict]                 # pack → {"total", "supplies", "taken": Counter(by whom)}
    small: dict[str, list[str]]            # pack → app icons it wins only as a small bitmap
    problems: list[str]                    # exceptions that can't be kept


OWN = ""                                   # the profile's own icons, in a Decision


def decide(own: set[str], order: list[tuple[str, Index]], prefer: dict[str, str]) -> Decision:
    winner = {n: OWN for n in own}
    for name, idx in order:
        for n in idx.icons:
            winner.setdefault(n, name)
    by_exception, problems = set(), []
    indexes = dict(order)
    for icon, pack in prefer.items():
        if pack not in indexes:
            problems.append(f"{icon}: there's no icon pack called {pack}")
        elif icon not in indexes[pack].icons:
            problems.append(f"{icon}: {pack} has no icon by that name")
        else:
            winner[icon] = pack
            by_exception.add(icon)
    stats = {}
    for name, idx in order:
        taken = Counter("your exceptions" if n in by_exception else (winner[n] or "the profile's own icons")
                        for n in idx.icons if winner[n] != name)
        stats[name] = {"total": len(idx.icons), "supplies": len(idx.icons) - sum(taken.values()),
                       "taken": taken}
    stats[OWN] = {"total": len(own), "supplies": sum(1 for n in own if winner[n] == OWN),
                  "taken": Counter("your exceptions" for n in own if winner[n] != OWN)}
    small: dict[str, list[str]] = {}
    for i, (name, idx) in enumerate(order):
        later = [x for _, x in order[i + 1:]]
        for n in sorted(idx.apps - idx.big):
            if winner.get(n) == name and n not in by_exception and any(n in x.big for x in later):
                small.setdefault(name, []).append(n)
    return Decision(winner, by_exception, stats, small, problems)


def best_file(idx: Index, name: str) -> str | None:
    """Its scalable file if it has one, else its biggest."""
    files = idx.icons.get(name, [])

    def rank(rel):
        sec = idx.dirs.get(rel.rsplit("/", 1)[0], {})
        return (sec.get("Type") == "Scalable", _int(sec.get("Size")), rel.endswith(".svg"))
    return max(files, key=rank) if files else None


# --- the module ------------------------------------------------------------------------------
class Icons(Module):
    name = AREA
    title = "Icons"
    summary = "The icon theme themer builds from the profile's icons and packs, and the pointer"
    triggers = ("icons",)
    ORDER_HEADING = "Order · the first that has an icon wins · [ ] moves a pack"

    def group_titles(self, profile, paths):
        out = {"": self.ORDER_HEADING, POINTER: "Pointer · Space picks one"}
        for p in packs(profile, paths):
            if p.kind == "icons" and p.variants:
                out[f"variants:{p.name}"] = f"{p.name} · Space picks a variant"
        return out

    def movable(self, profile, paths):
        return [f"{AREA}/{n}" for n in icon_order(profile, packs(profile, paths))]

    def picks(self, profile, paths):
        found = packs(profile, paths)
        out = {p.choose_key: (variant_of(profile, p), p.variants[0])
               for p in found if p.kind == "icons" and p.variants}
        if cursor_names(profile, found):
            out[CURSOR] = (cursor_pick(profile, found), cursor_default(profile, found))
        return out

    def running(self, dconf, group):
        if group != CURSOR:
            return None
        text = dconf.effective("/org/gnome/desktop/interface/cursor-theme")
        try:
            return gv.parse(text).get_string() if text else ""
        except Exception:
            return None

    def items(self, profile, paths):
        sec = profile.section("icons")
        found = packs(profile, paths)
        by_name = {p.name: p for p in found}
        order = icon_order(profile, found)
        overrides = profile.files("icons/overrides")
        aliases = profile.file("icons/aliases.txt")
        prefer = prefer_of(profile)
        out = []
        if self._combined_wanted(profile, order, overrides, aliases, prefer):
            fallbacks = sec.get("inherits", ["Adwaita", "hicolor"])
            out.append(Item(THEME_KEY, f"Icon theme {theme_name(profile)}",
                            "The one icon theme your desktop is set to. themer builds it: for each icon, the "
                            "first below that has it wins (the profile's own icons, then the packs in order), "
                            f"then {', '.join(fallbacks)} for anything none of them has. It goes with the area",
                            "", locked=True))
        if prefer:
            yours = sum(1 for k in prefer if k in profile.prefer)
            out.append(Item(PREFER_KEY, "Exceptions",
                            "Icons taken from a pack that wouldn't win them: "
                            + ", ".join(f"{k} from {v}" for k, v in prefer.items()),
                            ("your overlay's [prefer]" if yours else "")
                            + (" · " if yours and yours < len(prefer) else "")
                            + ("[icons] prefer in theme.toml" if yours < len(prefer) else ""), locked=True))
        if overrides or aliases:
            n = len(overrides)
            desc = file_summary(aliases) if not n else \
                f"{n} icon{'s' if n != 1 else ''} for apps the packs don't cover" + \
                (", plus aliases" if aliases else "")
            out.append(Item(OWN_KEY, "The profile's own icons", desc,
                            "icons/overrides" + (", icons/aliases.txt" if aliases else ""),
                            (Switch("file", "icons/overrides"), Switch("file", "icons/aliases.txt"))))
        for name in order:
            p = by_name[name]
            v = variant_of(profile, p)
            out.append(Item(p.key, p.name + (f" · {v}" if v else ""), self._description(profile, p),
                            self._source(paths, profile, p), self._switches(p)))
        for p in found:
            if p.kind == "icons" and p.variants:
                for v in p.variants:
                    out.append(Item(f"{p.key}/{v}", v, f"{p.name}'s {v} variant", "", group=f"variants:{p.name}",
                                    pick=v, pick_group=p.choose_key))
        cursors = cursor_names(profile, found)
        default = cursor_default(profile, found)
        for name in cursors:
            p = by_name.get(name)
            source = (self._source(paths, profile, p) if p else "installed on the system")
            out.append(Item(f"{AREA}/cursor/{name}", name,
                            self._description(profile, p) if p else
                            "The mouse pointer (cursor-theme), for X11 apps too",
                            source + (" · the profile's default" if name == default else ""),
                            group=POINTER, pick=name, pick_group=CURSOR))
        if cursors:
            out.append(Item(f"{AREA}/cursor/{YOURS}", "Leave the pointer as you have it",
                            "themer doesn't set the pointer at all", "", group=POINTER, pick=YOURS,
                            pick_group=CURSOR))
        return out

    def _combined_wanted(self, profile, order, overrides, aliases, prefer) -> bool:
        return bool(profile.section("icons").get("theme") or overrides or aliases or prefer or len(order) > 1)

    def _description(self, profile, p: Pack) -> str:
        fallback = "A pointer (cursor-theme), for X11 apps too" if p.kind == "cursor" else "An icon pack"
        if p.spec:
            return p.spec.get("description") or fallback
        folder = profile.file(p.rel)
        index = folder / (p.variants[0] if p.variants else "") / "index.theme"
        cp = configparser.RawConfigParser(strict=False, interpolation=None)
        try:
            cp.read(index, encoding="utf-8")
            return cp.get("Icon Theme", "Comment", fallback="") or fallback
        except (configparser.Error, UnicodeDecodeError):
            return fallback

    def _source(self, paths, profile, p: Pack) -> str:
        if p.spec:
            where = source_label(p.spec.get("source", ""))
            return where + (" · in your overlay" if p.added else "")
        folder = profile.file(p.rel)
        return (paths.show(folder) + "/" if p.added else f"{p.rel}/")

    def _switches(self, p: Pack) -> tuple:
        return (Switch("entry", "icons.pack", ("name", p.name)),) if p.spec else (Switch("file", p.rel),)

    # --- planning ---------------------------------------------------------------------------
    def _folder(self, pc, p: Pack, variant: str | None) -> Path:
        """The pack's files: built into the store from its download, or its folder."""
        if not p.spec:
            folder = pc.profile.file(p.rel)
            return folder / variant if variant else folder
        spec = p.spec
        raw, pin = resolve.unpack(pc.store, "icons", p.name, spec["source"], sha256=spec.get("sha256"),
                                  strip=spec.get("strip", 0), pins=pc.facts["pins"],
                                  profile_root=pc.profile.root, console=pc.console)
        build_steps = steps_for(spec, variant)
        key = key_of(pin, build_steps)

        def build(out, raw=raw, build_steps=build_steps):
            steps.run(raw, out, build_steps)
            icon_cache(out)

        return pc.store.ensure("icons", p.name, key, build)

    def plan(self, pc):
        profile = pc.profile
        sec = profile.section("icons")
        found = packs(profile, pc.paths)
        by_name = {p.name: p for p in found}
        order = icon_order(profile, found)
        ops, folders = [], {}
        for name in order:
            p = by_name[name]
            folders[name] = self._folder(pc, p, variant_of(profile, p))
            ops += tag([LinkOp(folders[name], pc.paths.icons / name)], p.key)
        indexes = [(n, read_index(folders[n])) for n in order]
        overrides = profile.files("icons/overrides")
        own_names = {Path(r).stem for r in overrides}
        aliases_txt = self._aliases_txt(pc)
        prefer = prefer_of(profile)
        decision = decide(own_names | set(aliases_txt), indexes, prefer)
        pc.facts["icon_decision"] = decision
        for problem in decision.problems:
            pc.notice(f"icon exception skipped: {problem}")
        theme = theme_name(profile)
        built = list(order)
        if self._combined_wanted(profile, order, overrides, aliases_txt, prefer):
            if theme in by_name:
                raise ManifestError(f"[icons] theme {theme!r} has the same name as a pack")
            fallbacks = list(dict.fromkeys(
                [i for i in sec.get("inherits", ["Adwaita", "hicolor"])]
                + [i for _, idx in indexes for i in idx.inherits if i not in by_name]))
            aliases = self._alias_targets(pc, aliases_txt, overrides, dict(indexes), decision)
            gen = pc.paths.generated / profile.id / "icons" / theme
            op = self._combined(gen, theme, fallbacks, overrides, aliases, dict(indexes), decision)
            ops += tag([op], OWN_KEY if overrides or aliases_txt else THEME_KEY)
            ops += tag([LinkOp(gen, pc.paths.icons / theme)], THEME_KEY)
            built.append(theme)
            active = theme
        else:
            active = order[0] if order else None
        if active:
            ops += tag([interface_key("icon-theme", gstr(active))], THEME_KEY if active == theme else f"{AREA}/{active}")
        pointer = cursor_pick(profile, found)
        if pointer and pointer != YOURS:
            for p in found:
                if p.kind == "cursor":
                    ops += tag([LinkOp(self._folder(pc, p, None), pc.paths.icons / p.name)], p.key)
            ops += tag(self._cursor(pc, pointer, sec.get("cursor-size")), f"{AREA}/cursor/{pointer}")
        # facts for other modules (desktop entries, requires)
        names = set(decision.winner)
        pc.facts["icon_theme"] = active
        pc.facts["icon_names"] = names
        pc.facts["icon_themes_built"] = built + [p.name for p in found if p.kind == "cursor"]
        return ops

    def _aliases_txt(self, pc) -> dict[str, str]:
        f = pc.profile.file("icons/aliases.txt")
        if not f:
            return {}
        out = {}
        for n, line in enumerate(f.read_text().splitlines(), 1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) != 2:
                raise ManifestError(f"{f}:{n}: expected 'app-id existing-icon'")
            out[parts[0]] = parts[1]
        return out

    def _alias_targets(self, pc, aliases: dict[str, str], overrides: dict[str, Path],
                       indexes: dict[str, Index], decision: Decision) -> dict[str, Path]:
        """Each alias's file: the profile's own icon by that name, else the winning pack's."""
        own = {Path(r).stem: src for r, src in overrides.items()}
        out = {}
        for alias, target in aliases.items():
            if target in own:
                out[alias] = own[target]
                continue
            pack = decision.winner.get(target)
            rel = best_file(indexes[pack], target) if pack else None
            if not rel:
                pc.console.warn(f"icon alias {alias}: no icon named {target} in the packs")
                continue
            out[alias] = indexes[pack].folder / rel
        return out

    def _combined(self, gen: Path, theme: str, fallbacks: list[str], overrides: dict[str, Path],
                  aliases: dict[str, Path], indexes: dict[str, Index], decision: Decision) -> GeneratedOp:
        own_stems = {Path(r).stem for r in overrides}
        wins = {name: sorted(f for n, w in decision.winner.items() if w == name for f in indexes[name].icons[n])
                for name in indexes}

        def build(out: Path):
            out.mkdir(parents=True, exist_ok=True)
            dirs: dict[str, str] = {}
            for rel, src in overrides.items():
                if Path(rel).stem in decision.by_exception:
                    continue                    # an exception takes this one from a pack
                p = out / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(src, p)
                d = str(Path(rel).parent)
                dirs[d] = _dir_entry(d)
            for name, target in aliases.items():
                if name in own_stems or name in decision.by_exception:
                    continue
                sub = "scalable/apps" if target.suffix == ".svg" else "48x48/apps"
                p = out / sub / (name + target.suffix)
                p.parent.mkdir(parents=True, exist_ok=True)
                if not os.path.lexists(p):
                    os.symlink(target, p)
                dirs[sub] = _dir_entry(sub)
            for name, files in wins.items():
                idx = indexes[name]
                for rel in files:
                    d = rel.rsplit("/", 1)[0]
                    p = out / name / rel
                    if f"{name}/{d}" not in dirs:      # by name: a pack may list apps and apps/scalable
                        p.parent.mkdir(parents=True, exist_ok=True)
                        settings = "".join(f"{k}={v}\n" for k, v in idx.dirs[d].items())
                        dirs[f"{name}/{d}"] = f"[{name}/{d}]\n{settings}"
                    os.symlink(idx.folder / rel, p)
            index = (f"[Icon Theme]\nName={theme}\nComment=Combined by linux-themer: for each icon, the first "
                     f"that has it\nInherits={','.join(fallbacks)}\nDirectories={','.join(dirs)}\n\n"
                     + "\n".join(dirs.values()))
            (out / "index.theme").write_text(index)
            icon_cache(out)

        fp = fingerprint(theme, fallbacks, sorted((k, str(v)) for k, v in overrides.items()),
                         sorted((k, str(v)) for k, v in aliases.items()), sorted(decision.by_exception),
                         [(n, str(indexes[n].folder), fingerprint(files)) for n, files in wins.items()])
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

    # --- what the decision means, for show / ui / doctor -------------------------------------
    def status(self, pc, item, profile):
        d: Decision | None = pc.facts.get("icon_decision")
        if d is None:
            return None
        if item.key == OWN_KEY:
            s = d.stats[OWN]
            notes = [f"{_n(s['taken']['your exceptions'])} of them replaced by your exceptions"] \
                if s["taken"] else []
            return Status(None, notes, f"{_n(s['total'])} icons, " +
                          ("all used" if s["supplies"] == s["total"] else f"{_n(s['supplies'])} used"))
        if item.key == PREFER_KEY:
            notes = [f"! {p}" for p in d.problems]
            return Status(f"{len(d.by_exception)} icon{'s' if len(d.by_exception) != 1 else ''}", notes)
        name = item.key.split("/", 1)[1]
        s = d.stats.get(name)
        if s is None:
            return None
        notes = []
        if s["supplies"] == 0 and s["total"]:
            notes.append("! Everything it has is taken by the ones above it: it adds nothing")
        if s["taken"]:
            notes.append(f"{_n(sum(s['taken'].values()))} of its icons are taken by ones above it: "
                         + ", ".join(f"{who} {_n(n)}" for who, n in s["taken"].most_common()))
        small = d.small.get(name, [])
        if small:
            notes.append(f"! It wins {_n(len(small))} app icon{'s' if len(small) != 1 else ''} only as a small "
                         f"bitmap (≤{SMALL}px) that a pack below has scalable: {', '.join(small[:5])}"
                         + ("…" if len(small) > 5 else "") + ". `themer icons prefer <icon> <pack>` takes one "
                         "from the other pack")
        summary = (f"supplies {_n(s['supplies'])} of {_n(s['total'])}" if s["supplies"] else "supplies nothing")
        return Status(None, notes, summary)

    def checks(self, pc):
        if "icon_decision" not in pc.facts:
            try:
                self.plan(pc)
            except Exception:           # a pack that can't be built is reported by its own ops
                return []
        d: Decision = pc.facts["icon_decision"]
        out = [Finding(self.name, "warn", "icon exception", p, "themer icons prefer <icon> <pack>")
               for p in d.problems]
        for name, s in d.stats.items():
            if name and s["total"] and not s["supplies"]:
                out.append(Finding(self.name, "info", f"icon pack {name}", "adds nothing: the ones above it "
                                   "have all its icons", "themer icons order"))
        for name, small in d.small.items():
            out.append(Finding(self.name, "info", f"icon pack {name}",
                               f"wins {len(small)} app icons only as a small bitmap a later pack has scalable "
                               f"({', '.join(small[:3])}…)", "themer icons which <icon>"))
        return out


def lookup(pc, name: str) -> dict:
    """Who has an icon, and who wins it: for `themer icons which` and `/` in themer ui."""
    module = Icons()
    module.plan(pc)                     # decides (and builds missing packs into the store)
    d: Decision = pc.facts["icon_decision"]
    found = packs(pc.profile, pc.paths)
    by_name = {p.name: p for p in found}
    rows = []
    own = {Path(r).stem: r for r in pc.profile.files("icons/overrides")}
    aliases = module._aliases_txt(pc)
    if name in own or name in aliases:
        rows.append({"source": "the profile's own icons", "pack": "", "has": True,
                     "files": [f"icons/overrides/{own[name]}"] if name in own else [f"alias of {aliases[name]}"],
                     "wins": d.winner.get(name) == OWN, "exception": False})
    for pack in icon_order(pc.profile, found):
        p = by_name[pack]
        idx = read_index(module._folder(pc, p, variant_of(pc.profile, p)))
        files = idx.icons.get(name, [])
        rows.append({"source": pack, "pack": pack, "has": bool(files), "files": files,
                     "sizes": _sizes(idx, files), "wins": d.winner.get(name) == pack,
                     "exception": name in d.by_exception and d.winner.get(name) == pack})
    return {"name": name, "rows": rows, "found": name in d.winner,
            "fallbacks": profile_fallbacks(pc.profile)}


def profile_fallbacks(profile) -> list[str]:
    return list(profile.section("icons").get("inherits", ["Adwaita", "hicolor"]))


def _sizes(idx: Index, files: list[str]) -> str:
    scalable, sizes = False, set()
    for rel in files:
        sec = idx.dirs.get(rel.rsplit("/", 1)[0], {})
        if sec.get("Type") == "Scalable":
            scalable = True
        elif _int(sec.get("Size")):
            sizes.add(_int(sec.get("Size")))
    parts = (["scalable"] if scalable else []) + \
        ([f"{min(sizes)}px" if len(sizes) == 1 else f"{min(sizes)}-{max(sizes)}px"] if sizes else [])
    return ", ".join(parts)
