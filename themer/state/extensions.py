"""Extensions that failed: extension-failures.json lists the ones switched off again after
failing to start. `themer show` and `themer ui` list them under "known incompatibilities".
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from themer.core.fs import atomic_write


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
