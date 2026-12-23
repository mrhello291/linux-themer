"""extensions: GNOME Shell extensions, installed, enabled and kept healthy.

    [[extension]]
    uuid = "blur-my-shell@aunetx"
    source = "ego"            # extensions.gnome.org (pinned in themer.lock)
                              # "local"  → profile extensions/<uuid>/ (the default when that folder exists)
                              # "system" → already installed under /usr/share (just enable it)
                              # "git+https://…@<commit>" (+ subdir = "…")
    prefer = "existing"       # if the user already has it installed: use theirs (default),
                              # or "pinned" to put the profile's version in place (theirs is backed up)

    [conflicts]
    disable-extensions = ["ubuntu-dock@ubuntu.com"]

Settings for an extension go in extensions.d/<name>.ini (dconf dump format) or .toml,
named after its uuid or the part before '@' (blur-my-shell.ini, blur-my-shell-pipelines.toml);
the dconf module applies them after the extensions are installed.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from themer.core import proc
from themer.core.errors import ManifestError, SourceError
from themer.core.fs import lock_tree
from themer.manifest.toggles import Switch
from themer.modules import choices
from themer.modules.base import Finding, Item, Module, Status
from themer.modules.common import (disable_extension, enable_extension, first_sentence,
                                   settings_owner, tag)
from themer.ops.link import LinkOp
from themer.platform import shell
from themer.sources import archive, ego, fetch, resolve
from themer.sources.store import key_of

SYSTEM_DIRS = (Path("/usr/share/gnome-shell/extensions"), Path("/usr/local/share/gnome-shell/extensions"))


def compile_schemas(folder: Path) -> None:
    schemas = folder / "schemas"
    if schemas.is_dir() and list(schemas.glob("*.gschema.xml")) and not (schemas / "gschemas.compiled").exists():
        proc.run(["glib-compile-schemas", str(schemas)])


def metadata(folder: Path) -> dict:
    try:
        return json.loads((folder / "metadata.json").read_text())
    except (OSError, ValueError):
        return {}


def release_folder(store_path, uuid: str, version, sha: str) -> Path:
    """The store folder for a release from extensions.gnome.org.

    GNOME's extension updater writes through the link in its extensions folder, so it may
    have put a newer release into this one. That folder is left as it is (the running shell
    has it loaded) and the release goes into the next free name."""
    key, n = f"v{version}-{sha[:12]}", 1
    while True:
        folder = Path(store_path("extensions", uuid, key if n == 1 else f"{key}-{n}"))
        if not folder.is_dir() or metadata(folder).get("version") in (version, None):
            return folder
        n += 1


def system_copy(uuid: str) -> Path | None:
    for d in SYSTEM_DIRS:
        if (d / uuid / "metadata.json").exists():
            return d / uuid
    return None


def item_key(uuid: str) -> str:
    return f"extensions/{uuid}"


def conflict_key(uuid: str) -> str:
    return f"extensions/off:{uuid}"


SOURCES = {"ego": "extensions.gnome.org", "local": "this profile", "system": "installed with the system",
           "installed": "added by you"}


def installed_folder(uuid: str, paths) -> Path | None:
    """Where uuid is installed on this machine: the user's folder first, then the system's."""
    dest = paths.extensions / uuid
    return dest if (dest / "metadata.json").exists() else system_copy(uuid)


def installed(paths) -> dict[str, Path]:
    """{uuid: folder} for every extension installed here (the user's copy wins)."""
    out: dict[str, Path] = {}
    for base in (paths.extensions, *SYSTEM_DIRS):
        if not base.is_dir():
            continue
        for d in sorted(base.iterdir()):
            if d.name not in out and (d / "metadata.json").is_file():
                out[d.name] = d
    return out


def supports(meta: dict, major: str | None) -> bool:
    supported = [str(s).split(".")[0] for s in meta.get("shell-version", [])]
    return not major or not supported or major in supported


REQUIRED = ("uuid", "name", "description", "shell-version")     # GNOME won't load it without these


def load_problem(folder: Path | None, major: str | None) -> str | None:
    """Why GNOME won't run the extension in folder, read from its metadata.json
    (None: nothing stops it). The shell doesn't even list one it can't load."""
    if folder is None:
        return None
    meta = metadata(folder)
    if not meta:
        return "GNOME can't load it: its metadata.json is missing or unreadable"
    missing = [k for k in REQUIRED if k not in meta]
    if missing:
        return f"GNOME can't load it: its metadata.json has no {', '.join(missing)}"
    if meta.get("uuid") != folder.name:
        return f"GNOME can't load it: its metadata.json says uuid {meta.get('uuid')!r}, its folder {folder.name!r}"
    if not supports(meta, major):
        return (f"it isn't made for GNOME {major} (it lists "
                f"{', '.join(str(s) for s in meta.get('shell-version', []))})")
    return None


def conflicts(profile) -> list[str]:
    """Extensions kept off while the profile is applied: its [conflicts] (unless the
    user said "keep" in [resolve], or the profile / the user switches it on itself),
    plus the ones the user chose to keep off ([resolve] uuid = "off")."""
    wanted = {e.get("uuid") for e in profile.section("extension", []) if e.get("enable", True)}
    declared = [u for u in profile.section("conflicts").get("disable-extensions", [])
                if u not in wanted and profile.resolve.get(u) != "keep"]
    chosen = [u for u, v in profile.resolve.items() if v == "off" and u not in wanted and u not in declared]
    return declared + chosen


def display_name(uuid: str, paths) -> str:
    folder = installed_folder(uuid, paths)
    return (metadata(folder).get("name") if folder else None) or _title(uuid)


class Extensions(Module):
    name = "extensions"
    title = "Extensions"
    summary = "GNOME Shell extensions: installed, switched on and set up"
    triggers = ("extension", "conflicts")
    groups = {"added": "Added by you · in your overlay"}

    def plan(self, pc):
        ops = []
        local_dirs = pc.profile.dirs("extensions")
        pc.facts["extension_folders"] = folders = {}
        for ext in pc.profile.section("extension", []):
            uuid = ext.get("uuid")
            if not uuid:
                raise ManifestError("[[extension]] needs a uuid")
            source = ext.get("source") or ("local" if uuid in local_dirs else "ego")
            if source == "installed" and not installed_folder(uuid, pc.paths):
                pc.console.warn(f"extension {uuid} (added by you) isn't installed here; left out")
                continue
            try:
                ops += tag(self._install(pc, uuid, source, ext, local_dirs), item_key(uuid))
            except SourceError as e:
                pc.console.warn(f"extension {uuid}: {e}")
                continue
            folders[uuid] = pc.facts.pop("_folder", None) or installed_folder(uuid, pc.paths)
            gaps = choices.settings_gaps(pc.profile, uuid, folders[uuid])
            if gaps:
                meta = metadata(folders[uuid])
                pc.notice(f"{meta.get('name') or uuid} {choices.show_version(meta.get('version'))} has no "
                          f"setting {', '.join(k.rsplit('/', 1)[1] for k, _ in gaps[:4])}"
                          + (f" (+{len(gaps) - 4} more)" if len(gaps) > 4 else "")
                          + f" from {gaps[0][1]}: saved, but this version ignores "
                          + ("it" if len(gaps) == 1 else "them"))
                pc.facts.setdefault("settings_gaps", {})[uuid] = gaps
            if ext.get("enable", True):
                ops += tag(enable_extension(uuid), item_key(uuid))
        for uuid in conflicts(pc.profile):
            ops += tag(disable_extension(uuid), conflict_key(uuid))
        return ops

    def items(self, profile, paths):
        out = []
        local_dirs = profile.dirs("extensions")
        settings: dict[str, list[str]] = {}
        for rel in profile.files("extensions.d"):
            settings.setdefault(settings_owner(profile, rel), []).append(f"extensions.d/{rel}")
        for ext in profile.section("extension", []):
            uuid = ext.get("uuid")
            if not uuid:
                continue
            source = ext.get("source") or ("local" if uuid in local_dirs else "ego")
            meta = _find_metadata(uuid, local_dirs, paths)
            where = SOURCES.get(source, "git" if source.startswith("git+") else source)
            pin = profile.lock.get("extensions", {}).get(uuid, {}).get("version")
            if source == "ego" and pin:
                where += f" v{pin}"
            elif source == "local":
                where += f" (extensions/{uuid})"
            switches = [Switch("entry", "extension", ("uuid", uuid)), Switch("file", f"extensions/{uuid}")]
            if settings.get(uuid):
                switches += [Switch("file", rel) for rel in settings[uuid]]
                where += f" · settings in {', '.join(settings[uuid])}"
            if ext.get("added"):
                folder = installed_folder(uuid, paths)
                where = "added by you" + (f" · installed in {paths.show(str(folder.parent))}" if folder
                                          else " · not installed here")
                out.append(Item(item_key(uuid), meta.get("name") or _title(uuid),
                                first_sentence(meta.get("description", "")), where, addable=True))
                continue
            overlay = str(paths.overlay(profile.id)) + os.sep
            yours = source == "local" and all(str(p).startswith(overlay)
                                              for p in profile.providers(f"extensions/{uuid}"))
            if yours:
                where = paths.show(local_dirs[uuid]) + "/" + where.split(")", 1)[1]
            out.append(Item(item_key(uuid), meta.get("name") or _title(uuid),
                            ext.get("description") or first_sentence(meta.get("description", "")),
                            where, tuple(switches), group="added" if yours else ""))
        listed = {e.get("uuid") for e in profile.section("extension", [])}
        clashing = profile.section("conflicts").get("disable-extensions", [])
        for uuid in clashing:
            if uuid in listed:
                continue
            name = _find_metadata(uuid, {}, paths).get("name") or _title(uuid)
            out.append(Item(conflict_key(uuid), name,
                            f"Clashes with this profile, so it's kept off while the profile is applied "
                            f"(and put back as it was when the profile is removed). Switch this off to "
                            f"leave {name} as you have it.",
                            "[conflicts] in theme.toml",
                            (Switch("value", "conflicts.disable-extensions", uuid),), group="incompatible"))
        kept_off = [u for u, v in profile.resolve.items()
                    if v == "off" and u not in listed and u not in clashing]
        for uuid in kept_off:
            name = display_name(uuid, paths)
            out.append(Item(conflict_key(uuid), name,
                            f"You chose to keep {name} off while the profile is applied (it's put back as it "
                            f"was when the profile is removed). Switch this off to leave {name} as you have it.",
                            "your choice ([resolve] in overlay.toml)", group="incompatible"))
        major = shell.major()
        for uuid, folder in installed(paths).items():
            if uuid in listed or uuid in clashing or uuid in kept_off:
                continue
            meta = metadata(folder)
            where = f"installed in {paths.show(str(folder.parent))}"
            desc = first_sentence(meta.get("description", ""))
            if not supports(meta, major):
                made_for = ", ".join(str(s) for s in meta.get("shell-version", []))
                out.append(Item(item_key(uuid), meta.get("name") or _title(uuid),
                                f"Not made for GNOME {major} (it lists {made_for}), so GNOME won't run it. "
                                + desc, where, locked=True, group="incompatible"))
                continue
            out.append(Item(item_key(uuid), meta.get("name") or _title(uuid), desc, where,
                            group="installed", addable=True))
        return out

    def status(self, pc, item, profile):
        from themer.modules import shortcuts
        mine = [s for s in shortcuts.shortcuts(pc.profile) if item.key == item_key(s.uuid) and s.value]
        return Status(notes=[f"{s.title}: {shortcuts.shown(s.value)} (Shortcuts changes it)" for s in mine]) \
            if mine else None

    def _install(self, pc, uuid: str, source: str, ext: dict, local_dirs: dict) -> list:
        dest = pc.paths.extensions / uuid
        owned = pc.ledger.get(f"link:{dest}") is not None
        theirs = dest.exists() and not owned
        if source == "system":
            if not system_copy(uuid) and not theirs:
                pc.console.warn(f"extension {uuid} isn't installed system-wide")
            return []
        decision = choices.version_decision(pc.profile, pc.paths, pc.ledger, {**ext, "source": source},
                                            pc.shell_major, pc.store.path)
        if decision and decision.answer == choices.MINE:
            # yours (or the system's) runs; if themer's link is in place from an earlier
            # choice, not planning it undoes it, which puts yours back from the backups
            pc.facts["_folder"] = dest if theirs else system_copy(uuid)
            return []
        if theirs and not decision and ext.get("prefer", "existing") == "existing":
            v = metadata(dest).get("version", "local")
            pc.console.debug(f"using your installed {uuid} (v{v})")
            return []
        if not theirs and not owned and not decision and system_copy(uuid) and source != "local" \
                and ext.get("prefer", "existing") == "existing":
            return []                       # the system's copy is the same version: nothing to install
        if source == "local":
            src = local_dirs.get(uuid)
            if not src:
                raise ManifestError(f"extension {uuid}: no extensions/{uuid}/ folder in the profile")
            if not (src / "metadata.json").exists():
                raise ManifestError(f"extension {uuid}: {src} has no metadata.json")
            if (src / "schemas").is_dir() and not (src / "schemas" / "gschemas.compiled").exists():
                built = pc.store.ensure("extensions", uuid, key_of("local", str(src), _tree(src)),
                                        lambda out: (resolve.copy_tree(src, out), compile_schemas(out)))
                pc.facts["_folder"] = built
                return [LinkOp(built, dest, effects=("extensions",))]
            pc.facts["_folder"] = src
            return [LinkOp(src, dest, effects=("extensions",))]
        if source == "ego":
            built = self._from_ego(pc, uuid, ext)
            pc.facts["_folder"] = built
            return [LinkOp(built, dest, effects=("extensions",))]
        if source.startswith("git+"):
            raw, commit = resolve.unpack(pc.store, "extensions", uuid, source, sha256=None, strip=0,
                                         pins=pc.facts["pins"], profile_root=pc.profile.root,
                                         console=pc.console)
            sub = raw / ext.get("subdir", "")
            built = pc.store.ensure("extensions", uuid, key_of("git", commit, ext.get("subdir")),
                                    lambda out: (resolve.copy_tree(sub, out), compile_schemas(out)))
            pc.facts["_folder"] = built
            return [LinkOp(built, dest, effects=("extensions",))]
        raise ManifestError(f"extension {uuid}: unknown source {source!r}")

    def _from_ego(self, pc, uuid: str, ext: dict) -> Path:
        pins = pc.facts["pins"]
        pin = pins.lock.get("extensions", {}).get(uuid)
        if not pin or (ext.get("version") and pin.get("version") != ext["version"]):
            if pc.offline:
                raise SourceError("not pinned in themer.lock and --offline is set")
            rel = ego.release(uuid, pc.shell_major or "50")
            if ext.get("version") and rel["version"] != ext["version"]:
                raise SourceError(f"version {ext['version']} wanted, extensions.gnome.org offers "
                                  f"{rel['version']} for GNOME {pc.shell_major}")
            pin = {"version": rel["version"], "version_tag": rel["version_tag"], "sha256": None}
            if not pins.quiet:
                pc.console.warn(f"extension {uuid} isn't pinned; using v{pin['version']} "
                                "(`themer lock` pins it)")
        built = pin.get("sha256") and release_folder(pc.store.path, uuid, pin["version"], pin["sha256"])
        if built and built.is_dir():   # already built: the download isn't needed
            lock_tree(built)
            pins.learned.setdefault("extensions", {})[uuid] = dict(pin)
            return built
        url = ego.download_url(uuid, pin["version_tag"])
        zipfile, sha = fetch.fetch(url, pin.get("sha256"), pc.paths, offline=pc.offline)
        pins.learned.setdefault("extensions", {})[uuid] = {
            "version": pin["version"], "version_tag": pin["version_tag"], "sha256": sha}

        def build(out: Path):
            archive.extract(zipfile, out)
            compile_schemas(out)

        key = release_folder(pc.store.path, uuid, pin["version"], sha).name
        if key.count("-") > 1:
            pc.console.warn(f"GNOME had replaced {uuid} v{pin['version']} with another release; "
                            "putting it back")
        built = pc.store.ensure("extensions", uuid, key, build)
        # GNOME installs updates at login over whatever is in the extensions folder. It can't
        # delete anything in here, so it drops the update and the release stays the pinned one
        lock_tree(built)
        return built

    def checks(self, pc):
        out = []
        running = shell.running()
        for ext in pc.profile.section("extension", []):
            uuid = ext["uuid"]
            dest = pc.paths.extensions / uuid
            folder = dest if dest.exists() else system_copy(uuid)
            if not folder:
                out.append(Finding(self.name, "error", uuid, "not installed", "themer apply"))
                continue
            meta = metadata(folder)
            ver = meta.get("version", "local")
            supported = [str(s).split(".")[0] for s in meta.get("shell-version", [])]
            if pc.shell_major and supported and pc.shell_major not in supported:
                out.append(Finding(self.name, "warn", uuid, f"v{ver} doesn't list GNOME {pc.shell_major}",
                                   "themer update " + uuid))
                continue
            if running:
                info = shell.extension_info(uuid) or {}
                state = info.get("state_name", "unknown")
                if state == "error":
                    out.append(Finding(self.name, "error", uuid, f"v{ver}: {info.get('error', 'failed')}"))
                    continue
                if state not in ("active", "unknown") and ext.get("enable", True):
                    out.append(Finding(self.name, "warn", uuid, f"v{ver}: {state}",
                                       "log out and back in" if state == "not installed" else ""))
                    continue
                out.append(Finding(self.name, "ok", uuid, f"v{ver} {state}"))
            else:
                out.append(Finding(self.name, "ok", uuid, f"v{ver} installed (shell not reachable)"))
        return out


def _title(uuid: str) -> str:
    """'Blur My Shell' from blur-my-shell@aunetx, until metadata.json is at hand."""
    return uuid.split("@", 1)[0].replace("-", " ").replace("_", " ").title()


def _find_metadata(uuid: str, local_dirs: dict, paths) -> dict:
    for folder in (local_dirs.get(uuid), paths.extensions / uuid, system_copy(uuid)):
        if folder and (folder / "metadata.json").exists():
            return metadata(folder)
    return {}


def _tree(src: Path) -> str:
    from themer.core.fs import tree_hash
    return tree_hash(src)
