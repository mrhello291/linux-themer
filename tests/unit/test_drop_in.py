"""Adding to a profile is dropping a file or folder into it (or into the overlay) and applying:
no manifest entry needed. Uses the "alpha" profile from the engine test."""
import json

from themer.engine import planner
from themer.manifest import overlay
from themer.modules import BY_NAME
from themer.modules.wallpaper import BG
from tests.unit.test_engine import ENABLED, write
from tests.unit.test_inspect import Base


class DropInTest(Base):
    def setUp(self):
        super().setUp()
        self.ov = self.paths.overlay("alpha")
        self.alpha = self.profiles / "alpha"

    def items(self, area):
        return {i.key: i for i in BY_NAME[area].items(self.full(), self.paths)}

    def ops(self, prefix):
        pc = self.app.plan_context(self.app.load_profile("alpha"))
        return [o for o in planner.plan(pc) if o.item_key.startswith(prefix)]

    def test_a_picture_straight_in_wallpapers_is_one(self):
        write(self.ov / "wallpapers" / "comet-night.jpg", "jpg")
        write(self.alpha / "wallpapers" / "Plain.svg", "<svg/>")
        write(self.alpha / "wallpapers" / "Dusk" / "dusk.png", "png")
        write(self.alpha / "wallpapers" / "Dusk.jpg", "jpg")           # the folder of that name wins
        write(self.alpha / "wallpapers" / "notes.txt", "not a picture")
        items = self.items("wallpaper")
        self.assertEqual([(i.pick, i.group) for i in items.values() if i.group in ("", "added")],
                         [("Dusk", ""), ("Plain", ""), ("comet-night", "added")])
        self.assertIn("Dusk/ (dusk.png)", items["wallpaper/Dusk"].source)
        self.assertIn("wallpapers/comet-night.jpg", items["wallpaper/comet-night"].source)
        overlay.update(self.ov / "overlay.toml", chosen={"wallpaper": "comet-night"})
        sets = {o.spec["key"]: o.spec["value"] for o in self.ops("wallpaper/comet-night")}
        uri = "'" + (self.ov / "wallpapers" / "comet-night.jpg").as_uri() + "'"
        self.assertEqual((sets[BG + "picture-uri"], sets[BG + "picture-uri-dark"]), (uri, uri))
        self.dconf.write(BG + "picture-uri", uri)
        self.assertEqual(BY_NAME["wallpaper"].running(self.dconf, "wallpaper"), "comet-night")

    def test_an_extension_folder_is_part_of_the_profile(self):
        ext = self.ov / "extensions" / "mine@me"
        write(ext / "metadata.json", json.dumps({"uuid": "mine@me", "name": "Mine", "shell-version": ["50"]}))
        write(ext / "extension.js", "export default class {}\n")
        write(self.ov / "extensions" / "empty@me" / "README", "no metadata: not an extension")
        items = self.items("extensions")
        self.assertEqual(items["extensions/mine@me"].group, "added")
        self.assertIn(".config/themer/overlay/alpha/extensions/mine@me/", items["extensions/mine@me"].source)
        self.assertEqual(items["extensions/hello@alpha"].group, "")
        self.assertNotIn("extensions/empty@me", items)
        self.apply()
        self.assertTrue((self.paths.extensions / "mine@me" / "metadata.json").is_file())
        self.assertIn("mine@me", self.dconf.read(ENABLED))
        self.disable("extensions/mine@me")                           # and switches off like any other
        self.apply()
        self.assertFalse((self.paths.extensions / "mine@me").exists())
        self.assertNotIn("mine@me", self.dconf.read(ENABLED))

    def test_an_entry_still_sets_a_folder_up(self):
        write(self.alpha / "extensions" / "quiet@alpha" / "metadata.json",
              json.dumps({"uuid": "quiet@alpha", "name": "Quiet", "shell-version": ["50"]}))
        toml = self.alpha / "theme.toml"
        toml.write_text(toml.read_text() + '\n[[extension]]\nuuid = "quiet@alpha"\nenable = false\n')
        uuids = [e["uuid"] for e in self.full().section("extension")]
        self.assertEqual(uuids.count("quiet@alpha"), 1)
        self.assertFalse([o for o in self.ops("extensions/quiet@alpha") if o.kind == "dconf-list"])

    def test_a_launcher_from_the_overlay_is_listed_as_yours(self):
        write(self.ov / "launchers" / "mine.desktop", "[Desktop Entry]\nType=Application\nName=Mine\nExec=true\n")
        write(self.alpha / "launchers" / "theirs.desktop",
              "[Desktop Entry]\nType=Application\nName=Theirs\nExec=true\n")
        items = self.items("launchers")
        self.assertEqual(items["launchers/mine.desktop"].group, "added")
        self.assertEqual(items["launchers/theirs.desktop"].group, "")
