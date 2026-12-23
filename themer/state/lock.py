"""Only one themer may change the desktop at a time, and it finishes what it started."""
from __future__ import annotations

import fcntl
import os
import signal
from contextlib import contextmanager
from pathlib import Path

from themer.core.errors import LockedError


@contextmanager
def state_lock(path: Path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise LockedError("another themer is running (state is locked)") from None
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
        with _hangup_waits():
            yield
    finally:
        os.close(fd)


@contextmanager
def _hangup_waits():
    """A terminal that closes ends the programs in it (SIGHUP). Changing fonts can crash the very
    terminal themer runs in, and half a look is worse than either whole one, so the signal waits
    until the changes are done. Programs themer starts inherit this."""
    before = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGHUP})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, before)
