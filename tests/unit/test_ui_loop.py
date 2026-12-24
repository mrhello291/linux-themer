"""The loop around `themer ui`: something that can't be saved or read is said on the status line,
and what was switched stays switched."""
import contextlib
import io
import unittest
from unittest import mock

from themer.core.errors import ThemerError
from themer.ui import app
from tests.unit.test_inspect import HELLO, Base
from themer.inspect import view

BROKEN = ThemerError("theme.toml: broken")
FULL = OSError(28, "No space left on device")


class Session:
    """Saves and reads like the real one, or fails with what's in `save_fails` / `read_fails`."""
    ref, start = "alpha", ""

    def __init__(self, test):
        self.test, self.save_fails, self.read_fails, self.saved, self.applied = test, None, None, [], 0

    def catalog(self):
        if self.read_fails:
            raise self.read_fails
        return view.build(self.test.app, self.test.full())

    def save(self, st):
        if self.save_fails:
            raise self.save_fails
        self.saved.append(list(st.wanted))
        self.test.disable(*st.wanted)
        return "overlay.toml"

    def apply(self):
        self.applied += 1
        return 0


class Screen:
    """In place of curses: the keys pressed one after the other, and the last status line."""
    keys: list = []

    def __init__(self, win):
        pass

    def redraw(self, st):
        pass


class UiLoopTest(Base):
    def setUp(self):
        super().setUp()
        self.session = Session(self)
        self.st = app.start(self.session)
        self.st.key("right"), self.st.key("space")
        self.assertEqual(self.st.wanted, [HELLO])

    def press(self, *keys) -> str:
        """Press keys in the loop; returns what it ended with ("still open" when it didn't)."""
        left = list(keys)

        class Win:
            def keypad(self, on):
                pass

            def get_wch(self):
                if not left:
                    raise EOFError
                return left.pop(0)
        with mock.patch.object(app, "CursesScreen", Screen), mock.patch("curses.curs_set"):
            try:
                return app._loop(Win(), self.st, self.session)
            except EOFError:
                return "still open"

    def test_a_refresh_that_fails(self):
        for error in (BROKEN, FULL):
            self.session.read_fails = error
            self.assertEqual(self.press("r", "y"), "still open")
            self.assertIn(str(error), self.st.message)
            self.assertEqual(self.st.wanted, [HELLO], "still switched, still not saved")

    def test_a_save_that_fails(self):
        for error in (BROKEN, FULL):
            for keys in (["s"], ["q", "s"]):                    # saving, and saving on the way out
                self.session.save_fails = error
                self.assertEqual(self.press(*keys), "still open")
                self.assertIn(str(error), self.st.message)
                self.assertEqual((self.st.wanted, self.st.dirty), ([HELLO], True))

    def test_saved_but_not_readable_afterwards(self):
        self.session.read_fails = BROKEN
        self.assertEqual(self.press("s"), "still open")
        self.assertEqual(self.session.saved, [[HELLO]])
        self.assertIn("Saved in overlay.toml", self.st.message)
        self.assertIn("theme.toml: broken", self.st.message)
        self.assertEqual(self.press("q", "s"), "quit", "saved: nothing to stay for")

    def test_save_works(self):
        self.assertEqual(self.press("s"), "still open")
        self.assertFalse(self.st.dirty)
        self.assertIn("Saved in overlay.toml", self.st.message)

    def test_refresh_asks_before_dropping_what_isnt_saved(self):
        self.assertEqual(self.press("r"), "still open")
        self.assertEqual(self.st.wanted, [HELLO])
        self.assertIn("Unsaved", self.st.message)
        self.press("j")                                         # any other key stays
        self.assertEqual((self.st.wanted, self.st.message), ([HELLO], ""))
        self.press("r", "s")                                    # save first
        self.assertEqual((self.session.saved, self.st.dirty), ([[HELLO]], False))

    def test_refresh_without_saving(self):
        self.press("r", "y")
        self.assertEqual((self.st.wanted, self.session.saved), ([], []))
        self.assertEqual(self.press("r"), "still open")         # nothing unsaved: nothing to ask
        self.assertEqual(self.st.message, "")

    def run_ui(self, *actions):
        """run() with a loop that ends with these actions, one after the other."""
        left = list(actions)
        out = io.StringIO()
        with mock.patch("curses.wrapper", lambda loop, st, session: left.pop(0)), \
                mock.patch.object(app, "start", lambda session: self.st), \
                mock.patch("sys.stdin.isatty", lambda: True, create=True), \
                mock.patch("builtins.input", lambda *a: ""), contextlib.redirect_stdout(out), \
                mock.patch.object(out, "isatty", lambda: True), contextlib.redirect_stderr(out):
            self.assertEqual(app.run(self.session), 0)
        self.assertEqual(left, [])

    def test_applying_what_cant_be_saved(self):
        self.session.save_fails = FULL
        self.run_ui("apply", "quit")
        self.assertEqual(self.session.applied, 0, "applying would leave out what isn't saved")
        self.assertEqual(self.st.wanted, [HELLO])
        self.assertIn("No space left", self.st.message)

    def test_applied_but_not_readable_afterwards(self):
        self.session.read_fails = BROKEN
        self.run_ui("apply", "quit")
        self.assertEqual(self.session.applied, 1)
        self.assertIn("theme.toml: broken", self.st.message)


if __name__ == "__main__":
    unittest.main()
