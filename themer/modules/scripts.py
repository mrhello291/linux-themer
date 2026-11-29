"""scripts: the profile's own scripts, for what the other areas can't do. One folder each:

    scripts/<name>/apply     runs when the profile is applied (asked first, and again when it changes)
    scripts/<name>/remove    its undo: runs on removal, or when it's switched off. Without one,
                             what apply did can't be undone, and themer says so
    scripts/<name>/check     optional: exit 0 if what apply did is still in place, 1 if not

    [scripts]
    enable = false           # never run this profile's scripts

An app's own scripts live in its folder (apps/<name>/apply …, see apps.py) and are
listed with the app. themer can't see what a script changes, so it records only
that the script ran, and relies on the remove script to undo it.
"""
from __future__ import annotations

import os

from themer.core.errors import ManifestError
from themer.manifest.toggles import Switch
from themer.modules.base import Item, Module
from themer.modules.common import file_summary, tag
from themer.ops.run import RunOp

PARTS = ("apply", "remove", "check")


def script_parts(profile, rel: str) -> dict[str, object]:
    """{"apply": path, "remove": path, "check": path} that exist in folder rel."""
    return {p: f for p in PARTS if (f := profile.file(f"{rel}/{p}")) and f.is_file()}


def script_source(parts: dict) -> str:
    """'script' / 'script, can't be undone' / 'script + check': for an item's source line."""
    if "apply" not in parts:
        return ""
    return "script" + (" + check" if "check" in parts else "") + \
        ("" if "remove" in parts else " (no remove script: can't be undone)")


def script_ops(pc, rel: str, name: str, key: str, env: dict | None = None) -> list:
    """The RunOp for folder rel's apply script (none without one), tagged with key."""
    if pc.profile.section("scripts").get("enable", True) is False:
        return []
    parts = script_parts(pc.profile, rel)
    if "apply" not in parts:
        return []
    for p, f in parts.items():
        if not os.access(f, os.X_OK):
            raise ManifestError(f"{f} must be executable (chmod +x)")
    folder = pc.profile.file(rel)
    env = {"THEMER_PROFILE": pc.profile.id, "THEMER_DIR": str(folder), **(env or {})}
    return tag([RunOp(f"{pc.profile.id}-{name}", parts["apply"], parts.get("remove"), cwd=folder,
                      check_script=parts.get("check"), env=env)], key)


def _no_hooks(profile):
    if profile.file("hooks/apply") or profile.file("hooks/remove"):
        raise ManifestError(f"{profile.file('hooks')}: scripts have a folder each now; move hooks/apply "
                            "and hooks/remove to scripts/<name>/apply and scripts/<name>/remove")


class Scripts(Module):
    name = "scripts"
    title = "Scripts"
    summary = "The profile's own scripts, for what the other areas can't do (asked before running)"
    triggers = ("scripts", "hooks")

    def items(self, profile, paths):
        _no_hooks(profile)
        out = []
        for name in profile.dirs("scripts"):
            rel = f"scripts/{name}"
            parts = script_parts(profile, rel)
            if "apply" not in parts:
                continue
            out.append(Item(f"scripts/{name}", name,
                            file_summary(parts["apply"]) or "Runs when the profile is applied",
                            f"{rel}/ · {script_source(parts)}", (Switch("file", rel),)))
        return out

    def plan(self, pc):
        _no_hooks(pc.profile)
        ops = []
        for name in pc.profile.dirs("scripts"):
            ops += script_ops(pc, f"scripts/{name}", f"script-{name}", f"scripts/{name}")
        return ops
