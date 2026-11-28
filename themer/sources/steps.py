"""Declarative build steps: assemble a source (icon pack …) without running its scripts.

Upstream install scripts write wherever they like, so themer never runs them.
Their effect is written as data instead:

    steps = [
      { copy = "src", to = "." },                       # folder contents, or a glob of files
      { copy = "dark/*.svg", to = "places/scalable" },
      { replace = ["#60c0f0", "#888888"], in = "places/scalable/*.svg", follow = true },
      { relink = ["blue", "grey"], in = "*/places/*" },  # re-point symlinks whose target contains "blue"
      { index = { Name = "Graphite-Colloid", Inherits = "Adwaita,hicolor" } },
      { delete = "**/*.png" },
    ]

Paths in `copy` are relative to the unpacked source; everything else is
relative to the output. No step can reach outside those two folders.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from gi.repository import GLib

from themer.core.errors import ManifestError
from themer.core.fs import is_within


def _globs(root: Path, pattern) -> list[Path]:
    pats = pattern if isinstance(pattern, list) else [pattern]
    out = []
    for p in pats:
        if p in (".", ""):
            out.append(root)
            continue
        if os.path.isabs(p) or ".." in Path(p).parts:
            raise ManifestError(f"build step path must stay inside the source: {p}")
        out += sorted(root.glob(p))
    return out


def merge_copy(src: Path, dst: Path) -> None:
    """Copy src's contents into dst like `cp -a src/. dst/`: existing entries are replaced."""
    for root, dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        target = dst / rel if rel != "." else dst
        target.mkdir(parents=True, exist_ok=True)
        entries = files + [d for d in dirs if os.path.islink(os.path.join(root, d))]
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for name in entries:
            s, d = os.path.join(root, name), target / name
            if os.path.lexists(d) and not (d.is_dir() and not d.is_symlink()):
                os.unlink(d)
            elif d.is_dir() and not d.is_symlink():
                shutil.rmtree(d)
            shutil.copy2(s, d, follow_symlinks=False)


def _copy(src_root: Path, out: Path, step: dict) -> None:
    to = out / step.get("to", ".")
    if not is_within(to, out):
        raise ManifestError(f"build step 'to' escapes the output: {step['to']}")
    matches = _globs(src_root, step["copy"])
    if not matches:
        raise ManifestError(f"build step copy: nothing matches {step['copy']!r}")
    to.mkdir(parents=True, exist_ok=True)
    for m in matches:
        if m.is_dir() and not m.is_symlink():
            merge_copy(m, to)
        else:
            dest = to / m.name
            if os.path.lexists(dest):
                os.unlink(dest)
            shutil.copy2(m, dest, follow_symlinks=False)


def _replace(out: Path, step: dict) -> None:
    pairs = step["replace"]
    if not (isinstance(pairs, list) and len(pairs) % 2 == 0 and pairs):
        raise ManifestError("build step replace needs [old, new, (old, new …)]")
    follow = step.get("follow", False)
    done = set()
    for m in _globs(out, step["in"]):
        if m.is_symlink():
            if not follow:
                continue
            real = Path(os.path.realpath(m))
            if not is_within(real, out):
                continue
            m = real
        if not m.is_file() or m in done:
            continue
        done.add(m)
        text = m.read_text(errors="surrogateescape")
        new = text
        for i in range(0, len(pairs), 2):
            new = new.replace(pairs[i], pairs[i + 1])
        if new != text:
            m.write_text(new, errors="surrogateescape")


def _relink(out: Path, step: dict) -> None:
    old, new = step["relink"]
    for m in _globs(out, step["in"]):
        if not m.is_symlink():
            continue
        target = os.readlink(m)
        if old in target:
            nt = target.replace(old, new)
            if os.path.lexists(m.parent / nt):
                os.unlink(m)
                os.symlink(nt, m)


def _index(out: Path, step: dict) -> None:
    f = out / step.get("file", "index.theme")
    kf = GLib.KeyFile()
    kf.load_from_file(str(f), GLib.KeyFileFlags.KEEP_COMMENTS | GLib.KeyFileFlags.KEEP_TRANSLATIONS)
    group = step.get("group", "Icon Theme")
    for k, v in step["index"].items():
        kf.set_value(group, k, str(v))
    if os.path.islink(f):
        os.unlink(f)
    f.write_text(kf.to_data()[0])


def _delete(out: Path, step: dict) -> None:
    for m in _globs(out, step["delete"]):
        if m == out:
            continue
        if m.is_dir() and not m.is_symlink():
            shutil.rmtree(m)
        elif os.path.lexists(m):
            m.unlink()


def run(src_root: Path, out: Path, steps: list[dict]) -> None:
    if not steps:
        merge_copy(src_root, out)
        return
    for step in steps:
        if "copy" in step:
            _copy(src_root, out, step)
        elif "replace" in step:
            _replace(out, step)
        elif "relink" in step:
            _relink(out, step)
        elif "index" in step:
            _index(out, step)
        elif "delete" in step:
            _delete(out, step)
        else:
            raise ManifestError(f"unknown build step: {step}")
