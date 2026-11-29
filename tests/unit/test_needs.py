"""What's in the Settings area (each key, with what it does), and settings a profile's look depends
on ([requires] settings): changing one is still yours to do, but themer says what it breaks.
Uses the "alpha" profile from the engine test."""
from themer.doctor import checks
from themer.engine.executor import Executor
from themer.inspect import view
from themer.modules import BY_NAME, requires
from themer.state.journal import Journal
from tests.unit.test_engine import write
from tests.unit.test_inspect import Base

SCHEME = "/org/gnome/desktop/interface/color-scheme"
BUTTONS = "/org/gnome/desktop/wm/preferences/button-layout"
WHY = "the CSS is dark only"


class NeedsTest(Base):
    def setUp(self):
        super().setUp()
        self.alpha = self.profiles / "alpha"
        toml = self.alpha / "theme.toml"
        toml.write_text(toml.read_text() + f'\n[requires.settings]\n"{SCHEME}" = "{WHY}"\n')
        write(self.alpha / "dconf" / "main.ini",
              "# Window buttons.\n\n[org/gnome/desktop/wm/preferences]\n# Only a close button\n"
              "button-layout='close:'\n; no comment for this one\n\naction-double-click-titlebar='none'\n")
        self.dconf.summaries[f"/org/gnome/desktop/wm/preferences/action-double-click-titlebar"] = \
            "Action on title bar double-click"

    def notes(self):
        cat = view.build(self.app, self.full())
        return {i.key: i.notes for i in cat.area("dconf").items}

    def change_it_yourself(self):
        self.apply()
        self.dconf.write(SCHEME, "'prefer-light'")
        Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal)).reconcile()

    def test_each_key_says_what_it_does(self):
        notes = self.notes()
        self.assertEqual(notes["dconf/main.ini"],
                         ["button-layout = 'close:': Only a close button",
                          "action-double-click-titlebar = 'none': Action on title bar double-click"])
        self.assertEqual(notes["dconf/settings"], [f"color-scheme = 'prefer-dark' · Alpha depends on it: {WHY}"])

    def test_the_profile_remembers_what_it_depends_on(self):
        self.assertEqual(self.full().info()["needs"], {SCHEME: WHY})
        self.apply()
        self.assertEqual(self.ledger.profile["needs"], {SCHEME: WHY})

    def test_changing_one_is_yours_but_explained(self):
        self.change_it_yourself()
        rid = f"dconf-key:{SCHEME}"
        self.assertIn(rid, self.ledger.released)
        self.assertEqual(requires.changed_needs(self.ledger.profile, self.ledger.released), [(rid, SCHEME, WHY)])
        self.assertTrue(self.notes()["dconf/settings"][0].startswith("! you changed it to 'prefer-light'. "))
        found = {f.subject: f for f in checks.released_findings(self.app)}
        f = next(f for f in found.values() if "color-scheme" in f.subject)
        self.assertEqual((f.status, f.fix), ("warn", f"themer reclaim '{rid}'"))
        self.assertIn(f"you changed color-scheme, which Alpha depends on: {WHY}", f.detail)
        self.assertEqual(self.dconf.read(SCHEME), "'prefer-light'", "left as you set it")

    def test_other_changed_keys_are_only_yours(self):
        self.apply()
        self.dconf.write(BUTTONS, "'close,minimize:'")
        Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal)).reconcile()
        self.assertEqual(requires.changed_needs(self.ledger.profile, self.ledger.released), [])
        self.assertEqual({f.status for f in checks.released_findings(self.app)}, {"info"})

    def test_a_needed_key_the_profile_doesnt_set(self):
        pc = self.app.plan_context(self.app.load_profile("alpha"))
        self.assertEqual(BY_NAME["dconf"].checks(pc), [])
        self.disable("dconf/settings")
        pc = self.app.plan_context(self.app.load_profile("alpha"))
        [f] = BY_NAME["dconf"].checks(pc)
        self.assertEqual((f.status, f.subject), ("warn", "color-scheme"))
        self.assertIn("nothing in the profile sets it now", f.detail)
