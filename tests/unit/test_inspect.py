"""Items, switches, the overlay's [disable] table, the inspect view and the ui state.

Uses the engine test's "alpha" profile, a fake HOME and in-memory dconf."""
import io
import os
import tempfile
import textwrap
import tomllib
import unittest
from pathlib import Path

from themer.core.console import Console
from themer.core.errors import ManifestError
from themer.core.paths import Paths
from themer.engine import planner
from themer.engine.executor import Executor
from themer.inspect import catalog, view
from themer.manifest import loader, overlay, toggles
from themer.manifest.toggles import Switch
from themer.modules import AREAS as AREA_ORDER, BY_NAME
from themer.modules.base import PlanContext
from themer.modules.common import file_summary, settings_owner
from themer.ops.base import Context
from themer.platform.dconf import MemoryDconf
from themer.platform.placeholders import Resolver
from themer.sources.resolve import Pins
from themer.sources.store import Store
from themer.state.backups import Backups
from themer.state.journal import Journal
from themer.state.ledger import Ledger
from themer.ui import render
from themer.ui.state import AREAS, DETAILS, ITEMS, State
from tests.unit.helpers import snapshot
from tests.unit.test_engine import ENABLED, make_profiles, write

HELLO = "extensions/hello@alpha"
OWN = (".local/share/themer", ".local/state", ".cache", ".config/themer")   # themer's own folders


def desktop_files(home: Path) -> dict:
    """Everything under home except themer's own folders (and the bare parents of those)."""
    return {k: v for k, v in snapshot(home).items()
            if not k.startswith(OWN) and k not in (".local", ".local/share", ".config")}


class FakeApp:
    """What view.build needs from commands.common.App, without a real desktop."""

    def __init__(self, paths, config, dconf, ledger):
        self.paths, self.config, self.dconf, self.ledger = paths, config, dconf, ledger
        self.offline = False

    def ctx(self, dry_run=False):
        return Context(paths=self.paths, dconf=self.dconf, console=Console(stream=io.StringIO()),
                       backups=Backups(self.paths.backups), dry_run=dry_run, assume_yes=True, effects=False)

    def load_profile(self, ref, switched=True):
        p = loader.load(ref, self.paths, self.config)
        return catalog.restrict(p, self.paths) if switched else p

    def plan_context(self, profile, lock_override=None, console=None):
        return PlanContext(profile=profile, paths=self.paths, dconf=self.dconf,
                           console=console or Console(stream=io.StringIO()), config=self.config,
                           ledger=self.ledger, store=Store(self.paths, offline=self.offline),
                           resolver=Resolver(self.dconf), shell_major="50", offline=self.offline,
                           facts={"pins": Pins({})})


class Base(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp(prefix="themer-inspect-"))
        self.home = tmp / "home"
        self.home.mkdir()
        os.environ["THEMER_SANDBOX"] = "1"
        self.paths = Paths.from_env({"HOME": str(self.home)})
        self.profiles = tmp / "profiles"
        make_profiles(self.profiles)
        self.dconf = MemoryDconf(values={ENABLED: "['mine@user']",
                                         "/org/gnome/desktop/interface/color-scheme": "'default'"},
                                 defaults={"/org/gnome/shell/disabled-extensions": "@as []"})
        self.config = {"profile_paths": [str(self.profiles)], "modules": {}}
        self.ledger = Ledger(self.paths.ledger)
        self.app = FakeApp(self.paths, self.config, self.dconf, self.ledger)
        self.overlay_file = self.paths.overlay("alpha") / "overlay.toml"

    def full(self):
        return loader.load("alpha", self.paths, self.config)

    def apply(self, ref="alpha"):
        profile = self.app.load_profile(ref)
        pc = self.app.plan_context(profile)
        ops = planner.plan(pc)
        ex = Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal))
        res = ex.apply(ops, profile.info())
        self.assertTrue(res.ok, res.failed)
        return res, ops

    def disable(self, *keys):
        self.overlay_file.parent.mkdir(parents=True, exist_ok=True)
        overlay.write(self.overlay_file, list(keys))


class WholeAreaTest(Base):
    def test_an_area_switched_off_reads_as_off(self):
        """It used to be shown as on with every item off, and saving in themer ui then wrote the items."""
        self.disable("icons")
        cat = view.build(self.app, self.full())
        self.assertFalse(cat.area("icons").on)
        self.assertFalse(any(i.on for i in cat.area("icons").items))
        self.assertEqual(cat.disabled, ["icons"])


class TogglesTest(Base):
    def test_switch_kinds(self):
        p = self.full()
        r = toggles.restrict(p, [Switch("entry", "extension", ("uuid", "hello@alpha")),
                                 Switch("value", "conflicts.disable-extensions", "ubuntu-dock@ubuntu.com"),
                                 Switch("key", "icons.theme"), Switch("key", "env"),
                                 Switch("file", "dconf/main.ini"), Switch("module", "flatpak")])
        self.assertEqual(r.section("extension"), [])
        self.assertEqual(r.section("conflicts")["disable-extensions"], [])
        self.assertNotIn("theme", r.section("icons"))
        self.assertEqual(r.section("env"), {})
        self.assertIs(r.section("modules")["flatpak"], False)
        self.assertEqual(r.files("dconf", "*.ini"), {})
        self.assertIsNone(r.file("dconf/main.ini"))
        # the original is untouched
        self.assertEqual(len(p.section("extension")), 1)
        self.assertIn("main.ini", p.files("dconf", "*.ini"))

    def test_masking_a_folder_hides_everything_below(self):
        r = toggles.restrict(self.full(), [Switch("file", "extensions/hello@alpha"), Switch("file", "icons")])
        self.assertEqual(r.dirs("extensions"), {})
        self.assertEqual(r.files("icons/overrides"), {})
        self.assertEqual(r.providers("icons/aliases.txt"), [])
        self.assertTrue(r.hidden("icons/overrides/scalable/apps/myapp.svg"))
        self.assertFalse(r.hidden("iconsets"))

    def test_unknown_kind(self):
        with self.assertRaises(ValueError):
            Switch("nope", "x")


def overlay_choose(text: str) -> dict:
    return tomllib.loads(text).get("choose", {})


class OverlayTest(Base):
    def test_new_file_gets_a_header_and_table(self):
        text = overlay.render("", ["a/b", "c"])
        self.assertTrue(text.startswith("# Your changes"))
        self.assertIn('[disable]\nitems = [\n  "a/b",\n  "c",\n]\n', text)

    def test_only_the_table_changes(self):
        mine = ('# my notes\n[[extension]]\nuuid = "x@y"   # keep me\n\n[disable]\nitems = ["old"]\n\n'
                '[settings]\n"/a/b" = "1"\n')
        out = overlay.render(mine, ["new", "new"])
        self.assertIn('# my notes\n[[extension]]\nuuid = "x@y"   # keep me', out)
        self.assertIn('[settings]\n"/a/b" = "1"', out)
        self.assertIn('items = [\n  "new",\n]', out)
        self.assertNotIn('"old"', out)
        cleared = overlay.render(out, [])
        self.assertNotIn("[disable]", cleared)
        self.assertIn("[settings]", cleared)
        self.assertEqual(overlay.render(overlay.render(mine, ["k"]), ["k"]), overlay.render(mine, ["k"]))

    def test_read_write_roundtrip_and_unicode(self):
        f = self.overlay_file
        f.parent.mkdir(parents=True)
        overlay.write(f, ["fonts/Mona Sans", 'home/.config/a "b"/ü'])
        self.assertEqual(overlay.read(f), ["fonts/Mona Sans", 'home/.config/a "b"/ü'])
        self.assertEqual(loader.load("alpha", self.paths, self.config).disabled,
                         ("fonts/Mona Sans", 'home/.config/a "b"/ü'))

    NOTED = textwrap.dedent("""\
        # what I changed, and why
        [disable]                      # items I switched off
        # too much at night
        items = [
          "a/b",   # blinks
          # the "loud" ones
          "c/d",
          "e/f",   # it's too bright, isn't it
        ]

        # my own extension, don't lose this note
        [[extension]]
        uuid = "x@y"   # keep me


        [choose]
        shell = "Solid"        # the dark one
        # the pointer: "yours" leaves mine
        cursor = 'yours'

        [order]
        icons = [
          "Numix",             # rounder
          "Colloid",
        ]
        # the end
        """)

    def test_your_comments_stay(self):
        out = overlay.render(self.NOTED, ["a/b", "e/f", "new"])
        self.assertEqual(out, self.NOTED.replace('  "c/d",\n', "").replace("isn't it\n", 'isn\'t it\n  "new",\n'),
                         "only the lines of what changed")
        out = overlay.render(self.NOTED, ["a/b", "c/d", "e/f"], chosen={"shell": "Light", "cursor": "yours"})
        self.assertEqual(out, self.NOTED.replace('shell = "Solid" ', 'shell = "Light" '))
        out = overlay.render(self.NOTED, ["a/b", "c/d", "e/f"], order={"icons": ["Colloid", "Numix"]})
        self.assertEqual(out, self.NOTED.replace('  "Numix",             # rounder\n  "Colloid",\n',
                                                 '  "Colloid",\n  "Numix",             # rounder\n'))

    def test_nothing_changed_changes_nothing(self):
        for text in (self.NOTED, '[disable]\nitems = ["a/b","c/d", "e/f"]   # short\n[choose]\nshell="Solid"\n\n\n\n# x'):
            self.assertEqual(overlay.render(text, ["a/b", "c/d", "e/f"], chosen=overlay_choose(text)), text)

    def test_a_table_that_empties_leaves_its_notes(self):
        out = overlay.render(self.NOTED, [], chosen={}, order={})
        self.assertEqual(tomllib.loads(out), {"extension": [{"uuid": "x@y"}]})
        for note in ("# what I changed, and why", "# too much at night", '# the "loud" ones', "# my own extension",
                     "# keep me", '# the pointer: "yours" leaves mine', "# the end"):
            self.assertIn(note, out)
        self.assertNotIn("# blinks", out, "a note on an entry's own line goes with it")

    def test_the_order_of_the_cities_is_kept_with_their_notes(self):
        text = '[cities]\n# home\nOslo = [59.91, 10.75]   # rain\n"São Paulo" = [-23.55, -46.63]\n\n# after\n'
        swapped = {"São Paulo": [-23.55, -46.63], "Oslo": [59.91, 10.75]}
        self.assertEqual(overlay.render(text, [], cities=swapped),
                         '[cities]\n"São Paulo" = [-23.55, -46.63]\n# home\nOslo = [59.91, 10.75]   # rain\n\n# after\n')
        self.assertEqual(overlay.render(text, [], cities={}), "[cities]\n# home\n\n# after\n")

    def test_every_change_reads_back(self):
        """Whatever is taken out, put in or moved, the file says exactly that."""
        lists = [[], ["a/b"], ["e/f", "a/b"], ["z", "c/d", 'q "u" # \\ o'], ["a/b", "c/d", "e/f"]]
        texts = [self.NOTED, "", "[disable]", "[disable]\nitems = []\n[order]\n", '[disable]\nitems = ["a/b", "c/d" ] # n\n']
        for text in texts:
            for keys in lists:
                for picks in ({}, {"cursor": "yours"}, {"cursor": "B", "icons/A b": "Light", "shell": "Solid"}):
                    with self.subTest(text=text[:20], keys=keys, picks=picks):
                        out = overlay.render(text, keys, chosen=picks, order={"icons": keys, "fonts": ["x"]})
                        data = tomllib.loads(out)
                        self.assertEqual(data.get("disable", {}).get("items", []), keys)
                        self.assertEqual(data.get("choose", {}), picks)
                        self.assertEqual(data["order"], {**({"icons": keys} if keys else {}), "fonts": ["x"]})
                        self.assertEqual(data.get("extension"), tomllib.loads(text).get("extension"))
                        self.assertEqual(overlay.render(out, keys, chosen=picks, order={"icons": keys, "fonts": ["x"]}),
                                         out, "writing it again changes nothing")

    def test_disable_belongs_in_the_overlay_only(self):
        write(self.profiles / "alpha" / "theme.toml",
              (self.profiles / "alpha" / "theme.toml").read_text() + '\n[disable]\nitems = ["x"]\n')
        with self.assertRaises(ManifestError):
            self.full()


class CatalogTest(Base):
    def test_items_and_keys(self):
        areas = catalog.areas(self.full(), self.paths)
        keys = set(catalog.by_key(areas))
        for k in (HELLO, "extensions/off:ubuntu-dock@ubuntu.com", "shell/Alpha", "apps/gtk-3.0",
                  "apps/gtk-4.0", "icons/theme", "icons/Alpha-Pack", "icons/own",
                  "fonts/rules/emoji.conf", "dconf/main.ini", "dconf/settings", "dconf/table",
                  "env/variables", "home/.config/someapp/theme.conf", "apps/flatpak"):
            self.assertIn(k, keys)
        self.assertTrue(catalog.by_key(areas)["icons/theme"].locked)
        self.assertEqual(catalog.by_key(areas)[HELLO].title, "Hello")
        # every area is a real module, in the order they're listed
        names = [a.name for a in areas]
        self.assertEqual(names, [m.name for m in AREA_ORDER if m.name in names])

    def test_every_op_is_tagged_with_an_item_or_its_area(self):
        profile = self.full()
        keys = set(catalog.by_key(catalog.areas(profile, self.paths)))
        ops = planner.plan(self.app.plan_context(profile))
        for op in ops:
            self.assertTrue(op.item_key in keys or op.item_key in BY_NAME, (op.id, op.item_key))
        tags = {op.id: op.item_key for op in ops}
        self.assertEqual(tags[f"link:{self.paths.extensions / 'hello@alpha'}"], HELLO)
        self.assertEqual(tags["dconf-key:/org/gnome/shell/extensions/hello/greeting"], HELLO)  # extensions.d
        self.assertEqual(tags["dconf-key:/org/gnome/desktop/wm/preferences/button-layout"], "dconf/main.ini")

    def test_descriptions(self):
        write(self.profiles / "alpha" / "dconf" / "main.ini",
              "# Window buttons: close only. More words here.\n[org/gnome/desktop/wm/preferences]\n"
              "button-layout='close:'\n")
        write(self.profiles / "alpha" / "theme.toml", (self.profiles / "alpha" / "theme.toml").read_text()
              + '\n[descriptions]\n"apps/gtk-4.0" = "Rounder buttons"\n')
        items = catalog.by_key(catalog.areas(self.full(), self.paths))
        self.assertEqual(items["dconf/main.ini"].description, "Window buttons: close only.")
        self.assertEqual(items["apps/gtk-4.0"].description, "Rounder buttons")

    def test_file_summary_styles(self):
        d = Path(tempfile.mkdtemp())
        cases = {"a.css": "/* Panel colours — and more */\nx{}", "b.conf": "\n# Qt via XWayland. So titlebars match\nA=1",
                 "c.xml": '<?xml version="1.0"?>\n<!DOCTYPE fontconfig>\n<fontconfig>\n  <!-- Emoji first. -->\n',
                 "d.ini": "[x]\na=1\n"}
        got = {}
        for name, text in cases.items():
            (d / name).write_text(text)
            got[name] = file_summary(d / name)
        self.assertEqual(got, {"a.css": "Panel colours", "b.conf": "Qt via XWayland.",
                               "c.xml": "Emoji first.", "d.ini": ""})

    def test_settings_owner(self):
        p = self.full()
        self.assertEqual(settings_owner(p, "hello.ini"), "hello@alpha")
        self.assertEqual(settings_owner(p, "hello-extra.toml"), "hello@alpha")
        self.assertEqual(settings_owner(p, "hello@alpha.ini"), "hello@alpha")
        self.assertIsNone(settings_owner(p, "helloworld.ini"))

    def test_unknown_and_area_keys(self):
        self.disable("gone/thing", "flatpak", HELLO)
        p = self.full()
        areas = catalog.areas(p, self.paths)
        self.assertEqual(catalog.unknown(p.disabled, areas), ["gone/thing"])
        r = catalog.restrict(p, self.paths)
        self.assertIs(r.section("modules")["flatpak"], False)
        self.assertEqual(r.section("extension"), [])


class SwitchCycleTest(Base):
    def test_switch_off_apply_switch_on_apply_remove(self):
        before_files = desktop_files(self.home)
        before_dconf = dict(self.dconf.values)
        self.apply()
        hello = self.paths.extensions / "hello@alpha"
        self.assertTrue(hello.exists())
        self.assertEqual(self.dconf.read("/org/gnome/shell/extensions/hello/greeting"), "'hi'")

        self.disable(HELLO, "dconf/main.ini", "icons")
        res, _ = self.apply()
        self.assertGreater(res.undone, 0)
        self.assertFalse(os.path.lexists(hello))
        self.assertNotIn("hello@alpha", self.dconf.read(ENABLED))
        self.assertIsNone(self.dconf.read("/org/gnome/shell/extensions/hello/greeting"))
        self.assertIsNone(self.dconf.read("/org/gnome/desktop/wm/preferences/button-layout"))
        self.assertIsNone(self.dconf.read("/org/gnome/desktop/interface/icon-theme"))
        self.assertFalse(os.path.lexists(self.paths.icons / "Alpha-Pack"))
        # everything else is still there
        self.assertTrue((self.home / ".config/gtk-4.0/gtk.css").is_symlink())
        self.assertEqual(self.dconf.read("/org/gnome/desktop/interface/color-scheme"), "'prefer-dark'")
        # ledger entries carry their item
        items = {e.get("item") for e in self.ledger.entries.values()}
        self.assertIn("apps/gtk-4.0", items)

        self.disable()
        res, _ = self.apply()
        self.assertTrue(hello.exists())
        self.assertEqual(self.dconf.read("/org/gnome/desktop/wm/preferences/button-layout"), "'close:'")

        ex = Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal))
        self.assertTrue(ex.remove_all().ok)
        self.assertEqual(desktop_files(self.home), before_files)
        self.assertEqual(self.dconf.values, before_dconf)


class ViewTest(Base):
    def test_states_follow_switches_and_the_ledger(self):
        cat = view.build(self.app, self.full())
        self.assertFalse(cat.applied)
        self.assertEqual(cat.item(HELLO).state, "not applied")
        self.apply()
        cat = view.build(self.app, self.full())
        self.assertTrue(cat.applied)
        it = cat.item(HELLO)
        self.assertEqual(it.state, "applied")
        self.assertTrue(all(c.status == "ok" for c in it.changes))
        self.assertTrue(any("greeting" in c.text for c in it.changes))

        self.disable(HELLO)                       # saved, not applied yet
        cat = view.build(self.app, self.full())
        it = cat.item(HELLO)
        self.assertFalse(it.on)
        self.assertEqual(it.state, "off, still applied")
        self.assertTrue(it.changes and all(c.status == view.TO_UNDO for c in it.changes))
        self.apply()
        self.assertEqual(view.build(self.app, self.full()).item(HELLO).state, "off")

    def test_user_change_shows_as_yours(self):
        self.apply()
        self.dconf.write("/org/gnome/desktop/wm/preferences/button-layout", "'appmenu:close'")
        ex = Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal))
        ex.reconcile()
        self.assertEqual(view.build(self.app, self.full()).item("dconf/main.ini").state, "changed by you")

    def test_json(self):
        data = view.build(self.app, self.full()).to_json()
        self.assertEqual(data["profile_id"], "alpha")
        self.assertTrue(any(a["name"] == "extensions" for a in data["areas"]))


class UiStateTest(Base):
    def state(self):
        return State.new(view.build(self.app, self.full()))

    def test_navigation_and_switching(self):
        st = self.state()
        self.assertEqual((st.focus, st.area.name), (AREAS, "extensions"))
        st.key("right")
        self.assertEqual(st.focus, ITEMS)
        self.assertEqual(st.item.key, HELLO)
        st.key("space")
        self.assertEqual(st.pending(), ([HELLO], []))
        self.assertFalse(st.item_on(st.item))
        st.key("space")
        self.assertFalse(st.dirty)
        st.key("enter")
        self.assertEqual(st.focus, DETAILS)
        st.key("left"), st.key("left")
        self.assertEqual(st.focus, AREAS)
        st.key("down")
        self.assertEqual(st.area.name, "shell")
        st.key("space")                                  # whole area off
        self.assertEqual(st.pending(), (["shell"], []))
        st.key("right")
        self.assertFalse(st.item_on(st.item))
        st.key("space")                                  # items of an area that's off can't be switched
        self.assertIn("switched off as a whole", st.message)

    def test_locked_items_and_quit_with_unsaved(self):
        st = self.state()
        while st.area.name != "icons":
            st.key("down")
        st.key("right")
        self.assertEqual(st.item.key, "icons/theme")
        st.key("space")
        self.assertIn("part of its area", st.message)
        self.assertFalse(st.dirty)
        st.key("down"), st.key("space")
        self.assertTrue(st.dirty)
        self.assertIsNone(st.key("q"))                   # asks first
        self.assertEqual(st.confirm, "quit")
        self.assertEqual(st.key("s"), "save-quit")
        st.key("u")
        self.assertFalse(st.dirty)
        self.assertEqual(st.key("q"), "quit")

    def test_reload_keeps_the_cursor(self):
        st = self.state()
        st.key("right"), st.key("space")
        self.disable(*st.wanted)
        st.reload(view.build(self.app, self.full()))
        self.assertEqual((st.area.name, st.item.key), ("extensions", HELLO))
        self.assertFalse(st.dirty)
        self.assertFalse(st.item.on)

    def test_drawing_at_many_sizes(self):
        st = self.state()
        for cols, rows in ((64, 16), (80, 24), (120, 40), (200, 60)):
            scr = render.TextScreen(rows, cols)
            render.draw(scr, st)
            text = scr.text()
            self.assertIn("Areas", text)
            self.assertIn("Hello", text)
            self.assertTrue(all(len(line) <= cols for line in text.splitlines()))
        small = render.TextScreen(10, 40)
        render.draw(small, st)
        self.assertIn("needs at least", small.text())
        st.key("right"), st.key("space")
        scr = render.TextScreen(30, 100)
        render.draw(scr, st)
        self.assertIn("→ off (unsaved)", scr.text())
        st.key("?")
        for rows in (40, 16):           # the help fits, or is cut, but never spills out of the screen
            scr = render.TextScreen(rows, 100)
            render.draw(scr, st)
            self.assertIn("Keys and marks", scr.text())
            self.assertEqual(len(scr.text().splitlines()), rows)
        self.assertIn("part of its area", render_text(st, 40, 100))


if __name__ == "__main__":
    unittest.main()


def render_text(st, rows, cols) -> str:
    scr = render.TextScreen(rows, cols)
    render.draw(scr, st)
    return scr.text()


class StoreFirstTest(unittest.TestCase):
    def test_an_unpacked_download_needs_no_cache(self):
        from themer.sources import resolve
        from themer.sources.store import key_of
        home = Path(tempfile.mkdtemp(prefix="themer-store-"))
        paths = Paths.from_env({"HOME": str(home)})
        store = Store(paths, offline=True)
        sha = "ab" * 32
        built = store.path("icons-src", "Pack", key_of("dl", sha, 1))
        built.mkdir(parents=True)
        pins = Pins({"downloads": {"https://example.org/pack.tar.xz": sha}})
        got, pin = resolve.unpack(store, "icons", "Pack", "https://example.org/pack.tar.xz", sha256=None,
                                  strip=1, pins=pins, profile_root=home, console=Console(stream=io.StringIO()))
        self.assertEqual((got, pin), (built, sha))
        self.assertFalse(paths.downloads.exists())


class ItemStateTest(unittest.TestCase):
    def test_states_from_change_statuses(self):
        C = view.Change
        cases = {
            ("ok", "ok"): "applied",
            ("ok", view.TO_UPDATE): "out of date",
            ("ok", view.TO_APPLY): "partly applied",
            ("ok", view.TO_UNDO): "partly applied",
            (view.TO_APPLY,): "not applied",
            ("ok", view.YOURS): "changed by you",
            ("ok", "unreadable"): "can't be read",
        }
        for statuses, want in cases.items():
            self.assertEqual(view._state(True, [C("x", s) for s in statuses], ""), want, statuses)
        self.assertEqual(view._state(False, [C("x", view.TO_UNDO)], ""), "off, still applied")
