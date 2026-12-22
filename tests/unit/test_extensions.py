"""Extensions beyond the profile: installed ones, [add], incompatibilities, health checks."""
import json
import shutil
import unittest
from pathlib import Path
from unittest import mock

from themer.commands import inspect as inspect_cmd
from themer.core.errors import ThemerError
from themer.core.fs import delete_tree
from themer.engine import health, planner
from themer.inspect import catalog, view
from themer.manifest import loader, overlay
from themer.modules import choices, extensions
from themer.sources.store import Store
from themer.state import extensions as records
from themer.ui.state import ITEMS, State
from tests.unit.test_engine import ENABLED, write
from tests.unit.test_inspect import Base

CLASH = "extensions/off:ubuntu-dock@ubuntu.com"


def install(base: Path, uuid: str, name: str, versions=("50",)):
    write(base / uuid / "metadata.json", json.dumps({"uuid": uuid, "name": name, "shell-version": list(versions),
                                                     "description": f"{name} does things."}))
    write(base / uuid / "extension.js", "export default class {}\n")


class ExtensionsBase(Base):
    def setUp(self):
        super().setUp()
        self.system = self.home.parent / "system-extensions"
        install(self.paths.extensions, "caffeine@x", "Caffeine")
        install(self.system, "windowlist@gnome", "Window List")
        install(self.system, "ubuntu-dock@ubuntu.com", "Ubuntu Dock")
        install(self.paths.extensions, "oldie@x", "Oldie", versions=("45", "46"))
        patches = [mock.patch.object(extensions, "SYSTEM_DIRS", (self.system,)),
                   mock.patch("themer.platform.shell.major", return_value="50")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def area(self):
        cat = view.build(self.app, self.full())
        return {i.key: i for i in cat.area("extensions").items}, cat


class GroupsTest(ExtensionsBase):
    def test_installed_and_incompatible_groups(self):
        items, _ = self.area()
        self.assertEqual(items["extensions/hello@alpha"].group, "")
        self.assertEqual(items["extensions/caffeine@x"].group, "installed")
        self.assertTrue(items["extensions/caffeine@x"].addable)
        self.assertEqual(items["extensions/windowlist@gnome"].group, "installed")
        # the clash is the extension itself, kept off, among the incompatibilities
        self.assertEqual(items[CLASH].group, "incompatible")
        self.assertEqual(items[CLASH].title, "Ubuntu Dock")
        self.assertNotIn("extensions/ubuntu-dock@ubuntu.com", items)
        old = items["extensions/oldie@x"]
        self.assertEqual((old.group, old.locked, old.state), ("incompatible", True, "can't run here"))
        self.assertIn("Not made for GNOME 50", old.description)
        # the profile's own come first, then installed, then incompatibilities
        order = [i.group for i in self.area()[1].area("extensions").items]
        self.assertEqual(order, sorted(order, key=view.GROUP_ORDER.get))

    def test_show_keeps_a_gap_after_a_state_that_fills_its_column(self):
        # "kept off at the next apply" is exactly as wide as the state column used to be
        import argparse
        import io
        from themer.core.console import Console
        self.app.console = Console(stream=io.StringIO(), color=False)
        args = argparse.Namespace(what="extensions", profile="alpha", json=False)
        with mock.patch.object(inspect_cmd, "App", return_value=self.app):
            inspect_cmd.run_show(args)
        rows = [r for r in self.app.console.stream.getvalue().splitlines()
                if "extensions/" in r and not r.startswith("      ")]      # item rows, not their details
        clash = next(r for r in rows if CLASH in r)
        self.assertIn("kept off at the next apply  " + CLASH, clash)
        for r in rows:
            self.assertRegex(r, r"\S  +extensions/", r)

    def test_installed_state_says_whether_it_is_on(self):
        self.dconf.write(ENABLED, "['caffeine@x']")
        items, _ = self.area()
        self.assertEqual(items["extensions/caffeine@x"].state, "on")
        self.assertEqual(items["extensions/windowlist@gnome"].state, "off")

    def test_a_failed_extension_is_listed_with_why(self):
        records.record_failure(self.paths, "windowlist@gnome", "TypeError: boom")
        items, _ = self.area()
        wl = items["extensions/windowlist@gnome"]
        self.assertEqual(wl.group, "incompatible")
        self.assertTrue(wl.addable)                     # it can be tried again
        self.assertIn("TypeError: boom", wl.description)


class AddTest(ExtensionsBase):
    def test_enable_adds_and_apply_only_switches_it_on(self):
        pid, changed, _ = inspect_cmd.switch(self.app, "alpha", ["extensions/caffeine@x"], True)
        self.assertEqual(changed, ["extensions/caffeine@x"])
        self.assertEqual(overlay.read_added(self.overlay_file), ["caffeine@x"])
        p = self.full()
        self.assertEqual(p.added, ("caffeine@x",))
        ext = [e for e in p.section("extension") if e["uuid"] == "caffeine@x"][0]
        self.assertEqual(ext["source"], "installed")
        res, ops = self.apply()
        mine = [op for op in ops if op.item_key == "extensions/caffeine@x"]
        self.assertEqual({op.kind for op in mine}, {"dconf-list"})    # nothing installed, only switched on
        self.assertIn("'caffeine@x'", self.dconf.read(ENABLED))
        items, _ = self.area()
        self.assertEqual((items["extensions/caffeine@x"].group, items["extensions/caffeine@x"].state),
                         ("", "applied"))

    def test_an_extension_already_on_can_be_added_and_stays_on_after_remove(self):
        self.dconf.write(ENABLED, "['mine@user', 'caffeine@x']")
        inspect_cmd.switch(self.app, "alpha", ["extensions/caffeine@x"], True)
        self.apply()
        from themer.engine.executor import Executor
        from themer.state.journal import Journal
        Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal)).remove_all()
        self.assertIn("'caffeine@x'", self.dconf.read(ENABLED))

    def test_disable_takes_an_added_one_out(self):
        inspect_cmd.switch(self.app, "alpha", ["extensions/caffeine@x"], True)
        inspect_cmd.switch(self.app, "alpha", ["extensions/caffeine@x"], False)
        self.assertEqual(overlay.read_added(self.overlay_file), [])
        self.assertEqual(overlay.read(self.overlay_file), [])

    def test_refusals(self):
        with self.assertRaisesRegex(ThemerError, "can't be switched on: Not made for GNOME 50"):
            inspect_cmd.switch(self.app, "alpha", ["extensions/oldie@x"], True)
        with self.assertRaisesRegex(ThemerError, "keeps Ubuntu Dock off"):
            inspect_cmd.switch(self.app, "alpha", ["extensions/ubuntu-dock@ubuntu.com"], True)
        with self.assertRaisesRegex(ThemerError, "leaves it as you have it"):
            inspect_cmd.switch(self.app, "alpha", ["extensions/windowlist@gnome"], False)

    def test_added_but_not_installed_here_is_left_out(self):
        self.overlay_file.parent.mkdir(parents=True, exist_ok=True)
        overlay.write(self.overlay_file, [], ["gone@nowhere"])
        pc = self.app.plan_context(self.app.load_profile("alpha"))
        ops = planner.plan(pc)
        self.assertFalse([op for op in ops if op.item_key == "extensions/gone@nowhere"])
        self.assertTrue(any("gone@nowhere" in w and "isn't installed here" in w for w in pc.console.warnings))

    def test_a_clash_the_user_adds_isnt_also_kept_off(self):
        self.overlay_file.parent.mkdir(parents=True, exist_ok=True)
        overlay.write(self.overlay_file, [], ["ubuntu-dock@ubuntu.com"])
        self.assertEqual(extensions.conflicts(self.full()), [])

    def test_overlay_keeps_both_tables_and_the_rest(self):
        text = overlay.render('# mine\n[settings]\n"/a/b" = "1"\n', ["x/y"], ["c@d"])
        self.assertIn("# mine", text)
        self.assertIn('[disable]\nitems = [\n  "x/y",\n]', text)
        self.assertIn('[add]\nextensions = [\n  "c@d",\n]', text)
        again = overlay.render(text, ["x/y"], [])
        self.assertNotIn("[add]", again)
        self.assertIn('"/a/b" = "1"', again)

    def test_add_belongs_in_the_overlay_only(self):
        write(self.profiles / "alpha" / "theme.toml",
              (self.profiles / "alpha" / "theme.toml").read_text() + '\n[add]\nextensions = ["x@y"]\n')
        from themer.core.errors import ManifestError
        with self.assertRaisesRegex(ManifestError, r"\[add\] belongs in your overlay"):
            self.full()


class UiAddTest(ExtensionsBase):
    def test_space_adds_and_takes_out(self):
        _, cat = self.area()
        st = State.new(cat)
        st.focus = ITEMS
        st.item_index = [i.key for i in st.items].index("extensions/caffeine@x")
        st.key("space")
        self.assertEqual(st.wanted_added, ["caffeine@x"])
        self.assertEqual(st.pending(), ([], ["extensions/caffeine@x"]))
        self.assertIn("isn't checked by themer", st.message)
        st.key("space")
        self.assertFalse(st.dirty)
        st.item_index = [i.key for i in st.items].index("extensions/oldie@x")
        st.key("space")
        self.assertFalse(st.dirty)
        self.assertIn("can't run here", st.message)


class HealthTest(unittest.TestCase):
    def test_compare(self):
        act = {"state_name": "active"}
        before = {"a@x": act, "b@x": act, "c@x": {"state_name": "initialized"}}   # installed, never run
        after = {"a@x": act, "b@x": {"state_name": "error", "error": "TypeError: b"},
                 "c@x": {"state_name": "error", "error": "SyntaxError"}, "d@x": {"state_name": "out of date"}}
        rep = health.compare(before, after, ["c@x", "d@x", "e@x"])
        self.assertEqual(rep.failed, {"c@x": "SyntaxError", "d@x": "it isn't made for this GNOME version"})
        self.assertEqual(rep.broken, {"b@x": "TypeError: b"})
        self.assertEqual(rep.later, ["e@x"])          # the shell hasn't seen it since login
        self.assertTrue(rep.bad)
        self.assertFalse(health.compare(before, before, ["a@x"]).bad)

    def test_one_that_ran_earlier_in_this_login_waits_for_the_next(self):
        # Graphite, then another profile, then Graphite again without logging out: GNOME imports an
        # extension's code once per login, so Dash to Dock fails with "already initialized"
        fail = {"state_name": "error", "error": "Error: DashToDock has been already initialized"}
        for was in ("inactive", "error"):
            rep = health.compare({"d@x": {"state_name": was}}, {"d@x": fail}, ["d@x"])
            self.assertEqual((rep.failed, rep.again), ({}, ["d@x"]), was)
            self.assertFalse(rep.bad, "not a failure: nothing to switch back off")
        rep = health.compare({"d@x": {"state_name": "initialized"}}, {"d@x": fail}, ["d@x"])
        self.assertEqual(list(rep.failed), ["d@x"], "never ran this login: a real failure")

    def test_a_version_the_shell_hasnt_loaded_yet_isnt_judged(self):
        # yours (v1, out of date) was loaded at login; themer just put v110 in its place
        after = {"d@x": {"state_name": "out of date", "version": 1.0}}
        rep = health.compare({}, after, ["d@x"], on_disk={"d@x": 110})
        self.assertEqual((rep.failed, rep.later), ({}, ["d@x"]))
        rep = health.compare({}, after, ["d@x"], on_disk={"d@x": "1"})       # the same files: it's real
        self.assertEqual(rep.failed, {"d@x": "it isn't made for this GNOME version"})

    def test_journal_errors_are_tied_to_the_extension_folder(self):
        log = ("JS ERROR: TypeError: x is undefined\n_init@file:///home/u/.local/share/gnome-shell/extensions/"
               "foo@bar/extension.js:10:5\n\nJS ERROR: other\n@resource:///org/gnome/shell/ui/main.js:1\n")
        with mock.patch("themer.core.proc.which", return_value="/usr/bin/journalctl"), \
             mock.patch("themer.core.proc.run", return_value=mock.Mock(stdout=log)):
            got = health.journal_errors({"foo@bar": Path("/home/u/.local/share/gnome-shell/extensions/foo@bar"),
                                         "quiet@x": Path("/elsewhere/quiet@x")}, 0)
        self.assertEqual(got, {"foo@bar": "TypeError: x is undefined"})


class VersionTest(unittest.TestCase):
    def test_the_shell_reports_versions_as_doubles(self):
        from themer.commands.apply import same_version
        self.assertTrue(same_version(78, 78.0))
        self.assertTrue(same_version("110", 110.0))
        self.assertFalse(same_version(79, 78.0))
        self.assertFalse(same_version("local", 1.0))


class NoteTest(Base):
    def test_a_new_shell_means_the_session_ended_while_switching_on(self):
        records.leave_note(self.paths, ["a@x"], 100)
        self.assertEqual(records.interrupted(self.paths, None), [])       # no shell yet: keep the note
        self.assertEqual(records.interrupted(self.paths, 200), ["a@x"])
        self.assertEqual(records.interrupted(self.paths, 200), [])        # read once
        records.leave_note(self.paths, ["a@x"], 100)
        self.assertEqual(records.interrupted(self.paths, 100), [])        # same shell: nothing happened

    def test_failures_are_recorded_and_forgotten(self):
        records.record_failure(self.paths, "a@x", "boom")
        self.assertEqual(records.failures(self.paths)["extensions/a@x"]["error"], "boom")
        records.forget_failure(self.paths, "a@x")
        self.assertEqual(records.failures(self.paths), {})


if __name__ == "__main__":
    unittest.main()


class CheckManyTest(ExtensionsBase):
    """`themer apply`'s check with several extensions switched on and several broken at once."""
    ACTIVE = {"state_name": "active"}

    def run_check(self, after, answers=(), yes=False):
        import argparse
        import io
        from themer.commands import apply as apply_cmd
        from themer.core.console import Console
        before = {u: self.ACTIVE for u in ("v1@x", "v2@x", "v3@x")}
        self.app.console = Console(stream=io.StringIO(), color=False)
        calls = {}

        def fake_switch(app, profile, off, keep_off=()):
            calls["off"], calls["keep_off"] = sorted(off), sorted(keep_off)

        with mock.patch.object(health, "settle", return_value=after), \
             mock.patch.object(health, "journal_errors", return_value={}), \
             mock.patch("themer.commands.apply.switch_back_off", side_effect=fake_switch), \
             mock.patch("themer.platform.shell.list_extensions", return_value={}), \
             mock.patch("sys.stdin.isatty", return_value=not yes), \
             mock.patch("builtins.input", side_effect=list(answers)):
            apply_cmd.check(self.app, argparse.Namespace(yes=yes), self.full(), before,
                            ["a@x", "b@x", "c@x"], 0)
        return calls, self.app.console.stream.getvalue()

    def after(self):
        err = {"state_name": "error", "error": "boom"}
        return {"a@x": self.ACTIVE, "b@x": {"state_name": "error", "error": "b fails"}, "c@x": self.ACTIVE,
                "v1@x": err, "v2@x": err, "v3@x": err}

    def test_a_different_answer_for_each(self):
        # b failed: switch it back off (y); v1 keep the new (2); v2 both (3); v3 keep the new (2)
        calls, out = self.run_check(self.after(), ["y", "2", "3", "2"])
        self.assertEqual(calls, {"off": ["b@x"], "keep_off": ["v1@x", "v3@x"]})
        self.assertEqual(out.count("Which should stay?"), 3)
        self.assertIn("v1@x stopped working when themer switched on a@x, c@x", out)   # b isn't blamed
        self.assertEqual(records.failures(self.paths)["extensions/b@x"]["error"], "b fails")

    def test_keeping_the_old_one_answers_the_rest(self):
        # b: leave it on (n); v1: keep the new (2); v2: keep the old (1) → a and c go, v1 isn't kept off,
        # and v3 isn't asked about
        calls, out = self.run_check(self.after(), ["n", "2", "1"])
        self.assertEqual(calls, {"off": ["a@x", "c@x"], "keep_off": []})
        self.assertEqual(out.count("Which should stay?"), 2)
        self.assertIn("answers the others too (v3@x); nothing more to ask", out)

    def test_yes_keeps_what_was_there(self):
        calls, out = self.run_check(self.after(), yes=True)
        self.assertEqual(calls, {"off": ["a@x", "b@x", "c@x"], "keep_off": []})
        self.assertEqual(out.count("Which should stay?"), 1)          # printed, then answered
        self.assertIn("→ keep v1@x", out)

    def test_only_failures(self):
        after = {"a@x": {"state_name": "error", "error": "a"}, "b@x": {"state_name": "error", "error": "b"},
                 "c@x": self.ACTIVE, **{u: self.ACTIVE for u in ("v1@x", "v2@x", "v3@x")}}
        calls, out = self.run_check(after, ["y", "n"])
        self.assertEqual(calls, {"off": ["a@x"], "keep_off": []})
        self.assertNotIn("Which should stay?", out)

    def test_nothing_wrong(self):
        after = {"a@x": self.ACTIVE, "b@x": self.ACTIVE, "c@x": self.ACTIVE,
                 **{u: self.ACTIVE for u in ("v1@x", "v2@x", "v3@x")}}
        calls, out = self.run_check(after)
        self.assertEqual(calls, {})
        self.assertIn("switched on and running: a@x, b@x, c@x", out)


class LoadProblemTest(ExtensionsBase):
    def test_why_gnome_wont_run_it(self):
        base = self.paths.extensions
        self.assertIsNone(extensions.load_problem(base / "caffeine@x", "50"))
        self.assertIn("isn't made for GNOME 50 (it lists 45, 46)", extensions.load_problem(base / "oldie@x", "50"))
        write(base / "nodesc@x" / "metadata.json", json.dumps({"uuid": "nodesc@x", "name": "N", "shell-version": ["50"]}))
        self.assertIn("has no description", extensions.load_problem(base / "nodesc@x", "50"))
        write(base / "wrong@x" / "metadata.json", json.dumps({"uuid": "other@x", "name": "W", "description": "d",
                                                             "shell-version": ["50"]}))
        self.assertIn("says uuid 'other@x'", extensions.load_problem(base / "wrong@x", "50"))
        (base / "empty@x").mkdir()
        self.assertIn("missing or unreadable", extensions.load_problem(base / "empty@x", "50"))
        self.assertIsNone(extensions.load_problem(None, "50"))

    def test_the_check_reports_one_the_shell_couldnt_load(self):
        import argparse
        import io
        from themer.commands import apply as apply_cmd
        from themer.core.console import Console
        write(self.paths.extensions / "nodesc@x" / "metadata.json",
              json.dumps({"uuid": "nodesc@x", "name": "No Desc", "shell-version": ["50"]}))
        self.app.console = Console(stream=io.StringIO(), color=False)
        with mock.patch.object(health, "settle", return_value={}), \
             mock.patch.object(health, "journal_errors", return_value={}), \
             mock.patch("themer.commands.apply.switch_back_off") as back, \
             mock.patch("themer.platform.shell.list_extensions", return_value={}):
            apply_cmd.check(self.app, argparse.Namespace(yes=True), self.full(), {}, ["nodesc@x", "caffeine@x"], 0)
        out = self.app.console.stream.getvalue()
        self.assertIn("No Desc didn't start: GNOME can't load it: its metadata.json has no description", out)
        self.assertNotIn("Caffeine didn't start", out)                     # fine, just not loaded yet
        self.assertEqual(back.call_args[0][2], ["nodesc@x"])


def gnome_installs_update(update: Path, dest: Path):
    """What GNOME Shell does at login with a downloaded update (extensionSystem.js,
    _installExtensionUpdates): empty the extension's folder, then move the update in."""
    def empty(folder, itself):
        for child in list(folder.iterdir()):
            if child.is_dir() and not child.is_symlink():
                empty(child, True)
            else:
                child.unlink()
        if itself:
            folder.rmdir()
    try:
        empty(dest, False)
        for child in list(update.iterdir()):
            shutil.move(child, dest / child.name)
    except OSError:
        pass                                    # GNOME logs it and goes on


class PinnedReleaseTest(Base):
    """The release a profile pins stays, whatever GNOME's own updater does."""
    UUID, SHA = "blur@x", "ab" * 32

    def setUp(self):
        super().setUp()
        self.store = Store(self.paths)
        self.addCleanup(delete_tree, self.paths.store, True)

    def release(self, folder: Path, version: int):
        write(folder / "metadata.json", json.dumps({"uuid": self.UUID, "version": version}))
        write(folder / "ui" / "extension.js", f"// {version}\n")

    def install(self):
        """themer's part: the pinned release from the store, as extensions.gnome.org gives it."""
        pin = {"version": 78, "version_tag": 1, "sha256": self.SHA}
        warned = []
        pc = mock.Mock(store=self.store, offline=False, shell_major="50", paths=self.paths,
                       console=mock.Mock(warn=warned.append),
                       facts={"pins": mock.Mock(lock={"extensions": {self.UUID: pin}}, learned={}, quiet=True)})
        with mock.patch.object(extensions.fetch, "fetch", return_value=("zip", self.SHA)), \
                mock.patch.object(extensions.archive, "extract", lambda _z, out: self.release(out, 78)):
            return extensions.Extensions()._from_ego(pc, self.UUID, {}), warned

    def update(self) -> Path:
        folder = self.home / "extension-updates" / self.UUID
        self.release(folder, 80)
        return folder

    def test_gnomes_updater_cant_replace_it(self):
        built, warned = self.install()
        gnome_installs_update(self.update(), built)
        self.assertEqual(extensions.metadata(built)["version"], 78)
        self.assertEqual((built / "ui" / "extension.js").read_text(), "// 78\n")
        self.assertEqual(self.install(), (built, []))
        self.assertEqual(warned, [])

    def test_a_replaced_one_is_put_back_beside_it(self):
        built, _ = self.install()
        delete_tree(built)
        self.release(built, 80)                 # what an earlier themer let happen
        again, warned = self.install()
        self.assertNotEqual(again, built)
        self.assertEqual(extensions.metadata(again)["version"], 78)
        self.assertEqual(extensions.metadata(built)["version"], 80)     # the shell has it loaded
        self.assertEqual(len(warned), 1)
        self.assertEqual(self.install(), (again, []))
        profile = mock.Mock(lock={"extensions": {self.UUID: {"version": 78, "sha256": self.SHA}}})
        self.assertEqual(choices.profile_copy(profile, self.UUID, "ego", self.store.path)[1]["version"], 78)

    def test_one_from_an_earlier_themer_is_protected_too(self):
        built = self.store.path("extensions", self.UUID, f"v78-{self.SHA[:12]}")
        self.release(built, 78)
        self.install()
        gnome_installs_update(self.update(), built)
        self.assertEqual(extensions.metadata(built)["version"], 78)
