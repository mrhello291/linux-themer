"""The Shortcuts area: found in the extensions' own settings, changed or switched off in the overlay,
and compared with every other shortcut in use. Uses the "alpha" profile from the engine test."""
import unittest

from themer.core.errors import ManifestError
from themer.inspect import catalog, view
from themer.manifest import loader, overlay
from themer.modules import BY_NAME, shortcuts
from themer.platform import accelerators as acc
from themer.platform.keybindings import Binding, looks_like_one, words
from themer.ui import render
from themer.ui.state import DETAILS, ITEMS, State
from tests.unit.test_engine import write
from tests.unit.test_inspect import Base, desktop_files

BASE = "/org/gnome/shell/extensions/hello/"
OPEN, GREET = "hello@alpha/open-hello", "hello@alpha/greet"
SCHEMA = """<schemalist><schema id="org.gnome.shell.extensions.hello" path="/org/gnome/shell/extensions/hello/">
  <key name="open-hello" type="as"><default><![CDATA[['<Super>h']]]></default><summary>Hello panel</summary></key>
  <key name="greet" type="as"><default>['&lt;Super&gt;j']</default>
    <summary>Keybinding to greet someone</summary></key>
  <key name="apps" type="as"><default>['Plank', 'Conky']</default><summary>Apps to leave alone</summary></key>
  <key name="none" type="as"><default>[]</default></key>
  <key name="greeting" type="s"><default>''</default></key>
</schema></schemalist>"""


class AcceleratorsTest(unittest.TestCase):
    def test_what_people_type(self):
        for text, want, shown in (("super+shift+e", "<Super><Shift>e", "Super+Shift+E"),
                                  ("Shift + SUPER + e", "<Super><Shift>e", "Super+Shift+E"),
                                  ("ctrl alt t", "<Control><Alt>t", "Ctrl+Alt+T"),
                                  ("super+/", "<Super>slash", "Super+/"), ("win+[", "<Super>bracketleft", "Super+["),
                                  ("super+pgup", "<Super>Page_Up", "Super+PgUp"), ("f5", "F5", "F5"),
                                  ("<Shift><Super>E", "<Super><Shift>e", "Super+Shift+E")):
            with self.subTest(text):
                self.assertEqual(acc.typed(text), want)
                self.assertEqual(acc.label(want), shown)

    def test_what_cant_be_one(self):
        for text in ("", "e", "shift+e", "super+", "super+a+b", "super+foo", "<Hyperr>e", "super+?"):
            with self.subTest(text), self.assertRaises(ValueError):
                acc.typed(text)

    def test_one_shortcut_has_many_spellings(self):
        same = {acc.canon(a) for a in ("<Super><Shift>e", "<Shift><Super>E", "<Shift><Mod4>e")}
        self.assertEqual(same, {"super+shift+e"})
        self.assertEqual(acc.canon("<Primary>c"), acc.canon("<Control>c"))
        self.assertEqual(acc.canon("not one"), "")

    def test_telling_shortcuts_from_other_lists(self):
        self.assertTrue(all(map(looks_like_one, ("<Super>e", "F5", "XF86Mail", "Print"))))
        self.assertFalse(any(map(looks_like_one, ("Plank", "org.gnome.Nautilus", "", "two words"))))
        self.assertEqual(words("Keybinding to toggle the menu", "x"), "Toggle the menu")
        self.assertEqual(words("", "open-it"), "Open it")


class ShortcutsBase(Base):
    def setUp(self):
        super().setUp()
        self.ext = self.profiles / "alpha" / "extensions" / "hello@alpha"
        write(self.ext / "schemas" / "org.gnome.shell.extensions.hello.gschema.xml", SCHEMA)
        self.dconf.bound = [Binding("/custom0/binding", "<Super><Shift>e", "Power Off", "your own shortcut"),
                            Binding("/org/gnome/shell/keybindings/toggle-quick-settings", "<Super>s", "Quick settings")]

    def save(self, disabled=(), **tables):
        self.overlay_file.parent.mkdir(parents=True, exist_ok=True)
        overlay.update(self.overlay_file, disabled=list(disabled), **tables)

    def area(self):
        return view.build(self.app, self.full()).area("shortcuts")

    def row(self, sid=OPEN):
        return next(i for i in self.area().items if i.key == f"shortcuts/{sid}")

    def state(self, *keys):
        st = State.new(view.build(self.app, self.full()))
        st.area_index = [a.name for a in st.areas].index("shortcuts")
        st.focus = ITEMS
        for k in keys:
            st.key(k)
        return st

    @staticmethod
    def drawn(st):
        scr = render.TextScreen(30, 120)
        render.draw(scr, st)
        return scr.text()


class ShortcutsTest(ShortcutsBase):
    def test_found_in_the_schema(self):
        rows = self.area().items
        self.assertEqual([(i.title, i.value, i.summary, i.state) for i in rows],
                         [("Hello panel", "<Super>h", "Super+H", "as it comes"),
                          ("Greet someone", "<Super>j", "Super+J", "as it comes")])

    def test_as_it_comes_is_never_written(self):
        self.apply()
        self.assertIsNone(self.dconf.read(BASE + "open-hello"))

    def test_change_switch_off_and_back(self):
        before = dict(self.dconf.values), desktop_files(self.home)
        self.save(shortcuts={OPEN: "<Super>p"}, disabled=[f"shortcuts/{GREET}"])
        self.assertEqual((self.row().state, self.row(GREET).state), ("not applied", "off at the next apply"))
        self.apply()
        self.assertEqual(self.dconf.read(BASE + "open-hello"), "['<Super>p']")
        self.assertEqual(self.dconf.read(BASE + "greet"), "@as []")
        self.assertEqual((self.row().state, self.row().summary), ("applied", "Super+P"))
        self.assertEqual((self.row(GREET).state, self.row(GREET).on), ("off", False))
        self.save(shortcuts={})
        self.apply()
        self.assertIsNone(self.dconf.read(BASE + "open-hello"))
        self.assertIsNone(self.dconf.read(BASE + "greet"))
        self.executor_remove()
        self.assertEqual((dict(self.dconf.values), desktop_files(self.home)), before)

    def executor_remove(self):
        from themer.engine.executor import Executor
        from themer.state.journal import Journal
        self.assertTrue(Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal)).remove_all().ok)

    def test_the_whole_area_off_switches_each_one_off(self):
        self.save(disabled=["shortcuts"])
        self.apply()
        self.assertEqual({self.dconf.read(BASE + k) for k in ("open-hello", "greet")}, {"@as []"})
        self.assertFalse(self.area().on)

    def test_a_settings_file_says_how_it_comes_and_your_choice_wins(self):
        write(self.profiles / "alpha" / "extensions.d" / "hello.ini",
              "[org/gnome/shell/extensions/hello]\ngreeting='hi'\nopen-hello=['<Super>y']\n")
        self.assertEqual(self.row().comes, "<Super>y")
        self.apply()
        self.assertEqual(self.dconf.read(BASE + "open-hello"), "['<Super>y']")
        self.save(shortcuts={OPEN: "<Super>p"})
        self.apply()                                    # one area sets the key, not two
        self.assertEqual(self.dconf.read(BASE + "open-hello"), "['<Super>p']")
        self.assertEqual(self.dconf.read(BASE + "greeting"), "'hi'")

    def test_nothing_for_an_extension_that_is_off(self):
        self.save(shortcuts={OPEN: "<Super>p"}, disabled=["extensions/hello@alpha"])
        self.apply()
        self.assertIsNone(self.dconf.read(BASE + "open-hello"))
        self.assertEqual(self.row().state, "its extension is off")

    def test_a_clash_is_said_everywhere(self):
        self.save(shortcuts={OPEN: "<Shift><Super>e", GREET: "<Super>s"})
        row = self.row()
        self.assertEqual(row.summary, 'Super+Shift+E · also "Power Off" (your own shortcut)')
        self.assertTrue(row.notes[0].startswith("! Super+Shift+E is also"))
        pc = self.app.plan_context(self.app.load_profile("alpha"))
        self.assertEqual([f.status for f in BY_NAME["shortcuts"].checks(pc)], ["warn", "warn"])
        BY_NAME["shortcuts"].plan(pc)
        self.assertEqual(len([n for n in pc.notices if "only one of them" in n]), 2)

    def test_a_key_the_profile_moves_away_is_free(self):
        self.save(shortcuts={GREET: "<Super>s"})
        self.assertIn("also", self.row(GREET).summary)
        toml = self.profiles / "alpha" / "theme.toml"
        toml.write_text(toml.read_text() + '\n["settings"]\n' if "[settings]" not in toml.read_text() else
                        toml.read_text().replace("[settings]", "[settings]\n\"/org/gnome/shell/keybindings/"
                                                 "toggle-quick-settings\" = \"['<Super>q']\"", 1))
        self.assertNotIn("also", self.row(GREET).summary)

    def test_two_of_the_profiles_own(self):
        self.save(shortcuts={OPEN: "<Super>j"})
        self.assertIn('also "Greet someone" (Hello)', self.row().summary)

    def test_set_outside_themer(self):
        self.apply()
        self.dconf.write(BASE + "open-hello", "['<Super>k']")
        self.assertEqual((self.row().state, self.row().summary), ("set outside themer", "Super+K"))

    def test_overlay_values_are_checked(self):
        for value in ('""', "3", '"Plank"'):
            write(self.overlay_file, f'[shortcuts]\n"{OPEN}" = {value}\n')
            with self.subTest(value), self.assertRaises(ManifestError):
                shortcuts.shortcuts(self.full())
        write(self.profiles / "alpha" / "theme.toml", '[theme]\nname = "Alpha"\n[shortcuts]\na = "<Super>b"\n')
        self.overlay_file.unlink()
        with self.assertRaises(ManifestError):          # yours to choose, not a profile's
            loader.load("alpha", self.paths, self.config)


class ShortcutsUiTest(ShortcutsBase):
    def test_typing_one(self):
        st = self.state("e", *"super+p", "enter")
        self.assertEqual(st.wanted_shortcuts, {OPEN: "<Super>p"})
        self.assertTrue(st.dirty)
        self.assertIn("→ Super+P (unsaved)", self.drawn(st))
        st.key("u")
        self.assertFalse(st.dirty)

    def test_what_the_prompt_says(self):
        self.assertIn('Super+S: also "Quick settings" (GNOME)', self.drawn(self.state("e", *"super+s")))
        self.assertIn("Super+Y: free", self.drawn(self.state("e", *"super+y")))
        self.assertIn('also "Greet someone"', self.drawn(self.state("e", *"super+j")))
        st = self.state("e", "y", "enter")
        self.assertEqual(st.entry, "y", "a wrong one stays, to be corrected")
        self.assertIn("is for typing", self.drawn(st))
        st.key("esc")
        self.assertFalse(st.dirty)

    def test_back_to_how_it_comes(self):
        self.save(shortcuts={OPEN: "<Super>p"})
        self.assertEqual(self.state("e", "enter").wanted_shortcuts, {})
        self.assertEqual(self.state("e", *"super+h", "enter").wanted_shortcuts, {})
        self.assertFalse(self.state("e", *"super+p", "enter").dirty)

    def test_typing_switches_it_on_again(self):
        self.save(disabled=[f"shortcuts/{OPEN}"])
        st = self.state("e", *"super+p", "enter")
        self.assertEqual((st.wanted, st.wanted_shortcuts), ([], {OPEN: "<Super>p"}))

    def test_a_clash_with_one_thats_off_is_none(self):
        st = self.state("down", "space", "up", "e", *"super+j")
        self.assertIn("Super+J: free", self.drawn(st))

    def test_e_elsewhere_and_with_the_area_off(self):
        st = State.new(view.build(self.app, self.full()))
        st.key("e")
        self.assertIsNone(st.entry)
        self.save(disabled=["shortcuts"])
        st = self.state("e")
        self.assertIsNone(st.entry)
        self.assertIn("switch it on first", st.message)
        self.assertEqual(self.state("right").focus, DETAILS)


if __name__ == "__main__":
    unittest.main()
