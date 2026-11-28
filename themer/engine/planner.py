"""The planner: asks every active module for its ops, in dependency order."""
from __future__ import annotations

from themer.core.errors import ThemerError
from themer.modules import MODULES
from themer.modules.base import PlanContext
from themer.ops.base import Op


def plan(pc: PlanContext, only: set[str] | None = None) -> list[Op]:
    ops: list[Op] = []
    seen: dict[str, Op] = {}
    for module in MODULES:
        if only and module.name not in only:
            continue
        if not module.active(pc):
            continue
        for op in module.plan(pc):
            if not op.module:
                op.module = module.name
            if not op.item_key:
                op.item_key = module.name   # belongs to the area as a whole
            other = seen.get(op.id)
            if other is not None:
                if other.spec == op.spec:
                    continue  # two modules want the same thing: fine
                raise ThemerError(f"modules {other.module!r} and {op.module!r} both want to "
                                  f"own {op.id} with different values")
            seen[op.id] = op
            ops.append(op)
    return ops
