"""The Apps area: GTK (its theme from gtk-3.0/settings.ini), Qt, Flatpak, the snap check,
single apps in apps/<name>/ (found however they were installed), and scripts.

Uses the "alpha" profile from the engine test, with apps added here. Snap folders are
pointed at temporary ones, so the host's own snaps never show up."""
import os
from unittest import mock

from themer.core.errors import ManifestError
from themer.engine.executor import Executor
from themer.inspect import catalog, view
from themer.modules import BY_NAME, apps
from themer.state.journal import Journal
from themer.ui import render
from themer.ui.state import ITEMS, State
from tests.unit.test_engine import write
from tests.unit.test_inspect import Base

APPS = BY_NAME["apps"]
GTK_THEME = "/org/gnome/desktop/interface/gtk-theme"
OPACITY = "/org/example/demo/opacity"


def launcher(folder, did):
    write(folder / f"{did}.desktop", f"[Desktop Entry]\nType=Application\nName={did}\nExec={did}\n")


def script(path, body):
    write(path, "#!/bin/sh\n" + body)
    path.chmod(0o755)


class AppsBase(Base):
    def setUp(self):
        super().setUp()
        self.alpha = self.profiles / "alpha"
        tmp = self.home.parent
        self.snap_launchers = tmp / "snapd" / "applications"
        self.snap_themes = tmp / "gtk-common-themes"
        self.snap_launchers.mkdir(parents=True)
        for patch in (mock.patch.object(apps, "SNAP_LAUNCHERS", self.snap_launchers),
                      mock.patch.object(apps, "SNAP_THEMES", self.snap_themes)):
            patch.start()
            self.addCleanup(patch.stop)
        self.flatpak_launchers = self.paths.data_home / "flatpak" / "exports" / "share" / "applications"
        # a single app, installed with the system (a launcher in ~/.local/share/applications)
        demo = self.alpha / "apps" / "demo"
        write(demo / "app.toml", 'name = "Demo"\ndescription = "A demo app, dimmed"\nid = ["org.example.Demo"]\n')
        write(demo / "dconf.ini", "[org/example/demo]\nopacity=0.5\n")
        write(demo / "config" / "demo" / "settings.json", '{"dark": true}\n')
        launcher(self.paths.applications, "org.example.Demo")
        write(self.alpha / "qt" / "env.conf", "# Qt apps through XWayland.\nQT_QPA_PLATFORM=xcb;wayland\n")

    def remove(self):
        Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal)).remove_all()

    def items(self):
        cat = view.build(self.app, self.full())
        return {i.key: i for i in cat.area("apps").items}, cat.area("apps")

    def snaps(self, *names):
        for n in names:
            launcher(self.snap_launchers, f"{n}_{n}")


class EveryAppFolderTest(AppsBase):
    """An app folder that's for every app: listed with GTK and Qt, with files outside ~/.config."""

    def setUp(self):
        super().setUp()
        self.tabs = self.alpha / "apps" / "tabs"
        write(self.tabs / "app.toml", 'name = "Tabs"\ndescription = "Tabs on the side"\nevery-app = true\n')
        write(self.tabs / "env.conf", "GTK_PATH=x\n")
        write(self.tabs / "home" / ".local" / "lib" / "tabs" / "tabs.so", "code")

    def test_one_row_for_all_of_it(self):
        self.apply()
        so, env = self.home / ".local/lib/tabs/tabs.so", self.home / ".config/environment.d/60-themer-app-tabs.conf"
        self.assertEqual((so.read_text(), env.read_text()), ("code", "GTK_PATH=x\n"))
        items, _ = self.items()
        row = items["apps/tabs"]
        self.assertEqual((row.group, row.state, len(row.changes)), ("", "applied", 2))
        self.assertIn("1 file in your home folder", row.source)
        self.assertEqual(items["apps/demo"].group, "single")
        self.disable("apps/tabs")
        self.apply()
        self.assertFalse(so.exists() or so.is_symlink() or env.is_symlink())

    def test_in_the_overlay_its_added_by_you(self):
        write(self.paths.overlay("alpha") / "apps" / "mine" / "app.toml", "every-app = true\n")
        write(self.paths.overlay("alpha") / "apps" / "mine" / "home" / ".minerc", "x")
        self.assertEqual(self.items()[0]["apps/mine"].group, "added")

    def test_not_about_one_app_too(self):
        write(self.tabs / "app.toml", 'every-app = true\nid = "org.example.Demo"\n')
        with self.assertRaises(ManifestError):
            apps.app_folders(self.full(), self.paths)


class GtkThemeTest(AppsBase):
    def test_the_theme_name_in_settings_ini_also_sets_gnomes_setting(self):
        self.apply()
        self.assertEqual(self.dconf.read(GTK_THEME), "'Adwaita-dark'")
        self.assertIn("gtk-theme-name=Adwaita-dark", (self.home / ".config/gtk-3.0/settings.ini").read_text())
        items, _ = self.items()
        self.assertEqual(items["apps/gtk-3.0"].state, "applied")
        self.assertIn("on Adwaita-dark", items["apps/gtk-3.0"].source)
        self.assertIn("set /org/gnome/desktop/interface/gtk-theme = 'Adwaita-dark'",
                      [c.text for c in items["apps/gtk-3.0"].changes])
        self.assertNotIn("apps/gtk-theme", items)            # one item with the CSS, not a row of its own

    def test_switching_gtk3_off_takes_the_theme_with_it(self):
        self.apply()
        self.disable("apps/gtk-3.0")
        self.apply()
        self.assertIsNone(self.dconf.read(GTK_THEME))
        self.assertFalse((self.home / ".config/gtk-3.0/gtk.css").exists())
        self.assertTrue((self.home / ".config/gtk-4.0/gtk.css").is_symlink())

    def test_the_old_key_is_refused_with_the_way_out(self):
        write(self.alpha / "theme.toml", (self.alpha / "theme.toml").read_text() + '[gtk]\ntheme = "Yaru"\n')
        with self.assertRaisesRegex(ManifestError, "gtk-theme-name=Yaru in gtk-3.0/settings.ini"):
            APPS.items(self.full(), self.paths)

    def test_old_switches_mean_the_same_thing(self):
        self.disable("gtk/gtk-4.0", "flatpak/access")
        self.assertEqual(self.full().disabled, ("apps/gtk-4.0", "apps/flatpak"))
        self.disable("gtk")
        self.assertEqual(self.full().disabled, ("apps/gtk-3.0", "apps/gtk-4.0", "apps/gtk-settings"))


class LayoutTest(AppsBase):
    def test_groups_and_order(self):
        self.snaps("firefox")
        write(self.paths.overlay("alpha") / "apps" / "mine" / "dconf.ini", "[org/example/mine]\nx=1\n")
        items = next(a for a in catalog.areas(self.full(), self.paths) if a.name == "apps").items
        self.assertEqual([(i.key, i.group) for i in items],
                         [("apps/gtk-3.0", ""), ("apps/gtk-4.0", ""), ("apps/qt", ""),
                          ("apps/flatpak", "sandboxed"), ("apps/snap", "sandboxed"),
                          ("apps/demo", "single"), ("apps/mine", "added")])
        by = {i.key: i for i in items}
        self.assertEqual((by["apps/demo"].title, by["apps/demo"].description), ("Demo", "A demo app, dimmed"))
        self.assertEqual(by["apps/demo"].source, "apps/demo/ · settings (1 key), 1 config file")
        self.assertEqual(by["apps/qt"].description, "Qt apps through XWayland.")
        self.assertTrue(by["apps/snap"].check and by["apps/snap"].locked)

    def test_no_snap_row_without_snap_apps(self):
        self.assertNotIn("apps/snap", {i.key for i in APPS.items(self.full(), self.paths)})

    def test_folder_names_the_other_parts_use_are_refused(self):
        write(self.alpha / "apps" / "flatpak" / "dconf.ini", "[a]\nb=1\n")
        with self.assertRaisesRegex(ManifestError, "can't be called that"):
            APPS.items(self.full(), self.paths)

    def test_a_bad_app_toml(self):
        write(self.alpha / "apps" / "demo" / "app.toml", 'name = "Demo"\nicon = "x"\n')
        with self.assertRaisesRegex(ManifestError, "unknown key 'icon'"):
            APPS.items(self.full(), self.paths)


class SingleAppTest(AppsBase):
    def test_installed_with_the_system(self):
        self.apply()
        self.assertEqual(self.dconf.read(OPACITY), "0.5")
        link = self.home / ".config/demo/settings.json"
        self.assertTrue(link.is_symlink())                   # linked: edits stay live
        self.assertEqual(link.resolve(), (self.alpha / "apps/demo/config/demo/settings.json").resolve())
        self.assertTrue((self.home / ".config/environment.d/60-themer-qt.conf").is_symlink())
        items, _ = self.items()
        self.assertEqual(items["apps/demo"].state, "applied")
        self.assertEqual(items["apps/demo"].notes, ["Found as installed with the system (org.example.Demo)"])

    def test_a_flatpak_gets_copies_where_its_sandbox_reads_them(self):
        os.remove(self.paths.applications / "org.example.Demo.desktop")
        launcher(self.flatpak_launchers, "org.example.Demo")
        self.apply()
        copy = self.home / ".var/app/org.example.Demo/config/demo/settings.json"
        self.assertTrue(copy.is_file() and not copy.is_symlink())
        self.assertFalse((self.home / ".config/demo").exists())
        items, _ = self.items()
        self.assertEqual(items["apps/demo"].notes, ["Found as a Flatpak (org.example.Demo)"])

    def test_a_snap_gets_copies_once_it_has_run(self):
        os.remove(self.paths.applications / "org.example.Demo.desktop")
        write(self.alpha / "apps" / "demo" / "app.toml", 'name = "Demo"\nid = "demo"\n')
        self.snaps("demo")
        with mock.patch.object(apps, "app_dirs", lambda paths: [self.snap_launchers]):
            pc = self.app.plan_context(self.app.load_profile("alpha"))
            APPS.plan(pc)
            self.assertTrue(any("hasn't been opened yet" in n for n in pc.notices))
            (self.home / "snap/demo/7").mkdir(parents=True)
            (self.home / "snap/demo/current").symlink_to("7")
            self.apply()
        copy = self.home / "snap/demo/7/.config/demo/settings.json"
        self.assertTrue(copy.is_file() and not copy.is_symlink())

    def test_not_installed_changes_nothing(self):
        os.remove(self.paths.applications / "org.example.Demo.desktop")
        self.apply()
        self.assertIsNone(self.dconf.read(OPACITY))
        items, _ = self.items()
        self.assertEqual(items["apps/demo"].state, "not installed here")
        self.assertIn("looked for org.example.Demo", items["apps/demo"].notes[0])

    def test_switched_off_and_removed(self):
        self.apply()
        self.disable("apps/demo")
        self.apply()
        self.assertIsNone(self.dconf.read(OPACITY))
        self.assertFalse(os.path.lexists(self.home / ".config/demo/settings.json"))
        self.disable()
        self.apply()
        self.remove()
        self.assertIsNone(self.dconf.read(OPACITY))
        self.assertIsNone(self.dconf.read(GTK_THEME))
        self.assertFalse(os.path.lexists(self.home / ".config/environment.d/60-themer-qt.conf"))

    def test_every_op_is_tagged_with_an_apps_item(self):
        keys = {i.key for i in APPS.items(self.full(), self.paths)}
        pc = self.app.plan_context(self.app.load_profile("alpha"))
        for op in APPS.plan(pc):
            self.assertIn(op.item_key, keys, op.describe())


class ScriptTest(AppsBase):
    def setUp(self):
        super().setUp()
        demo = self.alpha / "apps" / "demo"
        script(demo / "apply", 'echo "$THEMER_APP $THEMER_APP_COPIES" > "$THEMER_HOME/demo-ran"\n')
        script(demo / "remove", 'rm -f "$THEMER_HOME/demo-ran"\n')
        script(demo / "check", 'test -f "$THEMER_HOME/demo-ran"\n')

    def test_an_apps_script_runs_after_its_settings_and_is_undone(self):
        _, ops = self.apply()
        demo = [op for op in ops if op.item_key == "apps/demo"]
        self.assertEqual(demo[-1].kind, "run")
        self.assertEqual((self.home / "demo-ran").read_text(), "Demo system:org.example.Demo\n")
        items, _ = self.items()
        self.assertEqual(items["apps/demo"].state, "applied")
        self.assertIn("script + check", items["apps/demo"].source)
        self.remove()
        self.assertFalse((self.home / "demo-ran").exists())

    def test_a_check_that_fails_runs_it_again(self):
        self.apply()
        os.remove(self.home / "demo-ran")
        items, _ = self.items()
        self.assertEqual(items["apps/demo"].state, "needs repair")
        self.apply()
        self.assertTrue((self.home / "demo-ran").exists())

    def test_without_a_remove_script_it_says_so(self):
        os.remove(self.alpha / "apps" / "demo" / "remove")
        items, _ = self.items()
        self.assertIn("no remove script: can't be undone", items["apps/demo"].source)
        self.assertTrue(any("can't be undone" in c.text for c in items["apps/demo"].changes))

    def test_profile_scripts_have_a_folder_each(self):
        script(self.alpha / "scripts" / "tidy" / "apply", '# Tidies up.\ntouch "$THEMER_HOME/tidy"\n')
        script(self.alpha / "scripts" / "tidy" / "remove", 'rm -f "$THEMER_HOME/tidy"\n')
        items = {i.key: i for i in BY_NAME["scripts"].items(self.full(), self.paths)}
        self.assertEqual(items["scripts/tidy"].description, "Tidies up.")
        self.apply()
        self.assertTrue((self.home / "tidy").exists())
        self.disable("scripts/tidy")
        self.apply()
        self.assertFalse((self.home / "tidy").exists())

    def test_the_old_hooks_folder_is_refused_with_the_way_out(self):
        script(self.alpha / "hooks" / "apply", "true\n")
        with self.assertRaisesRegex(ManifestError, "move hooks/apply"):
            BY_NAME["scripts"].items(self.full(), self.paths)

    def test_the_old_hooks_section_says_its_new_name(self):
        write(self.alpha / "theme.toml", (self.alpha / "theme.toml").read_text() + "[hooks]\nenable = true\n")
        with self.assertRaisesRegex(ManifestError, r"\[hooks\] is now \[scripts\]"):
            self.full()

    def test_scripts_can_be_switched_off_for_the_profile(self):
        write(self.alpha / "theme.toml", (self.alpha / "theme.toml").read_text() + "[scripts]\nenable = false\n")
        self.apply()
        self.assertFalse((self.home / "demo-ran").exists())


class SnapCheckTest(AppsBase):
    def test_what_reaches_snaps(self):
        self.snaps("firefox", "spotify")
        (self.snap_themes / "themes" / "Adwaita-dark").mkdir(parents=True)
        items, _ = self.items()
        snap = items["apps/snap"]
        self.assertEqual(snap.state, "partly reaches them")
        self.assertEqual(snap.changes, [])
        self.assertEqual(snap.notes[0], "2 snap apps: firefox, spotify")
        self.assertIn("GTK 3 theme Adwaita-dark: it's in the gtk-common-themes snap", snap.notes[1])
        self.assertTrue(snap.notes[2].startswith("! Icon theme Alpha-Icons: snaps can't read"))

    def test_everything_reaches_them(self):
        self.snaps("firefox")
        (self.snap_themes / "themes" / "Adwaita-dark").mkdir(parents=True)
        (self.snap_themes / "icons" / "Alpha-Icons").mkdir(parents=True)
        items, _ = self.items()
        self.assertEqual(items["apps/snap"].state, "the theme reaches them")


class UiTest(AppsBase):
    def test_the_apps_area(self):
        self.snaps("firefox")
        self.apply()
        st = State.new(view.build(self.app, self.full()))
        st.area_index = [a.name for a in st.areas].index("apps")
        st.focus = ITEMS
        scr = render.TextScreen(34, 110)
        render.draw(scr, st)
        text = scr.text()
        self.assertRegex(text, r"│ ● Apps +5 │")             # the check isn't a part of the profile
        for heading in ("Every app", "Sandboxed apps", "Single apps"):
            self.assertIn(heading, text)
        self.assertIn(" i  Snap apps", text)
        st.item_index = [i.key for i in st.items].index("apps/snap")
        st.key("space")
        self.assertIn("is a check", st.message)
        self.assertFalse(st.dirty)
