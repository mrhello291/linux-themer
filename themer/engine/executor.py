"""The executor: turns a plan into changes, keeping journal and ledger honest.

Order of an apply:
  1. recover   – finish or roll back an operation a crash interrupted
  2. reconcile – entries the user took over are released (the user wins)
  3. undo      – owned entries the new plan no longer wants, newest first
  4. apply     – wanted ops, in plan order; unchanged + healthy ones are kept
  5. effects   – fc-cache, the X11 titlebars … once each

While a GNOME Shell runs, 3 and 4 leave changes to fonts, extensions and the shell theme
for the next login (engine/waiting.py). With hold=False (self-uninstall) nothing waits, and
extensions the shell runs are let go of first (engine/stale.py).
"""
from __future__ import annotations

import os
import time
import traceback
from dataclasses import dataclass, field

from themer.engine import effects, stale, waiting
from themer.platform import shell
from themer.platform.dconf import Buffered
from themer.ops.base import (OK, REPAIRABLE, TAKEN_OVER, UNKNOWN, UNREADABLE, Context, Op, check,
                             op_class)
from themer.state.journal import Journal
from themer.state.ledger import Ledger

# ops that set a value; their entry state holds the original (baseline) value
VALUE_KINDS = {"dconf-key", "dconf-list", "dconf-dict", "keyfile", "json"}

VERBS = {"link": ("linked", "unlinked"), "copy": ("copied", "removed"), "block": ("wrote", "removed"),
         "keyfile": ("set", "restored"), "json": ("set", "restored"), "dconf-key": ("set", "restored"),
         "dconf-list": ("listed", "unlisted"), "dconf-dict": ("set", "restored"),
         "generated": ("built", "removed"), "run": ("ran", "undid")}


@dataclass
class Result:
    applied: int = 0
    updated: int = 0
    kept: int = 0
    undone: int = 0
    released: list = field(default_factory=list)      # (entry, check) the user took over
    unreadable: list = field(default_factory=list)    # (entry, check) in a file that can't be read now
    skipped: list = field(default_factory=list)       # ops skipped because released earlier
    failed: list = field(default_factory=list)        # (label, error)
    notices: list = field(default_factory=list)
    effects: set = field(default_factory=set)
    waiting: dict = field(default_factory=dict)       # {op id: module} left for the next login

    @property
    def ok(self) -> bool:
        return not self.failed


class Executor:
    def __init__(self, ctx: Context, ledger: Ledger, journal: Journal, shell_states=None, shell_pid=None,
                 hold: bool = True):
        self.ctx = ctx
        self.ledger = ledger
        self.journal = journal
        self.shell_states = shell_states or shell.list_extensions     # for engine/stale.py's wait
        self.shell_pid = shell_pid or shell.pid
        self.hold = hold

    def _holding(self) -> bool:
        return self.hold and self.shell_pid() is not None

    # 1 -------------------------------------------------------------------
    def recover(self) -> None:
        rec = self.journal.pending()
        if not rec:
            return
        entry, action = rec["entry"], rec["action"]
        cls = op_class(entry["kind"])
        label = self.ctx.paths.show_text(cls.label(entry))
        if self.ctx.dry_run:
            self.ctx.console.warn(f"an earlier run was interrupted while {'removing' if action == 'undo' else 'changing'}"
                                  f" {label}; the next run that isn't a dry one settles that")
            return
        try:
            if action == "undo":
                cls.undo(self.ctx, entry)
                self.ledger.drop(entry["id"])
                self.ctx.console.warn(f"an earlier run was interrupted; finished removing {label}")
            elif cls.recover(self.ctx, entry):
                self.ledger.put(entry)
                self.ctx.console.warn(f"an earlier run was interrupted; kept its last change ({label})")
            else:
                self.ctx.console.warn(f"an earlier run was interrupted; rolled back its last change ({label})")
        except Exception as e:      # tried once: it must not stop this run, or every one after it
            self.ctx.console.debug(traceback.format_exc())
            if action == "apply":
                self.ledger.put(entry)              # it knows what was there before: that isn't lost
            why = self.ctx.paths.show_text(f"{label}: {e}")
            self.ctx.console.warn(f"an earlier run was interrupted, and its last change couldn't be settled "
                                  f"({why}). It stays on themer's list, and `themer remove` tries it again")
        self.ledger.save()
        self.journal.clear()

    # 2 -------------------------------------------------------------------
    def reconcile(self, result: Result | None = None) -> list:
        released = []
        for e in self.ledger.ordered():
            chk = check(self.ctx, e)
            if chk.status == UNREADABLE and result is not None:
                result.unreadable.append((e, chk))
            if chk.status in TAKEN_OVER:
                released.append((e, chk))
                if not self.ctx.dry_run:
                    self.ledger.release(e, f"{chk.status}: {chk.detail}".rstrip(": "))
        if released and not self.ctx.dry_run:
            self.ledger.save()
        if result is not None:
            result.released += released
        return released

    # 3 + 4 ---------------------------------------------------------------
    def apply(self, ops: list[Op], profile_info: dict | None, live: dict | None = None,
              only: set[str] | None = None) -> Result:
        """live: the running shell's extension states, for hold=False.
        only: change nothing but these ids (what waited for the login)."""
        result = Result()
        self.recover()
        self.reconcile(result)
        wanted = {op.id: op for op in ops}
        holding = self._holding()
        waits = waiting.find(self.ctx, ops) if holding else set()
        if not holding:
            self._release_stale(set(wanted), live, result)
        for e in self.ledger.ordered(reverse=True):
            if e["id"] not in wanted and (only is None or e["id"] in only):
                self._undo_or_wait(e, result, holding)
        if only is None and not self.ctx.dry_run:
            for rid in [r for r in self.ledger.released if r not in wanted]:
                self.ledger.unrelease(rid)  # no longer part of the look: forget it
        reclaimed = self.ledger.data.pop("reclaimed", {}) if not self.ctx.dry_run else {}
        for op in ops:
            if only is not None and op.id not in only:
                continue
            if op.id in self.ledger.released:
                result.skipped.append(op)
                continue
            prev = self.ledger.get(op.id)
            back = reclaimed.get(op.id)
            if prev is None and back and op.kind in VALUE_KINDS:
                # handed back by `themer reclaim`: undo must still return to the value from
                # before themer, not to whatever the user had set in between
                if op.id in waits:
                    self.ledger.data.setdefault("reclaimed", {})[op.id] = back
                    self._wait(op.id, op.module, op.describe(), result)
                    continue
                prev = {"id": op.id, "kind": back["kind"], "spec": back["spec"], "state": back["state"]}
                self._apply(op, prev, result)
                continue
            if prev and prev["spec"] == op.spec:
                status = check(self.ctx, prev).status
                if status in (OK, UNKNOWN):
                    result.kept += 1
                    if (prev.get("module"), prev.get("item")) != (op.module, op.item_key):
                        prev["module"], prev["item"] = op.module, op.item_key   # labels only
                    continue
                if status not in REPAIRABLE:
                    continue
            if op.id in waits:
                self._wait(op.id, op.module, op.describe(), result)
                continue
            self._apply(op, prev, result)
        return self._finish(profile_info, result)

    def remove_all(self, live: dict | None = None) -> Result:
        result = Result()
        self.recover()
        holding = self._holding()
        if not holding:
            self._release_stale(set(), live, result)
        for e in self.ledger.ordered(reverse=True):
            self._undo_or_wait(e, result, holding)
        if not self.ctx.dry_run:
            self.ledger.data["released"] = {}
        return self._finish(None, result)

    def _finish(self, profile_info: dict | None, result: Result) -> Result:
        if not self.ctx.dry_run:
            self.ledger.set_profile(profile_info)
            self.ledger.set_waiting(result.waiting, done=result.ok)
            self.ledger.save()
            stale.clean(self.ctx.paths)
        result.notices += effects.run(self.ctx, result.effects)
        return result

    def _undo_or_wait(self, entry: dict, result: Result, holding: bool) -> None:
        if holding and waiting.risky(self.ctx, entry["kind"], entry["spec"]):
            self._wait(entry["id"], entry.get("module") or "?", op_class(entry["kind"]).label(entry), result)
        else:
            self._undo(entry, result)

    def _wait(self, op_id: str, module: str, text: str, result: Result) -> None:
        result.waiting[op_id] = module
        if self.ctx.dry_run:
            self.ctx.console.step("(at login)", self.ctx.paths.show_text(text))

    def _release_stale(self, wanted: set[str], live: dict | None, result: Result) -> None:
        """Extensions the shell runs whose files are gone, or that this run is about to remove:
        let the shell go of them before anything else, the stale ones with placeholder
        stylesheets in place (engine/stale.py)."""
        if self.ctx.dry_run:
            return
        gone = stale.find(self.ctx.paths, self.ledger, wanted, live)
        uuids = sorted(set(gone) | set(stale.leaving(self.ctx.paths, self.ledger, wanted, live)))
        if not uuids:
            return
        for uuid in gone:
            stale.point_at_placeholder(self.ctx.paths, self.ledger, uuid)
        # every switch-off in one write of enabled-extensions: GNOME then switches them off
        # in one batch, newest first, restarting nothing; several writes start overlapping
        # batches that switch extensions off twice or restart them halfway
        buffered = Buffered(self.ctx.dconf, (stale.ENABLED, stale.DISABLED))
        real, self.ctx.dconf = self.ctx.dconf, buffered
        try:
            for uuid in uuids:
                for op_id in stale.switch_off_ids(uuid):
                    entry = self.ledger.get(op_id)
                    if entry and op_id not in wanted:
                        self._undo(entry, result)
        finally:
            self.ctx.dconf = real
            buffered.flush(stale.ENABLED)
        left = stale.wait_until_off(uuids, self.shell_states)
        buffered.flush(stale.DISABLED)
        if left:
            self.ctx.console.warn(f"the shell still runs {', '.join(left)}, whose files are going; "
                                  "log out and back in if an extension stops working")

    # one op ----------------------------------------------------------------
    def _apply(self, op: Op, prev: dict | None, result: Result) -> None:
        verb = VERBS.get(op.kind, ("applied", ""))[0]
        show = self.ctx.paths.show_text(op.describe())
        if self.ctx.dry_run:
            self.ctx.console.step(f"({verb})", show)
            result.applied += 1
            return
        try:
            state = op.prepare(self.ctx, prev)
            self.ctx.record = lambda st: self.journal.begin("apply", op.entry(st))
            self.ctx.record(state)
            state = op.apply(self.ctx, state, prev)
        except Exception as e:
            self.ctx.console.debug(traceback.format_exc())
            self._settle_failed(op)
            result.failed.append((show, str(e)))
            self.ctx.console.error(f"{show}: {e}")
            return
        entry = op.entry(state)
        self.ledger.put(entry)
        self.ledger.save()
        self.journal.clear()
        result.effects |= set(entry["effects"])
        if prev:
            result.updated += 1
        else:
            result.applied += 1
        self.ctx.console.step(verb, show)

    def _settle_failed(self, op: Op) -> None:
        """After a failed apply: keep the change if it fully landed, otherwise roll it back."""
        rec = self.journal.pending()
        if rec:
            entry = rec["entry"]
            try:
                if op_class(entry["kind"]).recover(self.ctx, entry):
                    self.ledger.put(entry)
                    self.ledger.save()
            except Exception:
                pass
        self.journal.clear()

    def _undo(self, entry: dict, result: Result) -> None:
        cls = op_class(entry["kind"])
        verb = VERBS.get(entry["kind"], ("", "undid"))[1]
        show = self.ctx.paths.show_text(cls.label(entry))
        if self.ctx.dry_run:
            self.ctx.console.step(f"({verb})", show)
            result.undone += 1
            return
        self.journal.begin("undo", entry)
        try:
            cls.undo(self.ctx, entry)
        except Exception as e:
            self.journal.clear()
            result.failed.append((show, str(e)))
            self.ctx.console.error(f"undo {show}: {e}")
            return
        self.ledger.drop(entry["id"])
        self._hand_over(entry)
        self.ledger.save()
        self.journal.clear()
        result.undone += 1
        result.effects |= set(entry.get("effects", []))
        self.ctx.console.step(verb, show)


    def _hand_over(self, entry: dict) -> None:
        """Folders this entry created that something else of themer's still uses go to that
        entry, so the last one out removes them (a rule file switched off alone, its
        neighbour removed later). The kind does the same for what's inside a shared file."""
        op_class(entry["kind"]).hand_over(entry, self.ledger.entries.values())
        left = [d for d in entry.get("state", {}).get("created", []) if os.path.isdir(d)]
        if not left:
            return
        for other in self.ledger.entries.values():
            spec = other.get("spec", {})
            where = str(spec.get("dest") or spec.get("file") or "")
            mine = [d for d in left if where.startswith(d.rstrip("/") + "/")]
            if mine:
                st = other.setdefault("state", {})
                st["created"] = sorted(set(st.get("created", [])) | set(mine), key=len)
                return


def stamp() -> int:
    return int(time.time())
