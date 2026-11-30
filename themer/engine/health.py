"""Did switching extensions on break anything?

GNOME Shell offers a few real signals (org.gnome.Shell.Extensions over D-Bus):

  - an extension that throws while starting goes to state ERROR, with its error
  - switching one on or off makes the shell restart the extensions loaded after
    it; one of those that breaks goes to ERROR too, so a casualty shows up
  - one the shell didn't see at login isn't listed at all: it starts after the
    next login, so it can't be checked yet
  - errors an extension throws later, while running, only reach the journal
  - one that ran earlier in this login and was switched off (state DISABLED, or
    ERROR from switching it off) can't start again until the next login: GNOME
    imports an extension's code once per session, and most extensions fail when
    started a second time from the same module. That isn't the extension being
    broken, so it's not reported as a failure

A visual clash (two docks, overlapping panels) gives no signal at all. A shell
crash ends the session on Wayland before anything can be checked: a note left
before switching on lets the next themer run say which extensions were being
switched on when that happened.

    snapshot() → apply → settle(uuids) → compare(before, after, uuids) → Report
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from themer.core import proc
from themer.platform import shell

BUSY = ("activating", "deactivating", "downloading")
RAN = ("inactive", "error")      # states of one that ran earlier in this login (not "initialized")


@dataclass
class Report:
    switched_on: list[str]
    failed: dict[str, str] = field(default_factory=dict)    # switched on, and didn't start: uuid → error
    broken: dict[str, str] = field(default_factory=dict)    # worked before, doesn't now: uuid → error
    later: list[str] = field(default_factory=list)          # the shell loads them at the next login
    again: list[str] = field(default_factory=list)          # ran earlier in this login: start at the next
    logged: dict[str, str] = field(default_factory=dict)    # started, but logged errors since

    @property
    def bad(self) -> bool:
        return bool(self.failed or self.broken)


def snapshot() -> dict[str, dict] | None:
    """Every extension's state in the running shell (None without one)."""
    return shell.list_extensions()


def settle(uuids: list[str], timeout: float = 8.0, sleep=time.sleep) -> dict[str, dict]:
    """The states once the shell has finished starting uuids (or timeout)."""
    sleep(1.5)                       # enable() can fail a moment after the switch
    deadline = time.monotonic() + timeout
    while True:
        states = shell.list_extensions() or {}
        busy = [u for u in uuids if states.get(u, {}).get("state_name") in BUSY]
        if not busy or time.monotonic() > deadline:
            return states
        sleep(0.5)


def _same(a, b) -> bool:
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


def compare(before: dict[str, dict], after: dict[str, dict], switched_on: list[str],
            on_disk: dict[str, object] | None = None) -> Report:
    """on_disk: {uuid: version} of the files installed now. The shell keeps what it
    loaded at login: if that's another version (themer just put the profile's copy
    in place of yours), its state says nothing about the new files yet."""
    rep = Report(list(switched_on))
    for uuid in switched_on:
        info = after.get(uuid)
        loaded = (info or {}).get("version")
        if not info or (on_disk and uuid in on_disk and on_disk[uuid] is not None and loaded is not None
                        and not _same(loaded, on_disk[uuid])):
            rep.later.append(uuid)
        elif info.get("state_name") == "error" and before.get(uuid, {}).get("state_name") in RAN:
            rep.again.append(uuid)
        elif info.get("state_name") == "error":
            rep.failed[uuid] = info.get("error") or "it failed to start"
        elif info.get("state_name") == "out of date":
            rep.failed[uuid] = "it isn't made for this GNOME version"
    for uuid, info in after.items():
        if uuid in switched_on:
            continue
        if before.get(uuid, {}).get("state_name") == "active" and info.get("state_name") == "error":
            rep.broken[uuid] = info.get("error") or "it stopped working"
    return rep


_JS_ERROR = re.compile(r"JS ERROR: (.*)")


def journal_errors(folders: dict[str, Path], since: float) -> dict[str, str]:
    """{uuid: first error} for JS errors gnome-shell logged since, whose stack runs
    through one of the folders. Best effort: {} without journalctl."""
    if not folders or not proc.which("journalctl"):
        return {}
    res = proc.run(["journalctl", "--user", "-b", "--no-pager", "-o", "cat", "--since", f"@{int(since)}",
                    "_COMM=gnome-shell"], check=False, timeout=15)
    out: dict[str, str] = {}
    message = None
    for line in (res.stdout or "").splitlines():
        m = _JS_ERROR.search(line)
        if m:
            message = m.group(1).strip()
            continue
        if message is None:
            continue
        for uuid, folder in folders.items():
            if uuid not in out and (str(folder) in line or f"/{uuid}/" in line):
                out[uuid] = message
        if not line.strip():
            message = None
    return out
