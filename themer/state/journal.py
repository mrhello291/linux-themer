"""Write-ahead journal: the one operation in flight, so a crash can be repaired.

Before an operation runs, its intent ("apply" or "undo" plus the entry it will
become) is written here. After the ledger is saved, the journal is cleared. If
themer finds a non-empty journal at start-up, the last run died mid-operation,
and the executor reconciles that one operation (see engine.executor.recover).
"""
from __future__ import annotations

import json
from pathlib import Path

from themer.core.fs import atomic_write


class Journal:
    def __init__(self, path: Path):
        self.path = Path(path)

    def begin(self, action: str, entry: dict) -> None:
        atomic_write(self.path, json.dumps({"action": action, "entry": entry}))

    def clear(self) -> None:
        if self.path.exists():
            self.path.unlink()

    def pending(self) -> dict | None:
        if not self.path.exists():
            return None
        try:
            return json.loads(self.path.read_text())
        except ValueError:
            return None
