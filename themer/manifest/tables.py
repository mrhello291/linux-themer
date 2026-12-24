"""Changing one table of a TOML file and leaving the rest as its author wrote it.

Only the lines of what changed are written: an entry that's gone, a new one, a new value.
Everything else stays to the letter, spacing and all. A comment on an entry's own line belongs
to it and goes with it; every other comment stays, even when the table around it goes.
"""
from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass

from themer.core.errors import ManifestError

_STRING = r'"(?:[^"\\\n]|\\.)*"|\'[^\'\n]*\''
_TOKENS = re.compile(rf"(?P<string>{_STRING})|(?P<comment>#[^\n]*)|(?P<newline>\n)|(?P<space>[^\S\n]+)|(?P<other>.)")
_PART = rf"(?:{_STRING}|[\w-]+)"
_ASSIGN = re.compile(rf"\s*{_PART}(?:\s*\.\s*{_PART})*\s*=[^\S\n]*")
_NEXT = re.compile(r"(?m)^[ \t]*\[")
_BARE = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass
class Entry:
    """key = value, with the comments and blank lines above it."""
    above: str
    key: str
    value: object
    text: str           # its line, or lines, as written


@dataclass
class Element:
    """One string of a list written over several lines, likewise."""
    above: str
    indent: str
    text: str           # quoted as written
    note: str           # the comment on its line, with the space before it


def set_table(text: str, name: str, values: dict, tall: bool = False, ordered: bool = False,
              keep_empty: bool = False) -> str:
    """text with its [name] table holding values.

    tall: a new list is written with one entry per line. ordered: the entries' order means
    something. keep_empty: without values the heading stays (having none isn't the same as not
    saying); otherwise the table goes."""
    whole = text if text.endswith("\n") or not text else text + "\n"
    m = re.search(rf"(?m)^[ \t]*\[{re.escape(name)}\][ \t]*(#.*)?\n", whole)
    if not m:
        return _append(text, name, values, tall) if values or keep_empty else text
    after = _NEXT.search(whole, m.end())
    stop = after.start() if after else len(whole)
    entries, below = _split(whole[m.end():stop], name)
    now = {e.key: e.value for e in entries if e.value != []}
    if now == values and (not ordered or list(now) == list(values)):
        return text
    below += whole[stop:]
    if not values and not keep_empty:
        notes = "".join(line.lstrip() for e in entries for line in _notes(e).splitlines(keepends=True) if line.strip())
        return _join(whole[:m.start()], notes + below)
    body = _entries(entries, values, tall, ordered)
    if not entries and below and not below.startswith("\n"):
        below = "\n" + below
    return whole[:m.end()] + body + below


def _append(text: str, name: str, values: dict, tall: bool) -> str:
    gap = "" if not text or text.endswith("\n\n") else "\n" if text.endswith("\n") else "\n\n"
    return f"{text}{gap}[{name}]\n" + "".join(_line(k, v, tall) for k, v in values.items())


def _join(before: str, after: str) -> str:
    """The text around a table that went, without the gap it left."""
    if not before or before.endswith("\n\n"):
        after = after.lstrip("\n")
    return before + after if after else before.rstrip("\n") + "\n" if before.strip() else ""


# --- a table's entries ----------------------------------------------------------------------
def _split(body: str, name: str) -> tuple[list[Entry], str]:
    """The table's entries, and the comments and blank lines after the last one: those can just
    as well be about what comes next."""
    entries, above, chunk = [], "", ""
    for line in body.splitlines(keepends=True):
        if not chunk and (not line.strip() or line.lstrip().startswith("#")):
            above += line
            continue
        chunk += line
        try:
            data = tomllib.loads(chunk)
        except tomllib.TOMLDecodeError:
            continue                            # it goes on on the next line
        entries.append(Entry(above, *next(iter(data.items())), chunk))
        above = chunk = ""
    if chunk:
        raise ManifestError(f"couldn't update [{name}]: {chunk.splitlines()[0].strip()!r} isn't TOML")
    return entries, above


def _entries(entries: list[Entry], values: dict, tall: bool, ordered: bool) -> str:
    out, have, above = {}, {e.key for e in entries if e.key in values}, ""
    for e in entries:
        if e.key not in values:
            above += _notes(e)                  # they stay, above what comes next
            continue
        text = e.text if e.value == values[e.key] else _revalue(e, values[e.key], tall)
        out[e.key], above = above + e.above + text, ""
    keys = list(values) if ordered else [e.key for e in entries if e.key in have]
    lines = [out.get(k) or _line(k, values[k], tall) for k in dict.fromkeys([*keys, *values])]
    return "".join(lines) + above


def _notes(e: Entry) -> str:
    """The comments that outlive an entry: above it, and on lines of their own inside its list."""
    start, stop = _value_span(e.text)
    elements, end = _elements(e.text[start:stop]) if e.text[start] == "[" else ([], "")
    return e.above + "".join(x.above for x in elements) + end


def _line(key: str, value, tall: bool) -> str:
    shown = key if _BARE.match(key) else json.dumps(key, ensure_ascii=False)
    return f"{shown} = {_tall([], value, '') if tall else _quote(value)}\n"


def _quote(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def _value_span(text: str) -> tuple[int, int]:
    """Where an entry's value is in its text: after the =, before the comment that ends it."""
    start = _ASSIGN.match(text).end()
    stop = start
    for t in _TOKENS.finditer(text, start):
        if t.lastgroup not in ("comment", "newline", "space"):
            stop = t.end()
    return start, stop


def _revalue(e: Entry, value, tall: bool) -> str:
    start, stop = _value_span(e.text)
    old = e.text[start:stop]
    strings = isinstance(value, list) and all(isinstance(v, str) for v in value)
    if strings and old[0] == "[" and (tall or "\n" in old):
        new = _tall(*_order(*_elements(old), value))
    else:
        new = _quote(value)
    return e.text[:start] + new + e.text[stop:]


# --- a list with one string per line -----------------------------------------------------------
def _elements(text: str) -> tuple[list[Element], str]:
    """The strings of "[ … ]", and the comments after the last one."""
    out: list[Element] = []
    above = space = ""
    fresh, last = False, None                   # nothing on this line yet; the element on this line
    for t in _TOKENS.finditer(text, 1, len(text) - 1):
        kind, word = t.lastgroup, t.group()
        if kind == "space":
            space = word
            continue
        if kind == "newline":
            above += "\n" if fresh else ""      # an empty line
            fresh, last = True, None
        elif kind == "comment" and last:
            last.note = (space or "  ") + word
        elif kind == "comment":
            above += f"{space if fresh else '  '}{word}\n"
            fresh = False
        elif kind == "string":
            last = Element(above, space if fresh else "  ", word, "")
            out.append(last)
            above, fresh = "", False
        space = ""
    return out, above


def _order(elements: list[Element], end: str, values: list[str]) -> tuple[list[Element], list[str], str]:
    """The elements still wanted, with the comments above the others handed to the next one."""
    kept, above = [], ""
    for x in elements:
        x.above, above = above + x.above, ""
        if tomllib.loads(f"v = {x.text}")["v"] in values:
            kept.append(x)
        else:
            above = x.above
    return kept, values, above + end


def _tall(elements: list[Element], values: list[str], end: str) -> str:
    have = {tomllib.loads(f"v = {x.text}")["v"]: x for x in reversed(elements)}
    lines = []
    for v in dict.fromkeys(values):
        x = have.get(v) or Element("", "  ", _quote(v), "")
        lines.append(f"{x.above}{x.indent or '  '}{x.text},{x.note}\n")
    return "[\n" + "".join(lines) + end + "]"
