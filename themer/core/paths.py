"""Where themer keeps things, derived from $HOME and the XDG variables.

Everything is computed from the environment at start-up, so a sandbox only has
to point HOME/XDG_* somewhere else to keep themer away from the real desktop.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote


def show_home(text: str, home: os.PathLike | str | None = None) -> str:
    """text for display, with every path in $HOME written ~: link targets and values too,
    and file:// URIs (whose home is %-encoded). home defaults to $HOME, as Paths' does."""
    h = str(home if home is not None else os.environ.get("HOME", "")).rstrip("/")
    if not h:
        return text
    for form in dict.fromkeys((h, quote(h))):
        # a whole path: not the tail of a longer one, and not the head of /home/me2
        text = re.sub(r"(?:(?<=file://)|(?<![\w./~%-]))" + re.escape(form) + r"(?![\w.%-])", "~", text)
    return text


def _xdg(env: dict, var: str, home: Path, default: str) -> Path:
    value = env.get(var, "")
    return Path(value) if value and os.path.isabs(value) else home / default


@dataclass(frozen=True)
class Paths:
    home: Path
    config_home: Path
    data_home: Path
    state_home: Path
    cache_home: Path

    @classmethod
    def from_env(cls, env: dict | None = None) -> "Paths":
        env = os.environ if env is None else env
        home = Path(env.get("HOME") or os.path.expanduser("~"))
        cache = env.get("THEMER_CACHE")
        return cls(
            home=home,
            config_home=_xdg(env, "XDG_CONFIG_HOME", home, ".config"),
            data_home=_xdg(env, "XDG_DATA_HOME", home, ".local/share"),
            state_home=_xdg(env, "XDG_STATE_HOME", home, ".local/state"),
            cache_home=Path(cache) if cache else _xdg(env, "XDG_CACHE_HOME", home, ".cache") / "themer",
        )

    # --- themer's own folders -------------------------------------------
    @property
    def config(self) -> Path:
        return self.config_home / "themer"

    @property
    def config_file(self) -> Path:
        return self.config / "config.toml"

    def overlay(self, profile_id: str) -> Path:
        return self.config / "overlay" / profile_id

    @property
    def data(self) -> Path:
        return self.data_home / "themer"

    @property
    def engine(self) -> Path:
        return self.data / "engine"

    @property
    def store(self) -> Path:
        return self.data / "store"

    @property
    def generated(self) -> Path:
        return self.data / "generated"

    @property
    def profiles(self) -> Path:
        return self.data / "profiles"

    @property
    def state(self) -> Path:
        return self.state_home / "themer"

    @property
    def ledger(self) -> Path:
        return self.state / "ledger.json"

    @property
    def journal(self) -> Path:
        return self.state / "journal.json"

    @property
    def backups(self) -> Path:
        return self.state / "backups"

    @property
    def lock(self) -> Path:
        return self.state / "lock"

    @property
    def downloads(self) -> Path:
        return self.cache_home / "downloads"

    # --- desktop locations ----------------------------------------------
    @property
    def bin(self) -> Path:
        return self.home / ".local" / "bin"

    @property
    def themes(self) -> Path:
        return self.home / ".themes"

    @property
    def icons(self) -> Path:
        return self.data_home / "icons"

    @property
    def fonts(self) -> Path:
        return self.data_home / "fonts"

    @property
    def extensions(self) -> Path:
        return self.data_home / "gnome-shell" / "extensions"

    @property
    def applications(self) -> Path:
        return self.data_home / "applications"

    @property
    def wallpaper_lists(self) -> Path:
        """Where GNOME Settings finds wallpapers to offer (Appearance)."""
        return self.data_home / "gnome-background-properties"

    @property
    def sounds(self) -> Path:
        return self.data_home / "sounds"

    @property
    def systemd_user(self) -> Path:
        return self.config_home / "systemd" / "user"

    # --- helpers --------------------------------------------------------
    def expand(self, text: str) -> Path:
        """Expand ~ and the {home}/{config}/{data}/{state} tokens a manifest may use."""
        text = text.format(home=self.home, config=self.config_home, data=self.data_home,
                           state=self.state_home)
        if text == "~" or text.startswith("~/"):
            text = str(self.home) + text[1:]
        return Path(text)

    def show(self, path: os.PathLike | str) -> str:
        """Path for display: $HOME becomes ~."""
        s = str(path)
        h = str(self.home)
        return "~" + s[len(h):] if s == h or s.startswith(h + "/") else s

    def show_text(self, text: str) -> str:
        """A line for display (a change, a finding): every path in $HOME in it becomes ~."""
        return show_home(text, self.home)
