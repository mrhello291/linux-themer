"""Unit tests never ask the desktop they run on: no shell answers here (a test that needs one
passes its own, as Executor(shell_pid=…) does)."""
from themer.platform import shell

shell.pid = lambda: None
