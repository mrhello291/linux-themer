"""The Icons area: themer decides every icon (the first that has it wins), the order and
exceptions in the overlay, a pack's variants, and the pointer as a pick.

A "delta" profile with two packs that reproduce what GTK gets wrong when left to
itself: pack A's own fallback (Base) has an icon pack B also has, and pack A has an
icon only as a 16px bitmap that pack B has scalable."""
import os
import unittest

from themer.engine import planner
from themer.engine.executor import Executor
from themer.inspect import view
from themer.manifest import loader, overlay
from themer.modules import BY_NAME, icons
from themer.state.journal import Journal
from themer.ui import render
from themer.ui.state import DETAILS, ITEMS, State
from tests.unit.test_engine import write
from tests.unit.test_inspect import Base

ICONS = BY_NAME["icons"]
SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48"/>'
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


def theme(folder, name, inherits, dirs: dict[str, str]):
    """An icon theme folder: dirs is {folder: "scalable" or a size}."""
    sections = "".join(
        f"\n[{d}]\nSize=48\nMinSize=8\nMaxSize=512\nType=Scalable\nContext=Applications\n" if kind == "scalable"
        else f"\n[{d}]\nSize={kind}\nType=Fixed\nContext=Applications\n" for d, kind in dirs.items())
    write(folder / "index.theme", f"[Icon Theme]\nName={name}\nInherits={inherits}\n"
          f"Directories={','.join(dirs)}\n{sections}")
    for d in dirs:
        (folder / d).mkdir(parents=True, exist_ok=True)


def icon(folder, rel, svg=True):
    path = folder / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(SVG.encode() if svg else PNG)


class IconsBase(Base):
    def setUp(self):
        super().setUp()
        d = self.delta = self.profiles / "delta"
        write(d / "theme.toml", """
            [theme]
            name = "Delta"
            [icons]
            theme = "Delta-Icons"
            cursor = "Pointy"
            [[icons.pack]]
            name = "Varied"
            source = "local:src/varied"
            variants = ["Dark", "Light"]
            steps = [ { copy = ".", to = "." },
                      { replace = ["#000000", "#ffffff"], in = "scalable/apps/*.svg", variant = "Dark" } ]
        """)
        a, b = d / "icons/packs/PackA", d / "icons/packs/PackB"
        theme(a, "PackA", "Base,hicolor", {"scalable/apps": "scalable", "16x16/apps": "16"})
        theme(b, "PackB", "hicolor", {"scalable/apps": "scalable"})
        icon(a, "scalable/apps/both.svg")
        icon(b, "scalable/apps/both.svg")
        icon(b, "scalable/apps/inbase-and-b.svg")
        icon(a, "16x16/apps/small.png", svg=False)
        icon(b, "scalable/apps/small.svg")
        # pack A's own fallback, installed on the machine: GTK would look here before pack B
        base = self.paths.icons / "Base"
        theme(base, "Base", "hicolor", {"scalable/apps": "scalable"})
        icon(base, "scalable/apps/inbase-and-b.svg")
        v = d / "src/varied"
        theme(v, "Varied", "hicolor", {"scalable/apps": "scalable"})
        (v / "scalable/apps/varied.svg").write_text('<svg fill="#000000"/>')
        icon(d, "icons/overrides/scalable/apps/mine.svg")
        cur = d / "icons/cursors/Pointy"
        write(cur / "index.theme", "[Icon Theme]\nName=Pointy\nComment=A pointy pointer\n")
        write(cur / "cursors/left_ptr", "x")
        self.ov = self.paths.overlay("delta") / "overlay.toml"

    def profile(self, switched=True):
        return self.app.load_profile("delta", switched)

    def apply_delta(self):
        profile = self.profile()
        ops = planner.plan(self.app.plan_context(profile))
        res = Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal)).apply(ops, profile.info())
        self.assertTrue(res.ok, res.failed)
        return ops

    def area(self):
        cat = view.build(self.app, self.profile(switched=False))
        return cat, cat.area("icons")

    def decision(self):
        pc = self.app.plan_context(self.profile())
        ICONS.plan(pc)
        return pc.facts["icon_decision"]

    def write_overlay(self, text):
        write(self.ov, text)


class OrderTest(IconsBase):
    def test_the_order_is_the_profiles_then_folders(self):
        self.assertEqual(icons.icon_order(self.profile(), icons.packs(self.profile(), self.paths)),
                         ["Varied", "PackA", "PackB"])

    def test_your_order_and_added_packs_first(self):
        self.write_overlay('[order]\nicons = ["PackB", "PackA"]\n')
        mine = self.paths.overlay("delta") / "icons/packs/Mine"
        theme(mine, "Mine", "hicolor", {"scalable/apps": "scalable"})
        self.assertEqual(icons.icon_order(self.profile(), icons.packs(self.profile(), self.paths)),
                         ["Mine", "PackB", "PackA", "Varied"])

    def test_the_first_that_has_it_wins_and_the_counts_say_so(self):
        d = self.decision()
        self.assertEqual(d.winner["both"], "PackA")
        self.assertEqual(d.winner["inbase-and-b"], "PackB")      # not pack A's own fallback
        self.assertEqual(d.winner["small"], "PackA")             # the order decides; it's reported
        self.assertEqual(d.winner["mine"], icons.OWN)
        self.assertEqual(d.small, {"PackA": ["small"]})
        self.assertEqual(d.stats["PackB"]["supplies"], 1)
        self.assertEqual(d.stats["PackB"]["taken"], {"PackA": 2})

    def test_exceptions(self):
        self.write_overlay('[prefer]\nsmall = "PackB"\nboth = "Nope"\nmine = "PackA"\n')
        d = self.decision()
        self.assertEqual(d.winner["small"], "PackB")
        self.assertIn("both: there's no icon pack called Nope", d.problems)
        self.assertIn("mine: PackA has no icon by that name", d.problems)
        self.assertEqual(d.small, {})


class BuildTest(IconsBase):
    def test_one_theme_of_links_to_the_winners(self):
        self.apply_delta()
        combined = self.paths.icons / "Delta-Icons"
        idx = (combined / "index.theme").read_text()
        self.assertIn("Inherits=Adwaita,hicolor,Base", idx)             # fallbacks only, last
        self.assertIn("[PackA/16x16/apps]\nSize=16\nType=Fixed", idx)  # each pack's folder settings
        both = combined / "PackA/scalable/apps/both.svg"
        self.assertEqual(os.readlink(both), str(self.delta / "icons/packs/PackA/scalable/apps/both.svg"))
        self.assertFalse((combined / "PackB/scalable/apps/both.svg").exists())   # B lost it: not there
        self.assertTrue((combined / "PackB/scalable/apps/inbase-and-b.svg").is_symlink())
        self.assertTrue((combined / "scalable/apps/mine.svg").is_symlink())
        self.assertEqual(self.dconf.read("/org/gnome/desktop/interface/icon-theme"), "'Delta-Icons'")

    def test_gtk_shows_the_winner(self):
        try:
            import gi
            gi.require_version("Gtk", "3.0")
            from gi.repository import Gtk
        except (ImportError, ValueError):
            raise unittest.SkipTest("GTK 3 isn't installed")
        self.write_overlay('[prefer]\nsmall = "PackB"\n')
        self.apply_delta()
        t = Gtk.IconTheme.new()
        t.set_search_path([str(self.paths.icons)])
        t.set_custom_theme("Delta-Icons")

        def found(name):
            info = t.lookup_icon(name, 48, 0)
            return os.path.realpath(info.get_filename()) if info else None
        a, b = self.delta / "icons/packs/PackA", self.delta / "icons/packs/PackB"
        self.assertEqual(found("both"), str(a / "scalable/apps/both.svg"))
        self.assertEqual(found("inbase-and-b"), str(b / "scalable/apps/inbase-and-b.svg"))
        self.assertEqual(found("small"), str(b / "scalable/apps/small.svg"))

    def test_a_pack_with_nested_folders_keeps_each_ones_settings(self):
        nested = self.delta / "icons/packs/PackA"
        theme(nested, "PackA", "hicolor", {"apps": "32", "apps/scalable": "scalable"})
        icon(nested, "apps/zzz.svg")                    # sorts after apps/scalable/…
        icon(nested, "apps/scalable/aaa.svg")
        self.apply_delta()
        idx = (self.paths.icons / "Delta-Icons/index.theme").read_text()
        self.assertIn("[PackA/apps]\nSize=32\nType=Fixed", idx)
        self.assertIn("[PackA/apps/scalable]\nSize=48", idx)

    def test_removal_takes_it_all(self):
        self.apply_delta()
        Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal)).remove_all()
        self.assertFalse(os.path.lexists(self.paths.icons / "Delta-Icons"))
        self.assertFalse(os.path.lexists(self.paths.icons / "PackA"))
        self.assertIsNone(self.dconf.read("/org/gnome/desktop/interface/icon-theme"))


class VariantAndPointerTest(IconsBase):
    def test_variants_are_picked(self):
        self.apply_delta()
        built = self.paths.icons / "Varied" / "scalable/apps/varied.svg"
        self.assertIn("#ffffff", built.read_text())          # Dark: the default, with its own step
        self.write_overlay('[choose]\n"icons/Varied" = "Light"\n')
        self.apply_delta()
        self.assertIn("#000000", built.read_text())
        _, area = self.area()
        items = {i.key: i for i in area.items}
        self.assertEqual(items["icons/Varied"].title, "Varied · Light")
        self.assertTrue(items["icons/Varied/Light"].on and not items["icons/Varied/Dark"].on)
        self.assertEqual(area.picks["icons/Varied"], ["Light", "Dark"])

    def test_a_step_for_a_variant_the_pack_doesnt_have(self):
        write(self.delta / "theme.toml", (self.delta / "theme.toml").read_text().replace(
            'variant = "Dark"', 'variant = "Dim"'))
        with self.assertRaisesRegex(Exception, "variant 'Dim'"):
            icons.packs(self.profile(), self.paths)

    def test_the_pointer(self):
        self.apply_delta()
        self.assertEqual(self.dconf.read("/org/gnome/desktop/interface/cursor-theme"), "'Pointy'")
        self.assertTrue((self.paths.icons / "Pointy").is_symlink())
        _, area = self.area()
        items = {i.key: i for i in area.items}
        self.assertEqual(items["icons/cursor/Pointy"].description, "A pointy pointer")
        self.assertEqual(items["icons/cursor/Pointy"].state, "in use")
        self.write_overlay('[choose]\ncursor = "yours"\n')
        self.apply_delta()
        self.assertIsNone(self.dconf.read("/org/gnome/desktop/interface/cursor-theme"))
        self.assertFalse(os.path.lexists(self.paths.icons / "Pointy"))

    def test_the_old_pointer_switch_means_leave_it(self):
        self.write_overlay('[disable]\nitems = ["icons/cursor"]\n')
        p = self.profile()
        self.assertEqual((p.disabled, p.chosen), ((), {"cursor": "yours"}))


class UiTest(IconsBase):
    def state(self):
        cat, _ = self.area()
        st = State.new(cat)
        st.area_index = [a.name for a in st.areas].index("icons")
        st.focus = ITEMS
        return st

    def draw(self, st):
        scr = render.TextScreen(34, 120)
        render.draw(scr, st)
        return scr.text()

    def test_the_area(self):
        self.apply_delta()
        st = self.state()
        text = self.draw(st)
        self.assertIn("Order · the first that has an icon wins", text)
        self.assertIn("supplies 1 of 3", text)                  # PackB
        self.assertIn("Varied · Space picks a variant", text)
        self.assertIn("Pointer · Space picks one", text)
        self.assertRegex(text, r"│ ● Icons +5 │")               # own, three packs, the pointer

    def test_moving_a_pack(self):
        st = self.state()
        st.item_index = [i.key for i in st.items].index("icons/PackB")
        st.key("[")
        self.assertEqual([i.key for i in st.items if i.key in st.area.order],
                         ["icons/Varied", "icons/PackB", "icons/PackA"])
        self.assertEqual(st.item.key, "icons/PackB")             # the cursor follows it
        st.message = ""
        self.assertIn("order changed", self.draw(st))
        st.key("]")
        self.assertFalse(st.dirty)                              # back where it was
        st.key("["), st.key("[")
        overlay.write(self.ov, st.wanted, order=st.wanted_order)
        self.assertEqual(overlay.read_order(self.ov), {"icons": ["PackB", "Varied", "PackA"]})
        self.assertEqual(icons.icon_order(self.profile(), icons.packs(self.profile(), self.paths)),
                         ["PackB", "Varied", "PackA"])

    def test_only_packs_move(self):
        st = self.state()
        st.item_index = [i.key for i in st.items].index("icons/own")
        st.key("[")
        self.assertIn("Only the ones under an order move", st.message)

    def test_finding_an_icon_and_taking_it_from_another_pack(self):
        st = self.state()
        for k in ["/", *"small", "enter"]:
            action = st.key(k)
        self.assertEqual((action, st.query), ("find", "small"))
        st.found = icons.lookup(self.app.plan_context(self.profile()), st.query)
        text = self.draw(st)
        self.assertIn("small: the first that has it wins", text)
        self.assertRegex(text, r"1  ✓ PackA +16px +wins")
        self.assertRegex(text, r"2    PackB +scalable")
        st.key("2")
        self.assertEqual(st.wanted_prefer, {"small": "PackB"})
        st.message = ""
        self.assertIn("1 exception", self.draw(st))
        st.key("0")
        self.assertFalse(st.dirty)
        st.key("2")
        overlay.write(self.ov, st.wanted, prefer=st.wanted_prefer)
        self.assertEqual(self.decision().winner["small"], "PackB")

    def test_typing_doesnt_trigger_keys(self):
        st = self.state()
        st.key("/")
        for k in "quit":
            self.assertIsNone(st.key(k))
        self.assertEqual(st.search, "quit")
        st.key("esc")
        self.assertIsNone(st.search)
        self.assertEqual(st.focus, DETAILS)


if __name__ == "__main__":
    unittest.main()
