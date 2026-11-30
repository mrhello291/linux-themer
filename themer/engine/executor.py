"""The executor: turns a plan into changes, keeping journal and ledger honest.

Order of an apply:
  1. recover   – finish or roll back an operation a crash interrupted; fonts kept for
                 the last session are deleted once it's over (engine/leaving.py)
  2. reconcile – entries the user took over are released (the user wins)
     (then extensions the shell runs whose files are gone, or are about to go, are let go of first:
      engine/stale.py)
  3. undo      – owned entries the new plan no longer wants, newest first (font files
                 the shell may still draw with are kept until you log out: engine/leaving.py)
  4. apply     – wanted ops, in plan order; unchanged + healthy ones are kept
  5. effects   – fc-cache, shell reload … once each
"""
from __future__ import annotations

import os
import time
import traceback
from dataclasses import dataclass, field

from themer.engine import effects, leaving, stale
from themer.platform import shell
from themer.platform.dconf import Buffered
from themer.ops.base import OK, REPAIRABLE, TAKEN_OVER, UNKNOWN, Context, Op, op_class
from themer.state.journal import Journal
from themer.state.ledger import Ledger

FONTS_KEPT = ("Its fonts stay readable for programs already running, which can't let go of them, "
              "and are hidden from every program started from now on; they're deleted after you log out.")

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
    skipped: list = field(default_factory=list)       # ops skipped because released earlier
    failed: list = field(default_factory=list)        # (label, error)
    notices: list = field(default_factory=list)
    effects: set = field(default_factory=set)

    @property
    def ok(self) -> bool:
        return not self.failed


class Executor:
    def __init__(self, ctx: Context, ledger: Ledger, journal: Journal, shell_states=None, shell_pid=None):
        self.ctx = ctx
        self.ledger = ledger
        self.journal = journal
        self.shell_states = shell_states or shell.list_extensions     # for engine/stale.py's wait
        self._shell_pid = shell_pid or shell.pid                       # for engine/leaving.py
        self._pid_known = False
        self._pid = None

    def shell_pid(self) -> int | None:
        if not self._pid_known:
            self._pid, self._pid_known = self._shell_pid(), True
        return self._pid

    # 1 -------------------------------------------------------------------
    def recover(self) -> None:
        if not self.ctx.dry_run and leaving.load(self.ctx.paths) \
                and leaving.sweep(self.ctx.paths, self.shell_pid()):
            effects.run(self.ctx, {"fonts"})        # the last session's fonts are gone now
        rec = self.journal.pending()
        if not rec:
            return
        entry, action = rec["entry"], rec["action"]
        cls = op_class(entry["kind"])
        label = cls.label(entry)
        if action == "apply":
            if cls.recover(self.ctx, entry):
                self.ledger.put(entry)
                self.ctx.console.warn(f"an earlier run was interrupted; kept its last change ({label})")
            else:
                self.ctx.console.warn(f"an earlier run was interrupted; rolled back its last change ({label})")
        else:
            cls.undo(self.ctx, entry)
            self.ledger.drop(entry["id"])
            self.ctx.console.warn(f"an earlier run was interrupted; finished removing {label}")
        self.ledger.save()
        self.journal.clear()

    # 2 -------------------------------------------------------------------
    def reconcile(self, result: Result | None = None) -> list:
        released = []
        for e in self.ledger.ordered():
            chk = op_class(e["kind"]).check(self.ctx, e)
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
    def apply(self, ops: list[Op], profile_info: dict | None, live: dict | None = None) -> Result:
        """live: the running shell's extension states, when there is one to ask."""
        result = Result()
        self.recover()
        self.reconcile(result)
        wanted = {op.id: op for op in ops}
        if not self.ctx.dry_run:
            leaving.take_back(self.ctx.paths, {op.spec["dest"] for op in ops if op.kind == "link"})
        self._release_stale(set(wanted), live, result)
        for e in self.ledger.ordered(reverse=True):
            if e["id"] not in wanted:
                self._undo(e, result)
        for rid in list(self.ledger.released):
            if rid not in wanted and not self.ctx.dry_run:
                self.ledger.unrelease(rid)  # no longer part of the look: forget it
        reclaimed = self.ledger.data.pop("reclaimed", {}) if not self.ctx.dry_run else {}
        for op in ops:
            if op.id in self.ledger.released:
                result.skipped.append(op)
                continue
            prev = self.ledger.get(op.id)
            back = reclaimed.get(op.id)
            if prev is None and back and op.kind in VALUE_KINDS:
                # handed back by `themer reclaim`: undo must still return to the value from
                # before themer, not to whatever the user had set in between
                prev = {"id": op.id, "kind": back["kind"], "spec": back["spec"], "state": back["state"]}
                self._apply(op, prev, result)
                continue
            if prev and prev["spec"] == op.spec:
                status = op_class(prev["kind"]).check(self.ctx, prev).status
                if status in (OK, UNKNOWN):
                    result.kept += 1
                    if (prev.get("module"), prev.get("item")) != (op.module, op.item_key):
                        prev["module"], prev["item"] = op.module, op.item_key   # labels only
                    continue
                if status not in REPAIRABLE:
                    continue
            self._apply(op, prev, result)
        if not self.ctx.dry_run:
            self.ledger.set_profile(profile_info)
            self.ledger.save()
        stale.clean(self.ctx.paths)
        result.notices += effects.run(self.ctx, result.effects)
        return result

    def remove_all(self, live: dict | None = None) -> Result:
        result = Result()
        self.recover()
        self._release_stale(set(), live, result)
        for e in self.ledger.ordered(reverse=True):
            self._undo(e, result)
        if not self.ctx.dry_run:
            self.ledger.data["released"] = {}
            self.ledger.set_profile(None)
            self.ledger.save()
        stale.clean(self.ctx.paths)
        result.notices += effects.run(self.ctx, result.effects)
        return result

    def _keep_font(self, entry: dict) -> bool:
        """A font link a running shell may still draw with (and nothing of yours to put back)."""
        return (leaving.is_font_link(self.ctx.paths, entry) and not entry["state"].get("backup")
                and self.shell_pid() is not None)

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
            self.journal.begin("apply", op.entry(state))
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
            if self._keep_font(entry):
                leaving.keep(self.ctx.paths, entry, self.shell_pid())
                if FONTS_KEPT not in result.notices:
                    result.notices.append(FONTS_KEPT)
            else:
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
        neighbour removed later)."""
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
