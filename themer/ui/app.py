"""`themer ui`: the curses loop around state.py and render.py.

Browsing never changes anything. `s` writes the switches to the overlay;
`a` saves, leaves the full screen, shows what an apply would change, asks, and
applies in the normal terminal (so hook scripts can ask their own questions),
then comes back. themer's lock is only taken while applying.

    themer ui --snapshot 110x34 [--keys "down,enter"]   draw once as text, no terminal needed
"""
from __future__ import annotations

import locale
import os
import sys
from typing import Protocol

from themer.core.errors import ThemerError
from themer.inspect.view import Catalog
from themer.ui.render import TextScreen, draw
from themer.ui.state import State


class Session(Protocol):
    """What the ui needs from the outside (commands/inspect.py provides it)."""
    ref: str
    start: str                                  # the area to start on ("" for the profile's first)

    def catalog(self) -> Catalog: ...
    def save(self, st: State) -> str: ...       # returns where it saved, for the status line
    def apply(self) -> int: ...                 # in the normal terminal: preview, ask, apply
    def find(self, name: str) -> dict: ...      # an icon's lookup (modules/icons.py lookup)
    def open(self, key: str) -> Catalog: ...    # show another profile (a Profiles row's key)
    def add(self, text: str) -> tuple[Catalog, str]: ...   # get one from a folder, archive or URL
    def city(self, text: str) -> list[dict]: ...           # the places a city's name can mean


def run(session: Session, snapshot_size: str | None = None, keys: str = "") -> int:
    if snapshot_size:
        return snapshot(session, snapshot_size, keys)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ThemerError("themer ui needs a terminal (`themer show` prints the same information)")
    import curses
    locale.setlocale(locale.LC_ALL, "")
    os.environ.setdefault("ESCDELAY", "25")
    print(f"Reading {session.ref}…", flush=True)
    st = start(session)
    while True:
        action = curses.wrapper(_loop, st, session)
        if action != "apply":
            return 0
        if st.dirty and not _save(st, session):
            continue
        try:
            session.apply()
        except TROUBLE as e:
            print(f"themer: {e}", file=sys.stderr)
        try:
            input("\nPress Enter to go back to themer ui (Ctrl+C to leave) ")
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if _read(st, session):
            st.message = f"Applied. {st.catalog.waits}".rstrip()


# what can go wrong while saving or reading: a mistake in a file, a full disk, no permission
TROUBLE = (ThemerError, OSError)


def _save(st: State, session: Session) -> bool:
    """Save the switches. When that fails they stay switched here, and the status line says why."""
    try:
        st.message = f"Saved in {session.save(st)}"
        return True
    except TROUBLE as e:
        st.message = f"couldn't save: {e}"
        return False


def _read(st: State, session: Session) -> bool:
    """Read the profile and what's in place again. When that fails, what's shown stays as it was."""
    try:
        catalog = session.catalog()
    except TROUBLE as e:
        st.message = f"couldn't read it again: {e}"
        return False
    st.reload(catalog)
    return True


def start(session: Session) -> State:
    st = State.new(session.catalog())
    names = [a.name for a in st.areas]
    if getattr(session, "start", "") in names:
        st.area_index = names.index(session.start)
    return st


def snapshot(session: Session, size: str, keys: str) -> int:
    try:
        cols, rows = (int(n) for n in size.lower().split("x"))
    except ValueError:
        raise ThemerError("--snapshot wants COLSxROWS, e.g. 110x34") from None
    st = start(session)
    for k in [k.strip() for k in keys.split(",") if k.strip()]:
        action = st.key(k)
        if action in ("save", "save-quit"):
            session.save(st)
            st.reload(session.catalog())
            st.message = "Saved"
        elif action == "find":
            _find(st, session)
        elif action in ("open", "add"):
            _open(st, session, action)
        elif action == "city":
            _city(st, session)
    scr = TextScreen(rows, cols)
    draw(scr, st)
    print(scr.text())
    return 0


# --- curses ---------------------------------------------------------------------
def _loop(win, st: State, session: Session) -> str:
    import curses
    scr = CursesScreen(win)
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    win.keypad(True)
    while True:
        scr.redraw(st)
        try:
            ch = win.get_wch()
        except KeyboardInterrupt:
            return "quit"
        if ch == curses.KEY_RESIZE:
            continue
        action = st.key(key_name(ch))
        if action in ("save", "save-quit"):
            st.message = "Saving…"
            scr.redraw(st)
            if not _save(st, session):
                continue
            if action == "save-quit":
                return "quit"
            saved = st.message
            st.message = f"{saved} · a applies it" if _read(st, session) else f"{saved}, but {st.message}"
        elif action == "find":
            st.message = f"Looking up {st.query}…"
            scr.redraw(st)
            _find(st, session)
        elif action in ("open", "add"):
            st.message = f"Reading {st.opening}…" if action == "open" else f"Getting {st.opening}…"
            scr.redraw(st)
            _open(st, session, action)
        elif action == "city":
            st.message = f"Looking up {st.opening}…"
            scr.redraw(st)
            _city(st, session)
        elif action == "play":
            st.message = play(st.item.preview) or f"Playing {st.item.title}"
        elif action == "refresh":
            st.message = "Reading…"
            scr.redraw(st)
            if _read(st, session):
                st.message = ""
        elif action in ("quit", "apply"):
            return action


PLAYERS = (("pw-play",), ("paplay",), ("canberra-gtk-play", "-f"))
_playing: list = []


def play(files) -> str:
    """Play sound files one after the other in the background, stopping one still playing.
    Returns what went wrong ("" when it plays)."""
    import shutil
    import subprocess
    import threading
    player = next((p for p in PLAYERS if shutil.which(p[0])), None)
    if player is None:
        return "Nothing to play sounds with: pw-play, paplay or canberra-gtk-play"
    for proc in _playing:
        proc.kill()
    _playing.clear()

    def run():
        for f in files:
            proc = subprocess.Popen([*player, str(f)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
            _playing.append(proc)
            if proc.wait() != 0:
                return

    threading.Thread(target=run, daemon=True).start()
    return ""


def _open(st: State, session: Session, action: str) -> None:
    """Show another profile in the other areas: a Profiles row, or one got from what was typed."""
    try:
        if action == "open":
            st.reload(session.open(st.opening))
            st.message = (f"Showing {st.catalog.profile_name}"
                          + ("" if st.catalog.applied else " · a switches to it (shows what changes first)"))
        else:
            catalog, message = session.add(st.opening)
            st.reload(catalog)
            keys = [i.key for i in st.items]
            here = f"profiles/{catalog.profile_id}"
            st.item_index = keys.index(here) if here in keys else st.item_index
            st.message = message
    except ThemerError as e:
        st.message = f"couldn't {'read' if action == 'open' else 'get'} it: {e}"


def _city(st: State, session: Session) -> None:
    try:
        rows = session.city(st.opening)
    except ThemerError as e:
        st.message = f"couldn't look it up: {e}"
        return
    st.message = ""
    if len(rows) == 1:
        st.add_city(rows[0])
    elif rows:
        st.city_rows = rows
    else:
        st.message = f"No city called {st.opening} found. \"{st.opening}, latitude, longitude\" adds it all the same"


def _find(st: State, session: Session) -> None:
    try:
        st.found = session.find(st.query)
        st.message = ""
    except ThemerError as e:
        st.found, st.message = None, f"couldn't look it up: {e}"


def key_name(ch) -> str:
    import curses
    if isinstance(ch, str):
        return {"\n": "enter", "\r": "enter", "\t": "tab", "\x1b": "esc", " ": "space",
                "\x7f": "backspace", "\x08": "backspace"}.get(ch, ch)
    return {curses.KEY_UP: "up", curses.KEY_DOWN: "down", curses.KEY_LEFT: "left", curses.KEY_RIGHT: "right",
            curses.KEY_PPAGE: "pgup", curses.KEY_NPAGE: "pgdn", curses.KEY_HOME: "home", curses.KEY_END: "end",
            curses.KEY_BTAB: "btab", curses.KEY_ENTER: "enter", curses.KEY_BACKSPACE: "backspace"}.get(ch, "")


class CursesScreen:
    def __init__(self, win):
        import curses
        self.win = win
        self.attrs = {"title": curses.A_BOLD, "dim": curses.A_DIM, "sel": curses.A_REVERSE | curses.A_BOLD,
                      "bar": curses.A_REVERSE, "": curses.A_NORMAL}
        if curses.has_colors():
            curses.start_color()
            try:
                curses.use_default_colors()
                bg = -1
            except curses.error:
                bg = curses.COLOR_BLACK
            for n, (name, fg) in enumerate((("ok", curses.COLOR_GREEN), ("warn", curses.COLOR_YELLOW),
                                            ("error", curses.COLOR_RED), ("info", curses.COLOR_CYAN)), 1):
                curses.init_pair(n, fg, bg)
                self.attrs[name] = curses.color_pair(n)
        else:
            self.attrs.update(ok=curses.A_NORMAL, warn=curses.A_BOLD, error=curses.A_BOLD, info=curses.A_NORMAL)

    def size(self):
        return self.win.getmaxyx()

    def put(self, y, x, text, style=""):
        import curses
        try:
            self.win.addstr(y, x, text, self.attrs.get(style, curses.A_NORMAL))
        except curses.error:
            pass            # writing the bottom-right cell raises after drawing it

    def redraw(self, st: State) -> None:
        self.win.erase()
        draw(self, st)
        self.win.refresh()
