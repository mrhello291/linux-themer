"""The ledger: everything themer currently owns on this machine.

An entry is one applied operation:

    {"id": "link:/home/u/.config/gtk-4.0/gtk.css", "kind": "link",
     "module": "gtk", "spec": {...what we wanted...},
     "state": {...what we found / did, e.g. backup id, original value...},
     "effects": ["gtk"], "seq": 12}

Undo uses only the entry, so the ledger alone is enough to clean up after a
profile folder has disappeared. `released` keeps entries the user took over
(their value now wins), so later applies leave them alone. `waiting` lists the
changes left for the next login (engine/waiting.py).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from themer.core.errors import ThemerError
from themer.core.fs import atomic_write

VERSION = 1
DAMAGED = ("{path} is damaged ({why}). It's themer's record of what it changed and what was there before, so "
           "nothing was changed now. If you have a copy of that file, put it back. If not, move it away: themer "
           "then starts afresh, but can't undo what it changed before.")


def _whole(data: dict) -> bool:
    """Has it what every command relies on?"""
    entries = data.get("entries")
    return (isinstance(data.get("seq"), int) and isinstance(entries, dict)
            and all(isinstance(e, dict) and {"id", "kind", "spec", "seq"} <= e.keys() for e in entries.values()))


class Ledger:
    def __init__(self, path: Path, data: dict | None = None):
        self.path = Path(path)
        self.data = data or {"version": VERSION, "profile": None, "entries": {},
                             "released": {}, "seq": 0}

    @classmethod
    def load(cls, path: Path) -> "Ledger":
        path = Path(path)
        if not path.exists():
            return cls(path)
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError) as e:          # ValueError: not JSON, or not even text
            raise ThemerError(DAMAGED.format(path=path, why=e)) from None
        version = data.get("version") if isinstance(data, dict) else None
        if isinstance(version, int) and version > VERSION:
            raise ThemerError(f"{path} was written by a newer themer (format {version}; this one knows {VERSION}). "
                              "Update themer, then run this again. Nothing was changed.")
        if version != VERSION or not _whole(data):
            raise ThemerError(DAMAGED.format(path=path, why="parts of it are missing"))
        data.setdefault("released", {})
        return cls(path, data)

    def save(self) -> None:
        atomic_write(self.path, json.dumps(self.data, indent=1, sort_keys=True) + "\n")

    # --- entries ----------------------------------------------------------
    @property
    def entries(self) -> dict[str, dict]:
        return self.data["entries"]

    def get(self, op_id: str) -> dict | None:
        return self.entries.get(op_id)

    def put(self, entry: dict) -> None:
        old = self.entries.get(entry["id"])
        if old is not None:
            entry["seq"] = old["seq"]
        else:
            self.data["seq"] += 1
            entry["seq"] = self.data["seq"]
        self.entries[entry["id"]] = entry

    def drop(self, op_id: str) -> None:
        self.entries.pop(op_id, None)

    def ordered(self, reverse: bool = False) -> list[dict]:
        return sorted(self.entries.values(), key=lambda e: e["seq"], reverse=reverse)

    # --- released (user took over) -----------------------------------------
    @property
    def released(self) -> dict[str, dict]:
        return self.data["released"]

    def release(self, entry: dict, reason: str) -> None:
        self.drop(entry["id"])
        self.released[entry["id"]] = {"kind": entry["kind"], "module": entry.get("module"),
                                      "spec": entry["spec"], "state": entry.get("state", {}),
                                      "reason": reason, "at": int(time.time())}

    def unrelease(self, op_id: str) -> dict | None:
        return self.released.pop(op_id, None)

    # --- waiting for the next login ------------------------------------------
    @property
    def waiting(self) -> dict[str, str]:
        """{op id: module}"""
        return self.data.get("waiting", {})

    def set_waiting(self, waiting: dict[str, str], done: bool = True) -> None:
        """What a run left for the login. done: it went well, so an earlier login's try is history."""
        if waiting:
            self.data["waiting"] = dict(waiting)
        else:
            self.data.pop("waiting", None)
        if done:
            self.data.pop("login_tried", None)

    # --- active profile ----------------------------------------------------
    @property
    def profile(self) -> dict | None:
        return self.data.get("profile")

    def set_profile(self, info: dict | None) -> None:
        self.data["profile"] = info

    @property
    def empty(self) -> bool:
        return not self.entries
