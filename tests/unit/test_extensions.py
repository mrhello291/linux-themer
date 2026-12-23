"""Extensions beyond the profile: installed ones, [add], incompatibilities, failures."""
import json
import shutil
import unittest
from pathlib import Path
from unittest import mock

from themer.commands import inspect as inspect_cmd
from themer.core.errors import ThemerError
from themer.core.fs import delete_tree
from themer.engine import planner
from themer.inspect import view
from themer.manifest import overlay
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


class FailuresTest(Base):
    def test_failures_are_recorded_and_forgotten(self):
        records.record_failure(self.paths, "a@x", "boom")
        self.assertEqual(records.failures(self.paths)["extensions/a@x"]["error"], "boom")
        records.forget_failure(self.paths, "a@x")
        self.assertEqual(records.failures(self.paths), {})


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


if __name__ == "__main__":
    unittest.main()
