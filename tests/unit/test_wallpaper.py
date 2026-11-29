"""Wallpapers: one folder per wallpaper, the profile's and the ones added in the overlay; one in use,
or yours left alone. Uses the "alpha" profile from the engine test, with wallpapers added here."""
from themer.commands import inspect as inspect_cmd
from themer.core.errors import ManifestError
from themer.engine import planner
from themer.engine.executor import Executor
from themer.inspect import catalog, view
from themer.manifest import overlay
from themer.modules import BY_NAME
from themer.modules.wallpaper import BG
from themer.state.journal import Journal
from themer.ui import render
from themer.ui.state import ITEMS, State
from tests.unit.test_engine import write
from tests.unit.test_inspect import Base

WALL = BY_NAME["wallpaper"]
URI, DARK = BG + "picture-uri", BG + "picture-uri-dark"


class WallBase(Base):
    def setUp(self):
        super().setUp()
        self.alpha = self.profiles / "alpha"
        w = self.alpha / "wallpapers"
        write(w / "Plain" / "plain.svg", "<svg/>")
        write(w / "Dusk" / "light.png", "png")
        write(w / "Dusk" / "dark.png", "png")
        write(w / "Dusk" / "wallpaper.toml", 'description = "Dusk over the hills"\noptions = "spanned"\n'
              'color = "#101012"\n')
        write(w / "Notes" / "README.txt", "not a picture")                    # not listed
        write(self.paths.overlay("alpha") / "wallpapers" / "Cat" / "cat.jpg", "jpg")
        self.dconf.write(URI, "'file:///home/me/my-own.jpg'")
        self.dconf.write(DARK, "'file:///home/me/my-own.jpg'")

    def items(self):
        cat = view.build(self.app, self.full())
        return {i.key: i for i in cat.area("wallpaper").items}, cat.area("wallpaper")

    def pick(self, name):
        return inspect_cmd.pick(self.app, "alpha", "wallpaper", name)

    def ops(self):
        pc = self.app.plan_context(self.app.load_profile("alpha"))
        return [o for o in planner.plan(pc) if o.item_key.startswith("wallpaper")], pc

    def keys(self, ops):
        return {o.spec["key"]: o.spec["value"] for o in ops if o.kind == "dconf-key"}

    def uri(self, rel):
        return "'" + (self.alpha / rel).as_uri() + "'"

    def remove(self):
        Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal)).remove_all()


class LayoutTest(WallBase):
    def test_wallpapers_are_the_profiles_then_yours(self):
        items = WALL.items(self.full(), self.paths)
        self.assertEqual([(i.key, i.group, i.pick) for i in items],
                         [("wallpaper/Dusk", "", "Dusk"), ("wallpaper/Plain", "", "Plain"),
                          ("wallpaper/Cat", "added", "Cat"), ("wallpaper/yours", "yours", "yours"),
                          ("wallpaper/in-settings", "settings", None)])
        by = {i.key: i for i in items}
        self.assertEqual(by["wallpaper/Dusk"].description, "Dusk over the hills")
        self.assertIn("(light.png · dark.png)", by["wallpaper/Dusk"].source)
        self.assertIn("the profile's default", by["wallpaper/Dusk"].source)
        self.assertIn(".config/themer/overlay/alpha/wallpapers/Cat", by["wallpaper/Cat"].source)

    def test_nothing_from_elsewhere_on_the_computer(self):
        write(self.home / ".local/share/backgrounds" / "mine.jpg", "jpg")
        write(self.home / ".local/share/backgrounds/Folder" / "x.jpg", "jpg")
        self.assertEqual({i.pick for i in WALL.items(self.full(), self.paths)} - {None},
                         {"Dusk", "Plain", "Cat", "yours"})

    def test_which_files_a_folder_uses(self):
        w = self.alpha / "wallpapers"
        write(w / "Two" / "a.jpg", "jpg")
        write(w / "Two" / "b.jpg", "jpg")                          # two, unnamed: which? not listed
        write(w / "Said" / "a.jpg", "jpg")
        write(w / "Said" / "b.jpg", "jpg")
        write(w / "Said" / "wallpaper.toml", 'light = "a.jpg"\ndark = "b.jpg"\n')
        write(w / "Gone" / "a.jpg", "jpg")
        write(w / "Gone" / "wallpaper.toml", 'dark = "missing.jpg"\n')
        write(w / "yours" / "a.jpg", "jpg")                        # the word for "leave mine"
        names = {i.pick for i in WALL.items(self.full(), self.paths)}
        self.assertIn("Said", names)
        self.assertFalse({"Two", "Gone"} & names)
        pc = self.app.plan_context(self.full())
        said = "\n".join(f.detail for f in WALL.checks(pc))
        self.assertIn("wallpapers/Two: no picture, or several without light/dark names", said)
        self.assertIn("dark = 'missing.jpg' isn't in the folder", said)
        self.assertIn("wallpapers/yours: 'yours' is a word themer uses", said)
        self.assertIn("wallpapers/Notes: no picture", said)

    def test_a_typo_in_wallpaper_toml_is_an_error(self):
        write(self.alpha / "wallpapers" / "Dusk" / "wallpaper.toml", 'option = "zoom"\n')
        with self.assertRaisesRegex(ManifestError, "unknown key 'option'"):
            WALL.items(self.full(), self.paths)
        write(self.alpha / "wallpapers" / "Dusk" / "wallpaper.toml", 'options = "fill"\n')
        with self.assertRaisesRegex(ManifestError, "one of none, wallpaper"):
            WALL.items(self.full(), self.paths)

    def test_the_old_single_wallpaper_keys_are_refused_with_the_way_out(self):
        write(self.alpha / "theme.toml", (self.alpha / "theme.toml").read_text()
              + '\n[wallpaper]\nfile = "wallpapers/day.jpg"\n')
        with self.assertRaisesRegex(ManifestError, r"Move the picture\(s\) to wallpapers/<Name>/"):
            WALL.items(self.full(), self.paths)

    def test_default(self):
        self.assertEqual(WALL.picks(self.full(), self.paths), {"wallpaper": ("Dusk", "Dusk")})
        write(self.alpha / "theme.toml", (self.alpha / "theme.toml").read_text()
              + '\n[wallpaper]\ndefault = "Plain"\n')
        self.assertEqual(WALL.picks(self.full(), self.paths), {"wallpaper": ("Plain", "Plain")})


class PlanTest(WallBase):
    def test_the_pick_sets_the_background_to_its_files_where_they_are(self):
        ops, _ = self.ops()
        self.assertEqual(self.keys(ops), {
            URI: self.uri("wallpapers/Dusk/light.png"), DARK: self.uri("wallpapers/Dusk/dark.png"),
            BG + "picture-options": "'spanned'", BG + "primary-color": "'#101012'"})
        self.assertEqual({o.item_key for o in ops if o.kind == "dconf-key"}, {"wallpaper/Dusk"})
        self.assertFalse([o for o in ops if o.kind == "link"], "pictures are used where they are")

    def test_one_picture_for_both_styles_and_the_profiles_options(self):
        write(self.alpha / "theme.toml", (self.alpha / "theme.toml").read_text()
              + '\n[wallpaper]\noptions = "centered"\n')
        self.pick("plain")                                         # any case
        self.assertEqual(overlay.read_chosen(self.overlay_file), {"wallpaper": "Plain"})
        ops, _ = self.ops()
        self.assertEqual(self.keys(ops), {URI: self.uri("wallpapers/Plain/plain.svg"),
                                          DARK: self.uri("wallpapers/Plain/plain.svg"),
                                          BG + "picture-options": "'centered'"})

    def test_listed_in_gnome_settings(self):
        ops, _ = self.ops()
        gen = [o for o in ops if o.kind == "generated"]
        self.assertEqual([(o.spec["dest"], o.item_key) for o in gen],
                         [(str(self.paths.wallpaper_lists / "themer-alpha.xml"), "wallpaper/in-settings")])
        self.apply()
        xml = (self.paths.wallpaper_lists / "themer-alpha.xml").read_text()
        self.assertEqual(xml.count("<wallpaper "), 3)
        self.assertIn(f"<filename>{self.alpha}/wallpapers/Dusk/light.png</filename>", xml)
        self.assertIn(f"<filename-dark>{self.alpha}/wallpapers/Dusk/dark.png</filename-dark>", xml)
        self.assertIn("<options>spanned</options>", xml)
        self.assertEqual(xml.count("<filename-dark>"), 1, "only a pair has a dark file")
        self.assertIn("/overlay/alpha/wallpapers/Cat/cat.jpg</filename>", xml)
        # switched off: no list, and the background is still set
        self.disable("wallpaper/in-settings")
        ops, _ = self.ops()
        self.assertFalse([o for o in ops if o.kind == "generated"])
        self.assertIn(URI, self.keys(ops))
        self.apply()
        self.assertFalse((self.paths.wallpaper_lists / "themer-alpha.xml").exists())

    def test_yours_sets_nothing(self):
        self.pick("yours")
        ops, _ = self.ops()
        self.assertEqual(self.keys(ops), {})
        self.assertTrue([o for o in ops if o.kind == "generated"], "the list is still offered")

    def test_a_pick_that_is_gone_falls_back_with_a_notice(self):
        overlay.update(self.overlay_file, chosen={"wallpaper": "Deleted"})
        ops, pc = self.ops()
        self.assertEqual(self.keys(ops)[URI], self.uri("wallpapers/Dusk/light.png"))
        self.assertTrue(any("Deleted, isn't in the profile any more" in n for n in pc.notices))

    def test_a_section_without_wallpapers_says_so(self):
        import shutil
        shutil.rmtree(self.alpha / "wallpapers")
        shutil.rmtree(self.paths.overlay("alpha") / "wallpapers")
        write(self.alpha / "theme.toml", (self.alpha / "theme.toml").read_text() + '\n[wallpaper]\noptions = "zoom"\n')
        ops, pc = self.ops()
        self.assertEqual(ops, [])
        self.assertTrue(any("no wallpapers" in n for n in pc.notices))
        self.assertEqual(WALL.items(self.full(), self.paths), [])


class LifecycleTest(WallBase):
    def test_apply_switch_yours_remove(self):
        self.apply()
        self.assertEqual(self.dconf.read(URI), self.uri("wallpapers/Dusk/light.png"))
        self.pick("Cat")
        self.apply()
        self.assertEqual(self.dconf.read(URI),
                         "'" + (self.paths.overlay("alpha") / "wallpapers/Cat/cat.jpg").as_uri() + "'")
        self.pick("yours")                                   # back to how it was before themer
        self.apply()
        self.assertEqual(self.dconf.read(URI), "'file:///home/me/my-own.jpg'")
        self.assertEqual(self.dconf.read(BG + "primary-color"), None)
        self.pick("Dusk")
        self.apply()
        self.remove()
        self.assertEqual(self.dconf.read(URI), "'file:///home/me/my-own.jpg'")
        self.assertEqual(self.dconf.read(DARK), "'file:///home/me/my-own.jpg'")
        self.assertFalse((self.paths.wallpaper_lists / "themer-alpha.xml").exists())

    def test_an_old_switch_for_the_one_wallpaper_means_the_area(self):
        self.disable("wallpaper/picture")
        p = self.full()
        self.assertEqual(p.disabled, ("wallpaper",))
        self.assertEqual(catalog.unknown(p.disabled, catalog.areas(p, self.paths)), [])


class ViewTest(WallBase):
    def test_states(self):
        items, area = self.items()
        self.assertEqual((area.picked, area.pick_default), ("Dusk", "Dusk"))
        self.apply()
        items, _ = self.items()
        self.assertEqual({k: (i.on, i.state) for k, i in items.items()},
                         {"wallpaper/Dusk": (True, "in use"), "wallpaper/Plain": (False, ""),
                          "wallpaper/Cat": (False, ""), "wallpaper/yours": (False, ""),
                          "wallpaper/in-settings": (True, "applied")})
        self.assertEqual(area.groups["yours"], "Or keep your own")

    def test_picked_in_gnome_settings(self):
        self.apply()
        self.dconf.write(URI, self.uri("wallpapers/Plain/plain.svg"))     # Settings → Appearance
        items, _ = self.items()
        self.assertEqual(items["wallpaper/Dusk"].state, "changed by you")
        self.assertEqual(items["wallpaper/Plain"].state, "in use, set outside themer")
        self.dconf.write(URI, "'file:///home/me/another.jpg'")
        items, _ = self.items()
        self.assertEqual(items["wallpaper/Dusk"].state, "changed by you")
        self.assertEqual(items["wallpaper/Plain"].state, "")


class UiTest(WallBase):
    def test_groups_and_picking_yours(self):
        self.apply()
        st = State.new(view.build(self.app, self.full()))
        st.area_index = [a.name for a in st.areas].index("wallpaper")
        st.focus = ITEMS
        scr = render.TextScreen(34, 110)
        render.draw(scr, st)
        text = scr.text()
        for want in ("In Alpha · Space picks one", "(•) Dusk", "( ) Plain", "Added by you · in your overlay",
                     "Or keep your own", "( ) Leave the wallpaper as you have it", "GNOME Settings",
                     "Listed in Settings → Appearance"):
            self.assertIn(want, text)
        for _ in range(3):
            st.key("down")
        self.assertEqual(st.item.key, "wallpaper/yours")
        st.key("space")
        self.assertEqual(st.wanted_chosen, {"wallpaper": "yours"})
