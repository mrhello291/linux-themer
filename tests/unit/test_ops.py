import itertools
import json
import unittest
from unittest import mock

from themer.core.paths import Paths, show_home
from themer.ops import base
from themer.ops.block import BlockOp
from themer.ops.copy import CopyOp
from themer.ops.dconf import DconfDictOp, DconfKeyOp, DconfListOp
from themer.ops.generated import GeneratedOp
from themer.ops.jsonfile import JsonOp
from themer.ops.keyfile import KeyfileOp
from themer.ops.link import LinkOp
from themer.platform.dconf import MemoryDconf
from tests.unit.helpers import make_ctx, run_op, snapshot


class LinkTest(unittest.TestCase):
    def setUp(self):
        self.ctx = make_ctx()
        self.home = self.ctx.paths.home
        self.src = self.home / "profile" / "gtk.css"
        self.src.parent.mkdir()
        self.src.write_text("theme")

    def test_link_into_new_dirs_and_undo_removes_them(self):
        before = snapshot(self.home)
        dest = self.home / ".config" / "gtk-4.0" / "gtk.css"
        e = run_op(self.ctx, LinkOp(self.src, dest))
        self.assertEqual(dest.read_text(), "theme")
        self.assertEqual(LinkOp.check(self.ctx, e).status, base.OK)
        LinkOp.undo(self.ctx, e)
        self.assertEqual(snapshot(self.home), before)

    def test_existing_file_is_backed_up_and_restored(self):
        dest = self.home / "gtk.css"
        dest.write_text("mine")
        e = run_op(self.ctx, LinkOp(self.src, dest))
        self.assertTrue(dest.is_symlink())
        LinkOp.undo(self.ctx, e)
        self.assertFalse(dest.is_symlink())
        self.assertEqual(dest.read_text(), "mine")

    def test_statuses(self):
        dest = self.home / "x"
        e = run_op(self.ctx, LinkOp(self.src, dest))
        dest.unlink()
        self.assertEqual(LinkOp.check(self.ctx, e).status, base.MISSING)
        dest.write_text("user file")
        self.assertEqual(LinkOp.check(self.ctx, e).status, base.REPLACED)
        dest.unlink()
        dest.symlink_to("/elsewhere")
        self.assertEqual(LinkOp.check(self.ctx, e).status, base.FOREIGN)
        dest.unlink()
        dest.symlink_to(self.src)
        self.src.unlink()
        self.assertEqual(LinkOp.check(self.ctx, e).status, base.DANGLING)

    def test_reapply_with_new_source_keeps_original_backup(self):
        dest = self.home / "gtk.css"
        dest.write_text("mine")
        e1 = run_op(self.ctx, LinkOp(self.src, dest))
        other = self.home / "profile" / "other.css"
        other.write_text("other")
        e2 = run_op(self.ctx, LinkOp(other, dest), prev=e1)
        self.assertEqual(dest.read_text(), "other")
        self.assertEqual(e2["state"]["backup"], e1["state"]["backup"])
        LinkOp.undo(self.ctx, e2)
        self.assertEqual(dest.read_text(), "mine")

    def test_undo_works_without_the_source(self):
        dest = self.home / "gtk.css"
        e = run_op(self.ctx, LinkOp(self.src, dest))
        self.src.unlink()
        LinkOp.undo(self.ctx, e)
        self.assertFalse(dest.is_symlink() or dest.exists())

    def test_recover_after_crash_between_backup_and_link(self):
        dest = self.home / "gtk.css"
        dest.write_text("mine")
        op = LinkOp(self.src, dest)
        state = op.prepare(self.ctx, None)
        self.ctx.backups.stash_as(dest, state["next_backup"])  # crash right after this
        entry = op.entry(state)
        self.assertFalse(LinkOp.recover(self.ctx, entry))
        self.assertEqual(dest.read_text(), "mine")


class CopyBlockTest(unittest.TestCase):
    def setUp(self):
        self.ctx = make_ctx()
        self.home = self.ctx.paths.home

    def test_copy_folder_roundtrip(self):
        src = self.home / "src"
        (src / "a").mkdir(parents=True)
        (src / "a" / "f").write_text("1")
        before = snapshot(self.home)
        dest = self.home / ".local/share/fonts/x"
        e = run_op(self.ctx, CopyOp(src, dest))
        self.assertEqual((dest / "a" / "f").read_text(), "1")
        self.assertEqual(CopyOp.check(self.ctx, e).status, base.OK)
        (dest / "a" / "f").write_text("edited")
        self.assertEqual(CopyOp.check(self.ctx, e).status, base.MODIFIED)
        (dest / "a" / "f").write_text("1")
        CopyOp.undo(self.ctx, e)
        self.assertEqual(snapshot(self.home), before)

    def test_block_in_users_file(self):
        f = self.home / "gtk.css"
        f.write_text("/* my css */\nwindow {}\n")
        e = run_op(self.ctx, BlockOp(f, "gtk", "button {}", style="css", position="top"))
        text = f.read_text()
        self.assertTrue(text.startswith("/* >>> themer:gtk"))
        self.assertIn("window {}", text)
        # re-apply replaces, never duplicates
        e = run_op(self.ctx, BlockOp(f, "gtk", "label {}", style="css", position="top"), prev=e)
        self.assertEqual(f.read_text().count(">>> themer:gtk"), 1)
        self.assertEqual(BlockOp.check(self.ctx, e).status, base.OK)
        BlockOp.undo(self.ctx, e)
        self.assertEqual(f.read_text(), "/* my css */\nwindow {}\n")

    def test_block_creates_and_deletes_file(self):
        f = self.home / ".config/environment.d/x.conf"
        before = snapshot(self.home)
        e = run_op(self.ctx, BlockOp(f, "env", "A=1"))
        BlockOp.undo(self.ctx, e)
        self.assertEqual(snapshot(self.home), before)

    def test_block_removal_leaves_every_byte(self):
        f = self.home / "gtk.css"
        for text in ("a {}", "a {}\n", "a {}\n\n\n", "\n", "", "a {}\r\nb {}\r\n", "a {}\r\nb {}", "a {}\r\nb {}\n"):
            for places in itertools.product(("top", "bottom"), repeat=2):
                for order in ((0, 1), (1, 0)):
                    with self.subTest(text=text, places=places, order=order):
                        f.write_bytes(text.encode())
                        ops = [BlockOp(f, name, "one {}\ntwo {}", style="css", position=p)
                               for name, p in zip(("x", "y"), places)]
                        entries = [run_op(self.ctx, op) for op in ops]
                        entries[0] = run_op(self.ctx, ops[0], prev=entries[0])      # applied again
                        for e in entries:
                            self.assertEqual(BlockOp.check(self.ctx, e).status, base.OK)
                        for n in order:
                            BlockOp.undo(self.ctx, entries[n])
                        self.assertEqual(f.read_bytes().decode(), text)

    def test_block_in_a_file_an_editor_saved_with_other_line_ends(self):
        f = self.home / "gtk.css"
        f.write_text("a {}\n")
        e = run_op(self.ctx, BlockOp(f, "x", "one {}\ntwo {}", style="css"))
        f.write_bytes(f.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(BlockOp.check(self.ctx, e).status, base.OK, "not an edit of the block")
        BlockOp.undo(self.ctx, e)
        self.assertEqual(f.read_bytes(), b"a {}\r\n")

    def test_block_of_an_earlier_themer(self):
        """It ended the file's last line and its own; that newline isn't told from yours any more."""
        f = self.home / "gtk.css"
        e = run_op(self.ctx, BlockOp(f, "x", "one {}", style="css"))
        block = f.read_text()
        f.write_text("a {}\n" + block + "/* added since */\n")
        BlockOp.undo(self.ctx, {**e, "state": {"hash": e["state"]["hash"], "created_file": False}})
        self.assertEqual(f.read_text(), "a {}\n/* added since */\n")

    def test_block_edited_by_user_is_released(self):
        f = self.home / "a.conf"
        e = run_op(self.ctx, BlockOp(f, "x", "A=1"))
        f.write_text(f.read_text().replace("A=1", "A=2"))
        self.assertEqual(BlockOp.check(self.ctx, e).status, base.MODIFIED)


class KeyJsonTest(unittest.TestCase):
    def setUp(self):
        self.ctx = make_ctx()
        self.home = self.ctx.paths.home

    def test_keyfile_keeps_comments_and_restores(self):
        f = self.home / "settings.ini"
        original = "# my comment\n[Settings]\ngtk-a=1\n"
        f.write_text(original)
        e = run_op(self.ctx, KeyfileOp(f, "Settings", "gtk-a", "2"))
        e2 = run_op(self.ctx, KeyfileOp(f, "Settings", "gtk-b", "x"))
        self.assertIn("# my comment", f.read_text())
        self.assertIn("gtk-a=2", f.read_text())
        KeyfileOp.undo(self.ctx, e2)
        KeyfileOp.undo(self.ctx, e)
        self.assertEqual(f.read_text().strip(), original.strip())

    def test_keyfile_list_add(self):
        f = self.home / "overrides/global"
        before = snapshot(self.home)
        e1 = run_op(self.ctx, KeyfileOp(f, "Context", "filesystems", "xdg-data/icons:ro", mode="list-add"))
        e2 = run_op(self.ctx, KeyfileOp(f, "Context", "filesystems", "~/.themes:ro", mode="list-add"))
        self.assertIn("filesystems=xdg-data/icons:ro;~/.themes:ro;", f.read_text())
        KeyfileOp.undo(self.ctx, e2)
        KeyfileOp.undo(self.ctx, e1)
        self.assertEqual(snapshot(self.home), before)

    KEYFILES = {
        "spaces": "# mine\n[Settings]\ngtk-a = 1   \n  gtk-c =x=y\n\n\n[Empty]\n",
        "no last newline": "[Settings]\ngtk-a = 1",
        "ends in blank lines": "[Settings]\ngtk-a=1\n\n\n",
        "comments all over": "\n# top\n[Other]\n\n[Settings]\n# a\ngtk-c=1\n# the end\n\n# next\n[Last]\nx = 1\n",
        "the same group and key twice": "[Settings]\ngtk-a=0\n[Other]\nq=1\n[Settings]\ngtk-a = 1\ngtk-a  =  5\n",
        "another group only": "[Other]\nx=1", "only a comment": "# hi", "blank": "\n", "empty": "",
        "translations": "[Settings]\nName = A\nName[de] = B\ngtk-a[de] = no\n",
        "a list": "[Settings]\ngtk-a = 1\n[Context]\nfilesystems = ~/a ; b\\;c;home\nshared=network;\n",
        "a list that ends in ;": "[Context]\nfilesystems=home;\n", "an empty list": "[Context]\nfilesystems =\n",
        "an empty group": "[Settings]\n[Context]\n\n[Other]\n",
        "Windows line ends": "[Settings]\r\ngtk-a = 1\r\n\r\n[Context]\r\nfilesystems =\r\n",
    }

    def test_keyfile_removal_leaves_every_byte(self):
        """Whatever the file looks like, in whatever order the changes are taken out again."""
        for name, text in self.KEYFILES.items():
            f = self.ctx.paths.home / "settings.ini"
            ops = [KeyfileOp(f, "Settings", "gtk-a", "2"), KeyfileOp(f, "Settings", "gtk-b", "x"),
                   KeyfileOp(f, "Context", "filesystems", "xdg-data/icons:ro", mode="list-add"),
                   KeyfileOp(f, "Context", "filesystems", "a;b", mode="list-add"),
                   KeyfileOp(f, "Brand New", "k", "v")]
            for order in itertools.permutations(range(len(ops))):
                f.write_bytes(text.encode())
                entries = [{**run_op(self.ctx, op), "seq": n} for n, op in enumerate(ops)]
                self.assertTrue(all(op.check(self.ctx, e).status == base.OK for op, e in zip(ops, entries)), name)
                left = {e["id"]: e for e in entries}
                for i in order:
                    KeyfileOp.undo(self.ctx, entries[i])
                    del left[entries[i]["id"]]
                    KeyfileOp.hand_over(entries[i], left.values())
                self.assertEqual(f.read_bytes().decode(), text, (name, order))

    def test_keyfile_changes_only_its_own_line(self):
        f = self.ctx.paths.home / "settings.ini"
        f.write_text(self.KEYFILES["spaces"])
        run_op(self.ctx, KeyfileOp(f, "Settings", "gtk-a", "2"))
        self.assertEqual(f.read_text(), self.KEYFILES["spaces"].replace("gtk-a = 1   ", "gtk-a = 2"))
        run_op(self.ctx, KeyfileOp(f, "Settings", "gtk-b", "x"))
        self.assertIn("  gtk-c =x=y\ngtk-b=x\n\n\n[Empty]\n", f.read_text())

    def test_keyfile_update_goes_back_to_the_first_line(self):
        f = self.ctx.paths.home / "settings.ini"
        f.write_text("[Settings]\ngtk-a = 1\n")
        e = run_op(self.ctx, KeyfileOp(f, "Settings", "gtk-a", "2"))
        e = run_op(self.ctx, KeyfileOp(f, "Settings", "gtk-a", "3"), prev=e)
        self.assertIn("gtk-a = 3", f.read_text())
        KeyfileOp.undo(self.ctx, e)
        self.assertEqual(f.read_text(), "[Settings]\ngtk-a = 1\n")

    def test_keyfile_entry_of_an_earlier_themer(self):
        """Its state has the value only; the group it added goes when it's empty, as it did then."""
        f = self.ctx.paths.home / "settings.ini"
        f.write_text("[Other]\nx=1\n\n[Settings]\ngtk-a=2\ngtk-b=x\n")
        a = {**KeyfileOp(f, "Settings", "gtk-a", "2").entry({"baseline": "1", "created_file": False}), "seq": 1}
        b = {**KeyfileOp(f, "Settings", "gtk-b", "x").entry({"baseline": None, "created_file": False}), "seq": 2}
        KeyfileOp.undo(self.ctx, b)
        KeyfileOp.undo(self.ctx, a)
        self.assertEqual(f.read_text(), "[Other]\nx=1\n\n[Settings]\ngtk-a=1\n")
        a["state"]["baseline"] = None
        f.write_text("[Other]\nx=1\n\n[Settings]\ngtk-a=2\n")
        KeyfileOp.undo(self.ctx, a)
        self.assertEqual(f.read_text(), "[Other]\nx=1\n")

    def test_keyfile_the_file_themer_made_goes_whoever_is_last(self):
        for order in ((0, 1), (1, 0)):
            f = self.ctx.paths.home / "new" / "settings.ini"
            entries = [{**run_op(self.ctx, KeyfileOp(f, "Settings", k, "1")), "seq": n} for n, k in enumerate("ab")]
            KeyfileOp.undo(self.ctx, entries[order[0]])
            KeyfileOp.hand_over(entries[order[0]], [entries[order[1]]])
            KeyfileOp.undo(self.ctx, entries[order[1]])
            self.assertFalse(f.exists(), order)

    def test_keyfile_user_change_wins(self):
        f = self.home / "s.ini"
        e = run_op(self.ctx, KeyfileOp(f, "S", "k", "ours"))
        f.write_text("[S]\nk=theirs\n")
        self.assertEqual(KeyfileOp.check(self.ctx, e).status, base.RELEASED)
        KeyfileOp.undo(self.ctx, e)
        self.assertIn("k=theirs", f.read_text())

    def test_json(self):
        f = self.home / "settings.json"
        f.write_text(json.dumps({"editor.fontSize": 12}))
        e = run_op(self.ctx, JsonOp(f, ["window", "titleBarStyle"], "native"))
        self.assertEqual(json.loads(f.read_text())["window"]["titleBarStyle"], "native")
        JsonOp.undo(self.ctx, e)
        self.assertEqual(json.loads(f.read_text()), {"editor.fontSize": 12, "window": {}})

    def test_json_refuses_comments(self):
        f = self.home / "settings.json"
        f.write_text('{\n // comment\n "a": 1\n}')
        with self.assertRaises(Exception):
            run_op(self.ctx, JsonOp(f, ["b"], 2))


class ShowHomeTest(unittest.TestCase):
    """Lines themer prints write every path in $HOME as ~, not only the one at the start."""
    H = "/home/me/Fun Projects/x"

    def test_paths_anywhere_in_a_line(self):
        line = f"{self.H}/.themes/G \u2192 {self.H}/store/G/1 and {self.H}"
        self.assertEqual(show_home(line, self.H), "~/.themes/G \u2192 ~/store/G/1 and ~")
        self.assertEqual(Paths.from_env({"HOME": self.H}).show_text(f"x = '{self.H}/a'"), "x = '~/a'")

    def test_file_uris_are_percent_encoded(self):
        self.assertEqual(show_home(f"'file:///home/me/Fun%20Projects/x/w.jpg'", self.H), "'file://~/w.jpg'")

    def test_only_whole_paths(self):
        for text in (f"{self.H}2/a", f"/srv{self.H}/a", f"{self.H}.bak"):
            self.assertEqual(show_home(text, self.H), text)
        self.assertEqual(show_home("/home/me/a", "/"), "/home/me/a")

    def test_a_dconf_value_is_cut_after_home_becomes_tilde(self):
        op = DconfKeyOp("/bg/uri", "'file:///home/me/Fun%20Projects/x/themes/graphite/wallpapers/Graphite/graphite.jpg'")
        with mock.patch.dict("os.environ", {"HOME": self.H}):
            self.assertEqual(op.describe(),
                             "/bg/uri = 'file://~/themes/graphite/wallpapers/Graphite/graphite.jpg'")


class DconfTest(unittest.TestCase):
    def test_key_baseline_and_release(self):
        d = MemoryDconf({"/a/b": "'old'"})
        ctx = make_ctx(d)
        e = run_op(ctx, DconfKeyOp("/a/b", "'new'"))
        self.assertEqual(d.read("/a/b"), "'new'")
        DconfKeyOp.undo(ctx, e)
        self.assertEqual(d.read("/a/b"), "'old'")
        e = run_op(ctx, DconfKeyOp("/a/c", "0.24"))
        d.write("/a/c", "0.23999999999999999")  # re-printed by dconf: still ours
        self.assertEqual(DconfKeyOp.check(ctx, e).status, base.OK)
        DconfKeyOp.undo(ctx, e)
        self.assertIsNone(d.read("/a/c"))  # was unset: reset
        e = run_op(ctx, DconfKeyOp("/a/c", "1"))
        d.write("/a/c", "5")
        self.assertEqual(DconfKeyOp.check(ctx, e).status, base.RELEASED)
        DconfKeyOp.undo(ctx, e)
        self.assertEqual(d.read("/a/c"), "5")

    def test_list_item_on_default_value_resets_cleanly(self):
        key = "/org/gnome/shell/disabled-extensions"
        d = MemoryDconf(defaults={key: "@as []"})
        ctx = make_ctx(d)
        e = run_op(ctx, DconfListOp(key, "ubuntu-dock@ubuntu.com", "add"))
        self.assertEqual(d.read(key), "['ubuntu-dock@ubuntu.com']")
        DconfListOp.undo(ctx, e)
        self.assertIsNone(d.read(key))

    def test_list_keeps_users_items(self):
        key = "/org/gnome/shell/enabled-extensions"
        d = MemoryDconf({key: "['mine@x']"})
        ctx = make_ctx(d)
        e = run_op(ctx, DconfListOp(key, "theirs@y", "add"))
        d.write(key, "['mine@x', 'theirs@y', 'later@z']")  # user enables another one
        DconfListOp.undo(ctx, e)
        self.assertEqual(d.read(key), "['mine@x', 'later@z']")

    def test_list_remove_then_undo_adds_back(self):
        key = "/k"
        d = MemoryDconf({key: "['a', 'b']"})
        ctx = make_ctx(d)
        e = run_op(ctx, DconfListOp(key, "a", "remove"))
        self.assertEqual(d.read(key), "['b']")
        DconfListOp.undo(ctx, e)
        self.assertEqual(set(eval(d.read(key))), {"a", "b"})

    def test_dict_entry(self):
        key = "/bms/pipelines"
        d = MemoryDconf({key: "{'pipeline_default': {'name': <'Default'>}}"})
        ctx = make_ctx(d)
        e = run_op(ctx, DconfDictOp(key, "pipeline_x", "{'name': <'X'>}"))
        self.assertIn("pipeline_x", d.read(key))
        self.assertIn("pipeline_default", d.read(key))
        DconfDictOp.undo(ctx, e)
        self.assertNotIn("pipeline_x", d.read(key))
        self.assertIn("pipeline_default", d.read(key))


class GeneratedTest(unittest.TestCase):
    def test_generated_folder(self):
        ctx = make_ctx()
        dest = ctx.paths.generated / "icons" / "T"

        def build(out):
            out.mkdir()
            (out / "index.theme").write_text("[Icon Theme]\n")

        e = run_op(ctx, GeneratedOp(dest, "fp1", build))
        self.assertTrue((dest / "index.theme").exists())
        (dest / "index.theme").write_text("tampered")
        self.assertEqual(GeneratedOp.check(ctx, e).status, base.STALE)
        GeneratedOp.undo(ctx, e)
        self.assertFalse(ctx.paths.data.exists())


if __name__ == "__main__":
    unittest.main()
