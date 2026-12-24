import json
import tempfile
import unittest
from pathlib import Path

from themer.core.errors import LockedError, ThemerError
from themer.core.fs import tree_hash
from themer.state.backups import Backups
from themer.state.journal import Journal
from themer.state.ledger import Ledger
from themer.state.lock import state_lock


class StateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_ledger_roundtrip_keeps_seq(self):
        led = Ledger(self.tmp / "ledger.json")
        led.put({"id": "a", "kind": "link", "spec": {}, "state": {}})
        led.put({"id": "b", "kind": "link", "spec": {}, "state": {}})
        led.put({"id": "a", "kind": "link", "spec": {"x": 1}, "state": {}})  # update keeps order
        led.save()
        again = Ledger.load(self.tmp / "ledger.json")
        self.assertEqual([e["id"] for e in again.ordered()], ["a", "b"])
        self.assertEqual([e["id"] for e in again.ordered(reverse=True)], ["b", "a"])

    def test_a_ledger_that_cant_be_used_is_said_plainly(self):
        path = self.tmp / "ledger.json"
        good = {"version": 1, "profile": None, "entries": {}, "released": {}, "seq": 0}
        for text, says in (("{ half", "damaged"), ("", "damaged"), ("[]", "damaged"), ("null", "damaged"),
                           ('{"version": 1}', "damaged"), (json.dumps({**good, "entries": []}), "damaged"),
                           (json.dumps({**good, "entries": {"a": {"id": "a"}}}), "damaged"),
                           ('{"entries": {}}', "damaged"), (json.dumps({**good, "version": 2}), "newer themer")):
            with self.subTest(text=text):
                path.write_text(text)
                with self.assertRaises(ThemerError) as e:
                    Ledger.load(path)
                self.assertIn(says, str(e.exception))
                self.assertIn(str(path), str(e.exception), "which file")
                self.assertEqual(path.read_text(), text, "left for you to look at")
        path.write_bytes(b"\xff\xfe")
        self.assertRaises(ThemerError, Ledger.load, path)

    def test_release_moves_entry(self):
        led = Ledger(self.tmp / "ledger.json")
        led.put({"id": "k", "kind": "dconf-key", "spec": {"v": 1}, "state": {}})
        led.release(led.get("k"), "changed by user")
        self.assertIsNone(led.get("k"))
        self.assertIn("k", led.released)
        self.assertIsNotNone(led.unrelease("k"))

    def test_backup_restore(self):
        f = self.tmp / "file.txt"
        f.write_text("original")
        b = Backups(self.tmp / "backups")
        bid = b.stash(f)
        self.assertFalse(f.exists())
        b.restore(bid, f)
        self.assertEqual(f.read_text(), "original")
        self.assertFalse((self.tmp / "backups").exists())

    def test_journal(self):
        j = Journal(self.tmp / "j.json")
        self.assertIsNone(j.pending())
        j.begin("apply", {"id": "x"})
        self.assertEqual(j.pending()["entry"]["id"], "x")
        j.clear()
        self.assertIsNone(j.pending())

    def test_lock_is_exclusive(self):
        with state_lock(self.tmp / "lock"):
            with self.assertRaises(LockedError):
                with state_lock(self.tmp / "lock"):
                    pass

    def test_tree_hash_sees_content_and_links(self):
        d = self.tmp / "d"
        (d / "sub").mkdir(parents=True)
        (d / "sub" / "a").write_text("1")
        h1 = tree_hash(d)
        (d / "link").symlink_to("sub/a")
        h2 = tree_hash(d)
        (d / "sub" / "a").write_text("2")
        self.assertEqual(len({h1, h2, tree_hash(d)}), 3)


if __name__ == "__main__":
    unittest.main()
