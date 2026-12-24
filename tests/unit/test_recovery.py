"""Crash safety: a run killed mid-operation is settled by the next run. And one thing that can't be
read, written or undone never stops the rest."""
import dataclasses
import os
import unittest
from pathlib import Path
from unittest import mock

from themer.engine.executor import Executor
from themer.ops import base
from themer.ops.copy import CopyOp
from themer.ops.dconf import DconfKeyOp
from themer.ops.generated import GeneratedOp
from themer.ops.keyfile import KeyfileOp
from themer.ops.link import LinkOp
from themer.ops.run import RunOp
from themer.platform.dconf import MemoryDconf
from themer.state.journal import Journal
from themer.state.ledger import Ledger
from tests.unit.helpers import make_ctx, snapshot


class Base(unittest.TestCase):
    def setUp(self):
        self.ctx = make_ctx(MemoryDconf({"/a/k": "'old'"}))
        self.home = self.ctx.paths.home
        self.ledger = Ledger(self.ctx.paths.ledger)
        self.journal = Journal(self.ctx.paths.journal)
        self.ex = Executor(self.ctx, self.ledger, self.journal, shell_states=dict, shell_pid=lambda: None)

    def apply(self, *ops):
        return self.ex.apply(list(ops), {"id": "p"})

    def said(self) -> str:
        return self.ctx.console.stream.getvalue()


class RecoveryTest(Base):
    def test_change_that_landed_is_recorded(self):
        op = DconfKeyOp("/a/k", "'new'")
        state = op.prepare(self.ctx, None)
        self.journal.begin("apply", op.entry(state))
        op.apply(self.ctx, state, None)          # ...and the process dies before the ledger is saved
        self.ex.recover()
        self.assertIsNotNone(self.ledger.get(op.id))
        self.assertIsNone(self.journal.pending())
        self.ex.remove_all()                     # the recorded baseline still restores correctly
        self.assertEqual(self.ctx.dconf.read("/a/k"), "'old'")

    def test_half_done_link_is_rolled_back(self):
        home = self.ctx.paths.home
        src, dest = home / "src.css", home / "gtk.css"
        src.write_text("theme")
        dest.write_text("mine")
        op = LinkOp(src, dest)
        state = op.prepare(self.ctx, None)
        self.journal.begin("apply", op.entry(state))
        self.ctx.backups.stash_as(dest, state["next_backup"])   # dies after moving the file away
        self.ex.recover()
        self.assertEqual(dest.read_text(), "mine")
        self.assertIsNone(self.ledger.get(op.id))

    def test_interrupted_undo_is_finished(self):
        op = DconfKeyOp("/a/k", "'new'")
        state = op.prepare(self.ctx, None)
        state = op.apply(self.ctx, state, None)
        entry = op.entry(state)
        self.ledger.put(entry)
        self.journal.begin("undo", entry)        # dies before undoing
        self.ex.recover()
        self.assertEqual(self.ctx.dconf.read("/a/k"), "'old'")
        self.assertIsNone(self.ledger.get(op.id))

    def test_a_removal_that_cant_be_finished_stops_nothing(self):
        do, undo = self.home / "do", self.home / "undo"
        do.write_text("#!/bin/sh\n"), undo.write_text("#!/bin/sh\necho no such thing\nexit 3\n")
        do.chmod(0o755), undo.chmod(0o755)
        script, other = RunOp("s", do, undo), DconfKeyOp("/a/k", "'new'")
        self.assertTrue(self.apply(script, other).ok)
        self.journal.begin("undo", self.ledger.get(script.id))   # dies while the remove script runs
        self.ex.recover()                                        # what `themer status` starts with
        self.assertIsNone(self.journal.pending(), "tried once, not at the start of every command")
        self.assertIsNotNone(self.ledger.get(script.id), "still on the list")
        self.assertIn("no such thing", self.said())
        self.journal.begin("undo", self.ledger.get(script.id))
        res = self.ex.remove_all()
        self.assertEqual(self.ctx.dconf.read("/a/k"), "'old'", "the rest is removed")
        self.assertEqual(len(res.failed), 1)

    def test_a_change_that_cant_be_judged_keeps_what_was_there_before(self):
        f = self.home / "settings.ini"
        f.write_text("[Settings]\nfont=Mine\n")
        op = KeyfileOp(f, "Settings", "font", "Theirs")
        state = op.prepare(self.ctx, None)
        self.journal.begin("apply", op.entry(state))
        f.write_text("half a li")                                # and it can't be read any more
        self.ex.recover()
        self.assertIsNone(self.journal.pending())
        self.assertEqual(self.ledger.get(op.id)["state"]["baseline"], "Mine")


    def test_a_dry_run_settles_nothing(self):
        self.dry = Executor(dataclasses.replace(self.ctx, dry_run=True), self.ledger, self.journal,
                            shell_states=dict, shell_pid=lambda: None)
        op, src = DconfKeyOp("/a/k", "'new'"), self.home / "src"
        src.write_text("x")
        link = LinkOp(src, self.home / "link")
        self.assertTrue(self.apply(op, link).ok)
        (self.ctx.paths.state / "stale").mkdir(parents=True, exist_ok=True)
        for action, entry in (("undo", self.ledger.get(link.id)), ("apply", self.ledger.get(op.id))):
            for run in (self.dry.remove_all, lambda: self.dry.apply([op], {"id": "p"})):
                self.journal.begin(action, entry)
                before = snapshot(self.home)
                run()
                self.assertEqual(snapshot(self.home), before, "not even themer's own records")
                self.assertEqual(self.ctx.dconf.read("/a/k"), "'new'")
        self.assertIn("interrupted while", self.said())
        self.ex.remove_all()                                    # a real one does settle it
        self.assertFalse((self.home / "link").is_symlink())


class UnreadableTest(Base):
    """A file of yours that themer sets a key in, and that it can't read any more."""

    def setUp(self):
        super().setUp()
        self.file = self.home / "settings.ini"
        self.file.write_text("[Settings]\nmine=1\n")
        self.key = KeyfileOp(self.file, "Settings", "font", "Mona Sans")
        self.assertTrue(self.apply(self.key).ok)

    def broken(self, how):
        self.file.write_bytes(how)
        before = self.file.read_bytes()
        res = self.apply(self.key, DconfKeyOp("/a/k", "'new'"))
        self.assertEqual(self.ctx.dconf.read("/a/k"), "'new'", "the rest is applied")
        self.assertEqual([e["id"] for e, _ in res.unreadable], [self.key.id])
        self.assertIn("settings.ini", res.unreadable[0][1].detail, "it says which file")
        self.assertEqual(self.file.read_bytes(), before, "left alone")
        self.assertEqual(res.released, [], "not taken for a change of yours")

    def test_not_an_ini_file_any_more(self):
        self.broken(b"this line has no equals sign\n")

    def test_not_text_any_more(self):
        self.broken(b"[Settings]\nmine=\xff\xfe\n")

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_no_permission(self):
        self.file.chmod(0)
        try:
            self.assertEqual(base.check(self.ctx, self.ledger.get(self.key.id)).status, base.UNREADABLE)
        finally:
            self.file.chmod(0o644)

    def test_once_mended_it_goes_on_as_before(self):
        good = self.file.read_bytes()
        self.broken(b"nonsense\n")
        self.file.write_bytes(good)
        self.assertEqual(self.apply(self.key).unreadable, [])
        self.assertTrue(self.ex.remove_all().ok)
        self.assertEqual(self.file.read_text(), "[Settings]\nmine=1\n")


def full_disk(src, dest):
    """copy_any on a disk that fills up halfway."""
    Path(dest).write_text("hal")
    raise OSError(28, "No space left on device")


class HalfWrittenTest(Base):
    """A copied or built file is made next to its place and moved in whole."""

    def setUp(self):
        super().setUp()
        self.src, self.dest = self.home / "src", self.home / "app" / "conf"
        self.src.write_text("one")

    def copy(self):
        return CopyOp(self.src, self.dest)

    def built(self, text):
        return GeneratedOp(self.dest, text, lambda out: out.write_text(text), owned=False)

    def killed(self, op, at):
        """Apply op in a process that is killed at a point: "made" (the new one is ready), "moved out"
        (the old folder is out of the way) or "moved in"."""
        prev = self.ledger.get(op.id)
        state = op.prepare(self.ctx, prev)
        self.ctx.record = lambda st: self.journal.begin("apply", op.entry(st))
        self.ctx.record(state)
        pid = os.fork()
        if pid == 0:
            real = {"replace": os.replace, "rename": os.rename}

            def step(name):
                def move(src, dst):
                    if at == "made" and self.dest in (Path(src), Path(dst)):
                        os._exit(0)
                    real[name](src, dst)
                    if at == "moved out" and Path(src) == self.dest or at == "moved in" and Path(dst) == self.dest:
                        os._exit(0)
                return move
            os.replace, os.rename = step("replace"), step("rename")
            try:
                op.apply(self.ctx, state, prev)
            finally:
                os._exit(1)                     # it never got to that point
        self.assertEqual(os.waitpid(pid, 0)[1], 0)

    def test_a_full_disk_leaves_the_old_copy(self):
        self.apply(self.copy())
        self.src.write_text("two")
        with mock.patch("themer.ops.copy.copy_any", full_disk):
            self.assertEqual(len(self.apply(self.copy()).failed), 1)
        self.assertEqual(self.dest.read_text(), "one")
        self.assertEqual(os.listdir(self.dest.parent), ["conf"], "nothing left next to it")
        res = self.apply(self.copy())                       # there's room again
        self.assertEqual((res.released, self.dest.read_text()), ([], "two"))
        self.ex.remove_all()
        self.assertFalse(self.dest.parent.exists())

    def test_a_full_disk_leaves_your_own_file(self):
        self.dest.parent.mkdir()
        self.dest.write_text("mine")
        with mock.patch("themer.ops.copy.copy_any", full_disk):
            self.assertEqual(len(self.apply(self.copy()).failed), 1)
        self.assertEqual(self.dest.read_text(), "mine")
        self.assertIsNone(self.ledger.get(self.copy().id))

    def test_rolling_back_a_copy_that_never_started_leaves_your_own_file(self):
        self.dest.parent.mkdir()
        self.dest.write_text("mine")
        op = self.copy()
        self.journal.begin("apply", op.entry(op.prepare(self.ctx, None)))     # dies right here
        self.ex.recover()
        self.assertEqual(self.dest.read_text(), "mine")

    def test_a_folder_that_cant_be_built_leaves_the_old_one(self):
        def bad(out):
            out.mkdir()
            (out / "a").write_text("new")
            raise OSError(28, "No space left on device")
        good = GeneratedOp(self.dest, "1", lambda out: (out.mkdir(), (out / "a").write_text("old")))
        self.apply(good)
        before = snapshot(self.dest.parent)
        self.assertEqual(len(self.apply(GeneratedOp(self.dest, "2", bad)).failed), 1)
        self.assertEqual(snapshot(self.dest.parent), before)

    def test_killed_at_any_point_of_an_update(self):
        for at in ("made", "moved in"):
            for make in (lambda n: (self.src.write_text(n), self.copy())[1], self.built):
                with self.subTest(at=at, op=make("one").kind):
                    self.setUp()
                    self.apply(make("one"))
                    self.killed(make("two"), at)
                    self.ex.recover()
                    self.assertEqual(self.dest.read_text(), "two" if at == "moved in" else "one")
                    self.assertEqual(os.listdir(self.dest.parent), ["conf"], "nothing left next to it")
                    res = self.apply(make("two"))
                    self.assertEqual((res.released, self.dest.read_text()), ([], "two"))
                    self.ex.remove_all()
                    self.assertFalse(self.dest.parent.exists(), "removed for good")

    def folder(self, name):
        return GeneratedOp(self.dest, name, lambda out: (out.mkdir(), (out / name).write_text(name)))

    def test_killed_at_any_point_of_updating_a_folder(self):
        for at, there in (("made", "one"), ("moved out", "one"), ("moved in", "two")):
            with self.subTest(at=at):
                self.setUp()
                self.apply(self.folder("one"))
                self.killed(self.folder("two"), at)
                self.assertEqual(self.dest.exists(), at != "moved out")
                self.ex.recover()
                self.assertEqual(os.listdir(self.dest), [there])
                self.assertEqual(os.listdir(self.dest.parent), ["conf"])
                self.assertTrue(self.apply(self.folder("two")).ok)
                self.assertEqual(os.listdir(self.dest), ["two"])

    def test_ctrl_c_while_a_folder_is_moved_in(self):
        self.apply(self.folder("one"))
        with mock.patch("os.replace", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt), \
                mock.patch.object(self.journal, "begin"):      # it writes with os.replace too
            self.apply(self.folder("two"))
        self.assertEqual(os.listdir(self.dest), ["one"])
        self.assertEqual(os.listdir(self.dest.parent), ["conf"])

    def test_killed_before_the_first_copy_is_in(self):
        self.killed(self.copy(), "made")
        self.ex.recover()
        self.assertFalse(self.dest.parent.exists(), "nor the folder made for it")

    def test_your_file_comes_back_after_a_copy_took_its_place(self):
        self.dest.parent.mkdir()
        self.dest.write_text("mine")
        self.killed(self.copy(), "moved in")
        self.ex.recover()
        self.assertEqual(self.dest.read_text(), "one")
        self.ex.remove_all()
        self.assertEqual(self.dest.read_text(), "mine")


if __name__ == "__main__":
    unittest.main()
