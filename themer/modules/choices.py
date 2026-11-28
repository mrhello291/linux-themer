"""Extension conflicts a person has to decide, and what themer recommends.

    version   the profile brings its own copy of an extension that's already
              installed here, in a different version (yours in ~/.local/share,
              or the system's): use yours ("mine") or the profile's ("profile")
    clash     the profile keeps an extension off ([conflicts]) that's on right now:
              switch it off while the profile is applied ("off") or leave it on ("keep")

Answers live in the overlay's [resolve] table, so each is asked once. Until
answered, planning follows the recommendation, so an apply that can't ask
(no terminal) still does the sensible thing.

A third kind is found only while applying: an extension that was running and
broke when the profile's extensions started (commands/apply.py asks right then;
"keep it off" is saved as [resolve] uuid = "off" and lands in conflicts() here).

settings_gaps() compares the profile's settings for an extension with the
schema of the version that will run, so settings that version doesn't have are
reported instead of being saved for nothing.
"""
from __future__ import annotations

import configparser
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from themer.modules.common import ENABLED, settings_owner
from themer.platform import gvariant as gv
from themer.state.backups import Backups

MINE, PROFILE, OFF, KEEP = "mine", "profile", "off", "keep"
INSTALLING = ("ego", "local")          # sources whose version themer knows before installing
VERSION_SOURCES = ("ego", "local", None)


@dataclass
class Decision:
    uuid: str
    kind: str                                   # "version" | "clash"
    title: str
    question: str
    choices: list[tuple[str, str, str]]         # (value, key letter, label)
    recommended: str
    why: str
    chosen: str | None = None                   # the saved [resolve] answer
    notes: list[str] = field(default_factory=list)

    @property
    def answer(self) -> str:
        return self.chosen or self.recommended

    @property
    def pending(self) -> bool:
        return self.chosen is None

    def label(self, value: str) -> str:
        return next((lbl for v, _, lbl in self.choices if v == value), value)


# --- versions ----------------------------------------------------------------------------
def parse_version(v) -> tuple | None:
    """78 / "78" / 78.0 / "45.1" → comparable tuple; None if it isn't a number."""
    if v is None or isinstance(v, bool):
        return None
    try:
        parts = [int(float(p)) if i == 0 else int(p) for i, p in enumerate(str(v).split("."))]
    except ValueError:
        return None
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def show_version(v) -> str:
    t = parse_version(v)
    return "v" + ".".join(str(p) for p in t) if t else (f"v{v}" if v not in (None, "") else "unknown version")


def profile_copy(profile, uuid: str, source: str, store_path) -> tuple[object, dict | None]:
    """(version, metadata or None) of the copy the profile would install."""
    from themer.modules import extensions as ext
    if source == "local":
        d = profile.dirs("extensions").get(uuid)
        meta = ext.metadata(d) if d else {}
        return meta.get("version"), meta or None
    pin = profile.lock.get("extensions", {}).get(uuid, {})
    meta = None
    if pin.get("sha256") and store_path:
        built = store_path("extensions", uuid, f"v{pin['version']}-{pin['sha256'][:12]}")
        if built and (Path(built) / "metadata.json").exists():
            meta = ext.metadata(Path(built))
    return pin.get("version"), meta


def version_decision(profile, paths, ledger, entry: dict, major: str | None, store_path=None) -> Decision | None:
    """A decision when the profile's copy of entry's extension meets a different one
    already installed here. None when there's nothing to decide."""
    from themer.modules import extensions as ext
    uuid = entry["uuid"]
    local_dirs = profile.dirs("extensions")
    source = entry.get("source") or ("local" if uuid in local_dirs else "ego")
    if source not in INSTALLING:
        return None
    chosen = profile.resolve.get(uuid)
    chosen = chosen if chosen in (MINE, PROFILE) else None
    dest = paths.extensions / uuid
    owned = ledger is not None and ledger.get(f"link:{dest}") is not None
    if owned:
        # themer's copy is in place; yours, if any, waits in themer's backups
        backed = ledger.get(f"link:{dest}")["state"].get("backup")
        if not backed and not ext.system_copy(uuid):
            return None
        if backed:
            kept = Backups(paths.backups)
            theirs = kept.item(backed) if kept.exists(backed) else None
            whose = "yours"
        else:
            theirs, whose = ext.system_copy(uuid), "the system's"
    elif (dest / "metadata.json").exists():
        theirs, whose = dest, "yours"
    elif ext.system_copy(uuid):
        theirs, whose = ext.system_copy(uuid), "the system's"
    else:
        return None
    their_meta = ext.metadata(theirs) if theirs else {}
    their_v = their_meta.get("version")
    their_ok = ext.supports(their_meta, major) if theirs else True
    prof_v, prof_meta = profile_copy(profile, uuid, source, store_path)
    prof_ok = ext.supports(prof_meta or {}, major)
    a, b = parse_version(their_v), parse_version(prof_v)
    if theirs and their_ok and (a is None or b is None or a == b) and not chosen:
        if a == b or entry.get("prefer", "existing") == "existing":
            return None                        # same version, or nothing to compare: use it as is
    name = their_meta.get("name") or (prof_meta or {}).get("name") or uuid
    pname = profile.name
    yours_label = f"use {whose} ({show_version(their_v)})" if theirs else f"use {whose} (kept aside by themer)"
    choices = [(MINE, "1", yours_label), (PROFILE, "2", f"use {pname}'s ({show_version(prof_v)})")]
    if theirs and not their_ok and prof_ok:
        rec, why = PROFILE, f"{whose[0].upper() + whose[1:]} isn't made for GNOME {major}"
    elif entry.get("prefer") == "pinned" and prof_ok:
        rec, why = PROFILE, f"{pname} asks for its own version"
    elif not prof_ok and their_ok:
        rec, why = MINE, f"{pname}'s isn't made for GNOME {major}"
    elif a and b and a < b:
        rec, why = MINE, (f"{whose[0].upper() + whose[1:]} is older ({show_version(their_v)} < "
                          f"{show_version(prof_v)}): some of {pname}'s settings for it may not apply")
    else:
        rec, why = MINE, f"{whose[0].upper() + whose[1:]} is the same or newer"
    q = (f"{name}: {whose} {show_version(their_v)} is installed; {pname} brings {show_version(prof_v)}"
         if theirs else f"{name}: {pname}'s {show_version(prof_v)} is in place of yours")
    return Decision(uuid, "version", name, q, choices, rec, why, chosen)


# --- clashes ---------------------------------------------------------------------------------
def clash_decision(profile, paths, ledger, dconf, uuid: str, name: str, live: dict | None = None) -> Decision | None:
    """A decision when the profile would switch off an extension that's on right now.

    live: the running shell's states. Ubuntu's session mode switches some extensions
    on (Ubuntu Dock) without listing them in enabled-extensions, so when a shell can
    be asked, its word counts."""
    from themer.modules import extensions as ext
    chosen = profile.resolve.get(uuid)
    chosen = chosen if chosen in (OFF, KEEP) else None
    if live:
        on_now = live.get(uuid, {}).get("state_name") in ("active", "activating")
    else:
        on_now = dconf is not None and uuid in gv.str_list(dconf.effective(ENABLED))
    ours = ledger is not None and ledger.get(f"dconf-list:{ENABLED}-{uuid}") is not None
    if not chosen and (not on_now or ours or not ext.installed_folder(uuid, paths)):
        return None                    # off already, or switched off by an earlier apply
    pname = profile.name
    return Decision(uuid, "clash", name, f"{name} is on, and {pname} keeps it off",
                    [(OFF, "1", f"switch {name} off while {pname} is applied"),
                     (KEEP, "2", f"keep {name} on (both run)")],
                    OFF, clash_reason(profile, uuid), chosen)


def clash_reason(profile, uuid: str) -> str:
    """The profile's own words for the clash ([descriptions] "extensions/off:<uuid>"), first sentence."""
    said = str(profile.section("descriptions").get(f"extensions/off:{uuid}", "")).strip()
    first = said.split(". ")[0].rstrip(".") if said else ""
    return first or f"{profile.name} says they clash"


def decisions(profile, paths, ledger, dconf, major: str | None, store_path=None,
              live: dict | None = None) -> list[Decision]:
    from themer.modules import extensions as ext
    out = []
    for entry in profile.section("extension", []):
        if entry.get("uuid") and not entry.get("added"):
            d = version_decision(profile, paths, ledger, entry, major, store_path)
            if d:
                out.append(d)
    listed = {e.get("uuid") for e in profile.section("extension", []) if e.get("enable", True)}
    declared = profile.section("conflicts").get("disable-extensions", [])
    for uuid in declared:
        if uuid in listed:
            continue
        name = ext.display_name(uuid, paths)
        d = clash_decision(profile, paths, ledger, dconf, uuid, name, live)
        if d:
            out.append(d)
    for uuid, answer in profile.resolve.items():
        if answer == OFF and uuid not in declared and uuid not in listed:
            out.append(kept_off(profile, uuid, ext.display_name(uuid, paths)))
    return out


def kept_off(profile, uuid: str, name: str) -> Decision:
    """An extension of yours you chose to keep off while the profile is applied."""
    pname = profile.name
    return Decision(uuid, "clash", name, f"You chose to keep {name} off while {pname} is applied",
                    [(OFF, "1", f"keep {name} off while {pname} is applied"),
                     (KEEP, "2", f"leave {name} as you have it")],
                    OFF, "it stopped working (or broke another) next to the profile's extensions",
                    profile.resolve.get(uuid))


def any_clash(profile, paths, uuid: str) -> Decision | None:
    """A decision for an extension the profile keeps off even when nothing is pending
    (`themer resolve ubuntu-dock@ubuntu.com keep` must work while it's off too)."""
    from themer.modules import extensions as ext
    if uuid in profile.section("conflicts").get("disable-extensions", []) or uuid in profile.resolve:
        d = kept_off(profile, uuid, ext.display_name(uuid, paths))
        d.question = f"{profile.name} keeps {d.title} off"
        d.why = clash_reason(profile, uuid) if uuid not in profile.resolve else d.why
        return d
    return None


# --- settings the installed version doesn't have ---------------------------------------------
def schema_paths(folder: Path) -> dict[str, set[str]] | None:
    """{settings path: key names} from an extension's schemas/*.gschema.xml (None: no schema)."""
    files = sorted((folder / "schemas").glob("*.gschema.xml")) if folder else []
    if not files:
        return None
    schemas: dict[str, dict] = {}
    for f in files:
        try:
            root = ET.parse(f).getroot()
        except (ET.ParseError, OSError):
            continue
        for s in root.iter("schema"):
            schemas[s.get("id")] = {"path": s.get("path"),
                                    "keys": {k.get("name") for k in s.findall("key")},
                                    "children": [(c.get("name"), c.get("schema")) for c in s.findall("child")]}
    paths: dict[str, set[str]] = {}

    def walk(sid: str, path: str | None, depth=0):
        s = schemas.get(sid)
        if not s or depth > 8:
            return
        path = s["path"] or path
        if not path:
            return
        paths.setdefault(path, set()).update(s["keys"])
        for name, child in s["children"]:
            if child in schemas:
                walk(child, schemas[child]["path"] or f"{path}{name}/", depth + 1)

    for sid in schemas:
        walk(sid, None)
    return paths


def _settings_keys(profile, uuid: str) -> list[tuple[str, str]]:
    """(full key, file) for every setting the profile's extensions.d gives uuid."""
    from themer.manifest.loader import read_toml
    out = []
    for rel, f in profile.files("extensions.d").items():
        if settings_owner(profile, rel) != uuid:
            continue
        if f.suffix == ".ini":
            cp = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",),
                                           comment_prefixes=("#", ";"))
            cp.optionxform = str
            try:
                cp.read(f, encoding="utf-8")
            except configparser.Error:
                continue
            for section in cp.sections():
                out += [(f"/{section.strip('/')}/{k}", f"extensions.d/{rel}") for k in cp[section]]
        elif f.suffix == ".toml":
            data = read_toml(f)
            for table in ("dict", "list-add", "list-remove"):
                out += [(k, f"extensions.d/{rel}") for k in data.get(table, {})]
    return out


def settings_gaps(profile, uuid: str, folder: Path | None) -> list[tuple[str, str]]:
    """(key, file) for the profile's settings that folder's version of uuid doesn't have."""
    known = schema_paths(folder) if folder else None
    if not known:
        return []
    roots = [p for p in known if not any(p != q and p.startswith(q) for q in known)]
    gaps = []
    for key, where in _settings_keys(profile, uuid):
        if "{" in key:
            continue                            # placeholders: filled in per machine
        base, name = key.rsplit("/", 1)
        base += "/"
        if not any(base.startswith(r) for r in roots):
            continue                            # not this extension's settings
        if name not in known.get(base, set()):
            gaps.append((key, where))
    return gaps
