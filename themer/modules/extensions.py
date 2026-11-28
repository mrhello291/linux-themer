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
import shutil
from pathlib import Path

from themer.core import proc
from themer.core.errors import ManifestError, SourceError
from themer.manifest.toggles import Switch
from themer.modules.base import Finding, Item, Module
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


def conflicts(profile) -> list[str]:
    """[conflicts] uuids, minus any the profile (or the user) switches on itself."""
    wanted = {e.get("uuid") for e in profile.section("extension", []) if e.get("enable", True)}
    return [u for u in profile.section("conflicts").get("disable-extensions", []) if u not in wanted]


class Extensions(Module):
    name = "extensions"
    title = "Extensions"
    summary = "GNOME Shell extensions: installed, switched on and set up"
    triggers = ("extension", "conflicts")

    def plan(self, pc):
        ops = []
        local_dirs = pc.profile.dirs("extensions")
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
            out.append(Item(item_key(uuid), meta.get("name") or _title(uuid),
                            ext.get("description") or first_sentence(meta.get("description", "")),
                            where, tuple(switches)))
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
        major = shell.major()
        for uuid, folder in installed(paths).items():
            if uuid in listed or uuid in clashing:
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

    def _install(self, pc, uuid: str, source: str, ext: dict, local_dirs: dict) -> list:
        dest = pc.paths.extensions / uuid
        owned = pc.ledger.get(f"link:{dest}") is not None
        theirs = dest.exists() and not owned
        if source == "system":
            if not system_copy(uuid) and not theirs:
                pc.console.warn(f"extension {uuid} isn't installed system-wide")
            return []
        if theirs and ext.get("prefer", "existing") == "existing":
            v = metadata(dest).get("version", "local")
            pc.console.debug(f"using your installed {uuid} (v{v})")
            return []
        if source == "local":
            src = local_dirs.get(uuid)
            if not src:
                raise ManifestError(f"extension {uuid}: no extensions/{uuid}/ folder in the profile")
            if not (src / "metadata.json").exists():
                raise ManifestError(f"extension {uuid}: {src} has no metadata.json")
            if (src / "schemas").is_dir() and not (src / "schemas" / "gschemas.compiled").exists():
                built = pc.store.ensure("extensions", uuid, key_of("local", str(src), _tree(src)),
                                        lambda out: (resolve.copy_tree(src, out), compile_schemas(out)))
                return [LinkOp(built, dest, effects=("extensions",))]
            return [LinkOp(src, dest, effects=("extensions",))]
        if source == "ego":
            return [LinkOp(self._from_ego(pc, uuid, ext), dest, effects=("extensions",))]
        if source.startswith("git+"):
            raw, commit = resolve.unpack(pc.store, "extensions", uuid, source, sha256=None, strip=0,
                                         pins=pc.facts["pins"], profile_root=pc.profile.root,
                                         console=pc.console)
            sub = raw / ext.get("subdir", "")
            built = pc.store.ensure("extensions", uuid, key_of("git", commit, ext.get("subdir")),
                                    lambda out: (resolve.copy_tree(sub, out), compile_schemas(out)))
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
        built = pin.get("sha256") and pc.store.path("extensions", uuid, f"v{pin['version']}-{pin['sha256'][:12]}")
        if built and built.is_dir():   # already built: the download isn't needed
            pins.learned.setdefault("extensions", {})[uuid] = dict(pin)
            return built
        url = ego.download_url(uuid, pin["version_tag"])
        zipfile, sha = fetch.fetch(url, pin.get("sha256"), pc.paths, offline=pc.offline)
        pins.learned.setdefault("extensions", {})[uuid] = {
            "version": pin["version"], "version_tag": pin["version_tag"], "sha256": sha}

        def build(out: Path):
            archive.extract(zipfile, out)
            compile_schemas(out)

        return pc.store.ensure("extensions", uuid, f"v{pin['version']}-{sha[:12]}", build)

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
