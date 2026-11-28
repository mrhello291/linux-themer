"""Turning a `source = "…"` string from theme.toml into files in the store.

    "https://…/thing.tar.gz"        download (sha256 from the manifest or themer.lock)
    "git+https://…/repo@<ref>"     git checkout
    "local:relative/path"          a folder inside the profile
"""
from __future__ import annotations

import shutil
from pathlib import Path

from themer.core.errors import SourceError
from themer.sources import archive, fetch, git
from themer.sources.store import Store, key_of


class Pins:
    """Pinned hashes/commits: theme.toml values win, then themer.lock, else unpinned."""

    def __init__(self, lock: dict):
        self.lock = lock
        self.learned: dict[str, dict] = {"downloads": {}, "git": {}}
        self.quiet = False     # True while `themer lock` is pinning: no "not pinned" warnings

    def sha(self, url: str, explicit: str | None) -> str | None:
        return explicit or self.lock.get("downloads", {}).get(url)

    def commit(self, source: str) -> str | None:
        return self.lock.get("git", {}).get(source)


def unpack(store: Store, kind: str, name: str, source: str, *, sha256: str | None, strip: int,
           pins: Pins, profile_root: Path, console) -> tuple[Path, str]:
    """Make the raw source available in the store; return (folder, pin)."""
    if source.startswith("local:"):
        p = (profile_root / source[6:]).resolve()
        if not p.exists():
            raise SourceError(f"{name}: {source} doesn't exist in the profile")
        return p, "local"
    if source.startswith("git+"):
        url, ref = git.parse(source)
        commit = pins.commit(source) or ref
        if not commit:
            raise SourceError(f"{name}: git sources need @<commit or tag>")
        key = key_of("git", url, commit)
        holder = {}

        def build(out: Path):
            holder["commit"] = git.checkout(url, commit, out)

        if store.offline and not store.path(kind + "-src", name, key).is_dir():
            raise SourceError(f"{name}: not in the store and --offline is set")
        path = store.ensure(kind + "-src", name, key, build)
        pins.learned["git"][source] = holder.get("commit", commit)
        return path, holder.get("commit", commit)
    if source.startswith(("https://", "http://")):
        pinned = pins.sha(source, sha256)
        if pinned and store.path(kind + "-src", name, key_of("dl", pinned, strip)).is_dir():
            # already unpacked: the download itself isn't needed (the cache may have been cleared)
            pins.learned["downloads"][source] = pinned
            return store.path(kind + "-src", name, key_of("dl", pinned, strip)), pinned
        file, got = fetch.fetch(source, pinned, store.paths, offline=store.offline)
        if not pinned and not pins.quiet:
            console.warn(f"{name}: download isn't pinned; `themer lock` will record sha256 {got[:12]}…")
        pins.learned["downloads"][source] = got
        hint = source.split("?")[0].rsplit("/", 1)[-1]
        key = key_of("dl", got, strip)
        path = store.ensure(kind + "-src", name, key,
                            lambda out: archive.extract(file, out, strip=strip, hint=hint))
        return path, got
    raise SourceError(f"{name}: don't know how to get source {source!r}")


def copy_tree(src: Path, dest: Path) -> None:
    shutil.copytree(src, dest, symlinks=True, dirs_exist_ok=True)
