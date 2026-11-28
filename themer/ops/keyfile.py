"""keyfile: own one key (or one item of a ;-list) in an INI-style file.

Uses GLib.KeyFile so comments and other keys in the file are kept as they are.
Used for gtk settings.ini, flatpak overrides and .desktop launchers.
"""
from __future__ import annotations

from gi.repository import GLib

from themer.core.errors import OpError
from themer.ops.base import MISSING, OK, RELEASED, Check, Op, register
from themer.ops.textfile import drop_if_created_and_empty, read_text, write_text

FLAGS = GLib.KeyFileFlags.KEEP_COMMENTS | GLib.KeyFileFlags.KEEP_TRANSLATIONS


def load(path) -> GLib.KeyFile:
    kf = GLib.KeyFile()
    text = read_text(path)
    if text:
        try:
            kf.load_from_data(text, len(text.encode()), FLAGS)
        except GLib.Error as e:
            raise OpError(f"can't parse {path}: {e.message}") from None
    return kf


def get(kf: GLib.KeyFile, group: str, key: str) -> str | None:
    try:
        return kf.get_value(group, key)
    except GLib.Error:
        return None


def get_list(kf, group, key) -> list[str]:
    try:
        return list(kf.get_string_list(group, key))
    except GLib.Error:
        return []


def save(path, kf: GLib.KeyFile, state: dict) -> None:
    for g in kf.get_groups()[0]:
        if not kf.get_keys(g)[0]:
            kf.remove_group(g)
    data = kf.to_data()[0]
    write_text(path, data, state)


@register
class KeyfileOp(Op):
    """mode "set": key = value.  mode "list-add": value is one item of a ;-separated list."""
    kind = "keyfile"

    def __init__(self, file, group, key, value, mode="set", **kw):
        if mode not in ("set", "list-add"):
            raise ValueError(mode)
        super().__init__(file=str(file), group=group, key=key, value=str(value), mode=mode, **kw)

    def ident(self):
        s = self.spec
        suffix = f"+{s['value']}" if s["mode"] == "list-add" else ""
        return f"{s['file']}[{s['group']}]{s['key']}{suffix}"

    def describe(self):
        return self.label(self.entry({}))

    @classmethod
    def label(cls, entry):
        s = entry["spec"]
        op = "+=" if s["mode"] == "list-add" else "="
        return f"{s['file']} [{s['group']}] {s['key']} {op} {s['value']}"

    def prepare(self, ctx, prev):
        if prev:
            return dict(prev["state"])
        s = self.spec
        kf = load(s["file"])
        if s["mode"] == "set":
            return {"baseline": get(kf, s["group"], s["key"])}
        return {"present_before": s["value"] in get_list(kf, s["group"], s["key"])}

    def apply(self, ctx, state, prev):
        s = self.spec
        kf = load(s["file"])
        if s["mode"] == "set":
            kf.set_value(s["group"], s["key"], s["value"])
        else:
            items = get_list(kf, s["group"], s["key"])
            if s["value"] not in items:
                kf.set_string_list(s["group"], s["key"], items + [s["value"]])
        save(s["file"], kf, state)
        return state

    @classmethod
    def check(cls, ctx, entry):
        s = entry["spec"]
        if read_text(s["file"]) is None:
            return Check(MISSING, "file is gone")
        kf = load(s["file"])
        if s["mode"] == "set":
            live = get(kf, s["group"], s["key"])
            return Check(OK) if live == s["value"] else Check(RELEASED, f"now {live!r}")
        return Check(OK) if s["value"] in get_list(kf, s["group"], s["key"]) else Check(RELEASED, "item removed")

    @classmethod
    def undo(cls, ctx, entry):
        s, st = entry["spec"], entry["state"]
        if read_text(s["file"]) is None:
            return
        kf = load(s["file"])
        if s["mode"] == "set":
            if get(kf, s["group"], s["key"]) != s["value"]:
                return  # the user changed it: theirs now
            if st.get("baseline") is None:
                try:
                    kf.remove_key(s["group"], s["key"])
                except GLib.Error:
                    pass
            else:
                kf.set_value(s["group"], s["key"], st["baseline"])
        else:
            items = get_list(kf, s["group"], s["key"])
            if s["value"] in items and not st.get("present_before"):
                items.remove(s["value"])
                if items:
                    kf.set_string_list(s["group"], s["key"], items)
                else:
                    kf.remove_key(s["group"], s["key"])
        save(s["file"], kf, st)
        drop_if_created_and_empty(s["file"], st)
