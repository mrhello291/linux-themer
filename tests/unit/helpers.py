import io
import tempfile
from pathlib import Path

from themer.core.console import Console
from themer.core.paths import Paths
from themer.ops.base import Context
from themer.platform.dconf import MemoryDconf
from themer.state.backups import Backups


def make_ctx(dconf=None) -> Context:
    home = Path(tempfile.mkdtemp(prefix="themer-test-"))
    paths = Paths.from_env({"HOME": str(home)})
    return Context(paths=paths, dconf=dconf or MemoryDconf(), console=Console(stream=io.StringIO()),
                   backups=Backups(paths.backups), assume_yes=True, effects=False)


def run_op(ctx, op, prev=None) -> dict:
    """prepare + apply, the way the executor does it; returns the ledger entry."""
    state = op.prepare(ctx, prev)
    state = op.apply(ctx, state, prev)
    return op.entry(state)


def snapshot(root: Path) -> dict:
    """Every path under root with its content (or link target), for exact before/after checks."""
    out = {}
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root))
        if p.is_symlink():
            out[rel] = "-> " + str(p.readlink())
        elif p.is_file():
            out[rel] = p.read_bytes()
        else:
            out[rel] = "dir"
    return out
