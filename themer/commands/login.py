"""The login step: puts in place what waited for a login (engine/waiting.py).

A run that leaves something waiting writes a small systemd user unit; the next login
starts it before GNOME Shell and every app, and it runs `themer at-login`:

    graphical-session-pre.target   ← themer-login.service comes before this one is reached
    gnome-session, GNOME Shell     ← start after it
    your apps

The target only *wants* the unit, so a login goes on whether the step works, fails or runs
into its time limit. The unit is good for one try: it's unhooked before the step starts, so
nothing can hold up a second login. What didn't make it stays listed as waiting, `themer status` says so, and `themer apply` sets up the
next try.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from themer.commands.common import App, engine_root, summary
from themer.core.fs import atomic_write, make_parents, remove_empty_dirs
from themer.engine import planner, waiting
from themer.platform import session

UNIT = "themer-login.service"
TARGET = "graphical-session-pre.target"
LIMIT = 30          # seconds a login may be held up
KEEP_ENV = ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "THEMER_CACHE")


def add_parser(sub):
    p = sub.add_parser("at-login")          # no help: the login runs it, people don't
    p.set_defaults(func=run, yes=True, offline=True, allow_hooks=False)


# --- setting it up ------------------------------------------------------------------------
def follow(app: App) -> None:
    """After a run: have the next login finish it, or take the unit away when nothing waits."""
    if app.ledger.waiting:
        _arm(app)
    else:
        disarm(app)


def armed(app: App) -> bool:
    return os.path.lexists(_files(app)[1])


def _files(app: App) -> tuple[Path, Path]:
    d = app.paths.systemd_user
    return d / UNIT, d / f"{TARGET}.wants" / UNIT


def _record(app: App) -> Path:
    return app.paths.state / "login-unit.json"      # the folders made for it, so they go with it


def _word(text: str) -> str:
    """One word of an ExecStart= or Environment= line."""
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
    return f'"{text}"' if re.search(r"[\s';]", text) else text


def _command(app: App) -> str:
    wrapper = app.paths.bin / "themer"
    words = [str(wrapper)] if wrapper.exists() else ["/usr/bin/env", f"PYTHONPATH={engine_root()}", "python3", "-P",
                                                     "-m", "themer"]
    return " ".join(_word(w) for w in [*words, "at-login"])


def _arm(app: App) -> None:
    unit, link = _files(app)
    env = "".join(f'Environment="{k}={os.environ[k]}"\n'.replace("%", "%%") for k in KEEP_ENV if os.environ.get(k))
    text = ("[Unit]\nDescription=Finish what themer left for this login (fonts, extensions)\n"
            f"Before={TARGET}\nRequires=dbus.socket\nAfter=dbus.socket\n\n"
            f"[Service]\nType=oneshot\nExecStartPre=/usr/bin/env rm -f {_word(str(link))}\n"
            f"ExecStart={_command(app)}\nTimeoutStartSec={LIMIT}\n{env}")
    if armed(app) and unit.is_file() and unit.read_text() == text:
        return
    rec = _record(app)
    created = json.loads(rec.read_text())["created"] if rec.exists() else []
    created += make_parents(unit) + make_parents(link)
    atomic_write(rec, json.dumps({"created": created}))
    atomic_write(unit, text)
    if not armed(app):
        link.symlink_to(unit)
    session.systemctl("daemon-reload")      # a login soon after the logout keeps the same systemd


def disarm(app: App) -> None:
    for f in _files(app):
        if os.path.lexists(f):
            f.unlink()
    rec = _record(app)
    if rec.exists():
        remove_empty_dirs(json.loads(rec.read_text())["created"])
        rec.unlink()


# --- at the login ---------------------------------------------------------------------------
def run(args) -> int:
    app = App(args)
    with app.locked() as ledger:
        disarm(app)
        if not ledger.waiting:
            return 0
        ledger.data["login_tried"] = True       # until it's known to have worked
        ledger.save()
        if ledger.profile:
            profile = app.load_profile(None)
            ops = planner.plan(app.plan_context(profile))
            # only what waited: scripts you said no to, or edits you haven't applied, stay out of it
            result = app.executor(app.ctx()).apply(ops, ledger.profile, only=set(ledger.waiting))
        else:
            result = app.executor(app.ctx()).remove_all()
            drop_uninstaller(app)
        follow(app)
        summary(app.console, result, "at login")
        return 0 if result.ok else 1


def drop_uninstaller(app: App) -> None:
    """The removal script goes once there's nothing left to remove."""
    if app.ledger.empty:
        (app.paths.state / "uninstall.sh").unlink(missing_ok=True)


# --- telling people -------------------------------------------------------------------------
def note(app: App) -> str | None:
    """What waits, in one line, or what became of it."""
    ledger = app.ledger
    if ledger.waiting and armed(app):
        return waiting.text(ledger.waiting)
    if ledger.waiting or ledger.data.get("login_tried"):
        return ("The last login couldn't put everything in place. `themer apply` sets it up for the next one"
                if ledger.profile else "The last login couldn't take everything out. `themer remove` sets it up "
                "for the next one") + f" (why: `journalctl --user -b -u {UNIT}`)."
    return None
