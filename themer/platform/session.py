"""Which desktop session are we in, and which processes belong to it?

Effects that poke processes (restarting mutter-x11-frames, asking GNOME Shell
things over D-Bus) must only ever touch *our* session. A sandboxed run has its
own D-Bus session, and must not restart the frames process of the real
desktop running next to it.
"""
from __future__ import annotations

import os
import signal
from pathlib import Path

from themer.core import proc


def bus_address() -> str | None:
    return os.environ.get("DBUS_SESSION_BUS_ADDRESS") or None


def sandboxed() -> bool:
    """True when the caller marked this run as a sandbox (tests/sandbox sets it)."""
    return os.environ.get("THEMER_SANDBOX") == "1"


def systemctl(*args: str) -> None:
    """systemctl --user, except from a sandbox that shares the real desktop's systemd
    (tests/sandbox/login.sh starts one of its own)."""
    own = os.environ.get("THEMER_SANDBOX_SYSTEMD") == "1"
    if (own or not sandboxed()) and proc.which("systemctl"):
        proc.run(["systemctl", "--user", *args], check=False)


def _environ(pid: str) -> dict[str, str]:
    try:
        raw = Path(f"/proc/{pid}/environ").read_bytes()
    except OSError:
        return {}
    out = {}
    for item in raw.split(b"\0"):
        k, _, v = item.partition(b"=")
        if k:
            out[k.decode(errors="replace")] = v.decode(errors="replace")
    return out


def our_processes(comm: str) -> list[int]:
    """PIDs named comm (the kernel's 15-char name) that share our D-Bus session."""
    ours = bus_address()
    if not ours:
        return []
    uid = os.getuid()
    pids = []
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            if d.stat().st_uid != uid or (d / "comm").read_text().strip() != comm:
                continue
        except OSError:
            continue
        if _environ(d.name).get("DBUS_SESSION_BUS_ADDRESS") == ours:
            pids.append(int(d.name))
    return pids


def signal_ours(comm: str, sig: int = signal.SIGINT) -> int:
    n = 0
    for pid in our_processes(comm):
        try:
            os.kill(pid, sig)
            n += 1
        except OSError:
            pass
    return n
