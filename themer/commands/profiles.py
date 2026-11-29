"""Profile management: list, new, add, path."""
from __future__ import annotations

import shutil
import textwrap
from pathlib import Path

from themer.commands.common import App
from themer.core import config as cfg
from themer.core.errors import ThemerError
from themer.manifest import loader
from themer.sources import git


def add_parsers(sub):
    p = sub.add_parser("list", help="list the profiles themer can find")
    p.set_defaults(func=run_list)

    p = sub.add_parser("new", help="create a new, empty profile folder to start from")
    p.add_argument("id", help="profile id (lowercase, e.g. my-theme)")
    p.add_argument("--in", dest="where", help="parent folder (default: ~/.local/share/themer/profiles)")
    p.set_defaults(func=run_new)

    p = sub.add_parser("add", help="add a profile from a git URL, or register a local folder of profiles")
    p.add_argument("source", help="git URL (https://…[@ref]) or a folder")
    p.set_defaults(func=run_add)

    p = sub.add_parser("path", help="manage the folders themer searches for profiles")
    p.add_argument("action", choices=["list", "add", "remove"])
    p.add_argument("folder", nargs="?")
    p.set_defaults(func=run_path)


def run_list(args) -> int:
    app = App(args)
    with app.locked() as ledger:
        active = (ledger.profile or {}).get("id")
    found = loader.available(app.paths, app.config)
    if not found:
        app.console.say("No profiles found. `themer path add <folder>` or `themer add <git-url>`.")
        return 0
    rows = []
    for pid, folder in found.items():
        try:
            p = loader.load(str(folder), app.paths, app.config, with_overlay=False)
            desc = p.theme.get("description", "")
            name = p.name
        except ThemerError as e:
            name, desc = "?", f"(broken: {e})"
        rows.append(("*" if pid == active else " ", pid, name, app.paths.show(folder), desc[:60]))
    app.console.table(rows, header=(" ", "id", "name", "folder", "description"))
    return 0


TEMPLATE = """\
[theme]
name = "{name}"
version = "0.1.0"
description = ""
gnome-shell = ["{shell}"]

# Everything below is optional; see docs/profile-format.md.
#
# Shell themes: shell/<Name>/gnome-shell/gnome-shell.css, one folder each.
# [shell]
# default = "{name}"
#
# Apps: gtk-3.0/ and gtk-4.0/ (gtk.css, settings.ini; gtk-theme-name=… in
# gtk-3.0/settings.ini picks the GTK 3 theme), qt/env.conf, and one folder per
# app in apps/<name>/ (app.toml, dconf.ini, config/, scripts).
#
# [icons]
# theme = "{name}"
#
# [[extension]]
# uuid = "blur-my-shell@aunetx"
#
# [settings]
# "/org/gnome/desktop/interface/color-scheme" = "'prefer-dark'"
"""


def run_new(args) -> int:
    app = App(args)
    if not loader.ID_RE.match(args.id):
        raise ThemerError("profile ids are lowercase letters, digits, . _ - (e.g. my-theme)")
    parent = Path(args.where).expanduser() if args.where else app.paths.profiles
    folder = parent / args.id
    if folder.exists():
        raise ThemerError(f"{app.paths.show(folder)} already exists")
    from themer.platform import shell
    name = args.id.replace("-", " ").title()
    for sub in (f"shell/{name.replace(' ', '-')}/gnome-shell", "gtk-4.0", "gtk-3.0", "icons/overrides",
                "extensions", "extensions.d", "dconf"):
        (folder / sub).mkdir(parents=True)
    (folder / "theme.toml").write_text(TEMPLATE.format(name=name, shell=shell.major() or "50"))
    (folder / "README.md").write_text(textwrap.dedent(f"""\
        # {args.id}

        A linux-themer profile. Put files in the folders (see docs/profile-format.md)
        and run `themer apply {args.id}`.
        """))
    if args.where and str(parent) not in app.config.get("profile_paths", []):
        _add_path(app, parent)
    app.console.ok(f"created {app.paths.show(folder)}")
    return 0


def run_add(args) -> int:
    app = App(args)
    src = Path(args.source).expanduser()
    if src.is_dir():
        if (src / loader.MANIFEST).is_file():
            src = src.parent
        _add_path(app, src.resolve())
        app.console.ok(f"themer now also looks for profiles in {app.paths.show(src.resolve())}")
        return 0
    url, ref = git.parse(args.source if args.source.startswith("git+") else "git+" + args.source)
    name = url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")
    dest = app.paths.profiles / name
    if dest.exists():
        raise ThemerError(f"{app.paths.show(dest)} already exists")
    dest.mkdir(parents=True)
    try:
        commit = git.checkout(url, ref, dest)
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    if not (dest / loader.MANIFEST).is_file():
        found = [p.parent.name for p in dest.glob("*/" + loader.MANIFEST)]
        if not found:
            shutil.rmtree(dest)
            raise ThemerError(f"{url} has no theme.toml (at the top or one folder down)")
        _add_path(app, dest)
        app.console.ok(f"added {len(found)} profile(s) from {url}: {', '.join(found)}")
    else:
        app.console.ok(f"added profile {name} from {url} at {commit[:10]}")
    return 0


def _add_path(app, folder: Path) -> None:
    conf = dict(app.config)
    paths = list(conf.get("profile_paths", []))
    shown = app.paths.show(folder)
    if shown not in paths and str(folder) not in paths:
        paths.append(shown)
    conf["profile_paths"] = paths
    cfg.save(app.paths, conf)
    app.config = conf


def run_path(args) -> int:
    app = App(args)
    if args.action == "list":
        for p in loader.search_path(app.paths, app.config):
            app.console.say(f"  {'✓' if p.is_dir() else '✗'} {app.paths.show(p)}")
        return 0
    if not args.folder:
        raise ThemerError(f"themer path {args.action} needs a folder")
    folder = Path(args.folder).expanduser().resolve()
    if args.action == "add":
        _add_path(app, folder)
    else:
        conf = dict(app.config)
        conf["profile_paths"] = [p for p in conf.get("profile_paths", [])
                                 if app.paths.expand(p).resolve() != folder]
        cfg.save(app.paths, conf)
    app.console.ok(f"{args.action}ed {app.paths.show(folder)}")
    return 0
