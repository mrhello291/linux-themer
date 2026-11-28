"""Running external commands (dconf, gsettings, fc-cache, gdbus …)."""
from __future__ import annotations

import shutil
import subprocess

from themer.core.errors import ThemerError


def which(cmd: str) -> str | None:
    return shutil.which(cmd)


def run(cmd: list[str], *, check: bool = True, input: str | None = None,
        env: dict | None = None, cwd=None, timeout: float | None = 120) -> subprocess.CompletedProcess:
    """Run a command and capture text output. Raises ThemerError on failure if check."""
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, input=input, env=env,
                             cwd=cwd, timeout=timeout)
    except FileNotFoundError as e:
        raise ThemerError(f"command not found: {cmd[0]}") from e
    except subprocess.TimeoutExpired as e:
        raise ThemerError(f"timed out: {' '.join(cmd)}") from e
    if check and res.returncode != 0:
        msg = (res.stderr or res.stdout).strip()
        raise ThemerError(f"{' '.join(cmd)} failed ({res.returncode}): {msg}")
    return res


def output(cmd: list[str], **kw) -> str:
    return run(cmd, **kw).stdout.strip()
