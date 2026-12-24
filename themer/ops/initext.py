"""One key of an INI-style file, changed in the text itself.

GLib.KeyFile reads these files, but writing with it rewrites all of them: "a = b" becomes
"a=b", empty groups and blank lines go. The file is yours, so only the line that changes is
touched here, and taking a change out again leaves every byte as it was.
"""
from __future__ import annotations

import re

_HEADING = re.compile(r"\s*\[(.*)\]\s*$")
_ENTRY = re.compile(r"(\s*([^\s=#\[][^=]*?)\s*=[^\S\r]*)(.*?)(\r?)$")
_ITEM = re.compile(r"(?:\\.|[^;\\])*(?:;|$)")


class IniText:
    def __init__(self, text: str):
        ends = text.count("\n")
        self.end = "\r\n" if ends and text.count("\r\n") == ends else "\n"      # as Windows writes it
        self.lines = text.split(self.end)
        self.ended = self.lines[-1] == ""       # with a newline; a file without one stays so
        if self.ended:
            self.lines.pop()

    def __str__(self) -> str:
        return self.end.join(self.lines) + (self.end if self.ended and self.lines else "")

    # --- finding ----------------------------------------------------------------------------
    def _rows(self, group: str) -> list[int]:
        """The group's lines, its headings too (a file can have several with one name)."""
        out, inside = [], False
        for n, line in enumerate(self.lines):
            m = _HEADING.match(line)
            inside = m.group(1) == group if m else inside
            if inside:
                out.append(n)
        return out

    def _find(self, group: str, key: str) -> int | None:
        """The key's line; of several, the last, which is the one that counts."""
        for n in reversed(self._rows(group)):
            m = _ENTRY.match(self.lines[n])
            if m and m.group(2) == key:
                return n
        return None

    def has_group(self, group: str) -> bool:
        return bool(self._rows(group))

    def line(self, group: str, key: str) -> str | None:
        n = self._find(group, key)
        return None if n is None else self.lines[n]

    # --- changing ---------------------------------------------------------------------------
    def set(self, group: str, key: str, value: str) -> None:
        n = self._find(group, key)
        if n is not None:
            m = _ENTRY.match(self.lines[n])
            self.lines[n] = m.group(1) + value + m.group(4)
            return
        rows = self._rows(group)
        if not rows:
            self.lines += [""] * self.gap() + [f"[{group}]"]
            rows = [len(self.lines) - 1]
        after = max(n for n in rows if _ENTRY.match(self.lines[n]) or _HEADING.match(self.lines[n]))
        self.lines.insert(after + 1, f"{key}={value}")

    def put_back(self, group: str, key: str, line: str) -> None:
        self.lines[self._find(group, key)] = line

    def drop(self, group: str, key: str) -> None:
        del self.lines[self._find(group, key)]

    def gap(self) -> int:
        """How many blank lines set() puts above a new group."""
        return int(bool(self.lines) and bool(self.lines[-1].strip()))

    def drop_group(self, group: str, gap: int) -> None:
        """Take out a group themer added, with the gap above it, unless something's in it."""
        rows = self._rows(group)
        if not rows or any(self.lines[n].strip() for n in rows[1:]):
            return
        first = rows[0]
        if gap and first and not self.lines[first - 1].strip():
            first -= 1
        del self.lines[first:rows[0] + 1]


# --- lists: "a;b;" or "a;b" ---------------------------------------------------------------------
def value_of(line: str) -> str:
    return _ENTRY.match(line).group(3)


def with_item(raw: str, item: str) -> str:
    """raw with item (already escaped) at the end, ending in ; only if it did before."""
    if not raw or raw.endswith(";"):
        return f"{raw}{item};"
    return f"{raw};{item}"


def without_item(raw: str, index: int) -> str:
    items = [m for m in _ITEM.findall(raw) if m]
    gone = items.pop(index)
    if items and not gone.endswith(";"):
        items[-1] = items[-1].removesuffix(";")
    return "".join(items)
