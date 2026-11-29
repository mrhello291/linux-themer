"""dconf ops: one key, one item of a string list, or one entry of a dictionary.

Each remembers the value from before themer touched it (the baseline) and only
puts it back if the live value is still the one we wrote. Values are compared
as GVariants (see platform.gvariant), so re-printed floats aren't mistaken for
user changes.
"""
from __future__ import annotations

from themer.core.paths import show_home
from themer.platform import gvariant as gv
from themer.ops.base import OK, RELEASED, Check, Op, register


@register
class DconfKeyOp(Op):
    kind = "dconf-key"

    def __init__(self, key, value, **kw):
        gv.validate(value)
        super().__init__(key=key, value=value, **kw)

    def ident(self):
        return self.spec["key"]

    def describe(self):
        # cut to 60 characters, after $HOME becomes ~ (a file:// wallpaper would lose its tail first)
        return f"{self.spec['key']} = {show_home(self.spec['value'])[:60]}"

    def prepare(self, ctx, prev):
        if prev:
            return dict(prev["state"])
        return {"baseline": ctx.dconf.read(self.spec["key"])}

    def apply(self, ctx, state, prev):
        ctx.dconf.write(self.spec["key"], self.spec["value"])
        return state

    @classmethod
    def check(cls, ctx, entry):
        live = ctx.dconf.read(entry["spec"]["key"])
        if gv.same(live, entry["spec"]["value"]):
            return Check(OK)
        return Check(RELEASED, f"now {live if live is not None else 'unset'}")

    @classmethod
    def undo(cls, ctx, entry):
        key, value = entry["spec"]["key"], entry["spec"]["value"]
        if not gv.same(ctx.dconf.read(key), value):
            return
        base = entry["state"].get("baseline")
        if base is None:
            ctx.dconf.reset(key)
        else:
            ctx.dconf.write(key, base)


def _tidy(ctx, key: str, value: str, was_set: bool) -> None:
    """Write value, or reset the key when it was unset before and is back to its default.

    With no schema to ask (an extension's key, say), an empty list/dictionary
    counts as the default: we created it, so it goes.
    """
    if not was_set:
        default = ctx.dconf.default(key)
        if default is not None and gv.same(value, default):
            ctx.dconf.reset(key)
            return
        if default is None and gv.parse(value).n_children() == 0:
            ctx.dconf.reset(key)
            return
    ctx.dconf.write(key, value)


@register
class DconfListOp(Op):
    """Add or remove one item of a string-list key (enabled-extensions …)."""
    kind = "dconf-list"

    def __init__(self, key, item, action="add", **kw):
        if action not in ("add", "remove"):
            raise ValueError(action)
        super().__init__(key=key, item=item, action=action, **kw)

    def ident(self):
        return f"{self.spec['key']}{'+' if self.spec['action'] == 'add' else '-'}{self.spec['item']}"

    def describe(self):
        return self.label(self.entry({}))

    @classmethod
    def label(cls, entry):
        s = entry["spec"]
        return f"{s['key']} {'+=' if s['action'] == 'add' else '-='} {s['item']}"

    def prepare(self, ctx, prev):
        if prev and prev["spec"]["action"] == self.spec["action"]:
            return dict(prev["state"])
        key = self.spec["key"]
        return {"present_before": self.spec["item"] in gv.str_list(ctx.dconf.effective(key)),
                "was_set": ctx.dconf.read(key) is not None}

    def apply(self, ctx, state, prev):
        key, item = self.spec["key"], self.spec["item"]
        items = gv.str_list(ctx.dconf.effective(key))
        want = self.spec["action"] == "add"
        if (item in items) == want:
            return state  # already so: don't turn an unset (default) key into a set one
        items = items + [item] if want else [i for i in items if i != item]
        ctx.dconf.write(key, gv.format_str_list(items))
        return state

    @classmethod
    def check(cls, ctx, entry):
        s = entry["spec"]
        present = s["item"] in gv.str_list(ctx.dconf.effective(s["key"]))
        if present == (s["action"] == "add"):
            return Check(OK)
        return Check(RELEASED, "removed by user" if s["action"] == "add" else "added back by user")

    @classmethod
    def undo(cls, ctx, entry):
        s, st = entry["spec"], entry["state"]
        want = s["action"] == "add"
        items = gv.str_list(ctx.dconf.effective(s["key"]))
        if (s["item"] in items) != want:
            return  # user changed it
        if st.get("present_before") == want:
            return  # it was like this before us
        items = [i for i in items if i != s["item"]] if want else items + [s["item"]]
        _tidy(ctx, s["key"], gv.format_str_list(items), st.get("was_set", True))


@register
class DconfDictOp(Op):
    """Set one entry of a dictionary key (Blur My Shell pipelines …)."""
    kind = "dconf-dict"

    def __init__(self, key, entry, value, dict_type=None, **kw):
        gv.validate(value)
        super().__init__(key=key, entry=entry, value=value, dict_type=dict_type, **kw)

    def ident(self):
        return f"{self.spec['key']}[{self.spec['entry']}]"

    def prepare(self, ctx, prev):
        if prev:
            return dict(prev["state"])
        key = self.spec["key"]
        return {"baseline": gv.dict_get(ctx.dconf.effective(key), self.spec["entry"]),
                "was_set": ctx.dconf.read(key) is not None}

    def apply(self, ctx, state, prev):
        s = self.spec
        new = gv.dict_set(ctx.dconf.effective(s["key"]), s["entry"], s["value"], s["dict_type"])
        ctx.dconf.write(s["key"], new)
        return state

    @classmethod
    def check(cls, ctx, entry):
        s = entry["spec"]
        live = gv.dict_get(ctx.dconf.effective(s["key"]), s["entry"])
        return Check(OK) if gv.same(live, s["value"]) else Check(RELEASED, "entry changed")

    @classmethod
    def undo(cls, ctx, entry):
        s, st = entry["spec"], entry["state"]
        cur = ctx.dconf.effective(s["key"])
        if not gv.same(gv.dict_get(cur, s["entry"]), s["value"]):
            return
        new = gv.dict_set(cur, s["entry"], st.get("baseline"), s["dict_type"])
        _tidy(ctx, s["key"], new, st.get("was_set", True))
