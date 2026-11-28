"""How theme.toml layers combine (base → profile → user overlay).

- tables merge key by key, recursively
- arrays of tables whose items have an identity key (uuid, name, family, id)
  merge item by item; an item with `remove = true` deletes the inherited one
- anything else: the later layer replaces the earlier value
"""
from __future__ import annotations

import copy

IDENTITY_KEYS = ("uuid", "name", "family", "id")


def _identity(item) -> tuple | None:
    if not isinstance(item, dict):
        return None
    for k in IDENTITY_KEYS:
        if k in item:
            return (k, item[k])
    return None


def _merge_list(base: list, top: list) -> list:
    if not (base and top) or not all(_identity(i) for i in base + top):
        return copy.deepcopy(top)
    out = {_identity(i): copy.deepcopy(i) for i in base}
    for item in top:
        ident = _identity(item)
        if item.get("remove"):
            out.pop(ident, None)
        elif ident in out:
            out[ident] = merge(out[ident], item)
        else:
            out[ident] = copy.deepcopy(item)
    return list(out.values())


def merge(base: dict, top: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in top.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge(out[k], v)
        elif isinstance(v, list) and isinstance(out.get(k), list):
            out[k] = _merge_list(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out
