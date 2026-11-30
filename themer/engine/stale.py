"""Extensions whose files are gone while the shell still runs them.

A profile update can rename or delete an extension the shell is running (a
`git pull` moves extensions/old@x to extensions/new@x). Its link then points
nowhere, but the shell keeps the extension and its stylesheet loaded. Switching
it off makes GNOME switch off and back on every extension started after it
("rebasing" its order). User Themes reloads the theme each time, which re-reads
every loaded stylesheet, and fails on the missing one. GNOME then marks User
Themes as failed until the next login (it can't reload one extension).

Switching profiles or removing one while the shell runs its extensions is the
same failure by themer's own hand: the undo would remove an extension's link a
moment before the shell gets round to switching it off. So those are released
first too, while their files are still there ("leaving" ones).

So before the executor undoes anything, it releases such extensions first:

  1. a stale one's link is pointed at a placeholder folder with empty
     stylesheets (and the ledger records that, so the normal undo still removes
     the link); a leaving one keeps its own files for now
  2. themer's own list entries that switch them on are undone, as the apply
     would have
  3. it waits until the shell has let go of them

The rest of the apply then runs as usual, and the placeholders are deleted.
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

from themer.core.paths import Paths
from themer.platform import gvariant as gv

ENABLED = "/org/gnome/shell/enabled-extensions"
DISABLED = "/org/gnome/shell/disabled-extensions"
STYLESHEETS = ("stylesheet.css", "stylesheet-dark.css", "stylesheet-light.css")


def placeholders(paths: Paths) -> Path:
    return paths.generated / ".stale-extensions"


def find(paths: Paths, ledger, wanted: set[str], live: dict | None) -> list[str]:
    """uuids of extensions the shell runs whose folder is a link of themer's that points nowhere,
    which themer switched on and the plan no longer wants."""
    if not live:
        return []
    out = []
    for e in ledger.entries.values():
        if e["kind"] != "link" or e["id"] in wanted:
            continue
        dest = Path(e["spec"]["dest"])
        if dest.parent != paths.extensions or not dest.is_symlink() or os.path.exists(dest):
            continue
        if os.readlink(dest) != e["spec"]["src"]:
            continue                                # not ours any more: reconcile deals with it
        ours = [i for i in switch_off_ids(dest.name) if ledger.get(i) and i not in wanted]
        if ours and live.get(dest.name, {}).get("state_name") == "active":
            out.append(dest.name)
    return sorted(out)


def leaving(paths: Paths, ledger, wanted: set[str], live: dict | None) -> list[str]:
    """uuids of extensions the shell runs whose files themer is about to remove: their link of
    themer's is still in place, but the plan no longer wants it (switching profiles, removing,
    switching the extension off). The shell must let go of them while their files are there,
    or switching them off fails the same way as for a stale one (see the module's doc)."""
    if not live:
        return []
    out = []
    for e in ledger.entries.values():
        if e["kind"] != "link" or e["id"] in wanted:
            continue
        dest = Path(e["spec"]["dest"])
        if dest.parent != paths.extensions or not dest.is_symlink() or not os.path.exists(dest):
            continue
        if os.readlink(dest) != e["spec"]["src"]:
            continue                                # not ours any more: reconcile deals with it
        ours = [i for i in switch_off_ids(dest.name) if ledger.get(i) and i not in wanted]
        if ours and live.get(dest.name, {}).get("state_name") == "active":
            out.append(dest.name)
    return sorted(out)


def point_at_placeholder(paths: Paths, ledger, uuid: str) -> None:
    stub = placeholders(paths) / uuid
    stub.mkdir(parents=True, exist_ok=True)
    for name in STYLESHEETS:
        (stub / name).write_text("/* placeholder: this extension's files are gone (linux-themer) */\n")
    dest = paths.extensions / uuid
    tmp = dest.with_name(f".{uuid}.themer-tmp")
    if os.path.lexists(tmp):
        tmp.unlink()
    os.symlink(stub, tmp)
    os.replace(tmp, dest)
    entry = ledger.get(f"link:{dest}")
    entry["spec"]["src"] = str(stub)
    ledger.save()


def newest_first(uuids: list[str], enabled: str | None) -> list[str]:
    """uuids in the reverse of the order the shell started them (its enabled-extensions
    order): switching off the newest restarts nothing else."""
    try:
        order = gv.str_list(enabled or "@as []")
    except Exception:
        order = []
    return sorted(uuids, key=lambda u: order.index(u) if u in order else -1, reverse=True)


def switch_off_ids(uuid: str) -> list[str]:
    """The ledger ids of themer's entries that keep uuid switched on."""
    return [f"dconf-list:{ENABLED}+{uuid}", f"dconf-list:{DISABLED}-{uuid}"]


def wait_until_off(uuids: list[str], states, timeout: float = 6.0, sleep=time.sleep) -> list[str]:
    """Wait for the shell to let go of uuids; returns the ones it still runs."""
    deadline = time.monotonic() + timeout
    while True:
        now = states() or {}
        left = [u for u in uuids if now.get(u, {}).get("state_name") in ("active", "deactivating")]
        if not left or time.monotonic() > deadline:
            return left
        sleep(0.3)


def clean(paths: Paths) -> None:
    shutil.rmtree(placeholders(paths), ignore_errors=True)
