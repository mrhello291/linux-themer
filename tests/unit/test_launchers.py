"""The Launchers area: the profile's own launchers (and {profile} in them), ones that start at
login, hidden ones, the dock's pinned apps, the icon fix, and the old names.

Launcher folders are pointed at temporary ones, so the host's own launchers never count."""
from unittest import mock

from themer.core.errors import ManifestError
from themer.engine.executor import Executor
from themer.inspect import catalog, view
from themer.modules import BY_NAME, launchers
from themer.state.journal import Journal
from tests.unit.test_engine import write
from tests.unit.test_inspect import Base

AREA = BY_NAME["launchers"]
FAVORITES = "/org/gnome/shell/favorite-apps"


def entry(path, name, extra=""):
    write(path, f"[Desktop Entry]\nType=Application\nName={name}\nExec={name.lower()}\n{extra}")


class LaunchersBase(Base):
    def setUp(self):
        super().setUp()
        self.alpha = self.profiles / "alpha"
        self.system = self.home.parent / "system-applications"
        self.system.mkdir()
        patch = mock.patch.object(launchers, "app_dirs", lambda paths: [paths.applications, self.system])
        patch.start()
        self.addCleanup(patch.stop)

    def section(self, body: str):
        toml = self.alpha / "theme.toml"
        toml.write_text(toml.read_text().replace("[launchers]\nfix-icons = false\n", f"[launchers]\n{body}\n"))

    def remove(self):
        Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal)).remove_all()

    def items(self):
        return {i.key: i for i in view.build(self.app, self.full()).area("launchers").items}


class OwnLaunchersTest(LaunchersBase):
    def test_own_and_autostart_launchers_are_linked_and_removed(self):
        entry(self.alpha / "launchers" / "notes.desktop", "Notes", "Comment=Quick notes\n")
        entry(self.alpha / "launchers" / "autostart" / "sync.desktop", "Sync")
        self.apply()
        notes = self.paths.applications / "notes.desktop"
        sync = self.paths.config_home / "autostart" / "sync.desktop"
        self.assertTrue(notes.is_symlink() and sync.is_symlink())
        items = self.items()
        self.assertEqual((items["launchers/notes.desktop"].title, items["launchers/notes.desktop"].description),
                         ("Notes", "Quick notes"))
        self.assertEqual(items["launchers/autostart/sync.desktop"].group, "autostart")
        self.assertEqual(items["launchers/notes.desktop"].state, "applied")
        self.remove()
        self.assertFalse(notes.exists() or sync.exists())

    def test_profile_in_a_launcher_is_the_folder_its_in(self):
        entry(self.alpha / "launchers" / "notes.desktop", "Notes", "Exec={profile}/bin/notes --new\n")
        self.apply()
        text = (self.paths.applications / "notes.desktop").read_text()
        self.assertIn(f"Exec={self.alpha / 'launchers'}/bin/notes --new", text)
        self.assertFalse((self.paths.applications / "notes.desktop").is_symlink())

    def test_a_file_that_isnt_a_launcher(self):
        write(self.alpha / "launchers" / "broken.desktop", "Name=Broken\n")
        with self.assertRaisesRegex(ManifestError, "not a launcher"):
            self.apply()

    def test_the_icon_fix_leaves_the_profiles_own_launchers_alone(self):
        self.section("fix-icons = true")
        entry(self.alpha / "launchers" / "red.desktop", "Red", "Icon=/opt/red.png\n")
        res, ops = self.apply()
        self.assertIn("Icon=/opt/red.png", (self.alpha / "launchers" / "red.desktop").read_text())
        self.assertFalse([op for op in ops if op.item_key == "launchers/fix-icons"])


class HiddenTest(LaunchersBase):
    def test_system_ones_get_a_copy_yours_get_the_key(self):
        entry(self.system / "fortune.desktop", "Fortune")
        mine = self.paths.applications / "mine.desktop"
        entry(mine, "Mine")
        self.section('hide = ["fortune", "mine.desktop", "nowhere"]')
        self.apply()
        copy = self.paths.applications / "fortune.desktop"
        self.assertIn("NoDisplay=true", copy.read_text())
        self.assertIn(launchers.MARK, copy.read_text())
        self.assertIn("NoDisplay=true", mine.read_text())
        items = self.items()
        self.assertEqual(items["launchers/hidden/fortune.desktop"].group, "hidden")
        self.assertEqual(items["launchers/hidden/nowhere.desktop"].state, "not installed here")
        self.assertEqual(items["launchers/hidden/fortune.desktop"].state, "applied")
        self.remove()
        self.assertFalse(copy.exists())
        self.assertNotIn("NoDisplay", mine.read_text())

    def test_hidden_and_fixed_is_only_hidden(self):
        # the profile's icon theme has "red" (aliases.txt), so Icon=/opt/red.png would be fixed
        entry(self.system / "red.desktop", "Red", "Icon=/opt/red.png\n")
        self.section('fix-icons = true\nhide = ["red"]')
        res, ops = self.apply()
        mine = [op for op in ops if op.id.endswith("red.desktop")]
        self.assertEqual([op.item_key for op in mine], ["launchers/hidden/red.desktop"])
        text = (self.paths.applications / "red.desktop").read_text()
        self.assertIn("NoDisplay=true", text)
        self.assertIn("Icon=/opt/red.png", text)
        # shown again: the icon fix takes it over
        self.disable("launchers/hidden/red.desktop")
        self.apply()
        text = (self.paths.applications / "red.desktop").read_text()
        self.assertNotIn("NoDisplay=true", text)
        self.assertIn("Icon=red", text)

    def test_the_icon_fix_skips_a_launcher_you_deleted(self):
        # Hidden=true in your folder deletes the system's launcher (the spec): nothing to fix
        entry(self.system / "red.desktop", "Red", "Icon=/opt/red.png\n")
        mine = self.paths.applications / "red.desktop"
        write(mine, "[Desktop Entry]\nHidden=true\n")
        self.section("fix-icons = true")
        res, ops = self.apply()
        self.assertFalse([op for op in ops if op.item_key == "launchers/fix-icons"])
        self.assertEqual(mine.read_text(), "[Desktop Entry]\nHidden=true\n")

    def test_reapplying_changes_nothing(self):
        entry(self.system / "fortune.desktop", "Fortune")
        self.section('hide = ["fortune"]')
        self.apply()
        res, _ = self.apply()
        self.assertEqual((res.applied, res.undone), (0, 0))


class DockTest(LaunchersBase):
    def test_pinned_apps_in_order_and_put_back(self):
        self.dconf.write(FAVORITES, "['org.gnome.Nautilus.desktop']")
        entry(self.system / "firefox_firefox.desktop", "Firefox")
        self.section('dock = ["firefox_firefox", "org.gnome.Ptyxis.desktop"]')
        self.apply()
        self.assertEqual(self.dconf.read(FAVORITES), "['firefox_firefox.desktop', 'org.gnome.Ptyxis.desktop']")
        dock = self.items()["launchers/dock"]
        self.assertEqual(dock.summary, "2 apps")
        self.assertIn("org.gnome.Ptyxis.desktop", " ".join(dock.notes))
        self.remove()
        self.assertEqual(self.dconf.read(FAVORITES), "['org.gnome.Nautilus.desktop']")


class NamesTest(LaunchersBase):
    def test_the_area_and_its_groups(self):
        entry(self.alpha / "launchers" / "notes.desktop", "Notes")
        entry(self.alpha / "launchers" / "autostart" / "sync.desktop", "Sync")
        self.section('fix-icons = true\nhide = ["fortune"]\ndock = ["a"]')
        area = next(a for a in catalog.areas(self.full(), self.paths) if a.name == "launchers")
        self.assertEqual(area.module.title, "Launchers")
        self.assertEqual([(i.key, i.group) for i in area.items],
                         [("launchers/notes.desktop", ""), ("launchers/dock", ""), ("launchers/fix-icons", ""),
                          ("launchers/autostart/sync.desktop", "autostart"),
                          ("launchers/hidden/fortune.desktop", "hidden")])

    def test_old_names(self):
        self.disable("desktop/fix-icons", "desktop")
        self.assertEqual(self.full().disabled, ("launchers/fix-icons", "launchers"))
        toml = self.alpha / "theme.toml"
        toml.write_text(toml.read_text().replace("[launchers]", "[desktop-entries]"))
        with self.assertRaisesRegex(ManifestError, r"\[desktop-entries\] is now \[launchers\]"):
            self.full()

    def test_modules_desktop_off_still_means_launchers_off(self):
        toml = self.alpha / "theme.toml"
        toml.write_text(toml.read_text() + "[modules]\ndesktop = false\n")
        self.assertIs(self.full().section("modules")["launchers"], False)
        self.config["modules"] = {"desktop": False}
        pc = self.app.plan_context(self.full())
        self.assertFalse(AREA.active(pc))
