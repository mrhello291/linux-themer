"""Backups: anything themer moves out of the way, kept until it's put back.

Each backup is a folder `<id>/` holding the moved item under its own name, plus
`origin.json` recording where it came from, so a person can always restore by
hand.
"""
from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from pathlib import Path

from themer.core.errors import OpError
from themer.core.fs import lexists, remove_path


class Backups:
    def __init__(self, root: Path):
        self.root = Path(root)

    def stash(self, path: Path) -> str:
        """Move path into a new backup; return its id."""
        return self.stash_as(path, uuid.uuid4().hex[:12])

    def stash_as(self, path: Path, bid: str) -> str:
        """Move path into a backup with an id chosen beforehand (recorded in the journal)."""
        path = Path(path)
        folder = self.root / bid
        folder.mkdir(parents=True)
        (folder / "origin.json").write_text(json.dumps({"path": str(path), "at": int(time.time())}))
        shutil.move(str(path), str(folder / path.name))
        return bid

    def item(self, bid: str) -> Path:
        meta = json.loads((self.root / bid / "origin.json").read_text())
        return self.root / bid / Path(meta["path"]).name

    def exists(self, bid: str) -> bool:
        return (self.root / bid / "origin.json").exists()

    def kept(self) -> dict[Path, str]:
        """{the item: where it came from} for everything still held. After a removal that's what
        couldn't go back, because something newer is in its place."""
        out = {}
        for folder in sorted(self.root.iterdir()) if self.root.is_dir() else []:
            try:
                origin = json.loads((folder / "origin.json").read_text())["path"]
            except (OSError, ValueError, KeyError):
                origin = "?"
            out.update({item: origin for item in sorted(folder.glob("*")) if item.name != "origin.json"})
        return out

    def restore(self, bid: str, dest: Path) -> None:
        """Move the backup back to dest (which must be free) and drop the backup."""
        dest = Path(dest)
        if lexists(dest):
            raise OpError(f"can't restore backup {bid}: {dest} is in the way")
        item = self.item(bid)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if lexists(item):
            shutil.move(str(item), str(dest))
        self.discard(bid)

    def discard(self, bid: str) -> None:
        folder = self.root / bid
        if folder.exists():
            remove_path(folder)
        try:
            os.rmdir(self.root)
        except OSError:
            pass
