"""An extension the shell runs whose folder went away (a profile update renamed it): the shell
must be able to let go of it before its link is removed, or User Themes trips over its stylesheet."""
import io
import json
import os
import shutil
import tempfile
import types
import unittest
from pathlib import Path

from themer.commands import apply as apply_cmd
from themer.core.console import Console
from themer.core.paths import Paths
from themer.engine import planner, stale
from themer.engine.executor import Executor
from themer.manifest import loader
from themer.modules.base import PlanContext
from themer.ops.base import Context
from themer.platform import gvariant as gv
from themer.platform.dconf import MemoryDconf
from themer.platform.placeholders import Resolver
from themer.sources.resolve import Pins
from themer.sources.store import Store
from themer.state.backups import Backups
from themer.state.journal import Journal
from themer.state.ledger import Ledger
from tests.unit.test_engine import DISABLED, ENABLED, make_profiles, write

ACTIVE = {"hello@alpha": {"state_name": "active"}}


class StaleTest(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp(prefix="themer-stale-"))
        (tmp / "home").mkdir()
        os.environ["THEMER_SANDBOX"] = "1"
        self.paths = Paths.from_env({"HOME": str(tmp / "home")})
        self.profiles = tmp / "profiles"
        make_profiles(self.profiles)
        self.dconf = MemoryDconf(values={ENABLED: "['mine@user']"}, defaults={DISABLED: "@as []"})
        self.config = {"profile_paths": [str(self.profiles)], "modules": {}}
        self.ledger = Ledger(self.paths.ledger)
        self.console = Console(stream=io.StringIO())
        self.seen = []
        self.assertTrue(self.apply().ok)
        self.dest = self.paths.extensions / "hello@alpha"
        self.assertTrue(os.path.exists(self.dest / "metadata.json"))
        # a profile update renames the extension; the shell still runs the old one
        a = self.profiles / "alpha"
        shutil.move(a / "extensions" / "hello@alpha", a / "extensions" / "hi@alpha")
        write(a / "extensions" / "hi@alpha" / "metadata.json",
              json.dumps({"uuid": "hi@alpha", "name": "Hi", "shell-version": ["50"]}))
        (a / "theme.toml").write_text((a / "theme.toml").read_text().replace("hello@alpha", "hi@alpha"))

    def states(self):
        """What the shell finds when it gets round to switching hello@alpha off."""
        self.seen.append({"readable": (self.dest / "stylesheet.css").is_file(),
                          "listed": "hello@alpha" in self.enabled(),
                          "link": os.readlink(self.dest) if self.dest.is_symlink() else None})
        return {"hello@alpha": {"state_name": "inactive"}}

    def enabled(self):
        return gv.str_list(self.dconf.read(ENABLED) or "@as []")

    def executor(self, states=None):
        ctx = Context(paths=self.paths, dconf=self.dconf, console=self.console,
                      backups=Backups(self.paths.backups), assume_yes=True, effects=False)
        return Executor(ctx, self.ledger, Journal(self.paths.journal), shell_states=states or self.states)

    def apply(self, live=None, states=None):
        profile = loader.load("alpha", self.paths, self.config)
        pc = PlanContext(profile=profile, paths=self.paths, dconf=self.dconf, console=self.console,
                         config=self.config, ledger=self.ledger, store=Store(self.paths),
                         resolver=Resolver(self.dconf), shell_major="50", facts={"pins": Pins({})})
        return self.executor(states).apply(planner.plan(pc), profile.info(), live)

    def test_the_shell_lets_go_before_the_link_is_removed(self):
        self.assertFalse(os.path.exists(self.dest), "the link points nowhere now")
        res = self.apply(ACTIVE)
        self.assertTrue(res.ok, res.failed)
        self.assertEqual(len(self.seen), 1)
        self.assertTrue(self.seen[0]["readable"], "a placeholder stylesheet while the shell lets go")
        self.assertFalse(self.seen[0]["listed"], "switched off before waiting")
        self.assertIn(".stale-extensions/hello@alpha", self.seen[0]["link"])
        # then the normal undo removed the link, and the placeholder went
        self.assertFalse(os.path.lexists(self.dest))
        self.assertFalse(stale.placeholders(self.paths).exists())
        self.assertFalse([k for k in self.ledger.entries if "hello@alpha" in k])
        self.assertIn("hi@alpha", self.enabled())
        self.assertNotIn("hello@alpha", gv.str_list(self.dconf.read(DISABLED) or "@as []"))

    def test_remove_too(self):
        res = self.executor().remove_all(ACTIVE)
        self.assertTrue(res.ok, res.failed)
        self.assertEqual([s["readable"] for s in self.seen], [True])
        self.assertFalse(os.path.lexists(self.dest))
        self.assertEqual(self.dconf.read(ENABLED), "['mine@user']")

    def test_only_when_the_shell_runs_it(self):
        for live in (None, {"hello@alpha": {"state_name": "inactive"}}):
            self.assertEqual(stale.find(self.paths, self.ledger, set(), live), [])
        self.assertEqual(stale.find(self.paths, self.ledger, set(), ACTIVE), ["hello@alpha"])
        self.assertTrue(self.apply(None).ok)
        self.assertEqual(self.seen, [], "no shell to ask: nothing waited for")

    def test_a_shell_that_doesnt_let_go_is_reported(self):
        orig = stale.wait_until_off
        stale.wait_until_off = lambda uuids, states: orig(uuids, states, timeout=0, sleep=lambda s: None)
        try:
            res = self.apply(ACTIVE, states=lambda: ACTIVE)
        finally:
            stale.wait_until_off = orig
        self.assertTrue(res.ok)
        self.assertIn("the shell still runs hello@alpha", self.console.stream.getvalue())

    def test_the_after_check_names_the_real_cause(self):
        app = types.SimpleNamespace(paths=self.paths)
        msg = (f"Gio.IOErrorEnum: Error opening file {self.paths.extensions}/hello@alpha/stylesheet.css: "
               "No such file or directory")
        self.assertEqual(apply_cmd.tripped_on_gone_files(app, {"user-theme@x": msg, "other@x": "TypeError"}),
                         {"user-theme@x": "hello@alpha"})


class LeavingTest(unittest.TestCase):
    """Switching profiles, or removing one, while the shell runs its extensions: the shell must
    let go of them while their files are still there (Graphite to Catppuccin Mocha after a login
    left User Themes failed until the next one)."""

    def setUp(self):
        tmp = Path(tempfile.mkdtemp(prefix="themer-leaving-"))
        (tmp / "home").mkdir()
        os.environ["THEMER_SANDBOX"] = "1"
        self.paths = Paths.from_env({"HOME": str(tmp / "home")})
        self.profiles = tmp / "profiles"
        make_profiles(self.profiles)
        self.dconf = MemoryDconf(values={ENABLED: "['mine@user']"}, defaults={DISABLED: "@as []"})
        self.config = {"profile_paths": [str(self.profiles)], "modules": {}}
        self.ledger = Ledger(self.paths.ledger)
        self.console = Console(stream=io.StringIO())
        self.seen = []
        self.dest = self.paths.extensions / "hello@alpha"
        self.assertTrue(self.apply("alpha").ok)
        self.assertTrue((self.dest / "metadata.json").is_file())

    def states(self):
        self.seen.append({"files": (self.dest / "metadata.json").is_file(),
                          "listed": "hello@alpha" in gv.str_list(self.dconf.read(ENABLED) or "@as []"),
                          "link": os.readlink(self.dest) if self.dest.is_symlink() else None})
        return {"hello@alpha": {"state_name": "inactive"}}

    def executor(self):
        ctx = Context(paths=self.paths, dconf=self.dconf, console=self.console,
                      backups=Backups(self.paths.backups), assume_yes=True, effects=False)
        return Executor(ctx, self.ledger, Journal(self.paths.journal), shell_states=self.states)

    def apply(self, pid, live=None):
        profile = loader.load(pid, self.paths, self.config)
        pc = PlanContext(profile=profile, paths=self.paths, dconf=self.dconf, console=self.console,
                         config=self.config, ledger=self.ledger, store=Store(self.paths),
                         resolver=Resolver(self.dconf), shell_major="50", facts={"pins": Pins({})})
        return self.executor().apply(planner.plan(pc), profile.info(), live)

    def assert_let_go_with_files(self):
        self.assertEqual(len(self.seen), 1, "waited once for the shell")
        self.assertTrue(self.seen[0]["files"], "its files still there while the shell lets go")
        self.assertFalse(self.seen[0]["listed"], "switched off before waiting")
        self.assertNotIn(".stale-extensions", self.seen[0]["link"], "its own files, no placeholder")
        self.assertFalse(os.path.lexists(self.dest), "then the link went")

    def test_switching_profiles(self):
        res = self.apply("beta", ACTIVE)
        self.assertTrue(res.ok, res.failed)
        self.assert_let_go_with_files()
        self.assertEqual(stale.leaving(self.paths, self.ledger, set(), ACTIVE), [])

    def test_removing(self):
        res = self.executor().remove_all(ACTIVE)
        self.assertTrue(res.ok, res.failed)
        self.assert_let_go_with_files()
        self.assertEqual(self.dconf.read(ENABLED), "['mine@user']")

    def test_only_what_leaves_and_runs(self):
        wanted = {e["id"] for e in self.ledger.entries.values()}
        self.assertEqual(stale.leaving(self.paths, self.ledger, wanted, ACTIVE), [], "still wanted")
        for live in (None, {"hello@alpha": {"state_name": "inactive"}}):
            self.assertEqual(stale.leaving(self.paths, self.ledger, set(), live), [])
        self.assertEqual(stale.leaving(self.paths, self.ledger, set(), ACTIVE), ["hello@alpha"])
        self.assertTrue(self.apply("beta", None).ok)
        self.assertEqual(self.seen, [], "no shell to ask: nothing waited for")


    def test_all_switched_off_in_one_write(self):
        # a second extension, so there are two to switch off
        a = self.profiles / "alpha"
        write(a / "extensions" / "bye@alpha" / "metadata.json",
              json.dumps({"uuid": "bye@alpha", "name": "Bye", "shell-version": ["50"]}))
        write(a / "extensions" / "bye@alpha" / "extension.js", "export default class {}\n")
        (a / "theme.toml").write_text((a / "theme.toml").read_text().replace(
            '[[extension]]\nuuid = "hello@alpha"', '[[extension]]\nuuid = "hello@alpha"\n[[extension]]\nuuid = "bye@alpha"'))
        self.assertTrue(self.apply("alpha").ok)
        self.assertIn("bye@alpha", gv.str_list(self.dconf.read(ENABLED)))
        writes = []
        orig = self.dconf.write
        self.dconf.write = lambda k, v: (writes.append((k, v)), orig(k, v))[1]
        live = {"hello@alpha": {"state_name": "active"}, "bye@alpha": {"state_name": "active"}}
        res = self.executor().remove_all(live)
        self.assertTrue(res.ok, res.failed)
        enabled = [gv.str_list(v) for k, v in writes if k == ENABLED]
        self.assertFalse({"hello@alpha", "bye@alpha"} & set(enabled[0]),
                         f"the first write switches both off at once: {enabled}")
        self.assertTrue(all("hello@alpha" not in e and "bye@alpha" not in e for e in enabled))
        self.assertEqual(self.dconf.read(ENABLED), "['mine@user']")
        self.assertFalse(os.path.lexists(self.paths.extensions / "bye@alpha"))


class BufferedTest(unittest.TestCase):
    def test_holds_some_keys_until_flushed(self):
        from themer.platform.dconf import Buffered
        real = MemoryDconf(values={"/a": "1", "/b": "2"})
        buf = Buffered(real, ["/a"])
        buf.write("/a", "3")
        buf.write("/b", "4")
        self.assertEqual((buf.read("/a"), real.read("/a"), real.read("/b")), ("3", "1", "4"))
        buf.reset("/a")
        self.assertIsNone(buf.read("/a"))
        buf.flush("/a")
        self.assertIsNone(real.read("/a"))
        buf.flush("/a")                                       # nothing pending: nothing written
