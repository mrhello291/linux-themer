"""Console output: one place decides colours, verbosity and wording style."""
from __future__ import annotations

import os
import sys

_COLORS = {"ok": "32", "warn": "33", "error": "31", "dim": "2", "bold": "1", "info": "36"}


class Console:
    def __init__(self, verbose: int = 0, quiet: bool = False, stream=None, color: bool | None = None):
        self.verbose = verbose
        self.quiet = quiet
        self.stream = stream or sys.stdout
        if color is None:
            color = self.stream.isatty() and "NO_COLOR" not in os.environ
        self.color = color
        self.warnings: list[str] = []

    def paint(self, text: str, style: str) -> str:
        return f"\033[{_COLORS[style]}m{text}\033[0m" if self.color else text

    def _out(self, text: str) -> None:
        print(text, file=self.stream)

    def say(self, text: str = "") -> None:
        if not self.quiet:
            self._out(text)

    def step(self, verb: str, what: str) -> None:
        """One line per change: '  linked   ~/.config/gtk-4.0/gtk.css'."""
        if not self.quiet:
            self._out(f"  {self.paint(f'{verb:<9}', 'info')}{what}")

    def debug(self, text: str) -> None:
        if self.verbose and not self.quiet:
            self._out(self.paint(f"  · {text}", "dim"))

    def heading(self, text: str) -> None:
        if not self.quiet:
            self._out(self.paint(text, "bold"))

    def ok(self, text: str) -> None:
        if not self.quiet:
            self._out(self.paint("✓ ", "ok") + text)

    def warn(self, text: str) -> None:
        self.warnings.append(text)
        print(self.paint("! ", "warn") + text, file=sys.stderr if self.stream is sys.stdout else self.stream)

    def error(self, text: str) -> None:
        print(self.paint("✗ ", "error") + text, file=sys.stderr if self.stream is sys.stdout else self.stream)

    def table(self, rows: list[tuple], header: tuple | None = None) -> None:
        if self.quiet or not rows and not header:
            return
        allrows = ([header] if header else []) + [tuple(str(c) for c in r) for r in rows]
        widths = [max(len(r[i]) for r in allrows) for i in range(len(allrows[0]))]
        for n, r in enumerate(allrows):
            line = "  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip()
            self._out(self.paint(line, "bold") if header and n == 0 else line)

    def confirm(self, question: str, assume: bool | None = None) -> bool:
        if assume is not None:
            return assume
        if not sys.stdin.isatty():
            return False
        reply = input(f"{question} [y/N] ").strip().lower()
        return reply in ("y", "yes")
