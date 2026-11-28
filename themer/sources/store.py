"""The store: unpacked and built sources, by kind/name/key.

    ~/.local/share/themer/store/icons/Graphite-Colloid/3f9a1c…/
    ~/.local/share/themer/store/extensions/blur-my-shell@aunetx/v78-1a2b…/

The key is a hash of everything that went into the build (source hash, build
steps), so a changed recipe gets a new folder and the old one stays intact
until `themer gc`. Entries are only ever created whole (built in a temp folder,
then renamed), so a crash never leaves a half-built entry behind.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Callable

from themer.core.fs import sha256_bytes
from themer.core.paths import Paths


def key_of(*parts) -> str:
    return sha256_bytes(json.dumps(parts, sort_keys=True, default=str))[:16]


class Store:
    def __init__(self, paths: Paths, offline: bool = False):
        self.paths = paths
        self.root = paths.store
        self.offline = offline

    def path(self, kind: str, name: str, key: str) -> Path:
        return self.root / kind / name / key

    def ensure(self, kind: str, name: str, key: str, build: Callable[[Path], None]) -> Path:
        dest = self.path(kind, name, key)
        if dest.is_dir():
            return dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(dir=dest.parent, prefix=f".{key}."))
        try:
            out = tmp / "out"
            out.mkdir()
            build(out)
            os.rename(out, dest)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return dest

    def entries(self) -> list[Path]:
        if not self.root.is_dir():
            return []
        return [k for kind in self.root.iterdir() if kind.is_dir()
                for name in kind.iterdir() if name.is_dir()
                for k in name.iterdir() if k.is_dir() and not k.name.startswith(".")]
