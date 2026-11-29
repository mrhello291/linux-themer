"""~/.config/themer/config.toml: the user's settings for themer itself.

    profile_paths = ["~/Fun Projects/linux-themer/profiles"]   # where to find profiles
    [modules]
    flatpak = false                                              # turn a module off
"""
from __future__ import annotations

import tomllib

from themer.core.errors import ThemerError
from themer.core.fs import atomic_write
from themer.core.paths import Paths


def load(paths: Paths) -> dict:
    f = paths.config_file
    if not f.exists():
        return {}
    try:
        with open(f, "rb") as fh:
            return tomllib.load(fh)
    except tomllib.TOMLDecodeError as e:
        raise ThemerError(f"{f}: {e}") from None


def _value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(v, list):
        return "[" + ", ".join(_value(i) for i in v) + "]"
    raise TypeError(type(v))


def dumps(data: dict) -> str:
    """TOML for the simple shapes config.toml uses (scalars, lists, one level of tables)."""
    lines = [f"{k} = {_value(v)}" for k, v in data.items() if not isinstance(v, dict)]
    for k, v in data.items():
        if isinstance(v, dict):
            lines += ["", f"[{k}]"] + [f"{kk} = {_value(vv)}" for kk, vv in v.items()]
    return "\n".join(lines) + "\n"


def save(paths: Paths, data: dict) -> None:
    atomic_write(paths.config_file, "# themer settings (see docs/usage.md)\n" + dumps(data))


OLD_MODULE_NAMES = {"launchers": "desktop"}      # what a module was called before


def module_enabled(config: dict, name: str, default: bool = True) -> bool:
    mods = config.get("modules", {})
    return bool(mods.get(name, mods.get(OLD_MODULE_NAMES.get(name, ""), default)))
