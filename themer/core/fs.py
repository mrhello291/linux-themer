"""Small filesystem helpers shared by ops, sources and modules."""
from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from pathlib import Path


def lexists(path: os.PathLike | str) -> bool:
    """True for anything at path, including a dangling symlink."""
    return os.path.lexists(path)


def atomic_write(path: Path, data: bytes | str, mode: int | None = None) -> None:
    """Write via a temp file + rename so readers never see half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode()
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if mode is not None:
            os.chmod(tmp, mode)
        elif path.exists() and not path.is_symlink():
            os.chmod(tmp, path.stat().st_mode & 0o7777)
        else:
            os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        if os.path.lexists(tmp):
            os.unlink(tmp)
        raise


def sha256_file(path: os.PathLike | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def tree_hash(path: os.PathLike | str) -> str:
    """Stable hash of a file or folder: relative names, link targets, file contents."""
    path = Path(path)
    h = hashlib.sha256()
    if path.is_symlink():
        h.update(b"L" + os.readlink(path).encode())
        return h.hexdigest()
    if path.is_file():
        h.update(b"F" + sha256_file(path).encode())
        return h.hexdigest()
    for root, dirs, files in os.walk(path):
        dirs.sort()
        rel = os.path.relpath(root, path)
        h.update(b"D" + rel.encode())
        for name in sorted(files + [d for d in dirs if os.path.islink(os.path.join(root, d))]):
            p = os.path.join(root, name)
            h.update(b"N" + os.path.join(rel, name).encode())
            if os.path.islink(p):
                h.update(b"L" + os.readlink(p).encode())
            else:
                h.update(b"F" + sha256_file(p).encode())
        # don't descend into symlinked dirs (they were hashed as links above)
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
    return h.hexdigest()


def make_parents(path: Path) -> list[str]:
    """mkdir -p path.parent; return the folders that had to be created (outermost first)."""
    created = []
    parent = Path(path).parent
    missing = []
    while not parent.exists():
        missing.append(parent)
        parent = parent.parent
    for d in reversed(missing):
        d.mkdir()
        created.append(str(d))
    return created


def remove_empty_dirs(dirs: list[str]) -> None:
    """Remove folders we created, innermost first, only while they're empty."""
    for d in reversed(dirs):
        try:
            os.rmdir(d)
        except OSError:
            pass


def remove_path(path: os.PathLike | str) -> None:
    """Delete a file, symlink or folder."""
    p = Path(path)
    if p.is_symlink() or p.is_file():
        p.unlink()
    elif p.is_dir():
        delete_tree(p)


def lock_tree(root: os.PathLike | str) -> None:
    """Make every folder in root read-only: nothing in it can be added, replaced or deleted."""
    for d, _, _ in os.walk(root):
        mode = os.stat(d).st_mode
        if mode & 0o222:
            os.chmod(d, mode & ~0o222)


def delete_tree(root: os.PathLike | str, ignore_errors: bool = False) -> None:
    """shutil.rmtree that also takes folders lock_tree made read-only."""
    for d, _, _ in os.walk(root):               # links aren't followed: only root's own folders
        try:
            os.chmod(d, os.stat(d).st_mode | 0o700)
        except OSError:
            pass                                # rmtree says what's wrong, if anything is
    shutil.rmtree(root, ignore_errors=ignore_errors)


def is_within(path: os.PathLike | str, root: os.PathLike | str) -> bool:
    try:
        Path(os.path.abspath(path)).relative_to(os.path.abspath(root))
        return True
    except ValueError:
        return False


def copy_any(src: Path, dest: Path) -> None:
    """Copy a file or folder, keeping symlinks as symlinks."""
    if src.is_dir() and not src.is_symlink():
        shutil.copytree(src, dest, symlinks=True)
    else:
        shutil.copy2(src, dest, follow_symlinks=False)
