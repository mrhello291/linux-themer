"""Sounds: sound sets, one folder each (the profile's and the ones added in the overlay); each event
GNOME plays is a pick of its own, from any set that has a sound for it; one set for everything else,
or yours left alone (GNOME Settings' own alert-sound theme, __custom, included)."""
import os

from themer.commands import inspect as inspect_cmd
from themer.engine import planner
from themer.engine.executor import Executor
from themer.inspect import view
from themer.manifest import overlay
from themer.modules import BY_NAME
from themer.modules.sounds import NAME_KEY, classify
from themer.state.journal import Journal
from tests.unit.test_engine import write
from tests.unit.test_inspect import Base

SOUNDS = BY_NAME["sounds"]


def theme(root, name, comment="", sounds=("bell.oga",)):
    write(root / "sounds" / name / "index.theme",
          f"[Sound Theme]\nName={name}\n" + (f"Comment={comment}\n" if comment else "")
          + "Inherits=freedesktop\nDirectories=stereo\n\n[stereo]\nOutputProfile=stereo\n")
    for s in sounds:
        write(root / "sounds" / name / "stereo" / s, f"{name}:{s}")


class SoundsBase(Base):
    def setUp(self):
        super().setUp()
        self.alpha = self.profiles / "alpha"
        theme(self.alpha, "Chime", "Soft glass chimes",
              sounds=("bell.oga", "complete.oga", "complete-soft.oga", "device-added.oga", "device-removed.oga",
                      "message-new-instant.oga", "trash-empty.oga"))
        theme(self.alpha, "Quiet", sounds=("bell-terminal.wav", "message-new-instant-rhodes.oga", "device-added.oga"))
        write(self.alpha / "sounds" / "Loose" / "bell.oga", "ogg")             # no index.theme: not listed
        theme(self.paths.overlay("alpha"), "Mine")
        self.dconf.write(NAME_KEY, "'__custom'")          # an alert sound picked in GNOME Settings
        write(self.paths.sounds / "__custom" / "index.theme", "[Sound Theme]\nName=__custom\nInherits=Yaru\n")
        self.out = self.paths.sounds / "themer-alpha" / "stereo"

    def ops(self):
        pc = self.app.plan_context(self.app.load_profile("alpha"))
        return [o for o in planner.plan(pc) if o.item_key.startswith("sounds")], pc

    def links(self):
        ops, _ = self.ops()
        return {os.path.basename(o.spec["dest"]): (os.path.relpath(o.spec["src"], self.profiles.parent), o.item_key)
                for o in ops if o.kind == "link"}

    def pick(self, group, name):
        return inspect_cmd.pick(self.app, "alpha", group, name)

    def remove(self):
        Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal)).remove_all()


class SoundsTest(SoundsBase):
    def test_classify(self):
        self.assertEqual(classify("bell"), ("bell", ""))
        self.assertEqual(classify("bell-terminal"), ("bell-terminal", ""))          # a name, not a variant
        self.assertEqual(classify("bell-slick"), ("bell", "slick"))
        self.assertEqual(classify("message-new-email"), ("message-new-email", ""))
        self.assertEqual(classify("message-new-instant-rhodes"), ("message-new-instant", "rhodes"))
        self.assertEqual(classify("desktop-login-service-login"), ("desktop-login", "service-login"))
        self.assertIsNone(classify("trash-empty"))

    def test_each_event_offers_the_sets_that_have_it(self):
        items = SOUNDS.items(self.full(), self.paths)
        by_group = {}
        for i in items:
            by_group.setdefault(i.choose_key, []).append(i.pick)
        self.assertEqual(by_group["sounds/alert"], ["Chime", "Quiet", "Mine"])      # bell-terminal.wav counts
        self.assertEqual(by_group["sounds/notification"], ["Chime", "Quiet/rhodes"])
        self.assertEqual(by_group["sounds/done"], ["Chime", "Chime/soft"])
        self.assertEqual(by_group["sounds/drive"], ["Chime"])            # Quiet has a drive going in, not out
        self.assertNotIn("sounds/volume", by_group)                      # no set has one
        self.assertEqual(by_group["sounds"], ["Chime", "Quiet", "Mine", "yours"])
        by = {i.key: i for i in items}
        self.assertEqual(by["sounds/notification/Quiet/rhodes"].title, "Quiet · Rhodes")
        self.assertEqual(by["sounds/drive/Chime"].source, "sounds/Chime/ in: device-added.oga · out: device-removed.oga")
        self.assertEqual(by["sounds/alert/Mine"].group, "event:alert")
        self.assertEqual((by["sounds/Mine"].group, by["sounds/Chime"].group), ("added", "sets"))
        self.assertIn("(7 sounds) · the profile's default", by["sounds/Chime"].source)
        pc = self.app.plan_context(self.full())
        self.assertIn("sounds/Loose: no index.theme", "\n".join(f.detail for f in SOUNDS.checks(pc)))

    def test_every_name_of_each_event_links_the_pick_and_the_set_does_the_rest(self):
        links = self.links()
        self.assertEqual(links["bell.oga"], ("profiles/alpha/sounds/Chime/stereo/bell.oga", "sounds/alert/Chime"))
        self.assertEqual(links["bell-window-system.oga"][0], "profiles/alpha/sounds/Chime/stereo/bell.oga")
        # mail has no sound of Chime's own: the event's first sound
        self.assertEqual(links["message-new-email.oga"][0], "profiles/alpha/sounds/Chime/stereo/message-new-instant.oga")
        self.assertEqual(links["device-removed.oga"][1], "sounds/drive/Chime")
        self.assertEqual(links["trash-empty.oga"], ("profiles/alpha/sounds/Chime/stereo/trash-empty.oga", "sounds/Chime"))
        self.assertNotIn("complete-soft.oga", links)                      # a variant isn't a sound of its own
        ops, _ = self.ops()
        name = next(o for o in ops if o.kind == "dconf-key")
        self.assertEqual((name.spec["value"], name.item_key), ("'themer-alpha'", "sounds/Chime"))

    def test_picks_per_event(self):
        self.pick("sounds/alert", "quiet")
        self.pick("sounds/notification", "Quiet/rhodes")
        self.pick("sounds/done", "Chime/soft")
        self.assertEqual(overlay.read_chosen(self.overlay_file),
                         {"sounds/alert": "Quiet", "sounds/notification": "Quiet/rhodes", "sounds/done": "Chime/soft"})
        links = self.links()
        self.assertEqual(links["bell.wav"], ("profiles/alpha/sounds/Quiet/stereo/bell-terminal.wav", "sounds/alert/Quiet"))
        self.assertNotIn("bell.oga", links)
        self.assertEqual(links["message.oga"][0], "profiles/alpha/sounds/Quiet/stereo/message-new-instant-rhodes.oga")
        self.assertEqual(links["complete.oga"][0], "profiles/alpha/sounds/Chime/stereo/complete-soft.oga")
        self.pick("sounds/alert", "Chime")                                # the default: nothing to keep
        self.assertNotIn("sounds/alert", overlay.read_chosen(self.overlay_file))

    def test_apply_pick_yours_remove(self):
        self.apply()
        self.assertEqual(self.dconf.read(NAME_KEY), "'themer-alpha'")
        self.assertEqual((self.out / "bell.oga").read_text(), "Chime:bell.oga")
        self.assertIn("Inherits=freedesktop", (self.out.parent / "index.theme").read_text())
        self.pick("sounds/alert", "Quiet")
        self.apply()
        self.assertEqual((self.out / "bell-terminal.wav").read_text(), "Quiet:bell-terminal.wav")
        self.assertFalse(os.path.lexists(self.out / "bell.oga"), "the old link went with the old pick")
        self.pick("sounds", "yours")                                     # your alert sound back
        self.apply()
        self.assertEqual(self.dconf.read(NAME_KEY), "'__custom'")
        self.assertFalse(os.path.lexists(self.out.parent))
        self.pick("sounds", "Chime")
        self.apply()
        self.remove()
        self.assertEqual(self.dconf.read(NAME_KEY), "'__custom'")
        self.assertFalse(os.path.lexists(self.out.parent))
        self.assertTrue((self.paths.sounds / "__custom/index.theme").exists(), "GNOME Settings' own is untouched")

    def test_defaults_from_theme_toml(self):
        with open(self.alpha / "theme.toml", "a") as f:
            f.write('\n[sounds]\ndefault = "Quiet"\ndone = "Chime/soft"\nalert = "Nope"\n')
        picks = SOUNDS.picks(self.full(), self.paths)
        self.assertEqual(picks["sounds"], ("Quiet", "Quiet"))
        self.assertEqual(picks["sounds/done"], ("Chime/soft", "Chime/soft"))
        self.assertEqual(picks["sounds/alert"], ("Quiet", "Quiet"))           # the set's own
        self.assertEqual(picks["sounds/drive"], ("Chime", "Chime"))           # Quiet has none: the first
        pc = self.app.plan_context(self.full())
        self.assertIn("[sounds] alert = 'Nope' names no option", "\n".join(f.detail for f in SOUNDS.checks(pc)))

    def test_yours_picks_no_event(self):
        self.pick("sounds", "yours")
        picks = SOUNDS.picks(self.full(), self.paths)
        self.assertEqual(picks["sounds/alert"], (None, "Chime"))
        self.assertEqual(self.links(), {})

    def test_a_pick_that_is_gone(self):
        overlay.update(self.overlay_file, chosen={"sounds/alert": "Gone"})
        _, pc = self.ops()
        self.assertIn("The sound you picked for sounds/alert, Gone, isn't in the profile any more: using Chime",
                      "\n".join(pc.notices))

    def test_names_that_are_taken_are_not_listed(self):
        theme(self.alpha, "__custom")
        theme(self.alpha, "yours")
        self.assertNotIn("__custom", {i.pick for i in SOUNDS.items(self.full(), self.paths)})
        pc = self.app.plan_context(self.full())
        said = "\n".join(f.detail for f in SOUNDS.checks(pc))
        self.assertIn("sounds/__custom: '__custom' is taken", said)
        self.assertIn("sounds/yours: 'yours' is taken", said)

    def test_your_file_in_a_profiles_set_replaces_its_sound(self):
        write(self.paths.overlay("alpha") / "sounds/Chime/stereo/bell.oga", "my bell")
        self.apply()
        self.assertEqual((self.out / "bell.oga").read_text(), "my bell")
        self.assertEqual((self.out / "complete.oga").read_text(), "Chime:complete.oga")

    def test_view(self):
        self.apply()
        items = {i.key: i for i in view.build(self.app, self.full()).area("sounds").items}
        self.assertEqual(items["sounds/Chime"].state, "in use")
        self.assertEqual(items["sounds/alert/Chime"].state, "in use")
        self.assertEqual(items["sounds/alert/Quiet"].state, "")
        self.pick("sounds/alert", "Quiet")
        items = {i.key: i for i in view.build(self.app, self.full()).area("sounds").items}
        self.assertEqual(items["sounds/alert/Chime"].state, "in use until the next apply")

    def test_preview(self):
        by = {i.key: i for i in SOUNDS.items(self.full(), self.paths)}
        self.assertEqual([os.path.basename(f) for f in by["sounds/drive/Chime"].preview],
                         ["device-added.oga", "device-removed.oga"])
        self.assertEqual([os.path.basename(f) for f in by["sounds/notification/Chime"].preview],
                         ["message-new-instant.oga"])                         # mail falls back: played once
        self.assertEqual([os.path.basename(f) for f in by["sounds/Chime"].preview],
                         ["bell.oga", "message-new-instant.oga", "complete.oga"])
        self.assertEqual(by["sounds/yours"].preview, ())
