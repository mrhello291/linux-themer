"""Getting a profile from wherever it is.

Every command that names a profile takes any of these, and gets a folder (or a
plain id) back:

    graphite                      an id, found on the search path
    ~/themes/my-look              a profile folder: used where it is, linked, so edits are live
    ~/themes                      a folder of profiles: the only one, or the one you pick
    ~/Downloads/look.tar.gz       an archive (.zip, .tar.*): unpacked into themer's profiles folder
    https://host/look.zip         a download of one: the same, after downloading it
    https://github.com/u/repo     a git repository (git+…, git@…, ….git, @ref): cloned the same way

What comes from an archive or git is copied into ~/.local/share/themer/profiles,
so tidying up Downloads doesn't take the look away. Getting the same source
again updates that copy (when it changed). One source with several profiles
keeps its own tree there, and its profile folders join the search path.
Nothing in a profile runs while it's fetched.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from themer.core import config as cfg
from themer.core.errors import ManifestError, ThemerError
from themer.core.fs import atomic_write
from themer.manifest import loader

ARCHIVES = (".zip", ".tar", ".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2")
DEPTH = 3            # how far down a folder or an archive is searched for profiles
SKIP = {".git", "node_modules", "__pycache__"}


@dataclass
class Found:
    """What a reference turned out to be."""
    ref: str                                       # what to load: a folder, or the id as given
    kind: str = "id"                               # id · folder · profiles · archive · download · git
    folder: Path | None = None
    notes: list[str] = field(default_factory=list)  # what happened ("unpacked into …")
    loose: bool = False                            # a folder outside the folders themer searches


def kind_of(ref: str) -> str:
    """What ref looks like, without touching the network."""
    low = ref.lower()
    if low.startswith("git+") or low.startswith("git@") or low.startswith("ssh://"):
        return "git"
    if re.match(r"^https?://", low):
        path = low.split("?", 1)[0].split("#", 1)[0]
        return "download" if path.endswith(ARCHIVES) else "git"
    p = Path(ref).expanduser()
    if p.is_dir():
        return "folder" if (p / loader.MANIFEST).is_file() else "profiles"
    if p.is_file() and (low.endswith(ARCHIVES) or _magic_archive(p)):
        return "archive"
    if low.endswith(".git"):
        return "git"
    return "id"


def _magic_archive(p: Path) -> bool:
    from themer.sources import archive
    try:
        return archive.kind(p) != "file"
    except OSError:
        return False


def profiles_in(folder: Path, depth: int = DEPTH) -> list[Path]:
    """Profile folders at or below folder (not inside another profile), sorted."""
    out: list[Path] = []

    def walk(d: Path, n: int) -> None:
        if (d / loader.MANIFEST).is_file():
            out.append(d)
            return
        if n >= depth:
            return
        try:
            subs = sorted(c for c in d.iterdir() if c.is_dir() and not c.is_symlink()
                          and c.name not in SKIP and not c.name.startswith("."))
        except OSError:
            return
        for c in subs:
            walk(c, n + 1)

    walk(folder, 0)
    return out


def profile_id(folder: Path) -> str:
    try:
        with open(folder / loader.MANIFEST, "rb") as f:
            pid = tomllib.load(f).get("theme", {}).get("id")
    except (OSError, tomllib.TOMLDecodeError):
        pid = None
    return str(pid) if pid else folder.name


def _has_id(folder: Path) -> bool:
    return profile_id(folder) != folder.name


def searched(app) -> list[Path]:
    return [p.resolve() for p in loader.search_path(app.paths, app.config) if p.is_dir()]


def is_loose(app, folder: Path) -> bool:
    """A profile folder that isn't in one of the folders themer searches."""
    return folder.resolve().parent not in searched(app)


# --- resolving -----------------------------------------------------------------
def resolve(app, ref: str | None, ask: bool = True, choose: bool = True) -> Found | None:
    """Turn ref into something loader.load takes. ask: with several profiles in one place,
    ask which (on a terminal); without, or with no terminal, it's an error naming them.
    choose=False fetches without picking one: a source with several gives its folder."""
    if not ref:
        return None
    kind = kind_of(ref)
    if kind == "id":
        return Found(ref)
    if kind == "folder":
        folder = Path(ref).expanduser().resolve()
        return Found(str(folder), "folder", folder, loose=is_loose(app, folder))
    if kind == "profiles":
        folder = Path(ref).expanduser().resolve()
        return _one_of(app, profiles_in(folder), folder, ask, "profiles")
    if kind == "archive":
        f = Path(ref).expanduser().resolve()
        return _import(app, ref, kind, ask, choose, lambda work: _unpack(f, work), _sha256(f), _stem(f.name))
    if kind == "download":
        from themer.sources import fetch
        app.console.say(app.console.paint(f"downloading {ref}", "dim"))
        f, digest = fetch.fetch(ref, None, app.paths, offline=app.offline)
        name = ref.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1]
        return _import(app, ref, kind, ask, choose, lambda work: _unpack(f, work, name), digest, _stem(name))
    return git_import(app, ref, ask, choose)


def git_import(app, ref: str, ask: bool = True, choose: bool = True) -> Found:
    from themer.sources import git
    if app.offline:
        raise ThemerError(f"--offline: can't clone {ref}")
    url, at = git.parse(ref if ref.startswith("git+") else "git+" + ref)
    app.console.say(app.console.paint(f"cloning {url}" + (f" at {at}" if at else ""), "dim"))
    name = url.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1].removesuffix(".git") or "profile"

    def get(work: Path) -> str:
        return git.checkout(url, at, work)
    return _import(app, ref, "git", ask, choose, get, None, name)


def _one_of(app, found: list[Path], where: Path, ask: bool, kind: str, notes=()) -> Found:
    shown = app.paths.show(where)
    if not found:
        raise ManifestError(f"{shown} has no profile: no {loader.MANIFEST} in it or up to {DEPTH} folders down")
    if len(found) == 1:
        f = found[0]
        return Found(str(f), kind, f, list(notes), loose=is_loose(app, f))
    names = [(str(f), f"{profile_id(f)}  ({app.paths.show(f)})") for f in found]
    pick = app.console.choose(f"{shown} has {len(found)} profiles. Which one?", names, names[0][0]) \
        if ask else None
    if pick is None:
        raise ManifestError(f"{shown} has {len(found)} profiles, name one: "
                            + ", ".join(app.paths.show(f) for f in found))
    f = Path(pick)
    return Found(pick, kind, f, list(notes), loose=is_loose(app, f))


# --- importing -------------------------------------------------------------------
def _sha256(f: Path) -> str:
    h = hashlib.sha256()
    with open(f, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _stem(name: str) -> str:
    low = name.lower()
    for ext in sorted(ARCHIVES, key=len, reverse=True):
        if low.endswith(ext):
            name = name[:-len(ext)]
            break
    return re.sub(r"[^a-z0-9._-]+", "-", name.lower()).strip("-.") or "profile"


def _unpack(f: Path, work: Path, hint: str = "") -> None:
    from themer.sources import archive
    archive.extract(f, work, hint=hint)


def records_file(app) -> Path:
    return app.paths.state / "imported.json"


def records(app) -> dict:
    """{folder in themer's profiles folder: {"source", "digest"}} for what themer fetched."""
    try:
        return json.loads(records_file(app).read_text())
    except (OSError, ValueError):
        return {}


def _remember(app, folder: Path, source: str, digest: str) -> None:
    rec = records(app)
    rec[str(folder)] = {"source": source, "digest": digest}
    atomic_write(records_file(app), json.dumps(rec, indent=1) + "\n")


def _import(app, source: str, kind: str, ask: bool, choose: bool, get, digest: str | None,
            name: str) -> Found:
    """Fetch into a temporary folder next to themer's profiles; move what it holds into place."""
    root = app.paths.profiles
    root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=".fetch-", dir=root))
    try:
        (work / "src").mkdir()
        got = get(work / "src")
        digest = digest or got or ""
        found = profiles_in(work / "src")
        if not found:
            raise ManifestError(f"{source} has no profile: no {loader.MANIFEST} in it or up to {DEPTH} "
                                "folders down")
        if len(found) == 1:
            top = found[0] == work / "src"            # the source is the profile itself: named after it
            src = found[0]
            dest = root / (profile_id(src) if not top or _has_id(src) else name)
        else:
            src, dest = work / "src", root / name
        if not loader.ID_RE.match(dest.name):
            raise ManifestError(f"{source}: {dest.name!r} isn't a usable profile id "
                                "(lowercase letters, digits, . _ -)")
        rec = records(app).get(str(dest))
        notes = []
        if dest.exists() or dest.is_symlink():
            if rec is None:
                raise ThemerError(f"{app.paths.show(dest)} already exists and themer didn't fetch it; "
                                  "move it away, or apply it by its id")
            if rec.get("digest") == digest:
                notes.append(f"{app.paths.show(dest)} is already this {_what(kind)}")
            else:
                old = work / "old"
                dest.rename(old)
                src.rename(dest)
                notes.append(f"updated {app.paths.show(dest)} from {source}")
        else:
            src.rename(dest)
            notes.append(f"{'cloned' if kind == 'git' else 'unpacked'} into {app.paths.show(dest)}")
        _remember(app, dest, source, digest)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if (dest / loader.MANIFEST).is_file():
        return Found(str(dest), kind, dest, notes)
    inside = profiles_in(dest)
    add_paths(app, sorted({p.parent for p in inside}))
    notes.append(f"its {len(inside)} profiles are listed by `themer list` now: "
                 + ", ".join(profile_id(p) for p in inside))
    if not choose:
        return Found(str(dest), kind, dest, notes)
    return _one_of(app, inside, dest, ask, kind, notes)


def _what(kind: str) -> str:
    return {"git": "commit", "download": "download", "archive": "archive"}.get(kind, kind)


def add_paths(app, folders) -> None:
    conf = dict(app.config)
    paths = list(conf.get("profile_paths", []))
    for folder in folders:
        shown = app.paths.show(folder)
        if shown not in paths and str(folder) not in paths:
            paths.append(shown)
    if paths != conf.get("profile_paths", []):
        conf["profile_paths"] = paths
        cfg.save(app.paths, conf)
        app.config = conf


# --- what themer knows of ---------------------------------------------------------
@dataclass
class Known:
    id: str
    folder: Path
    name: str
    description: str
    applied: bool
    source: str = ""           # where themer fetched it from, if it did
    error: str = ""


def known(app, active: dict | None = None, extra=()) -> list[Known]:
    """Every profile themer can find, the applied one wherever it lives, and extra folders
    (ones opened by path)."""
    found = dict(loader.available(app.paths, app.config))
    more = ([Path(active["root"])] if active and active.get("root") else []) + [Path(f) for f in extra]
    for folder in more:
        if (folder / loader.MANIFEST).is_file():
            pid = profile_id(folder)
            if pid not in found:
                found[pid] = folder
    fetched = records(app)
    out = []
    for pid, folder in found.items():
        try:
            p = loader.load(str(folder), app.paths, app.config, with_overlay=False)
            name, desc, err = p.name, p.theme.get("description", ""), ""
        except ThemerError as e:
            name, desc, err = pid, "", str(e)
        src = next((r["source"] for f, r in fetched.items()
                    if folder.resolve() == Path(f).resolve() or Path(f) in folder.resolve().parents), "")
        applied = bool(active) and (active.get("id") == pid
                                    and Path(active.get("root", "")).resolve() == folder.resolve())
        out.append(Known(pid, folder, name, desc, applied, src, err))
    return out
