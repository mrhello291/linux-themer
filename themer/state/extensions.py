"""Records about extensions themer switched on (see engine/health.py).

    extension-failures.json   ones switched back off after failing: shown under
                              "known incompatibilities" by `themer show` / `ui`
    switching-on.json         a note left while switching on: if the shell is a
                              different process the next time, the session ended
                              (a crash, most likely) before themer could check
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from themer.core.fs import atomic_write


# --- extensions that failed when themer switched them on -------------------------
def _failures_file(paths) -> Path:
    return paths.state / "extension-failures.json"


def failures(paths) -> dict[str, dict]:
    """{item key: {"error", "when"}} for extensions switched back off after failing."""
    try:
        return json.loads(_failures_file(paths).read_text())
    except (OSError, ValueError):
        return {}


def record_failure(paths, uuid: str, error: str) -> None:
    data = failures(paths)
    data[f"extensions/{uuid}"] = {"error": error, "when": time.strftime("%d %b %Y")}
    atomic_write(_failures_file(paths), json.dumps(data, indent=1))


def forget_failure(paths, uuid: str) -> None:
    data = failures(paths)
    if data.pop(f"extensions/{uuid}", None) is not None:
        atomic_write(_failures_file(paths), json.dumps(data, indent=1))


# --- a note left while switching on, in case the shell crashes ---------------------
def _note_file(paths) -> Path:
    return paths.state / "switching-on.json"


def leave_note(paths, uuids: list[str], shell_pid: int | None) -> None:
    atomic_write(_note_file(paths), json.dumps({"uuids": uuids, "shell": shell_pid, "when": time.time()}))


def clear_note(paths) -> None:
    _note_file(paths).unlink(missing_ok=True)


def interrupted(paths, now: int | None) -> list[str]:
    """Extensions themer was switching on when the shell went away (now: the pid of
    the shell running now). Reading forgets the note."""
    f = _note_file(paths)
    try:
        note = json.loads(f.read_text())
    except (OSError, ValueError):
        return []
    if now is None:
        return []                    # no shell to compare with: keep the note for later
    f.unlink(missing_ok=True)
    if note.get("shell") and note["shell"] != now:
        return list(note.get("uuids", []))
    return []
