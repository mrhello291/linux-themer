"""Unpacking downloads safely (no paths escaping the destination, no device files)."""
from __future__ import annotations

import os
import shutil
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

from themer.core.errors import SourceError


def kind(path: Path, hint: str = "") -> str:
    name = (hint or path.name).lower()
    with open(path, "rb") as f:
        magic = f.read(6)
    if magic.startswith(b"PK\x03\x04") or name.endswith(".zip"):
        return "zip"
    if magic[:2] == b"\x1f\x8b" or magic.startswith(b"\xfd7zXZ") or magic[:3] == b"BZh" \
            or name.endswith((".tar", ".tar.gz", ".tgz", ".tar.xz", ".tar.bz2")):
        return "tar"
    return "file"


def _strip(name: str, n: int) -> str | None:
    parts = PurePosixPath(name).parts[n:]
    if not parts:
        return None
    rel = PurePosixPath(*parts)
    if rel.is_absolute() or ".." in rel.parts:
        raise SourceError(f"archive member escapes the destination: {name}")
    return str(rel)


def extract(archive: Path, dest: Path, strip: int = 0, hint: str = "") -> None:
    """Unpack archive into dest (created). A plain file is copied in as-is."""
    dest.mkdir(parents=True, exist_ok=True)
    k = kind(archive, hint)
    if k == "file":
        shutil.copy2(archive, dest / (hint or archive.name))
        return
    if k == "zip":
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                rel = _strip(info.filename, strip)
                if not rel:
                    continue
                target = dest / rel
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
                mode = (info.external_attr >> 16) & 0o777
                if mode:
                    os.chmod(target, mode | 0o600)
        return
    with tarfile.open(archive) as t:
        members = []
        for m in t.getmembers():
            rel = _strip(m.name, strip)
            if not rel:
                continue
            if m.islnk():  # hard links: rebase their target like the member itself
                target = _strip(m.linkname, strip)
                if not target:
                    continue
                m.linkname = target
            m.name = rel
            members.append(m)
        try:
            t.extractall(dest, members=members, filter="data")
        except tarfile.FilterError as e:
            raise SourceError(f"unsafe archive {archive.name}: {e}") from None
