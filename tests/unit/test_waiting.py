"""Fonts, extensions and the shell theme wait for the next login while GNOME runs
(engine/waiting.py, commands/login.py). These run the real commands on a temporary home with
an in-memory dconf; `self.pid` plays the running shell."""
import contextlib
import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from themer import cli
from themer.commands import inspect as inspect_cmd
from themer.commands import login
from themer.engine import waiting
from themer.modules import fonts
from themer.platform import gvariant as gv
from themer.platform.dconf import MemoryDconf
from themer.state.ledger import Ledger
from themer.core.paths import Paths
from themer.ui import app as ui_app
from themer.ui import render
from tests.unit.helpers import snapshot
from tests.unit.test_engine import ENABLED, make_profiles, write

NAME = "/org/gnome/shell/extensions/user-theme/name"
FONT = "/org/gnome/desktop/interface/font-name"
SCHEME = "/org/gnome/desktop/interface/color-scheme"
GREETING = "/org/gnome/shell/extensions/hello/greeting"
HELLO = "extensions/hello@alpha"


class WaitingBase(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp(prefix="themer-waiting-"))
        self.home, self.profiles = tmp / "home", tmp / "profiles"
        self.home.mkdir()
        make_profiles(self.profiles)
        for who, family in (("alpha", "Alpha Sans"), ("beta", "Beta Sans")):
            write(self.profiles / who / "fontsrc" / f"{who}.ttf", f"font of {who}")
            toml = self.profiles / who / "theme.toml"
            toml.write_text(toml.read_text() + f'\n[fonts]\ninterface = "{family} 11"\n'
                            f'[[font]]\nfamily = "{family}"\nsource = "local:fontsrc"\n')
        self.dconf = MemoryDconf(values={ENABLED: "['mine@user']", SCHEME: "'default'", FONT: "'Own 11'"},
                                 defaults={"/org/gnome/shell/disabled-extensions": "@as []"})
        env = {"HOME": str(self.home), "THEMER_SANDBOX": "1", "PATH": os.environ["PATH"]}
        self.paths = Paths.from_env(env)
        write(self.paths.config_file, f'profile_paths = ["{self.profiles}"]\n')
        self.pid, self.states, self.reloads = 100, {}, []
        for p in (mock.patch.dict(os.environ, env, clear=True),
                  mock.patch("themer.commands.common.DconfCLI", lambda: self.dconf),
                  mock.patch("themer.platform.shell._bus", lambda: None),
                  mock.patch("themer.platform.shell.pid", lambda: self.pid),
                  mock.patch("themer.platform.shell.list_extensions", lambda: self.states if self.pid else None),
                  mock.patch("themer.platform.shell.major", lambda: "50"),
                  mock.patch("themer.platform.session.systemctl", lambda *a: self.reloads.append(a)),
                  mock.patch.object(waiting, "has_font", self.has_font),
                  mock.patch.object(fonts, "has_font", self.has_font)):
            p.start()
            self.addCleanup(p.stop)

    def has_font(self, family):
        return family == "Own" or any(family.split()[0].lower() in f.name for f in self.font_files())

    def font_files(self):
        return [f for d in self.paths.fonts.rglob("*") if d.is_symlink() for f in d.iterdir()]

    def themer(self, *argv, rc=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            got = cli.main(list(argv))
        self.assertEqual(got, rc, out.getvalue())
        return out.getvalue()

    def log_in(self, rc=0):
        """The shell is gone, the login step runs (as its unit has it), a new shell starts."""
        self.pid = None
        out = self.themer("at-login", rc=rc) if self.unit.exists() else ""
        self.pid = 200
        return out

    @property
    def unit(self):
        return self.paths.systemd_user / login.UNIT

    @property
    def ledger(self):
        return Ledger.load(self.paths.ledger)

    def enabled(self):
        return gv.str_list(self.dconf.read(ENABLED))

    def risky_state(self):
        """Everything that has to stay as it is while a shell runs."""
        def under(folder):
            return snapshot(folder) if folder.exists() else {}
        return ({k: v for k, v in self.dconf.values.items() if k.startswith("/org/gnome/shell/")},
                under(self.paths.fonts), under(self.paths.config_home / "fontconfig"), under(self.paths.extensions))


class CommandsTest(WaitingBase):
    def test_a_first_apply_changes_the_rest_now_and_these_at_login(self):
        before = self.risky_state()
        out = self.themer("apply", "alpha", "-y")
        self.assertEqual(self.risky_state(), before)
        self.assertEqual(self.dconf.read(SCHEME), "'prefer-dark'")
        self.assertTrue((self.home / ".config/gtk-4.0/gtk.css").is_symlink())
        self.assertEqual(self.dconf.read(FONT), "'Own 11'", "no app is asked for a font that isn't there yet")
        self.assertIn("Fonts, extensions, the shell theme and extension settings change when you log in next.", out)
        self.assertIn("Fonts, extensions", self.themer("status"))

        self.log_in()
        self.assertEqual(self.enabled(), ["mine@user", "hello@alpha",
                                          "user-theme@gnome-shell-extensions.gcampax.github.com"])
        self.assertEqual(self.dconf.read(NAME), "'Alpha'")
        self.assertEqual(self.dconf.read(FONT), "'Alpha Sans 11'")
        self.assertEqual([f.name for f in self.font_files()], ["alpha.ttf"])
        self.assertEqual(self.ledger.waiting, {})
        self.assertNotIn("log in", self.themer("status"))

    def test_without_a_shell_nothing_waits(self):
        self.pid = None
        self.themer("apply", "alpha", "-y")
        self.assertIn("hello@alpha", self.enabled())
        self.assertFalse(self.unit.exists())

    def test_the_result_is_the_same_as_applying_without_a_shell(self):
        def look():
            files = {k: v for k, v in snapshot(self.home).items() if not k.startswith((".local/state", ".cache"))}
            return files, dict(self.dconf.values)
        first = look()
        self.themer("apply", "alpha", "-y")
        self.log_in()
        waited = look()
        self.pid = None
        self.themer("remove")
        self.themer("apply", "alpha", "-y")
        self.assertEqual(look(), waited)
        self.pid = 300
        self.themer("remove")
        self.log_in()
        files, values = look()
        own = (".local/share/themer",)
        self.assertEqual({k: v for k, v in files.items() if not k.startswith(own)},
                         {k: v for k, v in first[0].items() if not k.startswith(own)} | {".local/share": "dir",
                                                                                          ".local": "dir"})
        self.assertEqual(values, first[1])

    def test_switching_and_back_again_leaves_nothing_to_do(self):
        self.themer("apply", "alpha", "-y")
        self.log_in()
        there = self.risky_state()
        out = self.themer("apply", "beta", "-y")
        self.assertIn("change when you log in next", out)
        self.assertEqual(self.risky_state(), there, "the old top bar and fonts, untouched")
        self.assertEqual(self.dconf.read(SCHEME), "'prefer-light'")
        self.assertTrue((self.home / ".themes/Beta").is_symlink(), "a theme nothing uses yet: its GTK part can")
        self.assertTrue((self.home / ".themes/Alpha").is_symlink(), "the shell still draws with it")
        self.assertTrue(self.unit.exists())
        out = self.themer("apply", "alpha", "-y")
        self.assertNotIn("log in next", out)
        self.assertFalse(self.unit.exists(), "nothing waits, so the login has nothing to do")
        self.assertEqual(self.risky_state(), there)

    def test_a_switch_arrives_whole_at_login(self):
        self.themer("apply", "alpha", "-y")
        self.log_in()
        self.themer("apply", "beta", "-y")
        self.log_in()
        self.assertEqual(self.dconf.read(NAME), "'Beta'")
        self.assertEqual(self.dconf.read(FONT), "'Beta Sans 11'")
        self.assertNotIn("hello@alpha", self.enabled())
        self.assertFalse((self.home / ".themes/Alpha").exists())
        self.assertEqual([f.name for f in self.font_files()], ["beta.ttf"])

    def test_remove_finishes_at_login(self):
        self.themer("apply", "alpha", "-y")
        self.log_in()
        there = self.risky_state()
        self.themer("remove")
        self.assertEqual(self.risky_state(), there)
        self.assertEqual(self.dconf.read(SCHEME), "'default'")
        self.assertEqual(self.dconf.read(FONT), "'Own 11'", "your own font is there, so it's back at once")
        out = self.themer("status")
        self.assertIn("No profile applied.", out)
        self.assertIn("log in next", out)
        self.assertNotIn("leftover", out)
        self.assertTrue((self.paths.state / "uninstall.sh").exists(), "until it's all out")
        self.log_in()
        self.assertTrue(self.ledger.empty)
        self.assertEqual(self.enabled(), ["mine@user"])
        self.assertEqual(self.font_files(), [])
        self.assertFalse((self.paths.state / "uninstall.sh").exists())

    def test_removing_twice_and_applying_again_before_the_login(self):
        self.themer("apply", "alpha", "-y")
        self.log_in()
        there = self.risky_state()
        self.themer("remove")
        self.themer("remove")
        self.assertTrue(self.unit.exists())
        self.assertNotIn("log in next", self.themer("apply", "alpha", "-y"))
        self.assertEqual(self.risky_state(), there)
        self.themer("remove")
        self.log_in()
        self.assertTrue(self.ledger.empty)
        self.assertEqual((self.enabled(), self.dconf.read(FONT)), (["mine@user"], "'Own 11'"))

    def test_a_setting_you_change_while_its_removal_waits_stays_yours(self):
        self.themer("apply", "alpha", "-y")
        self.log_in()
        self.themer("apply", "beta", "-y")
        self.dconf.write(GREETING, "'yours'")
        self.log_in()
        self.assertEqual(self.dconf.read(GREETING), "'yours'")
        self.assertEqual(self.ledger.waiting, {})

    def test_reclaiming_waits_too_and_still_knows_the_first_value(self):
        self.themer("apply", "alpha", "-y")
        self.log_in()
        self.dconf.write(GREETING, "'mine'")
        self.themer("status")
        self.themer("reclaim", f"dconf-key:{GREETING}")
        self.assertIn("log in next", self.themer("apply", "-y"))
        self.assertEqual(self.dconf.read(GREETING), "'mine'")
        self.log_in()
        self.assertEqual(self.dconf.read(GREETING), "'hi'")
        self.themer("remove")
        self.log_in()
        self.assertIsNone(self.dconf.read(GREETING))

    def test_a_dry_run_says_which_ones_wait_and_changes_nothing(self):
        out = self.themer("apply", "alpha", "-n")
        self.assertRegex(out, r"\(at login\) +/org/gnome/shell/enabled-extensions \+= hello@alpha")
        self.assertRegex(out, r"\(set\) +/org/gnome/desktop/interface/color-scheme")
        self.assertFalse(self.unit.exists())
        self.assertEqual(self.ledger.waiting, {})

    def test_applying_again_keeps_waiting(self):
        self.themer("apply", "alpha", "-y")
        before = self.risky_state()
        out = self.themer("apply", "alpha", "-y")
        self.assertIn("log in next", out)
        self.assertEqual(self.risky_state(), before)

    def test_doctor_doesnt_call_waiting_changes_problems(self):
        self.themer("apply", "alpha", "-y")
        out = self.themer("doctor")
        self.assertIn("log in next", out)
        self.assertNotIn("not applied yet", out)
        self.assertNotRegex(out, r"! (fonts|extensions)")

    def test_self_uninstall_warns_and_waits_for_nothing(self):
        self.themer("apply", "alpha", "-y")
        self.log_in()
        self.themer("apply", "beta", "-y")
        with mock.patch("themer.engine.stale.wait_until_off", return_value=[]):
            out = self.themer("self-uninstall", "-y")
        self.assertIn("Save your work first", out)
        self.assertEqual(self.enabled(), ["mine@user"])
        self.assertEqual(self.font_files(), [])
        self.assertFalse(self.unit.exists())


class LoginStepTest(WaitingBase):
    def test_the_unit(self):
        self.themer("apply", "alpha", "-y")
        text = self.unit.read_text()
        self.assertIn("Before=graphical-session-pre.target\n", text)
        self.assertIn("TimeoutStartSec=30\n", text)
        self.assertRegex(text, r"ExecStart=.*at-login\n")
        self.assertIn(f"ExecStartPre=/usr/bin/env rm -f {self.unit.parent}/graphical-session-pre.target.wants/", text)
        link = self.paths.systemd_user / "graphical-session-pre.target.wants" / login.UNIT
        self.assertEqual(os.readlink(link), str(self.unit))
        self.assertEqual(self.reloads, [("daemon-reload",)])
        self.log_in()
        self.assertFalse((self.home / ".config/systemd").exists(), "the folders made for it, too")

    def test_words_in_the_unit_are_quoted(self):
        self.assertEqual(login._word("/home/a b/50%/x$y"), '"/home/a b/50%%/x$$y"')
        self.assertEqual(login._word("at-login"), "at-login")

    def test_a_failing_step_gets_one_try_and_says_so(self):
        self.themer("apply", "alpha", "-y")
        broken = self.profiles / "alpha" / "theme.toml"
        good = broken.read_text()
        broken.write_text("not toml [")
        self.log_in(rc=1)
        self.assertFalse(self.unit.exists(), "a login isn't held up twice by the same problem")
        broken.write_text(good)
        self.assertIn("The last login couldn't put everything in place", self.themer("status"))
        self.themer("apply", "-y")
        self.assertTrue(self.unit.exists())
        self.assertIn("log in next", self.themer("status"))
        self.log_in()
        self.assertIn("hello@alpha", self.enabled())
        self.assertNotIn("couldn't", self.themer("status"))

    def test_one_change_failing_doesnt_stop_the_others(self):
        self.themer("apply", "alpha", "-y")
        real = self.dconf.write

        def write_all_but_the_name(key, value):
            if key == NAME:
                raise OSError("no")
            real(key, value)
        with mock.patch.object(self.dconf, "write", write_all_but_the_name):
            self.log_in(rc=1)
        self.assertIn("hello@alpha", self.enabled())
        self.assertIn("couldn't put everything in place", self.themer("status"))

    def test_a_step_killed_halfway_is_noticed(self):
        self.themer("apply", "alpha", "-y")
        with mock.patch("themer.commands.login.planner.plan", side_effect=KeyboardInterrupt):
            self.log_in(rc=130)
        self.assertIn("couldn't put everything in place", self.themer("status"))

    def test_only_what_waited_happens(self):
        """Not a switch you saved without applying, and never a script you said no to."""
        marker = self.home / "ran"
        write(self.profiles / "alpha" / "scripts" / "hello" / "apply", f"#!/bin/sh\ntouch {marker}\n")
        (self.profiles / "alpha" / "scripts" / "hello" / "apply").chmod(0o755)
        with mock.patch("themer.core.console.Console.confirm", return_value=False):
            self.themer("apply", "alpha", rc=1)
        self.assertFalse(marker.exists())
        self.themer("disable", "dconf/main.ini")
        self.log_in()
        self.assertFalse(marker.exists())
        self.assertEqual(self.dconf.read("/org/gnome/desktop/wm/preferences/button-layout"), "'close:'")
        self.assertIn("hello@alpha", self.enabled())

    def test_a_profile_folder_that_vanished(self):
        self.themer("apply", "alpha", "-y")
        self.log_in()
        (self.profiles / "alpha").rename(self.profiles.parent / "gone")
        self.themer("watch", "run")
        self.assertIn("hello@alpha", self.enabled())
        self.log_in()
        self.assertEqual(self.enabled(), ["mine@user"])
        self.assertTrue(self.ledger.empty)


class FontNameTest(WaitingBase):
    def test_a_font_thats_there_is_used_at_once(self):
        toml = self.profiles / "beta" / "theme.toml"
        toml.write_text(toml.read_text().replace('interface = "Beta Sans 11"', 'interface = "Own 14"'))
        self.themer("apply", "beta", "-y")
        self.assertEqual(self.dconf.read(FONT), "'Own 14'")
        self.assertIn("fonts", self.ledger.waiting.values())

    def test_a_missing_font_the_profile_doesnt_ship_waits_for_nothing(self):
        toml = self.profiles / "beta" / "theme.toml"
        toml.write_text(re.sub(r"\[\[font\]\].*", "", toml.read_text(), flags=re.S)
                        .replace('"Beta Sans 11"\n', '"Beta Sans 11"\nevery-app = false\n'))
        self.themer("apply", "beta", "-y")
        self.assertEqual(self.dconf.read(FONT), "'Beta Sans 11'")
        self.assertNotIn("fonts", self.ledger.waiting.values())


class FromTheUiTest(WaitingBase):
    """What the person asked for: switching, picking or changing something in `themer ui` waits too."""

    def setUp(self):
        super().setUp()
        write(self.profiles / "alpha" / "shell" / "Other" / "gnome-shell" / "gnome-shell.css", "stage {}\n")
        self.themer("apply", "alpha", "-y")
        self.log_in()
        with contextlib.redirect_stdout(io.StringIO()):
            args = cli.parser().parse_args(["ui"])
            self.session = inspect_cmd.Session(args)
        self.st = ui_app.start(self.session)

    def go(self, key):
        """Put the cursor on an item."""
        area = key.split("/", 1)[0]
        self.st.area_index = [a.name for a in self.st.areas].index(area)
        self.st.focus = "items"
        self.st.item_index = [i.key for i in self.st.items].index(key)

    def apply(self):
        """What `a` does: save, preview, yes, apply, read it all again."""
        self.session.save(self.st)
        with mock.patch("builtins.input", return_value="y"), \
             mock.patch("sys.stdin.isatty", return_value=True), \
             contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(self.session.apply(), 0)
        self.st.reload(self.session.catalog())
        return out.getvalue()

    def state(self, key):
        return self.session.catalog().item(key).state

    def test_switching_an_extension_off_and_on(self):
        self.go(HELLO)
        self.st.key("space")
        self.assertIn("at your next login", self.st.message)
        before = self.risky_state()
        out = self.apply()
        self.assertIn("(at login)", out)
        self.assertIn("log in next", out)
        self.assertEqual(self.risky_state(), before)
        self.assertEqual(self.state(HELLO), "off at your next login")
        self.assertIn("log in next", self.st.catalog.waits)
        self.log_in()
        self.assertNotIn("hello@alpha", self.enabled())
        self.assertEqual(self.state(HELLO), "off")

        self.st.reload(self.session.catalog())
        self.go(HELLO)
        self.st.key("space")
        self.apply()
        self.assertNotIn("hello@alpha", self.enabled())
        self.assertEqual(self.state(HELLO), "at your next login")
        self.log_in()
        self.assertIn("hello@alpha", self.enabled())
        self.assertEqual(self.state(HELLO), "applied")

    def test_the_screen_says_so_and_keeps_its_key_hints(self):
        def screen():
            cv = render.TextScreen(30, 150)
            render.draw(cv, self.st)
            return cv.text()
        hints = screen().splitlines()[-1]
        self.go(HELLO)
        self.st.key("space")
        self.apply()
        self.st.message = ""
        self.assertIn("applied · some at your next login", screen().splitlines()[0])
        self.assertEqual(screen().splitlines()[-1], hints)
        self.unit.unlink()                  # a login step that never got there
        (self.unit.parent / "graphical-session-pre.target.wants" / login.UNIT).unlink()
        self.st.reload(self.session.catalog())
        self.assertIn("incomplete since the last login", screen().splitlines()[0])

    def test_changing_your_mind_before_the_login(self):
        self.go(HELLO)
        self.st.key("space")
        self.apply()
        self.go(HELLO)
        self.st.key("space")
        self.assertNotIn("log in next", self.apply())
        self.assertEqual(self.state(HELLO), "applied")
        self.assertFalse(self.unit.exists())

    def test_picking_another_shell_theme(self):
        self.go("shell/Other")
        self.st.key("space")
        self.assertIn("at your next login", self.st.message)
        self.apply()
        self.assertEqual(self.dconf.read(NAME), "'Alpha'")
        self.assertEqual(self.state("shell/Other"), "at your next login")
        self.assertEqual(self.state("shell/Alpha"), "in use until you log in next")
        self.log_in()
        self.assertEqual(self.dconf.read(NAME), "'Other'")
        self.assertEqual((self.state("shell/Other"), self.state("shell/Alpha")), ("in use", "ready"))

    def test_an_extension_of_yours_added(self):
        write(self.paths.extensions / "extra@x" / "metadata.json",
              '{"uuid": "extra@x", "name": "Extra", "description": "x", "shell-version": ["50"]}')
        self.st.reload(self.session.catalog())
        self.go("extensions/extra@x")
        self.st.key("space")
        self.apply()
        self.assertNotIn("extra@x", self.enabled())
        self.assertEqual(self.state("extensions/extra@x"), "at your next login")
        self.log_in()
        self.assertIn("extra@x", self.enabled())
        self.states = {"extra@x": {"state_name": "error", "error": "boom"}}
        self.assertEqual(self.state("extensions/extra@x"), "fails to start")
        self.assertIn("Extra failed to start: boom", self.themer("status"))
        self.st.reload(self.session.catalog())
        self.go("extensions/extra@x")
        self.st.key("space")
        self.apply()
        self.log_in()
        self.states = {}
        self.assertIn("failed when switched on", self.state("extensions/extra@x"))

    def test_the_profiles_own_extension_failing_is_shown(self):
        self.states = {"hello@alpha": {"state_name": "error", "error": "boom"}}
        it = self.session.catalog().item(HELLO)
        self.assertEqual((it.state, it.notes), ("fails to start", ["! boom"]))

    def test_other_areas_change_at_once(self):
        self.go("dconf/main.ini")
        self.st.key("space")
        self.assertNotIn("login", self.st.message)
        self.apply()
        self.assertIsNone(self.dconf.read("/org/gnome/desktop/wm/preferences/button-layout"))
        self.assertFalse(self.unit.exists())

    def test_the_commands_say_when_and_wait_too(self):
        self.assertIn("(at your next login)", self.themer("disable", HELLO))
        self.assertIn("log in next", self.themer("apply", "-y"))
        out = self.themer("pick", "shell", "Other", "--apply", "-y")
        self.assertIn("log in next", out)
        self.assertEqual(self.dconf.read(NAME), "'Alpha'")


if __name__ == "__main__":
    unittest.main()
