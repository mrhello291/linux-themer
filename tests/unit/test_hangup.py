"""The terminal themer runs in can close (a font change can crash it): the changes are finished first."""
import io
import os
import pty
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from themer.core.console import Console

REPO = Path(__file__).resolve().parents[2]
WORK = textwrap.dedent("""
    import sys, time
    from pathlib import Path
    from themer.core.console import Console
    from themer.state.lock import state_lock
    out = Path(sys.argv[1])
    with state_lock(out / "lock"):
        (out / "started").touch()
        c = Console()
        for n in range(20):
            c.step("linked", str(n)); c.warn("w"); time.sleep(0.05)
        (out / "finished").touch()
    time.sleep(5)
    (out / "outlived").touch()
""")


class HangupTest(unittest.TestCase):
    def test_changes_finish_then_the_program_ends(self):
        out = Path(tempfile.mkdtemp(prefix="themer-hangup-"))
        master, slave = pty.openpty()
        p = subprocess.Popen([sys.executable, "-c", f"import fcntl, termios; fcntl.ioctl(0, termios.TIOCSCTTY, 0)\n{WORK}",
                              str(out)], stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
                             cwd=REPO, env={**os.environ, "PYTHONPATH": str(REPO)})
        os.close(slave)
        while not (out / "started").exists() and p.poll() is None:
            pass
        os.close(master)                      # the terminal is gone
        self.assertEqual(p.wait(timeout=10), -1, "ended by the hangup, but only afterwards")
        self.assertTrue((out / "finished").exists(), "the changes were finished")
        self.assertFalse((out / "outlived").exists(), "nothing keeps running without its terminal")

    def test_output_nobody_reads_stops_nothing(self):
        class Closed(io.StringIO):
            def write(self, s):
                raise OSError(5, "Input/output error")
        c = Console(stream=Closed())
        c.say("x"), c.step("linked", "y"), c.warn("z"), c.error("e")
        self.assertEqual(c.warnings, ["z"])


if __name__ == "__main__":
    unittest.main()
