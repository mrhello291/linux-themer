"""json: own one key path in a JSON settings file (VS Code, Chromium prefs …).

Refuses files with comments (JSONC) rather than silently dropping them.
"""
from __future__ import annotations

import json

from themer.core.errors import OpError
from themer.ops.base import MISSING, OK, RELEASED, Check, Op, register
from themer.ops.textfile import drop_if_created_and_empty, read_text, write_text

_ABSENT = {"__themer_absent__": True}


def load(path) -> dict:
    text = read_text(path)
    if text is None or not text.strip():
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        raise OpError(f"{path} isn't plain JSON (comments or trailing commas?); "
                      "themer won't rewrite it") from None
    if not isinstance(data, dict):
        raise OpError(f"{path}: expected a JSON object at the top")
    return data


def dig(data: dict, keys: list[str]):
    for k in keys:
        if not isinstance(data, dict) or k not in data:
            return _ABSENT
        data = data[k]
    return data


def put(data: dict, keys: list[str], value) -> None:
    for k in keys[:-1]:
        data = data.setdefault(k, {})
    if value is _ABSENT:
        data.pop(keys[-1], None)
    else:
        data[keys[-1]] = value


@register
class JsonOp(Op):
    kind = "json"

    def __init__(self, file, keys: list[str], value, **kw):
        super().__init__(file=str(file), keys=list(keys), value=value, **kw)

    def ident(self):
        return f"{self.spec['file']}:{'.'.join(self.spec['keys'])}"

    def prepare(self, ctx, prev):
        if prev:
            return dict(prev["state"])
        v = dig(load(self.spec["file"]), self.spec["keys"])
        return {"present": v is not _ABSENT, "baseline": None if v is _ABSENT else v}

    def apply(self, ctx, state, prev):
        data = load(self.spec["file"])
        put(data, self.spec["keys"], self.spec["value"])
        write_text(self.spec["file"], json.dumps(data, indent=2) + "\n", state)
        return state

    @classmethod
    def check(cls, ctx, entry):
        s = entry["spec"]
        if read_text(s["file"]) is None:
            return Check(MISSING, "file is gone")
        live = dig(load(s["file"]), s["keys"])
        return Check(OK) if live == s["value"] else Check(RELEASED, "value changed")

    @classmethod
    def undo(cls, ctx, entry):
        s, st = entry["spec"], entry["state"]
        if read_text(s["file"]) is None:
            return
        data = load(s["file"])
        if dig(data, s["keys"]) != s["value"]:
            return
        put(data, s["keys"], st["baseline"] if st.get("present") else _ABSENT)
        text = json.dumps(data, indent=2) + "\n" if data else ""
        write_text(s["file"], text, st)
        drop_if_created_and_empty(s["file"], st)
