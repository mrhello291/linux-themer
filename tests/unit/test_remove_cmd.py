"""`themer remove <profile>`: naming the applied profile is fine; naming another is refused."""
import os
import tempfile
import unittest

from themer.commands.remove import names_it

ACTIVE = {"id": "catppuccin-mocha", "name": "Catppuccin Mocha (unofficial)", "root": "/x/profiles/catppuccin-mocha"}


class NamesItTest(unittest.TestCase):
    def test_id_name_or_folder(self):
        for ref in ("catppuccin-mocha", "Catppuccin Mocha (unofficial)", "catppuccin mocha (unofficial)"):
            self.assertTrue(names_it(ref, ACTIVE), ref)
        with tempfile.TemporaryDirectory() as d:
            link = os.path.join(d, "here")
            os.symlink(d, link)
            self.assertTrue(names_it(link, {**ACTIVE, "root": d}), "a folder, however it's reached")

    def test_another_profile_or_nothing(self):
        self.assertFalse(names_it("graphite", ACTIVE))
        self.assertFalse(names_it("catppuccin-mocha", None))
