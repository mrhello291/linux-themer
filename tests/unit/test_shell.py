"""Shell themes: one folder per theme, the profile's and the ones added in the overlay; one in use.

Uses the "alpha" profile (shell/Alpha/) from the engine test, with more themes added here."""
import os

from themer.commands import inspect as inspect_cmd
from themer.core.errors import ManifestError, ThemerError
from themer.engine import planner
from themer.engine.executor import Executor
from themer.inspect import catalog, view
from themer.manifest import overlay
from themer.modules import BY_NAME
from themer.modules.shell import NAME_KEY
from themer.state.journal import Journal
from themer.ui import render
from themer.ui.state import ITEMS, State
from tests.unit.test_engine import write
from tests.unit.test_inspect import Base

SHELL = BY_NAME["shell"]


def theme(root, name, css="stage { color: green; }\n", extra=None):
    write(root / "shell" / name / "gnome-shell" / "gnome-shell.css", css)
    for rel, text in (extra or {}).items():
        write(root / "shell" / name / "gnome-shell" / rel, text)


class ShellBase(Base):
    def setUp(self):
        super().setUp()
        self.alpha = self.profiles / "alpha"
        theme(self.alpha, "Alpha-Solid", "/* No glass, for Power Saver. */\nstage { color: grey; }\n",
              {"assets/dot.svg": "<svg/>"})
        (self.alpha / "shell" / "Notes").mkdir()            # a folder without a theme in it: not listed
        theme(self.paths.overlay("alpha"), "Mine", "/* My own tweak. */\nstage { color: pink; }\n")

    def items(self):
        cat = view.build(self.app, self.full())
        return {i.key: i for i in cat.area("shell").items}, cat.area("shell")

    def pick(self, name):
        return inspect_cmd.pick(self.app, "alpha", "shell", name)

    def name(self):
        return self.dconf.read(NAME_KEY)

    def remove(self):
        Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal)).remove_all()


class LayoutTest(ShellBase):
    def test_themes_are_the_profiles_then_yours(self):
        items = catalog.areas(self.full(), self.paths)
        shell = next(a for a in items if a.name == "shell").items
        self.assertEqual([(i.key, i.group, i.pick) for i in shell],
                         [("shell/Alpha", "", "Alpha"), ("shell/Alpha-Solid", "", "Alpha-Solid"),
                          ("shell/Mine", "added", "Mine")])
        by = {i.key: i for i in shell}
        self.assertEqual(by["shell/Alpha-Solid"].description, "No glass, for Power Saver.")
        self.assertIn("the profile's default", by["shell/Alpha"].source)
        self.assertIn(".config/themer/overlay/alpha/shell/Mine", by["shell/Mine"].source)

    def test_nothing_from_elsewhere_on_the_computer(self):
        theme(self.home / ".themes", "Orchis-Dark")
        theme(self.home / ".local/share", "Yaru-Other")
        keys = {i.key for i in SHELL.items(self.full(), self.paths)}
        self.assertEqual(keys, {"shell/Alpha", "shell/Alpha-Solid", "shell/Mine"})

    def test_the_old_single_theme_layout_is_refused_with_the_way_out(self):
        write(self.alpha / "shell" / "gnome-shell.css", "stage {}\n")
        with self.assertRaisesRegex(ManifestError, r"move shell/\* to shell/<Name>/gnome-shell/"):
            SHELL.items(self.full(), self.paths)

    def test_default(self):
        self.assertEqual(SHELL.pick_default(self.full(), self.paths), "Alpha")
        write(self.alpha / "theme.toml", (self.alpha / "theme.toml").read_text()
              + '\n[shell]\ndefault = "Alpha-Solid"\n')
        self.assertEqual(SHELL.pick_default(self.full(), self.paths), "Alpha-Solid")

    def test_a_default_naming_no_theme_falls_back_and_doctor_says_so(self):
        write(self.alpha / "theme.toml", (self.alpha / "theme.toml").read_text() + '\n[shell]\ndefault = "Gone"\n')
        self.assertEqual(SHELL.pick_default(self.full(), self.paths), "Alpha")
        pc = self.app.plan_context(self.full())
        self.assertTrue(any("names no theme" in f.detail for f in SHELL.checks(pc)))

    def test_only_your_own_themes(self):
        import shutil
        shutil.rmtree(self.alpha / "shell")
        self.assertEqual([i.pick for i in SHELL.items(self.full(), self.paths)], ["Mine"])
        self.assertEqual(SHELL.pick_default(self.full(), self.paths), "Mine")


class PlanTest(ShellBase):
    def ops(self):
        pc = self.app.plan_context(self.app.load_profile("alpha"))
        return [o for o in planner.plan(pc) if o.module == "shell" or o.item_key.startswith("shell")], pc

    def test_every_theme_is_one_link_into_its_folder(self):
        ops, _ = self.ops()
        links = {o.spec["dest"]: o.spec["src"] for o in ops if o.kind == "link"}
        self.assertEqual(links, {
            str(self.paths.themes / "Alpha"): str(self.alpha / "shell/Alpha"),
            str(self.paths.themes / "Alpha-Solid"): str(self.alpha / "shell/Alpha-Solid"),
            str(self.paths.themes / "Mine"): str(self.paths.overlay("alpha") / "shell/Mine")})
        self.assertFalse([o for o in ops if o.kind == "generated"], "no generated folder for one layer")
        name = next(o for o in ops if o.kind == "dconf-key")
        self.assertEqual((name.spec["value"], name.item_key), ("'Alpha'", "shell/Alpha"))

    def test_the_pick_sets_the_name(self):
        self.pick("alpha-solid")                              # any case
        self.assertEqual(overlay.read_chosen(self.overlay_file), {"shell": "Alpha-Solid"})
        self.assertIn('[choose]\nshell = "Alpha-Solid"\n', self.overlay_file.read_text())
        ops, _ = self.ops()
        name = next(o for o in ops if o.kind == "dconf-key")
        self.assertEqual((name.spec["value"], name.item_key), ("'Alpha-Solid'", "shell/Alpha-Solid"))

    def test_a_pick_that_is_gone_falls_back_with_a_notice(self):
        overlay.update(self.overlay_file, chosen={"shell": "Deleted"})
        ops, pc = self.ops()
        self.assertEqual(next(o for o in ops if o.kind == "dconf-key").spec["value"], "'Alpha'")
        self.assertTrue(any("Deleted, isn't in the profile any more" in n for n in pc.notices))

    def test_your_files_for_the_profiles_theme_make_a_folder_of_links(self):
        write(self.paths.overlay("alpha") / "shell/Alpha/gnome-shell/gnome-shell.css", "stage { color: pink; }\n")
        ops, _ = self.ops()
        gen = [o for o in ops if o.kind == "generated"]
        self.assertEqual(len(gen), 1)
        self.apply()
        css = self.paths.themes / "Alpha/gnome-shell/gnome-shell.css"
        self.assertEqual(css.read_text(), "stage { color: pink; }\n")
        self.assertEqual(os.path.realpath(css),
                         str(self.paths.overlay("alpha") / "shell/Alpha/gnome-shell/gnome-shell.css"))


class LifecycleTest(ShellBase):
    def test_apply_switch_remove(self):
        mine_before = self.paths.themes / "Alpha"
        write(mine_before / "gnome-shell" / "gnome-shell.css", "/* a theme of the same name, mine */\n")
        self.dconf.write(NAME_KEY, "'Yaru-dark'")
        self.apply()
        self.assertEqual(self.name(), "'Alpha'")
        self.assertTrue((self.paths.themes / "Alpha").is_symlink())
        self.assertEqual((self.paths.themes / "Alpha-Solid/gnome-shell/assets/dot.svg").read_text(), "<svg/>")
        # switch: only the name changes, the links stay
        self.pick("Mine")
        res, _ = self.apply()
        self.assertEqual(self.name(), "'Mine'")
        self.assertTrue((self.paths.themes / "Alpha").is_symlink())
        # back to the default: the overlay forgets the pick
        self.pick("Alpha")
        self.assertEqual(overlay.read_chosen(self.overlay_file), {})
        self.apply()
        self.assertEqual(self.name(), "'Alpha'")
        self.remove()
        self.assertEqual(self.name(), "'Yaru-dark'")
        self.assertFalse((self.paths.themes / "Alpha").is_symlink())
        self.assertEqual((self.paths.themes / "Alpha/gnome-shell/gnome-shell.css").read_text(),
                         "/* a theme of the same name, mine */\n")
        self.assertFalse(os.path.lexists(self.paths.themes / "Mine"))

    def test_an_old_switch_for_the_one_theme_means_the_area(self):
        self.disable("shell/theme")
        p = self.full()
        self.assertEqual(p.disabled, ("shell",))
        self.assertEqual(catalog.unknown(p.disabled, catalog.areas(p, self.paths)), [])

    def test_pick_refusals(self):
        with self.assertRaisesRegex(ThemerError, "choices: Alpha, Alpha-Solid, Mine"):
            self.pick("Orchis")
        with self.assertRaisesRegex(ThemerError, "nothing to pick"):
            inspect_cmd.pick(self.app, "alpha", "icons", "x")
        with self.assertRaisesRegex(ThemerError, "themer pick shell Mine"):
            inspect_cmd.switch(self.app, "alpha", ["shell/Mine"], True)


class ViewTest(ShellBase):
    def test_states(self):
        items, area = self.items()
        self.assertEqual((area.picked, area.pick_default), ("Alpha", "Alpha"))
        self.assertEqual(items["shell/Alpha"].state, "not applied")
        self.assertEqual(items["shell/Mine"].state, "ready at the next apply")
        self.apply()
        items, _ = self.items()
        self.assertEqual({k: (i.on, i.state) for k, i in items.items()},
                         {"shell/Alpha": (True, "in use"), "shell/Alpha-Solid": (False, "ready"),
                          "shell/Mine": (False, "ready")})
        self.assertEqual(area.groups["added"], "Added by you · in your overlay")

    def test_changed_outside_themer(self):
        self.apply()
        self.dconf.write(NAME_KEY, "'Alpha-Solid'")          # Tweaks, say
        for _ in range(2):          # straight away, and after the next apply released it
            items, _ = self.items()
            self.assertEqual(items["shell/Alpha"].state, "changed by you")
            self.assertEqual(items["shell/Alpha-Solid"].state, "in use, set outside themer")
            self.apply()
        self.assertEqual(self.name(), "'Alpha-Solid'")       # the user wins

    def test_area_off(self):
        self.apply()
        self.disable("shell")
        items, _ = self.items()
        self.assertTrue(all(not i.on for i in items.values()))
        self.assertEqual(items["shell/Alpha"].state, "off, still applied")


class UiTest(ShellBase):
    def state(self):
        st = State.new(view.build(self.app, self.full()))
        st.area_index = [a.name for a in st.areas].index("shell")
        st.focus = ITEMS
        return st

    def draw(self, st, cols=110, rows=30):
        scr = render.TextScreen(rows, cols)
        render.draw(scr, st)
        return scr.text()

    def test_pick_save_and_back(self):
        self.apply()
        st = self.state()
        text = self.draw(st)
        self.assertIn("Shell theme Alpha", " ".join(text.split()))       # the sidebar names the one in use
        self.assertIn("In Alpha · Space picks one", text)
        self.assertIn("Added by you · in your overlay", text)
        self.assertIn("(•) Alpha", text)
        self.assertIn("( ) Mine", text)
        st.key("down"), st.key("down")
        self.assertIn("Space picks it", self.draw(st))
        st.key("space")
        self.assertEqual(st.wanted_chosen, {"shell": "Mine"})
        self.assertTrue(st.dirty)
        text = self.draw(st)
        self.assertIn("(•) Mine", text)
        self.assertIn("( ) Alpha", text)
        self.assertIn("→ in use (unsaved)", text)
        st.message = ""                                       # the next key press clears it
        self.assertIn("Unsaved: 1 picked", self.draw(st))
        st.key("u")
        self.assertEqual(st.wanted_chosen, {})
        st.key("space")
        overlay.write(self.overlay_file, st.wanted, st.wanted_added, st.wanted_resolve, st.wanted_chosen)
        self.assertEqual(overlay.read_chosen(self.overlay_file), {"shell": "Mine"})
        st.reload(view.build(self.app, self.full()))
        self.assertFalse(st.dirty)
        self.assertEqual(st.item.key, "shell/Mine")
        # picking the default again clears the saved pick
        st.key("up"), st.key("up"), st.key("space")
        self.assertEqual(st.wanted_chosen, {})
        self.assertEqual(st.picks_changed(), ["shell"])
        st.key("space")
        self.assertIn("is the one in use", st.message)

    def test_area_off_refuses_a_pick(self):
        self.disable("shell")
        st = self.state()
        st.key("down"), st.key("space")
        self.assertIn("switched off as a whole", st.message)
        self.assertEqual(st.wanted_chosen, {})
