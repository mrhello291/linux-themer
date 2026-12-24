"""What every command needs: paths, config, console, the locked ledger, contexts."""
from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path

import themer
from themer.core import config as cfg
from themer.core.console import Console
from themer.core.errors import ThemerError
from themer.core.fs import atomic_write
from themer.core.paths import Paths
from themer.engine.executor import Executor
from themer.inspect import catalog
from themer.manifest import loader
from themer.manifest.profile import Profile
from themer.modules.base import PlanContext
from themer.ops.base import Context
from themer.platform import shell
from themer.platform.dconf import DconfCLI
from themer.platform.placeholders import Resolver
from themer.sources.resolve import Pins
from themer.sources.store import Store
from themer.state.backups import Backups
from themer.state.journal import Journal
from themer.state.ledger import Ledger
from themer.state.lock import state_lock


def engine_root() -> Path:
    """The folder holding the `themer` package that is running right now."""
    return Path(themer.__file__).resolve().parent.parent


class App:
    def __init__(self, args):
        if os.geteuid() == 0 and os.environ.get("THEMER_ALLOW_ROOT") != "1":
            raise ThemerError("themer changes your own desktop: run it as your user, not root")
        self.args = args
        self.paths = Paths.from_env()
        self.console = Console(verbose=getattr(args, "verbose", 0), quiet=getattr(args, "quiet", False))
        self.config = cfg.load(self.paths)
        self.dconf = DconfCLI()
        self.offline = getattr(args, "offline", False)
        self.ledger: Ledger | None = None

    @contextmanager
    def locked(self):
        with state_lock(self.paths.lock):
            self.ledger = Ledger.load(self.paths.ledger)
            yield self.ledger

    def ctx(self, dry_run: bool = False) -> Context:
        return Context(paths=self.paths, dconf=self.dconf, console=self.console,
                       backups=Backups(self.paths.backups), dry_run=dry_run,
                       assume_yes=True if getattr(self.args, "yes", False) else None,
                       allow_hooks=getattr(self.args, "allow_hooks", False))

    def executor(self, ctx: Context, hold: bool = True) -> Executor:
        return Executor(ctx, self.ledger, Journal(self.paths.journal), hold=hold)

    def ledger_now(self) -> Ledger:
        """The ledger to read from: the locked one, or the file as it is."""
        return self.ledger or Ledger.load(self.paths.ledger)

    def active_ref(self) -> str:
        active = self.ledger_now().profile
        if not active:
            raise ThemerError("no profile is applied; name one (see `themer list`)")
        return active["root"] if Path(active["root"]).is_dir() else active["id"]

    def load_profile(self, ref: str | None, switched: bool = True) -> Profile:
        """The profile to plan with. With switched (the default), items the user switched
        off in their overlay are left out; switched=False gives the profile as a whole."""
        profile = loader.load(ref or self.active_ref(), self.paths, self.config)
        return catalog.restrict(profile, self.paths) if switched else profile

    def plan_context(self, profile: Profile, lock_override: dict | None = None,
                     console: Console | None = None) -> PlanContext:
        return PlanContext(profile=profile, paths=self.paths, dconf=self.dconf, console=console or self.console,
                           config=self.config, ledger=self.ledger_now(),
                           store=Store(self.paths, offline=self.offline), resolver=Resolver(self.dconf),
                           shell_major=shell.major(), offline=self.offline,
                           facts={"pins": Pins(profile.lock if lock_override is None else lock_override)})

    def extension_states(self) -> dict[str, dict] | None:
        return shell.list_extensions()

    def profile_info(self, profile: Profile) -> dict:
        return {**profile.info(), "applied_at": int(time.time()), "gnome_shell": shell.version()}

    def write_uninstaller(self) -> None:
        """A standalone script that removes everything, even with the profile folder gone."""
        engine = self.paths.engine if (self.paths.engine / "themer").is_dir() else engine_root()
        script = ("#!/bin/sh\n# Written by linux-themer. Removes everything the applied profile changed,\n"
                  "# even after the profile folder (or the cloned repo) has been deleted.\n"
                  f"PYTHONPATH='{engine}' exec python3 -P -m themer remove \"$@\"\n")
        atomic_write(self.paths.state / "uninstall.sh", script, mode=0o755)


def tell_unreadable(app: App, checks: list) -> None:
    """Say which files themer can't read, once each: several changes can be in one."""
    for why in dict.fromkeys(chk.detail for chk in checks):
        app.console.warn(f"{app.paths.show_text(why)}. themer leaves it as it is until it can be read again")


def summary(console: Console, result, what: str) -> None:
    parts = []
    for n, label in ((result.applied, "applied"), (result.updated, "updated"), (result.kept, "unchanged"),
                     (result.undone, "removed")):
        if n:
            parts.append(f"{n} {label}")
    if result.released:
        console.say()
        console.heading("Changed by you since last time (left as you set them, no longer managed):")
        for entry, chk in result.released:
            console.say(f"  {entry['kind']:<10} {console_path(console, entry)}  ({chk.status}{': ' + chk.detail if chk.detail else ''})")
        console.say("  `themer reclaim` hands them back to the profile.")
    if result.skipped:
        console.say(f"  {len(result.skipped)} released item(s) skipped (yours now; `themer reclaim` to undo)")
    for n in result.notices:
        console.say(f"• {n}")
    if result.failed:
        console.error(f"{what}: {len(result.failed)} step(s) failed")
        for label, err in result.failed:
            console.say(f"  {label}: {err}")
    else:
        console.ok(f"{what}: " + (", ".join(parts) or "nothing to do"))


def console_path(console: Console, entry: dict) -> str:
    return entry["id"].split(":", 1)[1]
