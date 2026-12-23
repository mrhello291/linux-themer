import tempfile
import textwrap
import unittest
from pathlib import Path

from themer.core.errors import ManifestError
from themer.core.paths import Paths
from themer.manifest import loader
from themer.manifest.merge import merge


def write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text))


class ManifestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.paths = Paths.from_env({"HOME": str(self.tmp / "home")})
        self.pdir = self.tmp / "profiles"
        self.config = {"profile_paths": [str(self.pdir)]}
        write(self.pdir / "base" / "theme.toml", """
            [theme]
            name = "Base"
            [settings]
            "/a/x" = "1"
            "/a/y" = "2"
            [[extension]]
            uuid = "one@x"
            source = "ego"
            [[extension]]
            uuid = "two@x"
            source = "ego"
        """)
        write(self.pdir / "base" / "shell" / "gnome-shell.css", "base")
        write(self.pdir / "base" / "shell" / "only-base.svg", "svg")
        write(self.pdir / "child" / "theme.toml", """
            [theme]
            name = "Child"
            extends = ["base"]
            [settings]
            "/a/y" = "3"
            [[extension]]
            uuid = "two@x"
            remove = true
            [[extension]]
            uuid = "three@x"
            source = "local"
        """)
        write(self.pdir / "child" / "shell" / "gnome-shell.css", "child")

    def test_extends_merges_settings_and_items(self):
        p = loader.load("child", self.paths, self.config)
        self.assertEqual(p.section("settings"), {"/a/x": "1", "/a/y": "3"})
        self.assertEqual([e["uuid"] for e in p.section("extension", [])], ["one@x", "three@x"])
        self.assertEqual(p.layers, [self.pdir / "base", self.pdir / "child"])

    def test_extends_a_profile_from_another_folder(self):
        write(self.tmp / "own" / "mine" / "theme.toml", '[theme]\nname = "Mine"\nextends = ["base"]\n')
        p = loader.load(str(self.tmp / "own" / "mine"), self.paths, self.config)
        self.assertEqual(p.layers, [self.pdir / "base", self.tmp / "own" / "mine"])

    def test_missing_base_says_who_needs_it(self):
        write(self.pdir / "alone" / "theme.toml", '[theme]\nname = "Alone"\nextends = ["gone"]\n')
        with self.assertRaises(ManifestError) as e:
            loader.load("alone", self.paths, self.config)
        self.assertIn("alone builds on the profile 'gone'", str(e.exception))
        self.assertIn("themer add", str(e.exception))

    def test_files_last_layer_wins(self):
        p = loader.load("child", self.paths, self.config)
        files = p.files("shell")
        self.assertEqual(files["gnome-shell.css"].read_text(), "child")
        self.assertEqual(files["only-base.svg"].read_text(), "svg")

    def test_overlay_layer(self):
        ov = self.paths.overlay("child")
        write(ov / "shell" / "gnome-shell.css", "mine")
        write(ov / "overlay.toml", '[settings]\n"/a/z" = "9"\n')
        p = loader.load("child", self.paths, self.config)
        self.assertEqual(p.files("shell")["gnome-shell.css"].read_text(), "mine")
        self.assertEqual(p.section("settings")["/a/z"], "9")

    def test_typos_are_errors(self):
        write(self.pdir / "bad" / "theme.toml", '[theme]\nname = "x"\n[shel]\nname = "y"\n')
        with self.assertRaisesRegex(ManifestError, "unknown section"):
            loader.load("bad", self.paths, self.config)
        write(self.pdir / "bad2" / "theme.toml", '[theme]\nname = "x"\n[shell]\nnmae = "y"\n')
        with self.assertRaisesRegex(ManifestError, "unknown key"):
            loader.load("bad2", self.paths, self.config)

    def test_extends_loop(self):
        write(self.pdir / "a" / "theme.toml", '[theme]\nname = "a"\nextends = ["b"]\n')
        write(self.pdir / "b" / "theme.toml", '[theme]\nname = "b"\nextends = ["a"]\n')
        with self.assertRaisesRegex(ManifestError, "loop"):
            loader.load("a", self.paths, self.config)

    def test_merge_plain_lists_replace(self):
        self.assertEqual(merge({"a": [1, 2]}, {"a": [3]}), {"a": [3]})


if __name__ == "__main__":
    unittest.main()
