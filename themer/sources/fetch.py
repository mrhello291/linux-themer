"""Downloads, verified by sha256 and cached by hash.

A pinned download (sha256 known) is fetched once and reused from
~/.cache/themer/downloads/<sha256>. An unpinned one is fetched, hashed, cached,
and reported, so `themer lock` can pin it.
"""
from __future__ import annotations

import hashlib
import os
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from themer import __version__
from themer.core.errors import SourceError
from themer.core.paths import Paths

USER_AGENT = f"linux-themer/{__version__}"


def _get(url: str, dest: Path) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    h = hashlib.sha256()
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
            for chunk in iter(lambda: r.read(1 << 20), b""):
                h.update(chunk)
                f.write(chunk)
    except (urllib.error.URLError, OSError) as e:
        raise SourceError(f"download failed: {url}: {e}") from None
    return h.hexdigest()


def get_json(url: str):
    import json
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise SourceError(f"request failed: {url}: {e}") from None


def fetch(url: str, sha256: str | None, paths: Paths, offline: bool = False) -> tuple[Path, str]:
    """Return (cached file, its sha256)."""
    cache = paths.downloads
    if sha256:
        hit = cache / sha256
        if hit.is_file():
            return hit, sha256
    if offline:
        raise SourceError(f"not in the download cache and --offline is set: {url}")
    cache.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=cache, prefix=".part-")
    os.close(fd)
    tmp = Path(tmp)
    try:
        got = _get(url, tmp)
        if sha256 and got != sha256:
            raise SourceError(f"sha256 mismatch for {url}\n  expected {sha256}\n  got      {got}")
        final = cache / got
        os.replace(tmp, final)
        return final, got
    finally:
        if tmp.exists():
            tmp.unlink()
