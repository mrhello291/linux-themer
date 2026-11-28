"""Helpers several modules share."""
from __future__ import annotations

import os
from pathlib import Path

from themer.core.fs import sha256_bytes
from themer.ops.dconf import DconfKeyOp, DconfListOp
from themer.ops.generated import GeneratedOp
from themer.platform import gvariant as gv

ENABLED = "/org/gnome/shell/enabled-extensions"
DISABLED = "/org/gnome/shell/disabled-extensions"
INTERFACE = "/org/gnome/desktop/interface/"


def gstr(text: str) -> str:
    """A Python string as GVariant text: 'Graphite'."""
    return gv.key_text(text)


def enable_extension(uuid: str, effects=("extensions",)) -> list:
    return [DconfListOp(ENABLED, uuid, "add", effects=effects),
            DconfListOp(DISABLED, uuid, "remove", effects=effects)]


def disable_extension(uuid: str) -> list:
    return [DconfListOp(ENABLED, uuid, "remove", effects=("extensions",)),
            DconfListOp(DISABLED, uuid, "add", effects=("extensions",))]


def interface_key(name: str, value: str, **kw) -> DconfKeyOp:
    return DconfKeyOp(INTERFACE + name, value, **kw)


def fingerprint(*parts) -> str:
    return sha256_bytes(repr(parts))[:16]


def link_farm(dest_dir: Path, files: dict[str, Path]) -> None:
    """Fill dest_dir with symlinks: {relative name: target}."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    for rel, target in files.items():
        p = dest_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, p)


def merged_dir_op(pc, subdir: str, dest: Path, extra_files: dict[str, Path] | None = None,
                  extra_text: dict[str, str] | None = None) -> tuple[Path, GeneratedOp | None]:
    """A folder combining `subdir` from every layer (later layers win per file).

    With one provider and nothing extra, returns that folder itself (edits stay
    live) and no op. Otherwise returns a generated folder of symlinks.
    """
    providers = pc.profile.providers(subdir)
    if len(providers) == 1 and not extra_files and not extra_text:
        return providers[0], None
    files = pc.profile.files(subdir)
    files.update(extra_files or {})

    def build(out: Path):
        link_farm(out, files)
        for rel, text in (extra_text or {}).items():
            (out / rel).parent.mkdir(parents=True, exist_ok=True)
            (out / rel).write_text(text)

    fp = fingerprint(sorted((k, str(v)) for k, v in files.items()), sorted((extra_text or {}).items()))
    return dest, GeneratedOp(dest, fp, build)
