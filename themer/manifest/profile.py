"""A loaded profile: its merged manifest plus the stack of folders it's made of.

Layer order is lowest first: profiles it extends, the profile itself, then the
user's overlay (~/.config/themer/overlay/<id>/). For any file path inside the
profile layout, the last layer that has it wins.

`masked` paths (relative to the profile layout, e.g. "dconf/ptyxis.ini" or a
whole folder like "extensions/foo@bar") are hidden in every layer: that's how
an item the user switched off disappears from planning (see manifest/toggles.py).
`disabled` holds the item keys from the overlay's [disable] table, as written;
`added` the extension uuids from its [add] table (each also becomes an
[[extension]] with source = "installed" in the manifest); `chosen` its [choose]
table: where one of several is used (the shell theme, the pointer), the one
picked; `order` its [order] table (icon packs, first first) and `prefer` its
[prefer] table (one icon taken from a pack other than the one that would win).
"""
from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Profile:
    id: str
    root: Path
    manifest: dict
    layers: list[Path]
    lock: dict = field(default_factory=dict)
    masked: frozenset[str] = frozenset()
    disabled: tuple[str, ...] = ()
    added: tuple[str, ...] = ()
    resolve: dict = field(default_factory=dict)     # the overlay's [resolve]: {uuid: choice}
    chosen: dict = field(default_factory=dict)      # the overlay's [choose]: {group: name}
    order: dict = field(default_factory=dict)       # the overlay's [order]: {area: [names, first first]}
    prefer: dict = field(default_factory=dict)      # the overlay's [prefer]: {icon name: pack}
    added_packs: tuple[str, ...] = ()               # [[icons.pack]] names only the overlay has

    # --- metadata ---------------------------------------------------------
    @property
    def theme(self) -> dict:
        return self.manifest.get("theme", {})

    @property
    def name(self) -> str:
        return self.theme.get("name", self.id)

    def section(self, name: str, default=None):
        v = self.manifest.get(name)
        if v is None:
            return {} if default is None else default
        return v

    # --- files across layers ----------------------------------------------
    def hidden(self, rel: str) -> bool:
        rel = rel.strip("/")
        return any(rel == m or rel.startswith(m + "/") for m in self.masked)

    def file(self, rel: str) -> Path | None:
        """The winning copy of a file (or folder) at rel, or None."""
        if self.hidden(rel):
            return None
        for layer in reversed(self.layers):
            p = layer / rel
            if os.path.lexists(p):
                return p
        return None

    def providers(self, rel: str) -> list[Path]:
        """Every layer's copy of rel, lowest first."""
        if self.hidden(rel):
            return []
        return [layer / rel for layer in self.layers if os.path.lexists(layer / rel)]

    def files(self, subdir: str, pattern: str = "*", recursive: bool = True) -> dict[str, Path]:
        """{relative name: winning path} for files under subdir in any layer."""
        out: dict[str, Path] = {}
        for layer in self.layers:
            base = layer / subdir
            if not base.is_dir():
                continue
            walker = os.walk(base, followlinks=False) if recursive else [(str(base), [], os.listdir(base))]
            for root, dirs, names in walker:
                dirs.sort()
                for n in sorted(names + [d for d in dirs if os.path.islink(os.path.join(root, d))]):
                    p = Path(root) / n
                    if p.is_dir() and not p.is_symlink():
                        continue
                    rel = str(p.relative_to(base))
                    if fnmatch.fnmatch(n, pattern) and not self.hidden(f"{subdir}/{rel}"):
                        out[rel] = p
        return dict(sorted(out.items()))

    def dirs(self, subdir: str) -> dict[str, Path]:
        """{name: winning path} for the immediate sub-folders of subdir (extensions/<uuid>/)."""
        out: dict[str, Path] = {}
        for layer in self.layers:
            base = layer / subdir
            if base.is_dir():
                for p in sorted(base.iterdir()):
                    if p.is_dir() and not self.hidden(f"{subdir}/{p.name}"):
                        out[p.name] = p
        return out

    def needs(self) -> dict[str, str]:
        """[requires] settings: {full dconf key: why the profile's look depends on it}."""
        return {"/" + str(k).lstrip("/"): str(v) for k, v in self.section("requires").get("settings", {}).items()}

    def info(self) -> dict:
        """What the ledger remembers about the active profile (needs: so status and doctor can
        explain a changed setting without loading the profile)."""
        return {"id": self.id, "name": self.name, "root": str(self.root),
                "layers": [str(p) for p in self.layers], "version": self.theme.get("version"),
                "needs": self.needs()}
