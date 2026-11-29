"""Fonts a running shell may still draw with: undoing their link keeps them until you log out,
hidden from new programs (engine/leaving.py). GNOME Shell never reloads fontconfig, so deleting
them at once made it draw boxes or nothing where text was."""
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from themer.core.console import Console
from themer.core.paths import Paths
from themer.engine import leaving
from themer.engine.executor import FONTS_KEPT, Executor
from themer.modules.common import tag
from themer.ops.base import Context
from themer.ops.link import LinkOp
from themer.platform.dconf import MemoryDconf
from themer.state.backups import Backups
from themer.state.journal import Journal
from themer.state.ledger import Ledger


class LeavingTest(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp(prefix="themer-leaving-"))
        (tmp / "home").mkdir()
        os.environ["THEMER_SANDBOX"] = "1"
        self.paths = Paths.from_env({"HOME": str(tmp / "home")})
        self.store = tmp / "store" / "MonaSans"
        self.store.mkdir(parents=True)
        (self.store / "MonaSans.ttf").write_text("font")
        self.dest = self.paths.fonts / "themer-alpha" / "MonaSans"
        self.other = tmp / "plain.txt"
        self.other.write_text("x")
        self.ledger = Ledger(self.paths.ledger)

    def run_with(self, ops, pid):
        ctx = Context(paths=self.paths, dconf=MemoryDconf(), console=Console(stream=io.StringIO()),
                      backups=Backups(self.paths.backups), assume_yes=True, effects=False)
        ex = Executor(ctx, self.ledger, Journal(self.paths.journal), shell_pid=lambda: pid)
        return ex.apply(ops, {"id": "alpha"})

    def ops(self):
        font = tag([LinkOp(self.store, self.dest, effects=("fonts",))], "fonts/Mona Sans")
        rest = tag([LinkOp(self.other, self.paths.config_home / "plain.txt")], "home/plain")
        for op in font + rest:
            op.module = op.item_key.split("/")[0]
        return font + rest

    def test_kept_while_the_shell_that_drew_them_runs(self):
        self.run_with(self.ops(), 100)
        self.assertTrue(self.dest.is_symlink())
        res = self.run_with([], 100)
        self.assertIn(FONTS_KEPT, res.notices)
        self.assertTrue(self.dest.is_symlink(), "still readable for programs already running")
        self.assertFalse((self.paths.config_home / "plain.txt").exists(), "everything else goes at once")
        self.assertFalse(self.ledger.entries, "themer doesn't own it any more")
        rule = leaving.rule_file(self.paths).read_text()
        self.assertIn(f"<glob>*{self.dest}/*</glob>", rule)
        self.assertIn("<rejectfont>", rule)
        self.assertIn(f"Exec=sh {leaving.script_file(self.paths)}", leaving.autostart_file(self.paths).read_text())
        self.assertEqual(leaving.pending(self.paths), [str(self.dest)])

    def test_the_same_session_keeps_them_a_later_one_deletes_them(self):
        self.run_with(self.ops(), 100)
        self.run_with([], 100)
        self.run_with([], 100)
        self.assertTrue(self.dest.is_symlink())
        self.run_with([], 200)                     # logged in again: another shell
        self.assertFalse(os.path.lexists(self.dest))
        self.assertFalse((self.paths.fonts / "themer-alpha").exists(), "the folder themer made, too")
        for f in (leaving.rule_file, leaving.record_file, leaving.script_file, leaving.autostart_file):
            self.assertFalse(f(self.paths).exists(), f.__name__)

    def test_no_shell_running_deletes_them_at_once(self):
        self.run_with(self.ops(), None)
        res = self.run_with([], None)
        self.assertNotIn(FONTS_KEPT, res.notices)
        self.assertFalse(os.path.lexists(self.dest))
        self.assertFalse(leaving.rule_file(self.paths).exists())

    def test_applying_them_again_takes_them_back(self):
        self.run_with(self.ops(), 100)
        self.run_with([], 100)
        res = self.run_with(self.ops(), 100)
        self.assertTrue(res.ok, res.failed)
        self.assertEqual(os.readlink(self.dest), str(self.store))
        self.assertTrue(self.ledger.get(f"link:{self.dest}"), "themer's again")
        self.assertEqual(leaving.pending(self.paths), [])
        self.assertFalse(leaving.rule_file(self.paths).exists())

    def test_the_login_script_deletes_everything_without_themer(self):
        self.run_with(self.ops(), 100)
        self.run_with([], 100)
        home = self.paths.home                     # fc-cache in it: never the real one
        subprocess.run(["sh", str(leaving.script_file(self.paths))], check=True,
                       env={"PATH": "/usr/bin:/bin", "HOME": str(home), "XDG_CACHE_HOME": str(home / ".cache"),
                            "XDG_CONFIG_HOME": str(self.paths.config_home),
                            "XDG_DATA_HOME": str(self.paths.data_home)})
        self.assertFalse(os.path.lexists(self.dest))
        self.assertFalse((self.paths.fonts / "themer-alpha").exists())
        for f in (leaving.rule_file, leaving.record_file, leaving.script_file, leaving.autostart_file):
            self.assertFalse(f(self.paths).exists(), f.__name__)
        self.assertTrue((self.store / "MonaSans.ttf").is_file(), "only the link: the store keeps its copy")

    def test_a_link_someone_else_replaced_is_left_alone(self):
        self.run_with(self.ops(), 100)
        self.run_with([], 100)
        self.dest.unlink()
        self.dest.symlink_to(self.other)
        self.run_with([], 200)
        self.assertEqual(os.readlink(self.dest), str(self.other))
