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

Settings for an extension go in extensions.d/<uuid>.ini (dconf dump format);
the dconf module applies them after the extensions are installed.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from themer.core import proc
from themer.core.errors import ManifestError, SourceError
from themer.modules.base import Finding, Module
from themer.modules.common import disable_extension, enable_extension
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


class Extensions(Module):
    name = "extensions"
    triggers = ("extension", "conflicts")

    def plan(self, pc):
        ops = []
        local_dirs = pc.profile.dirs("extensions")
        for ext in pc.profile.section("extension", []):
            uuid = ext.get("uuid")
            if not uuid:
                raise ManifestError("[[extension]] needs a uuid")
            source = ext.get("source") or ("local" if uuid in local_dirs else "ego")
            try:
                ops += self._install(pc, uuid, source, ext, local_dirs)
            except SourceError as e:
                pc.console.warn(f"extension {uuid}: {e}")
                continue
            if ext.get("enable", True):
                ops += enable_extension(uuid)
        for uuid in pc.profile.section("conflicts").get("disable-extensions", []):
            ops += disable_extension(uuid)
        return ops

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


def _tree(src: Path) -> str:
    from themer.core.fs import tree_hash
    return tree_hash(src)
