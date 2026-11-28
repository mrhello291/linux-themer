"""Extension conflicts: versions, clashes, answers in [resolve], settings a version lacks."""
import argparse
import io
import json
import unittest
from pathlib import Path
from unittest import mock

from themer.commands import resolve as resolve_cmd
from themer.core.console import Console
from themer.core.errors import ManifestError, ThemerError
from themer.engine import planner
from themer.engine.executor import Executor
from themer.inspect import view
from themer.manifest import overlay
from themer.modules import choices, extensions
from themer.ops.base import Context
from themer.state.backups import Backups
from themer.state.journal import Journal
from themer.ui.state import ITEMS, State
from tests.unit.helpers import snapshot
from tests.unit.test_engine import ENABLED, write
from tests.unit.test_extensions import ExtensionsBase, install

HELLO = "hello@alpha"


def meta(folder: Path, version, shell=("50",), name="Hello"):
    write(folder / "metadata.json", json.dumps({"uuid": folder.name, "name": name, "version": version,
                                                "shell-version": list(shell)}))
    write(folder / "extension.js", f"// v{version}\n")


class ChoicesBase(ExtensionsBase):
    def setUp(self):
        super().setUp()
        self.profile_ext = self.profiles / "alpha" / "extensions" / HELLO
        meta(self.profile_ext, 3)
        self.mine = self.paths.extensions / HELLO

    def resolve(self, **answers):
        self.overlay_file.parent.mkdir(parents=True, exist_ok=True)
        overlay.update(self.overlay_file, resolve={k.replace("_", "@", 1) if "@" not in k else k: v
                                                   for k, v in answers.items()})

    def set_resolve(self, mapping: dict):
        self.overlay_file.parent.mkdir(parents=True, exist_ok=True)
        overlay.update(self.overlay_file, resolve=mapping)

    def decisions(self):
        return {d.uuid: d for d in choices.decisions(self.full(), self.paths, self.ledger, self.dconf, "50")}

    def executor(self):
        ctx = Context(paths=self.paths, dconf=self.dconf, console=Console(stream=io.StringIO()),
                      backups=Backups(self.paths.backups), assume_yes=True, effects=False)
        return Executor(ctx, self.ledger, Journal(self.paths.journal))

    def link_ops(self, ops):
        return [op for op in ops if op.kind == "link" and op.item_key == f"extensions/{HELLO}"]


class VersionTest(ChoicesBase):
    def test_same_version_is_no_question_and_yours_is_used(self):
        meta(self.mine, 3)
        self.assertNotIn(HELLO, self.decisions())
        _, ops = self.apply()
        self.assertEqual(self.link_ops(ops), [])
        self.assertFalse(self.mine.is_symlink())

    def test_recommendations(self):
        cases = [
            ((2, ("50",)), (3, ("50",)), "mine", "older"),          # yours older, still runs
            ((5, ("50",)), (3, ("50",)), "mine", "same or newer"),  # yours newer
            ((2, ("45",)), (3, ("50",)), "profile", "isn't made for GNOME 50"),   # yours can't run
            ((2, ("50",)), (3, ("45",)), "mine", "Alpha's isn't made"),           # the profile's can't
        ]
        for (yv, ys), (pv, ps), rec, why in cases:
            meta(self.mine, yv, ys)
            meta(self.profile_ext, pv, ps)
            d = self.decisions()[HELLO]
            self.assertEqual((d.kind, d.recommended, d.pending), ("version", rec, True), (yv, pv))
            self.assertIn(why, d.why)
            self.assertEqual([v for v, _, _ in d.choices], ["mine", "profile"])

    def test_prefer_pinned_recommends_the_profiles(self):
        meta(self.mine, 5)
        toml = self.profiles / "alpha" / "theme.toml"
        toml.write_text(toml.read_text().replace('uuid = "hello@alpha"', 'uuid = "hello@alpha"\nprefer = "pinned"'))
        self.assertEqual(self.decisions()[HELLO].recommended, "profile")

    def test_unanswered_follows_the_recommendation(self):
        meta(self.mine, 2, ("45",))                        # yours can't run: the profile's is installed
        _, ops = self.apply()
        self.assertEqual(len(self.link_ops(ops)), 1)
        self.assertTrue(self.mine.is_symlink())

    def test_profile_then_mine_then_remove_restores_yours_exactly(self):
        meta(self.mine, 2)
        before = snapshot(self.paths.extensions)
        self.set_resolve({HELLO: "profile"})
        _, ops = self.apply()
        self.assertTrue(self.mine.is_symlink())            # the profile's, yours backed up
        self.assertIn('"version": 3', (self.mine / "metadata.json").read_text())
        self.assertIn("'hello@alpha'", self.dconf.read(ENABLED))
        d = self.decisions()[HELLO]
        self.assertEqual((d.chosen, d.pending), ("profile", False))   # still shown, as decided
        self.assertIn("yours (v2)", d.label("mine"))                    # read from themer's backup
        self.assertEqual(d.recommended, "mine")
        self.set_resolve({HELLO: "mine"})
        _, ops = self.apply()
        self.assertFalse(self.mine.is_symlink())           # yours is back
        self.assertEqual(snapshot(self.paths.extensions), before)
        self.assertIn("'hello@alpha'", self.dconf.read(ENABLED))   # and still switched on
        self.set_resolve({HELLO: "profile"})
        self.apply()
        self.executor().remove_all()
        self.assertEqual(snapshot(self.paths.extensions), before)

    def test_the_systems_copy(self):
        meta(self.system / HELLO, 1)
        d = self.decisions()[HELLO]
        self.assertIn("the system's (v1)", d.label("mine"))
        self.set_resolve({HELLO: "mine"})
        _, ops = self.apply()
        self.assertEqual(self.link_ops(ops), [])           # the system's runs; nothing installed
        self.set_resolve({HELLO: "profile"})
        _, ops = self.apply()
        self.assertTrue(self.mine.is_symlink())            # the profile's, over the system's
        self.executor().remove_all()
        self.assertFalse(self.mine.exists())

    def test_the_systems_copy_in_the_same_version_is_used_as_is(self):
        meta(self.system / HELLO, 3)
        self.assertNotIn(HELLO, self.decisions())

    def test_a_bad_answer_is_refused(self):
        self.overlay_file.parent.mkdir(parents=True, exist_ok=True)
        self.overlay_file.write_text('[resolve]\n"hello@alpha" = "whatever"\n')
        with self.assertRaisesRegex(ManifestError, "choose one of mine, profile, off, keep"):
            self.full()

    def test_versions_compare_as_numbers(self):
        self.assertEqual(choices.parse_version(78), choices.parse_version("78.0"))
        self.assertLess(choices.parse_version("45.1"), choices.parse_version(46))
        self.assertIsNone(choices.parse_version("local"))
        self.assertEqual(choices.show_version(78.0), "v78")


class ClashTest(ChoicesBase):
    DOCK = "ubuntu-dock@ubuntu.com"

    def test_a_clash_that_is_on_is_a_question(self):
        self.dconf.write(ENABLED, f"['mine@user', '{self.DOCK}']")
        d = self.decisions()[self.DOCK]
        self.assertEqual((d.kind, d.recommended, d.pending), ("clash", "off", True))
        _, ops = self.apply()                                     # unanswered: recommended, off
        self.assertNotIn(self.DOCK, self.dconf.read(ENABLED))

    def test_on_by_ubuntus_session_mode_counts_as_on(self):
        # not in enabled-extensions, but the running shell has it active
        live = {self.DOCK: {"state_name": "active"}}
        found = {d.uuid: d for d in choices.decisions(self.full(), self.paths, self.ledger, self.dconf, "50",
                                                      live=live)}
        self.assertTrue(found[self.DOCK].pending)
        self.assertNotIn(self.DOCK, self.decisions())             # without a shell: dconf says it's off

    def test_a_switched_off_extension_has_nothing_to_decide(self):
        meta(self.mine, 2)
        self.disable(f"extensions/{HELLO}")
        items = {i.key: i for i in view.build(self.app, self.full()).area("extensions").items}
        self.assertNotEqual(items[f"extensions/{HELLO}"].group, "conflicts")

    def test_keep_leaves_it_on_and_off_switches_it_off(self):
        self.dconf.write(ENABLED, f"['mine@user', '{self.DOCK}']")
        self.set_resolve({self.DOCK: "keep"})
        self.assertEqual(extensions.conflicts(self.full()), [])
        self.apply()
        self.assertIn(self.DOCK, self.dconf.read(ENABLED))
        self.set_resolve({self.DOCK: "off"})
        self.apply()
        self.assertNotIn(self.DOCK, self.dconf.read(ENABLED))
        self.executor().remove_all()
        self.assertIn(self.DOCK, self.dconf.read(ENABLED))        # back as it was

    def test_no_question_when_it_is_off_or_themer_switched_it_off(self):
        self.assertNotIn(self.DOCK, self.decisions())             # off already
        self.dconf.write(ENABLED, f"['mine@user', '{self.DOCK}']")
        self.set_resolve({self.DOCK: "off"})
        self.apply()
        self.set_resolve({})
        self.assertNotIn(self.DOCK, self.decisions())             # off because of themer: decided before

    def test_your_extension_kept_off_by_choice(self):
        self.dconf.write(ENABLED, "['mine@user', 'caffeine@x']")
        self.set_resolve({"caffeine@x": "off"})
        self.assertIn("caffeine@x", extensions.conflicts(self.full()))
        self.apply()
        self.assertNotIn("caffeine@x", self.dconf.read(ENABLED))
        items = {i.key: i for i in view.build(self.app, self.full()).area("extensions").items}
        row = items["extensions/off:caffeine@x"]
        self.assertEqual((row.group, row.state), ("incompatible", "kept off"))
        self.assertEqual([v for v, _, _ in row.choices], ["off", "keep"])
        self.assertNotIn("extensions/caffeine@x", items)          # not also under "installed"
        self.executor().remove_all()
        self.assertIn("caffeine@x", self.dconf.read(ENABLED))

    def test_undoing_keep_off_and_resolving_a_quiet_clash(self):
        self.app.console = Console(stream=io.StringIO(), color=False)
        self.set_resolve({"caffeine@x": "off"})
        found = self.decisions()
        self.assertEqual((found["caffeine@x"].chosen, found["caffeine@x"].pending), ("off", False))
        args = argparse.Namespace(extension="caffeine@x", choice="keep", profile="alpha", forget=False,
                                  apply=False, yes=False, verbose=0, quiet=False)
        with mock.patch.object(resolve_cmd, "App", return_value=self.app):
            resolve_cmd.run(args)
            self.assertNotIn("caffeine@x", extensions.conflicts(self.full()))
            # Ubuntu Dock is off, so nothing was pending; keeping it is still a valid answer
            args.extension, args.choice = self.DOCK, "keep"
            resolve_cmd.run(args)
        self.assertEqual(extensions.conflicts(self.full()), [])
        with self.assertRaisesRegex(ThemerError, f"resolve {self.DOCK} keep"):
            from themer.commands import inspect as inspect_cmd
            self.set_resolve({})
            inspect_cmd.switch(self.app, "alpha", [f"extensions/{self.DOCK}"], True)

    def test_conflicts_group_comes_first(self):
        self.dconf.write(ENABLED, f"['mine@user', '{self.DOCK}']")
        meta(self.mine, 2)
        items = view.build(self.app, self.full()).area("extensions").items
        self.assertEqual([i.group for i in items[:2]], ["conflicts", "conflicts"])
        self.assertEqual({i.key for i in items[:2]}, {f"extensions/{HELLO}", f"extensions/off:{self.DOCK}"})


class AskTest(ChoicesBase):
    def app_with_console(self):
        self.app.console = Console(stream=io.StringIO(), color=False)
        return self.app

    def test_assume_takes_the_recommendation(self):
        meta(self.mine, 2, ("45",))
        app = self.app_with_console()
        got = resolve_cmd.ask(app, self.full(), list(self.decisions().values()), assume=True)
        self.assertEqual(got, {HELLO: "profile"})

    def test_nobody_to_ask_decides_nothing(self):
        meta(self.mine, 2)
        app = self.app_with_console()
        with mock.patch("sys.stdin.isatty", return_value=False):
            got = resolve_cmd.ask(app, self.full(), list(self.decisions().values()), assume=False)
        self.assertEqual(got, {})
        self.assertIn("no terminal to ask on", app.console.stream.getvalue())

    def test_an_answer_typed_in(self):
        meta(self.mine, 2)
        app = self.app_with_console()
        with mock.patch("sys.stdin.isatty", return_value=True), mock.patch("builtins.input", side_effect=["9", "2"]):
            got = resolve_cmd.ask(app, self.full(), list(self.decisions().values()), assume=False)
        self.assertEqual(got, {HELLO: "profile"})             # "9" isn't a choice: asked again

    def run_cmd(self, *argv, **kw):
        args = argparse.Namespace(extension=None, choice=None, profile="alpha", forget=False, apply=False,
                                  yes=False, verbose=0, quiet=False)
        for k, v in zip(("extension", "choice"), argv):
            setattr(args, k, v)
        for k, v in kw.items():
            setattr(args, k, v)
        app = self.app_with_console()
        with mock.patch.object(resolve_cmd, "App", return_value=app):
            rc = resolve_cmd.run(args)
        return rc, app.console.stream.getvalue()

    def test_three_at_once_answered_differently(self):
        toml = self.profiles / "alpha" / "theme.toml"
        toml.write_text(toml.read_text().replace('disable-extensions = ["ubuntu-dock@ubuntu.com"]',
                                                 'disable-extensions = ["ubuntu-dock@ubuntu.com", "caffeine@x"]'))
        self.dconf.write(ENABLED, "['mine@user', 'ubuntu-dock@ubuntu.com', 'caffeine@x']")
        meta(self.mine, 2)
        pending = [d for d in self.decisions().values() if d.pending]
        self.assertEqual(sorted(d.uuid for d in pending), ["caffeine@x", HELLO, "ubuntu-dock@ubuntu.com"])
        app = self.app_with_console()
        order = [d.uuid for d in pending]
        typed = {HELLO: "2", "ubuntu-dock@ubuntu.com": "", "caffeine@x": "2"}   # "" = Enter: the recommendation
        with mock.patch("sys.stdin.isatty", return_value=True), \
             mock.patch("builtins.input", side_effect=[typed[u] for u in order]):
            got = resolve_cmd.ask(app, self.full(), pending, assume=False)
        self.assertEqual(got, {HELLO: "profile", "ubuntu-dock@ubuntu.com": "off", "caffeine@x": "keep"})
        resolve_cmd.save(app, "alpha", got)
        self.assertEqual([d for d in self.decisions().values() if d.pending], [])
        self.assertEqual(extensions.conflicts(self.full()), ["ubuntu-dock@ubuntu.com"])
        self.apply()
        enabled = self.dconf.read(ENABLED)
        self.assertNotIn("ubuntu-dock", enabled)
        self.assertIn("caffeine@x", enabled)
        self.assertTrue(self.mine.is_symlink())
        self.executor().remove_all()
        self.assertIn("ubuntu-dock", self.dconf.read(ENABLED))
        self.assertFalse(self.mine.is_symlink())

    def test_the_resolve_command(self):
        meta(self.mine, 2)
        rc, out = self.run_cmd()
        self.assertIn("needs your choice", out)
        self.assertIn("(recommended)", out)
        rc, out = self.run_cmd(HELLO, "2")                    # by number
        self.assertEqual(overlay.read_resolve(self.overlay_file), {HELLO: "profile"})
        self.assertIn("not what themer recommends", out)
        rc, out = self.run_cmd(f"extensions/{HELLO}", "mine")  # by item key and value
        self.assertEqual(overlay.read_resolve(self.overlay_file), {HELLO: "mine"})
        rc, out = self.run_cmd()
        self.assertIn("you chose: use yours (v2)", out)
        with self.assertRaisesRegex(ThemerError, "isn't a choice"):
            self.run_cmd(HELLO, "keep")
        with self.assertRaisesRegex(ThemerError, "nothing to decide about nope@x"):
            self.run_cmd("nope@x", "mine")
        self.run_cmd(HELLO, forget=True)
        self.assertEqual(overlay.read_resolve(self.overlay_file), {})


class UiChoiceTest(ChoicesBase):
    def test_choose_with_numbers_and_space(self):
        meta(self.mine, 2)
        st = State.new(view.build(self.app, self.full()))
        st.focus = ITEMS
        st.item_index = [i.key for i in st.items].index(f"extensions/{HELLO}")
        st.key("2")
        self.assertEqual(st.wanted_resolve, {HELLO: "profile"})
        self.assertTrue(st.dirty)
        self.assertEqual(st.decided(), [HELLO])
        st.key("space")                                       # flips to the other answer
        self.assertEqual(st.wanted_resolve, {HELLO: "mine"})
        st.key("u")
        self.assertFalse(st.dirty)
        st.key("1")
        self.assertEqual(st.wanted_resolve, {HELLO: "mine"})
        from themer.ui import render
        text = render.TextScreen(40, 120)
        render.draw(text, st)
        self.assertIn("→ use yours (v2) (unsaved)", text.text())
        self.assertIn("Conflicts", text.text())


class SettingsGapTest(ChoicesBase):
    SCHEMA = """<schemalist>
      <schema id="org.x.hello" path="/org/gnome/shell/extensions/hello/">
        <key name="greeting" type="s"><default>''</default></key>
        <child name="panel" schema="org.x.hello.panel"/>
      </schema>
      <schema id="org.x.hello.panel"><key name="blur" type="b"><default>true</default></key></schema>
    </schemalist>"""

    def test_settings_this_version_doesnt_have(self):
        write(self.profile_ext / "schemas" / "org.x.hello.gschema.xml", self.SCHEMA)
        write(self.profiles / "alpha" / "extensions.d" / "hello.ini",
              "[org/gnome/shell/extensions/hello]\ngreeting='hi'\nshout=true\n"
              "[org/gnome/shell/extensions/hello/panel]\nblur=false\nradius=3\n"
              "[org/gnome/shell/extensions/hello/gone]\nx=1\n"
              "[org/gnome/desktop/interface]\nnot-ours=1\n")
        write(self.profiles / "alpha" / "extensions.d" / "hello-more.toml",
              '[dict."/org/gnome/shell/extensions/hello/pipelines"]\na = "1"\n')
        gaps = [k for k, _ in choices.settings_gaps(self.full(), HELLO, self.profile_ext)]
        self.assertEqual(sorted(gaps), sorted(["/org/gnome/shell/extensions/hello/shout",
                                               "/org/gnome/shell/extensions/hello/panel/radius",
                                               "/org/gnome/shell/extensions/hello/gone/x",
                                               "/org/gnome/shell/extensions/hello/pipelines"]))
        pc = self.app.plan_context(self.app.load_profile("alpha"))
        planner.plan(pc)
        self.assertTrue(any("has no setting" in n and "shout" in n for n in pc.notices), pc.notices)
        items = {i.key: i for i in view.build(self.app, self.full()).area("extensions").items}
        self.assertIn("ignores 4 of the profile's settings", items[f"extensions/{HELLO}"].description)

    def test_no_schema_means_nothing_to_check(self):
        write(self.profiles / "alpha" / "extensions.d" / "hello.ini", "[org/gnome/shell/extensions/hello]\nx=1\n")
        self.assertEqual(choices.settings_gaps(self.full(), HELLO, self.profile_ext), [])
        self.assertEqual(choices.settings_gaps(self.full(), HELLO, None), [])


if __name__ == "__main__":
    unittest.main()
