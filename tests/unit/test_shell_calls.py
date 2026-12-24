"""Asking the running GNOME Shell about extensions, when its helper quits just then: it does so two
seconds after its last caller left, and a question that arrives at that moment gets no answer."""
import unittest
from unittest import mock

from gi.repository import Gio, GLib

from themer.platform import shell

LOST = ("org.freedesktop.DBus.Error.NoReply", "org.freedesktop.DBus.Error.UnknownMethod")     # both seen


class Bus:
    """Answers like a shell with one extension, after failing with these errors."""

    def __init__(self, *errors):
        self.errors, self.asked = list(errors), 0

    def call_sync(self, name, path, iface, method, *rest):
        if method == "NameHasOwner":
            return GLib.Variant("(b)", (True,))
        self.asked += 1
        if self.errors:
            raise self.errors.pop(0)
        one = {"state": GLib.Variant("d", 1.0)}
        return {"ListExtensions": GLib.Variant("(a{sa{sv}})", ({"a@b": one},)),
                "GetExtensionInfo": GLib.Variant("(a{sv})", (one,)),
                "GetExtensionErrors": GLib.Variant("(as)", (["oops"],))}[method]


def error(name: str) -> GLib.Error:
    return Gio.DBusError.new_for_dbus_error(name, "gone")


class ShellCallsTest(unittest.TestCase):
    def ask(self, *errors):
        bus = Bus(*errors)
        with mock.patch.object(shell, "_bus", lambda: bus), mock.patch("time.sleep"):
            return bus, shell.list_extensions(), shell.extension_info("a@b"), shell.extension_errors("a@b")

    def test_a_lost_question_is_asked_again(self):
        for name in LOST:
            bus, listed, info, errors = self.ask(error(name), error(name))
            self.assertEqual(listed["a@b"]["state_name"], "active", name)
            self.assertEqual((info["state_name"], errors), ("active", ["oops"]))

    def test_it_gives_up_in_the_end(self):
        bus, listed, info, errors = self.ask(*[error(LOST[0])] * 100)
        self.assertEqual((listed, info, errors), (None, None, []))
        self.assertLess(bus.asked, 40)

    def test_any_other_error_is_an_answer(self):
        bus, listed, info, errors = self.ask(error("org.freedesktop.DBus.Error.AccessDenied"))
        self.assertIsNone(listed)
        self.assertEqual(bus.asked, 3, "once for each question")


if __name__ == "__main__":
    unittest.main()
