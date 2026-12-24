"""`themer self-uninstall`: themer's own files go, a file of yours it still holds doesn't."""
import argparse
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from themer.commands import system
from themer.commands.common import App
from themer.core.console import Console
from themer.ops.link import LinkOp


class SelfUninstallTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="themer-uninstall-"))
        env = {k: v for k, v in os.environ.items() if not k.startswith(("XDG_", "THEMER_"))}
        # THEMER_SANDBOX: never talks to the real systemd; no shell answers
        for patch in (mock.patch.dict(os.environ, {**env, "HOME": str(self.home), "THEMER_SANDBOX": "1"}, clear=True),
                      mock.patch("themer.platform.shell.list_extensions", lambda: None),
                      mock.patch("themer.platform.shell.pid", lambda: None)):
            patch.start()
            self.addCleanup(patch.stop)
        self.args = argparse.Namespace(yes=True, purge=False)
        self.mine = self.home / ".themes" / "Look"
        self.mine.mkdir(parents=True)
        (self.mine / "mine.css").write_text("my original")
        self.app = App(self.args)
        self.state = self.app.paths.state
        src = self.home / "theme"
        src.mkdir()
        with self.app.locked(), contextlib.redirect_stdout(io.StringIO()):
            self.app.console = Console()
            self.app.executor(self.app.ctx()).apply([LinkOp(src, self.mine)], {"id": "p", "name": "P", "root": str(src)})
        self.assertTrue(self.mine.is_symlink())

    def uninstall(self) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertEqual(system.run_self_uninstall(self.args), 0)
        return out.getvalue()

    def replace_the_link(self):
        self.mine.unlink()
        self.mine.mkdir()
        (self.mine / "mine.css").write_text("my newer one")

    def kept(self) -> list[Path]:
        return [p for p in self.state.rglob("mine.css")]

    def test_what_can_go_back_does_and_nothing_stays(self):
        self.uninstall()
        self.assertEqual((self.mine / "mine.css").read_text(), "my original")
        self.assertFalse(self.state.exists())
        self.assertFalse(self.app.paths.data.exists())

    def test_an_original_that_cant_go_back_is_kept(self):
        for purge in (False, True):
            for status_first in (False, True):
                with self.subTest(purge=purge, status_first=status_first):
                    self.setUp()
                    self.args.purge = purge
                    self.replace_the_link()
                    if status_first:                    # `themer status` lets go of it before
                        with self.app.locked():
                            self.app.executor(self.app.ctx()).reconcile()
                    said = self.uninstall()
                    self.assertEqual((self.mine / "mine.css").read_text(), "my newer one")
                    self.assertEqual([p.read_text() for p in self.kept()], ["my original"])
                    self.assertIn("~/.themes/Look", said)
                    self.assertIn(self.app.paths.show(self.kept()[0].parent), said, "says where it is")
                    self.assertEqual([p.name for p in self.state.iterdir()], ["backups"], "the rest is gone")


if __name__ == "__main__":
    unittest.main()
