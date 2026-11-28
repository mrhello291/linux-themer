"""git sources: `git+https://host/repo@<commit or tag>`."""
from __future__ import annotations

import shutil
from pathlib import Path

from themer.core import proc
from themer.core.errors import SourceError


def parse(source: str) -> tuple[str, str | None]:
    """'git+https://x/y.git@abc123' -> ('https://x/y.git', 'abc123')."""
    url = source[4:] if source.startswith("git+") else source
    ref = None
    tail = url.rsplit("/", 1)[-1]
    if "@" in tail:
        url, ref = url.rsplit("@", 1)
    return url, ref


def checkout(url: str, ref: str | None, dest: Path) -> str:
    """Clone url at ref into dest (no .git kept); return the resolved commit."""
    if not proc.which("git"):
        raise SourceError("git is needed for git+ sources")
    work = dest.parent / f".{dest.name}.git"
    shutil.rmtree(work, ignore_errors=True)
    proc.run(["git", "init", "-q", str(work)])
    proc.run(["git", "-C", str(work), "remote", "add", "origin", url])
    proc.run(["git", "-C", str(work), "fetch", "-q", "--depth", "1", "origin", ref or "HEAD"], timeout=600)
    proc.run(["git", "-C", str(work), "checkout", "-q", "FETCH_HEAD"])
    commit = proc.output(["git", "-C", str(work), "rev-parse", "HEAD"])
    shutil.rmtree(work / ".git")
    for item in work.iterdir():
        shutil.move(str(item), str(dest / item.name))
    shutil.rmtree(work, ignore_errors=True)
    return commit
