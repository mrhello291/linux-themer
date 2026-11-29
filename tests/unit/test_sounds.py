"""Sound themes: one folder per theme, the profile's and the ones added in the overlay; one in use,
or yours left alone (GNOME Settings' own alert-sound theme, __custom, included)."""
import os

from themer.commands import inspect as inspect_cmd
from themer.engine import planner
from themer.engine.executor import Executor
from themer.inspect import view
from themer.manifest import overlay
from themer.modules import BY_NAME
from themer.modules.sounds import NAME_KEY
from themer.state.journal import Journal
from tests.unit.test_engine import write
from tests.unit.test_inspect import Base

SOUNDS = BY_NAME["sounds"]


def theme(root, name, comment="", inherits="freedesktop", sounds=("bell.oga",)):
    write(root / "sounds" / name / "index.theme",
          f"[Sound Theme]\nName={name}\n" + (f"Comment={comment}\n" if comment else "")
          + f"Inherits={inherits}\nDirectories=stereo\n\n[stereo]\nOutputProfile=stereo\n")
    for s in sounds:
        write(root / "sounds" / name / "stereo" / s, "ogg")


class SoundsBase(Base):
    def setUp(self):
        super().setUp()
        self.alpha = self.profiles / "alpha"
        theme(self.alpha, "Chime", "Soft glass chimes", sounds=("bell.oga", "complete.oga"))
        theme(self.alpha, "Quiet")
        write(self.alpha / "sounds" / "Loose" / "bell.oga", "ogg")             # no index.theme: not listed
        theme(self.paths.overlay("alpha"), "Mine")
        self.dconf.write(NAME_KEY, "'__custom'")          # an alert sound picked in GNOME Settings
        write(self.paths.sounds / "__custom" / "index.theme", "[Sound Theme]\nName=__custom\nInherits=Yaru\n")

    def ops(self):
        pc = self.app.plan_context(self.app.load_profile("alpha"))
        return [o for o in planner.plan(pc) if o.item_key.startswith("sounds")], pc

    def pick(self, name):
        return inspect_cmd.pick(self.app, "alpha", "sounds", name)

    def remove(self):
        Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal)).remove_all()


class SoundsTest(SoundsBase):
    def test_themes_are_the_profiles_then_yours(self):
        items = SOUNDS.items(self.full(), self.paths)
        self.assertEqual([(i.key, i.group, i.pick) for i in items],
                         [("sounds/Chime", "", "Chime"), ("sounds/Quiet", "", "Quiet"),
                          ("sounds/Mine", "added", "Mine"), ("sounds/yours", "yours", "yours")])
        by = {i.key: i for i in items}
        self.assertEqual(by["sounds/Chime"].description, "Soft glass chimes")
        self.assertIn("(2 sounds) · the profile's default", by["sounds/Chime"].source)
        self.assertEqual(by["sounds/Quiet"].description, "Alerts and event sounds; the rest from freedesktop")
        pc = self.app.plan_context(self.full())
        self.assertIn("sounds/Loose: no index.theme", "\n".join(f.detail for f in SOUNDS.checks(pc)))

    def test_every_theme_is_linked_and_the_pick_is_set(self):
        ops, _ = self.ops()
        links = {o.spec["dest"]: o.spec["src"] for o in ops if o.kind == "link"}
        self.assertEqual(links, {str(self.paths.sounds / "Chime"): str(self.alpha / "sounds/Chime"),
                                 str(self.paths.sounds / "Quiet"): str(self.alpha / "sounds/Quiet"),
                                 str(self.paths.sounds / "Mine"): str(self.paths.overlay("alpha") / "sounds/Mine")})
        name = next(o for o in ops if o.kind == "dconf-key")
        self.assertEqual((name.spec["value"], name.item_key), ("'Chime'", "sounds/Chime"))

    def test_apply_pick_yours_remove(self):
        self.apply()
        self.assertEqual(self.dconf.read(NAME_KEY), "'Chime'")
        self.assertTrue((self.paths.sounds / "Chime/stereo/complete.oga").exists())
        self.pick("quiet")
        self.assertEqual(overlay.read_chosen(self.overlay_file), {"sounds": "Quiet"})
        self.apply()
        self.assertEqual(self.dconf.read(NAME_KEY), "'Quiet'")
        self.pick("yours")                                      # your alert sound back
        self.apply()
        self.assertEqual(self.dconf.read(NAME_KEY), "'__custom'")
        self.pick("Chime")
        self.apply()
        self.remove()
        self.assertEqual(self.dconf.read(NAME_KEY), "'__custom'")
        self.assertFalse(os.path.lexists(self.paths.sounds / "Chime"))
        self.assertTrue((self.paths.sounds / "__custom/index.theme").exists(), "GNOME Settings' own is untouched")

    def test_names_that_are_taken_are_not_listed(self):
        theme(self.alpha, "__custom")
        theme(self.alpha, "yours")
        self.assertNotIn("__custom", {i.pick for i in SOUNDS.items(self.full(), self.paths)})
        pc = self.app.plan_context(self.full())
        said = "\n".join(f.detail for f in SOUNDS.checks(pc))
        self.assertIn("sounds/__custom: '__custom' is taken", said)
        self.assertIn("sounds/yours: 'yours' is taken", said)

    def test_your_files_for_the_profiles_theme_make_a_folder_of_links(self):
        write(self.paths.overlay("alpha") / "sounds/Chime/stereo/bell.oga", "my bell")
        self.apply()
        self.assertEqual((self.paths.sounds / "Chime/stereo/bell.oga").read_text(), "my bell")
        self.assertEqual((self.paths.sounds / "Chime/stereo/complete.oga").read_text(), "ogg")

    def test_view(self):
        self.apply()
        items = {i.key: i for i in view.build(self.app, self.full()).area("sounds").items}
        self.assertEqual(items["sounds/Chime"].state, "in use")
        self.assertEqual(items["sounds/Quiet"].state, "ready")
        self.dconf.write(NAME_KEY, "'Quiet'")                     # Settings or Tweaks, say
        items = {i.key: i for i in view.build(self.app, self.full()).area("sounds").items}
        self.assertEqual(items["sounds/Chime"].state, "changed by you")
        self.assertEqual(items["sounds/Quiet"].state, "in use, set outside themer")
