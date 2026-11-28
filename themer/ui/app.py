"""`themer ui`: the curses loop around state.py and render.py.

Browsing never changes anything. `s` writes the switches to the overlay;
`a` saves, leaves the full screen, shows what an apply would change, asks, and
applies in the normal terminal (so hook scripts can ask their own questions),
then comes back. themer's lock is only taken while applying.

    themer ui --snapshot 110x34 [--keys "down,enter"]   draw once as text, no terminal needed
"""
from __future__ import annotations

import argparse
import locale
import os
import sys

from themer.commands import apply as apply_cmd
from themer.commands.common import App
from themer.core.errors import ThemerError
from themer.inspect import view
from themer.manifest import loader, overlay
from themer.ui.render import TextScreen, draw
from themer.ui.state import State


class Session:
    """Loading the catalog and saving switches, for one profile."""

    def __init__(self, args):
        self.args = args
        app = App(args)
        self.profile_id = app.load_profile(args.profile or app.active_ref(), switched=False).id
        self.ref = args.profile or self.profile_id

    def catalog(self) -> view.Catalog:
        app = App(self.args)            # fresh ledger and config every time
        return view.build(app, app.load_profile(self.ref, switched=False))

    def overlay_file(self):
        app = App(self.args)
        return app.paths.overlay(self.profile_id) / loader.OVERLAY_MANIFEST

    def save(self, st: State) -> None:
        f = self.overlay_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        overlay.write(f, st.wanted)

    def apply(self) -> int:
        a = argparse.Namespace(profile=self.ref, dry_run=True, allow_hooks=False, yes=False, offline=False,
                               verbose=getattr(self.args, "verbose", 0), quiet=False)
        print()
        apply_cmd.run(a)
        print()
        if not App(self.args).console.confirm("Apply these changes?"):
            print("Nothing applied.")
            return 0
        a.dry_run = False
        return apply_cmd.run(a)


def run(args) -> int:
    session = Session(args)
    if args.snapshot:
        return snapshot(session, args.snapshot, args.keys or "")
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ThemerError("themer ui needs a terminal (`themer show` prints the same information)")
    import curses
    locale.setlocale(locale.LC_ALL, "")
    os.environ.setdefault("ESCDELAY", "25")
    print(f"Reading {session.ref}…", flush=True)
    st = State.new(session.catalog())
    while True:
        action = curses.wrapper(_loop, st, session)
        if action != "apply":
            return 0
        if st.dirty:
            session.save(st)
        try:
            session.apply()
        except ThemerError as e:
            print(f"themer: {e}", file=sys.stderr)
        try:
            input("\nPress Enter to go back to themer ui (Ctrl+C to leave) ")
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        st.reload(session.catalog())
        st.message = "Applied" if not st.dirty else ""


def snapshot(session: Session, size: str, keys: str) -> int:
    try:
        cols, rows = (int(n) for n in size.lower().split("x"))
    except ValueError:
        raise ThemerError("--snapshot wants COLSxROWS, e.g. 110x34") from None
    st = State.new(session.catalog())
    for k in [k.strip() for k in keys.split(",") if k.strip()]:
        action = st.key(k)
        if action in ("save", "save-quit"):
            session.save(st)
            st.reload(session.catalog())
            st.message = "Saved"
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
            session.save(st)
            st.reload(session.catalog())
            st.message = f"Saved in {App(session.args).paths.show(session.overlay_file())} · a applies it"
            if action == "save-quit":
                return "quit"
        elif action == "refresh":
            st.message = "Reading…"
            scr.redraw(st)
            st.reload(session.catalog())
        elif action in ("quit", "apply"):
            return action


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
