"""themer itself: watch (auto-remove when the profile folder is deleted), self-uninstall."""
from __future__ import annotations

import json
from pathlib import Path

from themer.commands import login
from themer.commands.common import App, engine_root, summary
from themer.core.errors import ThemerError
from themer.core.fs import atomic_write, delete_tree, make_parents, remove_empty_dirs
from themer.platform import session, shell

UNIT = "themer-watch"


def add_parsers(sub):
    p = sub.add_parser("watch", help="remove the profile automatically if its folder is deleted")
    p.add_argument("action", choices=["enable", "disable", "run"])
    p.set_defaults(func=run_watch)

    p = sub.add_parser("self-uninstall", help="remove the applied profile, then themer itself")
    p.add_argument("--purge", action="store_true", help="also delete config, overlays and the download cache")
    p.add_argument("-y", "--yes", action="store_true")
    p.set_defaults(func=run_self_uninstall)


def _wrapper(app) -> str:
    w = app.paths.bin / "themer"
    if w.exists():
        return str(w)
    return f"env PYTHONPATH={engine_root()} python3 -P -m themer"


def _unit_paths(app) -> tuple[Path, Path]:
    d = app.paths.systemd_user
    return d / f"{UNIT}.path", d / f"{UNIT}.service"


def watch_enable(app) -> None:
    prof = app.ledger.profile
    if not prof:
        raise ThemerError("no profile is applied")
    layers = [Path(p) for p in prof.get("layers", [prof["root"]])]
    watched = [p for p in layers if p.exists()]
    path_unit, svc_unit = _unit_paths(app)
    record = app.paths.state / "watch.json"
    created = json.loads(record.read_text()).get("created", []) if record.exists() else []
    created += make_parents(path_unit)
    atomic_write(record, json.dumps({"created": created}))
    lines = "\n".join(f"PathChanged={p}" for p in watched)
    atomic_write(path_unit, f"[Unit]\nDescription=Watch the applied linux-themer profile folder\n\n"
                            f"[Path]\n{lines}\nUnit={UNIT}.service\n\n[Install]\nWantedBy=default.target\n")
    atomic_write(svc_unit, f"[Unit]\nDescription=Remove the linux-themer profile if its folder is gone\n\n"
                           f"[Service]\nType=oneshot\nExecStart={_wrapper(app)} watch run\n")
    session.systemctl("daemon-reload")
    session.systemctl("enable", "--now", f"{UNIT}.path")


def watch_disable(app) -> None:
    session.systemctl("disable", "--now", f"{UNIT}.path")
    for f in _unit_paths(app):
        if f.exists():
            f.unlink()
    record = app.paths.state / "watch.json"
    if record.exists():
        remove_empty_dirs(json.loads(record.read_text()).get("created", []))
        record.unlink()
    session.systemctl("daemon-reload")


def run_watch(args) -> int:
    app = App(args)
    with app.locked() as ledger:
        if args.action == "enable":
            watch_enable(app)
            app.console.ok("watching the profile folder: deleting it removes the theme")
            return 0
        if args.action == "disable":
            watch_disable(app)
            app.console.ok("stopped watching")
            return 0
        prof = ledger.profile
        if not prof:
            return 0
        if Path(prof["root"]).is_dir() and (Path(prof["root"]) / "theme.toml").is_file():
            return 0  # still there (the folder only changed)
        app.console.say(f"profile folder {prof['root']} is gone: removing what it applied")
        result = app.executor(app.ctx()).remove_all()
        login.follow(app)
        login.drop_uninstaller(app)
        summary(app.console, result, "removed")
        watch_disable(app)
        return 0 if result.ok else 1


def run_self_uninstall(args) -> int:
    app = App(args)
    live = shell.list_extensions()
    if live is not None and app.ledger_now().entries:
        # nothing can wait for a login: themer, which would finish it, is gone by then
        app.console.warn("Save your work first. This changes fonts and extensions while GNOME is running, which "
                         "can close an open terminal or, rarely, freeze the desktop. To avoid that, run "
                         "`themer remove`, log out and back in, then run this.")
    if not app.console.confirm("Remove the applied profile and uninstall themer?", True if args.yes else None):
        raise ThemerError("cancelled")
    with app.locked() as ledger:
        if ledger.entries or ledger.profile:
            result = app.executor(app.ctx(), hold=False).remove_all(live)
            summary(app.console, result, "removed")
            if not result.ok:
                raise ThemerError("some changes couldn't be undone; fix them, then run this again")
        watch_disable(app)
        login.disarm(app)
    if live is not None:
        app.console.say("• Log out and back in: programs already running may draw boxes where they used "
                        "the profile's fonts until then.")
    for p in (app.paths.bin / "themer", app.paths.state / "uninstall.sh"):
        if p.is_file() or p.is_symlink():
            p.unlink()
    for d in (app.paths.data, app.paths.state):
        delete_tree(d, ignore_errors=True)
    if args.purge:
        for d in (app.paths.config, app.paths.cache_home):
            delete_tree(d, ignore_errors=True)
    app.console.ok("themer is uninstalled" + ("" if args.purge else
                                                f" (kept {app.paths.show(app.paths.config)}; --purge removes it)"))
    return 0
