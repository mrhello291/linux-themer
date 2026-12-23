"""The Widgets area: a switch per [[widget]], and the weather's cities. Uses the "alpha" profile
from the engine test."""
import unittest
from unittest import mock

from themer.commands import cities as cities_cmd
from themer.core.errors import ManifestError
from themer.inspect import view
from themer.manifest import overlay
from themer.modules import widgets
from themer.platform import gvariant as gv
from themer.sources import cities
from themer.ui import app as ui_app
from themer.ui import render
from themer.ui.state import ITEMS, State
from tests.unit.test_engine import write
from tests.unit.test_inspect import Base

BASE = "/org/gnome/shell/extensions/hello/"
TOML = f"""
[[widget]]
name = "Next event"
extension = "hello@alpha"
key = "{BASE}show-event"

[[widget]]
name = "Weather"
extension = "hello@alpha"
key = "{BASE}show-weather"
cities = "{BASE}cities"
"""
OSLO, LISBON = [59.91, 10.75], [38.73, -9.15]


class WidgetsBase(Base):
    def setUp(self):
        super().setUp()
        self.toml = self.profiles / "alpha" / "theme.toml"
        self.toml.write_text(self.toml.read_text() + TOML)

    def save(self, disabled=(), **tables):
        self.overlay_file.parent.mkdir(parents=True, exist_ok=True)
        overlay.update(self.overlay_file, disabled=list(disabled), **tables)

    def rows(self):
        return {i.key.removeprefix("widgets/"): i for i in view.build(self.app, self.full()).area("widgets").items}

    def set_by_file(self, text):
        write(self.profiles / "alpha" / "extensions.d" / "hello.ini", f"[org/gnome/shell/extensions/hello]\n{text}\n")


class WidgetsTest(WidgetsBase):
    def test_on_is_never_written_and_off_is(self):
        self.apply()
        self.assertIsNone(self.dconf.read(BASE + "show-event"))
        self.assertEqual({k: i.state for k, i in self.rows().items()},
                         {"next-event": "shown", "weather": "needs a city"})
        self.save(disabled=["widgets/next-event"])
        self.assertEqual(self.rows()["next-event"].state, "off at the next apply")
        self.apply()
        self.assertEqual(self.dconf.read(BASE + "show-event"), "false")
        self.assertEqual(self.rows()["next-event"].state, "off")
        self.save()
        self.apply()
        self.assertIsNone(self.dconf.read(BASE + "show-event"))

    def test_the_whole_area_off(self):
        self.save(disabled=["widgets"])
        self.apply()
        self.assertEqual({self.dconf.read(BASE + k) for k in ("show-event", "show-weather")}, {"false"})

    def test_one_that_comes_switched_off(self):
        self.set_by_file("show-event=false")
        self.apply()
        self.assertEqual(self.dconf.read(BASE + "show-event"), "true", "on here means on")

    def test_its_extension_off(self):
        self.save(disabled=["extensions/hello@alpha", "widgets/next-event"], cities={"Oslo": OSLO})
        self.apply()
        self.assertIsNone(self.dconf.read(BASE + "show-event"))
        self.assertIsNone(self.dconf.read(BASE + "cities"))
        self.assertEqual(self.rows()["weather"].state, "its extension is off")

    def test_cities_in_your_order(self):
        self.save(cities={"Oslo": OSLO, "Lisbon": LISBON})
        self.apply()
        self.assertEqual(gv.parse(self.dconf.read(BASE + "cities"), "a(sdd)").unpack(),
                         [("Oslo", *OSLO), ("Lisbon", *LISBON)])
        self.assertEqual(list(self.rows())[2:], ["city/Oslo", "city/Lisbon"])
        self.assertEqual(self.rows()["weather"].state, "applied")

    def test_yours_replace_a_settings_files(self):
        self.set_by_file("cities=[('Paris', 48.85, 2.35)]")
        self.assertEqual(widgets.cities(self.full()), {"Paris": [48.85, 2.35]})
        self.apply()
        self.assertIn("Paris", self.dconf.read(BASE + "cities"))
        self.save(cities={"Oslo": OSLO})
        self.apply()
        self.assertNotIn("Paris", self.dconf.read(BASE + "cities"))
        self.save(cities={})                       # none, which isn't "as the file has it"
        self.assertEqual(widgets.cities(self.full()), {})
        self.apply()
        self.assertIsNone(self.dconf.read(BASE + "cities"))

    def test_mistakes_are_errors(self):
        for text in ("Oslo = 3", 'Oslo = ["a", "b"]', "Oslo = [91, 0]", "Oslo = [1]", '" " = [1, 2]'):
            write(self.overlay_file, f"[cities]\n{text}\n")
            with self.subTest(text), self.assertRaises(ManifestError):
                widgets.cities(self.full())
        self.overlay_file.unlink()
        self.toml.write_text(self.toml.read_text() + '\n[[widget]]\nname = "Half"\n')
        with self.assertRaises(ManifestError):
            widgets.widgets(self.full())

    def test_the_overlay_keeps_the_rest(self):
        text = '# mine\n[choose]\nshell = "Alpha"\n\n[cities]\nOslo = [59.91, 10.75]\n\n[order]\nicons = ["a"]\n'
        out = overlay.render(text, [], cities={"São Paulo": [-23.55, -46.63]})
        self.assertIn('[cities]\n"São Paulo" = [-23.55, -46.63]\n\n[order]', out)
        self.assertIn("# mine\n[choose]", out)
        self.assertEqual(overlay.render(text, []), text)


class CitiesTest(WidgetsBase):
    ANSWER = {"results": [{"name": "Oslo", "latitude": 59.91273, "longitude": 10.74609, "country": "Norway", "admin1": "Oslo"},
                          {"name": "Oslo", "latitude": 48.19526, "longitude": -97.13202, "country": "United States",
                           "admin1": "Minnesota"}, {"name": "broken"}]}
    FOUND = [{"name": "Oslo", "where": "Norway", "at": [59.91, 10.75]},
             {"name": "Oslo", "where": "Minnesota, United States", "at": [48.2, -97.13]}]

    def test_looking_one_up(self):
        with mock.patch("themer.sources.fetch.get_json", return_value=self.ANSWER) as get:
            self.assertEqual(cities.search("São Paulo & co"), self.FOUND)
        self.assertIn("name=S%C3%A3o+Paulo+%26+co&", get.call_args[0][0])
        with mock.patch("themer.sources.fetch.get_json", return_value={}):
            self.assertEqual(cities.search("nowhere"), [])

    def test_with_its_position_nobody_is_asked(self):
        with mock.patch("themer.sources.fetch.get_json", side_effect=AssertionError):
            self.assertEqual(cities_cmd.lookup("New York, 40.71, -74.01"),
                             [{"name": "New York", "where": "", "at": [40.71, -74.01]}])
        self.assertIsNone(widgets.typed_city("Lisbon"))

    def test_a_second_one_of_the_same_name(self):
        have = {"Oslo": OSLO}
        self.assertEqual(widgets.free_name("Oslo", "Norway", OSLO, have), "Oslo")
        self.assertEqual(widgets.free_name("Oslo", "Minnesota, United States", [48.2, -97.13], have), "Oslo, Minnesota")

    def ui(self, *keys, rows=None):
        st = State.new(view.build(self.app, self.full()))
        st.area_index = [a.name for a in st.areas].index("widgets")
        st.focus = ITEMS
        session = mock.Mock()
        session.city = mock.Mock(return_value=rows or [])
        for k in keys:
            if st.key(k) == "city":
                ui_app._city(st, session)
        return st

    @staticmethod
    def drawn(st):
        scr = render.TextScreen(30, 120)
        render.draw(scr, st)
        return scr.text()

    def test_adding_one_in_the_ui(self):
        st = self.ui("end", "enter", *"Oslo", "enter", rows=self.FOUND)
        self.assertIn("2  Oslo, Minnesota, United States", self.drawn(st))
        st.key("9")
        self.assertEqual(st.wanted_cities, {})
        st.key("1")
        self.assertEqual(st.wanted_cities, {"Oslo": OSLO})
        self.assertIn("→ added (unsaved)", self.drawn(st))
        self.assertEqual(st.item.title, "Oslo")
        self.assertTrue(st.cities_changed() and st.dirty)
        st = self.ui("end", "enter", *"Oslo", "enter", rows=self.FOUND[:1])
        self.assertEqual(st.wanted_cities, {"Oslo": OSLO}, "one match needs no question")
        self.assertIn("No city called X", self.ui("end", "enter", "X", "enter").message)

    def test_moving_and_taking_out(self):
        self.save(cities={"Oslo": OSLO, "Lisbon": LISBON, "Paris": [48.85, 2.35]})
        st = self.ui("down", "down", "]")
        self.assertEqual(list(st.wanted_cities), ["Lisbon", "Oslo", "Paris"])
        self.assertEqual(st.item.title, "Oslo")
        st.key("[")
        self.assertFalse(st.dirty)
        st.key("down")
        st.key("space")
        self.assertEqual((list(st.wanted_cities), st.item.title), (["Oslo", "Paris"], "Lisbon"))
        self.assertIn("→ taken out (unsaved)", self.drawn(st))
        st.key("space")
        self.assertFalse(st.dirty, "back where it was")
        st.key("space")
        st.key("u")
        self.assertEqual(list(st.wanted_cities), ["Oslo", "Lisbon", "Paris"])


if __name__ == "__main__":
    unittest.main()
