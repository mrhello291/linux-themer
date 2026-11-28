"""Drive a full-screen terminal program the way a person would: in a pseudo-terminal
of a given size, typing keys and waiting for things to appear (or happen)."""
from __future__ import annotations

import fcntl
import os
import pty
import re
import select
import struct
import termios
import time

ANSI = re.compile(r"\x1b(\[[0-9;?]*[A-Za-z]|\][^\x07]*\x07|[()][A-Z0-9]|[=>78M]|O[A-Z])")


class Tty:
    def __init__(self, argv: list[str], cols: int = 120, rows: int = 36, env: dict | None = None):
        env = dict(env or os.environ, TERM="xterm-256color", LANG=os.environ.get("LANG", "C.UTF-8"))
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.execvpe(argv[0], argv, env)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        self.raw = b""
        self.status: int | None = None

    def read(self, timeout: float = 0.2) -> None:
        end = time.time() + timeout
        while time.time() < end:
            r, _, _ = select.select([self.fd], [], [], max(end - time.time(), 0))
            if not r:
                break
            try:
                chunk = os.read(self.fd, 65536)
            except OSError:
                break
            if not chunk:
                break
            self.raw += chunk

    @property
    def text(self) -> str:
        return ANSI.sub("", self.raw.decode("utf-8", "replace"))

    def wait(self, what, timeout: float = 60) -> bool:
        """Wait until `what` (a string in the output, or a callable) is true."""
        end = time.time() + timeout
        while time.time() < end:
            self.read(0.2)
            if (what() if callable(what) else what in self.text):
                return True
            if self.exited():
                self.read(0.2)
                return bool(what() if callable(what) else what in self.text)
        return False

    def send(self, keys: str, pause: float = 0.15) -> None:
        for ch in keys:
            os.write(self.fd, ch.encode())
            time.sleep(pause)
            self.read(0.05)

    def exited(self) -> bool:
        if self.status is None:
            pid, st = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                self.status = os.waitstatus_to_exitcode(st)
        return self.status is not None

    def close(self, timeout: float = 10) -> int | None:
        end = time.time() + timeout
        while not self.exited() and time.time() < end:
            self.read(0.2)
        if not self.exited():
            os.kill(self.pid, 9)
            os.waitpid(self.pid, 0)
        os.close(self.fd)
        return self.status
