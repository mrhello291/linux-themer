"""Crash safety: a run killed mid-operation is settled by the next run."""
import unittest

from themer.engine.executor import Executor
from themer.ops.dconf import DconfKeyOp
from themer.ops.link import LinkOp
from themer.platform.dconf import MemoryDconf
from themer.state.journal import Journal
from themer.state.ledger import Ledger
from tests.unit.helpers import make_ctx


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.ctx = make_ctx(MemoryDconf({"/a/k": "'old'"}))
        self.ledger = Ledger(self.ctx.paths.ledger)
        self.journal = Journal(self.ctx.paths.journal)
        self.ex = Executor(self.ctx, self.ledger, self.journal)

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


if __name__ == "__main__":
    unittest.main()
