"""Helpers several modules share."""
from __future__ import annotations

import os
import re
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


def settings_owner(profile, rel: str) -> str | None:
    """The [[extension]] uuid an extensions.d/ settings file configures, if listed.

    The file is named after the uuid or the part before '@', optionally followed
    by "-anything": blur-my-shell.ini, blur-my-shell-pipelines.toml."""
    stem = Path(rel).stem
    for ext in profile.section("extension", []):
        uuid = ext.get("uuid", "")
        for name in (uuid, uuid.split("@", 1)[0]):
            if name and (stem == name or stem.startswith(name + "-")):
                return uuid
    return None


def first_sentence(text: str, limit: int = 220) -> str:
    text = " ".join((text or "").split())
    end = re.search(r"(?<=[.!?])\s", text)
    text = text[:end.start()] if end else text
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def source_label(source) -> str:
    """'github.com/JetBrains/JetBrainsMono' for a URL, short and recognisable."""
    if isinstance(source, list):
        source = source[0] if source else ""
    s = str(source)
    for prefix in ("git+", "https://", "http://", "local:"):
        s = s.removeprefix(prefix)
    if s.startswith("api.github.com/repos/"):
        s = "github.com/" + s.removeprefix("api.github.com/repos/")
    if s.startswith("raw.githubusercontent.com/"):
        s = "github.com/" + s.removeprefix("raw.githubusercontent.com/")
    parts = s.split("/")
    return "/".join(parts[:3]) if len(parts) > 3 else s


def tag(ops: list, key: str) -> list:
    """Mark ops as belonging to one item ("extensions/blur-my-shell@aunetx")."""
    for op in ops:
        op.item_key = key
    return ops


_COMMENT = re.compile(r"^\s*(?:#+|//+|/\*+|<!--|;+)\s?(.*?)\s*(?:\*/|-->)?\s*$")


def file_summary(path: Path | None, limit: int = 110) -> str:
    """The first sentence of a file's leading comment ("" if it has none).

    Profiles describe their files with a comment at the top (# …, // …, /* … */,
    <!-- … -->); that's what `themer show` and `themer ui` display for them.
    """
    if not path or not path.is_file():
        return ""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = [next(f, "") for _ in range(25)]
    except OSError:
        return ""
    words: list[str] = []
    for line in head:
        stripped = line.strip()
        if not words and stripped.startswith("#!"):
            continue                                    # a script's interpreter line
        if not stripped or stripped.startswith("<?xml") or stripped.startswith("<!DOCTYPE"):
            if words:
                break
            continue
        m = _COMMENT.match(line)
        if not m:
            if words or not stripped.startswith(("<fontconfig", "[")):
                break
            continue
        text = m.group(1).strip(" =-*")
        if not text:
            if words:
                break
            continue
        words.append(text)
    text = " ".join(words)
    end = re.search(r"(?<=[.!?])\s|\s[—–]\s", text)
    if end:
        text = text[:end.start()].rstrip(":")
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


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
