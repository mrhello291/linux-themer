"""Naming a profile by a folder, a folder of profiles, an archive or a git URL
(commands/locate.py), and the Profiles area of `themer ui`."""
import io
import shutil
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

from themer.commands import locate
from themer.core.console import Console
from themer.core.errors import ManifestError, ThemerError
from themer.core.paths import Paths
from themer.inspect.view import AreaView, Catalog, ItemView
from themer.ui import render
from themer.ui.state import ADD_KEY, AREAS, ITEMS, PROFILES, State


class App:
    def __init__(self, home: Path):
        self.paths = Paths.from_env({"HOME": str(home)})
        self.config = {"profile_paths": []}
        self.console = Console(stream=io.StringIO())
        self.offline = False


def profile(folder: Path, name: str, version: str = "1") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "theme.toml").write_text(f'[theme]\nname = "{name}"\nversion = "{version}"\n')
    return folder


def tar(src: Path, out: Path, top: str) -> Path:
    with tarfile.open(out, "w:gz") as t:
        t.add(src, arcname=top)
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="themer-locate-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "home").mkdir()
        self.app = App(self.tmp / "home")


class KindTest(Base):
    def test_kinds(self):
        one = profile(self.tmp / "one", "One")
        many = self.tmp / "many"
        profile(many / "a", "A")
        arc = tar(one, self.tmp / "one.tar.gz", "one")
        cases = {"graphite": "id", str(one): "folder", str(many): "profiles", str(arc): "archive",
                 "https://github.com/u/look": "git", "https://x.org/look.tar.xz?dl=1": "download",
                 "https://x.org/look.zip": "download", "git+https://x/y.git@v1": "git",
                 "git@github.com:u/look.git": "git"}
        for ref, kind in cases.items():
            self.assertEqual(locate.kind_of(ref), kind, ref)

    def test_profiles_in_stops_at_a_profile_and_skips_hidden(self):
        root = self.tmp / "r"
        profile(root / "a", "A")
        profile(root / "a" / "inner", "Inner")             # inside a profile: not another one
        profile(root / "x" / "profiles" / "b", "B")
        profile(root / ".git" / "c", "C")
        profile(root / "1" / "2" / "3" / "4", "Deep")      # deeper than DEPTH
        self.assertEqual([p.name for p in locate.profiles_in(root)], ["a", "b"])


class FolderTest(Base):
    def test_a_profile_folder_is_used_where_it_is(self):
        one = profile(self.tmp / "loose" / "one", "One")
        f = locate.resolve(self.app, str(one))
        self.assertEqual((f.kind, f.folder, f.loose), ("folder", one.resolve(), True))
        self.app.config["profile_paths"] = [str(self.tmp / "loose")]
        self.assertFalse(locate.resolve(self.app, str(one)).loose)

    def test_a_folder_of_profiles(self):
        many = self.tmp / "many"
        profile(many / "a", "A")
        f = locate.resolve(self.app, str(many))
        self.assertEqual(f.folder, (many / "a").resolve())    # the only one
        profile(many / "b", "B")
        with self.assertRaises(ManifestError) as e:
            locate.resolve(self.app, str(many), ask=False)
        self.assertIn("has 2 profiles", str(e.exception))
        with self.assertRaises(ManifestError):
            locate.resolve(self.app, str(self.tmp / "home"))   # none at all

    def test_an_id_is_left_alone(self):
        self.assertEqual(locate.resolve(self.app, "graphite").ref, "graphite")
        self.assertIsNone(locate.resolve(self.app, None))


class ArchiveTest(Base):
    def test_unpacked_into_themers_profiles_then_updated(self):
        src = profile(self.tmp / "src" / "look", "Look")
        arc = tar(src, self.tmp / "look-1.0.tar.gz", "look-1.0")
        f = locate.resolve(self.app, str(arc))
        dest = self.app.paths.profiles / "look-1.0"           # named after its folder (no [theme] id)
        self.assertEqual(f.folder, dest)
        self.assertTrue((dest / "theme.toml").is_file())
        self.assertIn("unpacked into", f.notes[0])
        self.assertFalse(any(p.name.startswith(".fetch-") for p in self.app.paths.profiles.iterdir()))
        again = locate.resolve(self.app, str(arc))
        self.assertIn("already this archive", again.notes[0])
        profile(src, "Look", version="2")
        tar(src, arc, "look-1.0")
        newer = locate.resolve(self.app, str(arc))
        self.assertIn("updated", newer.notes[0])
        self.assertIn('version = "2"', (dest / "theme.toml").read_text())
        known = {k.id: k for k in locate.known(self.app)}
        self.assertEqual(known["look-1.0"].source, str(arc))

    def test_a_folder_themer_didnt_fetch_is_never_replaced(self):
        mine = profile(self.app.paths.profiles / "look", "Mine")
        src = profile(self.tmp / "src" / "look", "Look")
        with self.assertRaises(ThemerError) as e:
            locate.resolve(self.app, str(tar(src, self.tmp / "look.tar.gz", "look")))
        self.assertIn("didn't fetch it", str(e.exception))
        self.assertIn("Mine", (mine / "theme.toml").read_text())

    def test_a_zip_with_several_profiles(self):
        z = self.tmp / "pack.zip"
        with zipfile.ZipFile(z, "w") as zf:
            for pid in ("a", "b"):
                zf.writestr(f"pack-main/profiles/{pid}/theme.toml", f'[theme]\nname = "{pid}"\n')
        f = locate.resolve(self.app, str(z), choose=False)
        tree = self.app.paths.profiles / "pack"
        self.assertEqual(f.folder, tree)
        self.assertEqual(self.app.config["profile_paths"], [self.app.paths.show(tree / "pack-main" / "profiles")])
        self.assertEqual(sorted(k.id for k in locate.known(self.app)), ["a", "b"])
        with self.assertRaises(ManifestError):
            locate.resolve(self.app, str(z), ask=False)           # several, and nobody to ask

    def test_unsafe_members_are_refused(self):
        bad = self.tmp / "bad.tar.gz"
        with tarfile.open(bad, "w:gz") as t:
            data = b'[theme]\nname = "x"\n'
            info = tarfile.TarInfo("../escape/theme.toml")
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
        with self.assertRaises(ThemerError):
            locate.resolve(self.app, str(bad))
        self.assertFalse((self.app.paths.profiles.parent / "escape").exists())


@unittest.skipUnless(shutil.which("git"), "git is needed")
class GitTest(Base):
    def test_cloned_then_updated(self):
        repo = profile(self.tmp / "repo", "Repo")
        git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run(git + ["add", "."], check=True)
        subprocess.run(git + ["commit", "-qm", "one"], check=True)
        url = f"git+file://{repo}"
        f = locate.resolve(self.app, url)
        self.assertEqual(f.folder, self.app.paths.profiles / "repo")
        self.assertFalse((f.folder / ".git").exists())
        self.assertIn("already this commit", locate.resolve(self.app, url).notes[0])
        profile(repo, "Repo", version="2")
        subprocess.run(git + ["commit", "-qam", "two"], check=True)
        self.assertIn("updated", locate.resolve(self.app, url).notes[0])

    def test_offline_never_clones(self):
        self.app.offline = True
        with self.assertRaises(ThemerError):
            locate.resolve(self.app, "https://example.invalid/look")


class KnownTest(Base):
    def test_the_applied_one_and_extra_folders_are_listed(self):
        here = profile(self.tmp / "p" / "here", "Here")
        loose = profile(self.tmp / "elsewhere" / "loose", "Loose")
        extra = profile(self.tmp / "opened" / "extra", "Extra")
        self.app.config["profile_paths"] = [str(self.tmp / "p")]
        found = locate.known(self.app, {"id": "loose", "root": str(loose)}, [extra])
        self.assertEqual([(k.id, k.applied) for k in found], [("here", False), ("loose", True), ("extra", False)])
        self.assertTrue(locate.is_loose(self.app, loose))
        self.assertFalse(locate.is_loose(self.app, here))


# --- the Profiles area of themer ui ----------------------------------------------------
def catalog(shown: str, applied: str | None) -> Catalog:
    rows = [ItemView(f"{PROFILES}/{p}", p.title(), f"The {p} look", f"~/p/{p}", False, p == applied,
                     "applied" if p == applied else "not applied", pick=p, pick_group=PROFILES,
                     summary="shown here" if p == shown else "") for p in ("graphite", "ember")]
    rows.append(ItemView(ADD_KEY, "Add a folder, archive or URL…", "", "", False, True, "", group="add"))
    areas = [AreaView(PROFILES, "Profiles", "the looks", True, rows, picks={PROFILES: [applied, None]},
                      groups={"": "Profiles themer can find", "add": "Get another"}),
             AreaView("shell", "Shell", "shell themes", True,
                      [ItemView("shell/X", "X", "", "", False, True, "applied")])]
    return Catalog(shown, shown.title(), shown == applied, applied, [], [], areas)


class ProfilesAreaTest(unittest.TestCase):
    def test_starts_on_the_profiles_own_areas(self):
        for shown, applied in (("graphite", "graphite"), ("ember", "graphite"), ("graphite", None)):
            self.assertEqual(State.new(catalog(shown, applied)).area.name, "shell")

    def test_space_shows_another_and_never_saves_a_pick(self):
        st = State.new(catalog("graphite", "graphite"))
        st.key("up"), st.key("right")
        self.assertEqual((st.focus, st.item.key), (ITEMS, "profiles/graphite"))
        self.assertIsNone(st.key("space"))
        self.assertIn("shown here", st.message)
        st.key("down")
        self.assertEqual(st.key("space"), "open")
        self.assertEqual(st.opening, "profiles/ember")
        self.assertFalse(st.dirty)
        self.assertEqual(st.wanted_chosen, {})
        st.key("left")
        self.assertEqual(st.focus, AREAS)
        self.assertIsNone(st.key("space"))                # the area itself can't be switched off
        self.assertNotIn(PROFILES, st.wanted)

    def test_unsaved_switches_keep_you_on_this_profile(self):
        st = State.new(catalog("graphite", "graphite"))
        st.key("right"), st.key("space")                  # Shell's X off
        self.assertTrue(st.dirty)
        st.key("left"), st.key("up"), st.key("right"), st.key("down")
        self.assertIsNone(st.key("space"))
        self.assertIn("Unsaved switches", st.message)

    def test_typing_a_folder_to_add(self):
        st = State.new(catalog("graphite", None))
        st.key("up"), st.key("right")
        while st.item.key != ADD_KEY:
            st.key("down")
        st.key("enter")
        self.assertEqual(st.entry, "")
        for k in "~/my look":
            st.key("space" if k == " " else k)
        self.assertIn("Folder, archive or URL: ~/my look", text(st))
        self.assertEqual(st.key("enter"), "add")
        self.assertEqual((st.opening, st.entry), ("~/my look", None))
        st.key("space")
        self.assertEqual(st.entry, "")
        st.key("esc")
        self.assertIsNone(st.entry)

    def test_drawing(self):
        st = State.new(catalog("ember", "graphite"))
        st.key("up"), st.key("right")
        out = text(st)
        self.assertIn("(•) Graphite", out)
        self.assertIn("( ) Ember", out)
        self.assertIn(" +  Add a folder", out)
        self.assertIn("Profiles    2", out)
        st.key("down")
        self.assertIn("a switches to it (undoing graphite first)", text(st))


def text(st, rows=30, cols=110) -> str:
    scr = render.TextScreen(rows, cols)
    render.draw(scr, st)
    return scr.text()


if __name__ == "__main__":
    unittest.main()
