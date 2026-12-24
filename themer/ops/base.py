"""The operation protocol shared by every kind of change themer makes.

Life of an operation:

    state = op.prepare(ctx, prev)      read what's there now; allocate ids. No changes.
    -- journal records (op, state) --
    state = op.apply(ctx, state, prev) make the change
    -- ledger stores the entry --

and later, from the stored entry alone (no manifest, no module):

    Kind.check(ctx, entry)   -> Check     is it still as we left it?
    Kind.undo(ctx, entry)                 put things back (must be idempotent)
    Kind.recover(ctx, entry) -> bool      after a crash: did the change land?

`prev` is the ledger entry with the same id from an earlier apply, if any. Ops
carry its original values (backup, baseline) forward, so undo always goes back
to the state from before themer, however many times the profile changed since.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, ClassVar

from themer.core.console import Console
from themer.core.errors import OpError
from themer.core.paths import Paths
from themer.platform.dconf import DconfBackend
from themer.state.backups import Backups

# --- check statuses ----------------------------------------------------------
OK = "ok"
MISSING = "missing"      # our change is gone: re-apply
DANGLING = "dangling"    # our link points at something that no longer exists
STALE = "stale"          # generated output is out of date: rebuild
REPLACED = "replaced"    # a real file sits where our link was
FOREIGN = "foreign"      # someone else's link sits where ours was
MODIFIED = "modified"    # content we wrote was edited
RELEASED = "released"    # a value we set was changed by the user
UNKNOWN = "unknown"      # can't tell (e.g. hooks)
UNREADABLE = "unreadable"    # the file it's in can't be read or parsed: left alone until it can

# Statuses that mean "someone else changed it": the user wins, we let go.
TAKEN_OVER = {REPLACED, FOREIGN, MODIFIED, RELEASED}
# Statuses we can fix by applying again.
REPAIRABLE = {MISSING, DANGLING, STALE}


@dataclass
class Check:
    status: str
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.status in (OK, UNKNOWN)


@dataclass
class Context:
    paths: Paths
    dconf: DconfBackend
    console: Console
    backups: Backups
    dry_run: bool = False
    assume_yes: bool | None = None
    allow_hooks: bool = False
    effects: bool = True          # False in unit tests: never touch processes or caches
    # an op that makes its change in steps tells the journal how far it is: record(state)
    record: Callable[[dict], None] = lambda state: None
    extra: dict = field(default_factory=dict)

    def env(self) -> dict:
        """Environment for helper commands: HOME and XDG folders always from our Paths."""
        import os
        p = self.paths
        return dict(os.environ, HOME=str(p.home), XDG_CONFIG_HOME=str(p.config_home),
                    XDG_DATA_HOME=str(p.data_home), XDG_STATE_HOME=str(p.state_home))


REGISTRY: dict[str, type["Op"]] = {}


def register(cls):
    REGISTRY[cls.kind] = cls
    return cls


def op_class(kind: str) -> type["Op"]:
    try:
        return REGISTRY[kind]
    except KeyError:
        raise OpError(f"themer's records have a change of a kind it doesn't know ({kind}), "
                      "probably from a newer themer") from None


def check(ctx: Context, entry: dict) -> Check:
    """Kind.check, for one entry among many: a file that can't be read is this entry's trouble,
    and the others are still checked, applied and removed."""
    try:
        return op_class(entry["kind"]).check(ctx, entry)
    except (OpError, OSError) as e:
        return Check(UNREADABLE, str(e))


class Op:
    kind: ClassVar[str] = ""
    effects: ClassVar[tuple[str, ...]] = ()
    # Which item of the profile this op belongs to ("extensions/blur-my-shell@aunetx").
    # Set by modules; a label only: it isn't part of the spec and never decides anything.
    item_key: str = ""

    def __init__(self, module: str = "", effects: tuple[str, ...] = (), **spec):
        self.module = module
        self.extra_effects = tuple(effects)
        self.spec = spec

    # identity --------------------------------------------------------------
    def ident(self) -> str:
        raise NotImplementedError

    @property
    def id(self) -> str:
        return f"{self.kind}:{self.ident()}"

    def describe(self) -> str:
        return self.ident()

    def entry(self, state: dict) -> dict:
        return {"id": self.id, "kind": self.kind, "module": self.module, "item": self.item_key,
                "spec": self.spec, "state": state,
                "effects": sorted(set(self.effects) | set(self.extra_effects))}

    # lifecycle -------------------------------------------------------------
    def prepare(self, ctx: Context, prev: dict | None) -> dict:
        return dict(prev["state"]) if prev else {}

    def apply(self, ctx: Context, state: dict, prev: dict | None) -> dict:
        raise NotImplementedError

    @classmethod
    def check(cls, ctx: Context, entry: dict) -> Check:
        raise NotImplementedError

    @classmethod
    def undo(cls, ctx: Context, entry: dict) -> None:
        raise NotImplementedError

    @classmethod
    def recover(cls, ctx: Context, entry: dict) -> bool:
        return cls.check(ctx, entry).status == OK

    @classmethod
    def hand_over(cls, entry: dict, others) -> None:
        """entry is undone and these others stay: tell them what's now up to them to undo."""

    @classmethod
    def label(cls, entry: dict) -> str:
        """Short human description of a stored entry."""
        return entry["id"].split(":", 1)[1]
