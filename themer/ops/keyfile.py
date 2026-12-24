"""keyfile: own one key (or one item of a ;-list) in an INI-style file.

GLib.KeyFile says what's in the file, as it does for the apps that read it; initext.py
changes the one line, so the rest stays to the letter.
Used for gtk settings.ini, flatpak overrides and .desktop launchers.

The state has what taking it out needs: "line", the key's line as it was (None: there was
none), and "new_group" when themer added the group, with the blank lines it put above it.
"""
from __future__ import annotations

from gi.repository import GLib

from themer.core.errors import OpError
from themer.ops.base import MISSING, OK, RELEASED, Check, Op, register
from themer.ops.initext import IniText, value_of, with_item, without_item
from themer.ops.textfile import drop_if_created_and_empty, read_text, write_text

FLAGS = GLib.KeyFileFlags.KEEP_COMMENTS | GLib.KeyFileFlags.KEEP_TRANSLATIONS


def parse(path, text: str) -> GLib.KeyFile:
    kf = GLib.KeyFile()
    if text:
        try:
            kf.load_from_data(text, len(text.encode()), FLAGS)
        except GLib.Error as e:
            raise OpError(f"can't parse {path}: {e.message}") from None
    return kf


def load(path) -> tuple[GLib.KeyFile, IniText]:
    text = read_text(path, newline="") or ""        # a file with Windows line ends keeps them
    return parse(path, text), IniText(text)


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


def escaped(item: str) -> str:
    kf = GLib.KeyFile()
    kf.set_string_list("g", "k", [item])
    return kf.get_value("g", "k").removesuffix(";")


def save(path, ini: IniText, state: dict) -> None:
    text = str(ini)
    parse(path, text)           # never leave a file its apps can't read
    write_text(path, text, state)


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
        s = self.spec
        kf, ini = load(s["file"])
        if prev:
            state = dict(prev["state"])
        elif s["mode"] == "set":
            state = {"baseline": get(kf, s["group"], s["key"]), "line": ini.line(s["group"], s["key"])}
        else:
            state = {"present_before": s["value"] in get_list(kf, s["group"], s["key"]),
                     "line": ini.line(s["group"], s["key"])}
        if not ini.has_group(s["group"]):
            state["new_group"] = ini.gap()
        return state

    def apply(self, ctx, state, prev):
        s = self.spec
        kf, ini = load(s["file"])
        if s["mode"] == "set":
            ini.set(s["group"], s["key"], s["value"])
        elif s["value"] not in get_list(kf, s["group"], s["key"]):
            ini.set(s["group"], s["key"], with_item(get(kf, s["group"], s["key"]) or "", escaped(s["value"])))
        save(s["file"], ini, state)
        return state

    @classmethod
    def check(cls, ctx, entry):
        s = entry["spec"]
        if read_text(s["file"]) is None:
            return Check(MISSING, "file is gone")
        kf, _ = load(s["file"])
        if s["mode"] == "set":
            live = get(kf, s["group"], s["key"])
            return Check(OK) if live == s["value"] else Check(RELEASED, f"now {live!r}")
        return Check(OK) if s["value"] in get_list(kf, s["group"], s["key"]) else Check(RELEASED, "item removed")

    @classmethod
    def undo(cls, ctx, entry):
        s, st = entry["spec"], entry["state"]
        if read_text(s["file"]) is None:
            return
        kf, ini = load(s["file"])
        where, was = (s["group"], s["key"]), st.get("line")
        if s["mode"] == "set":
            if get(kf, *where) != s["value"]:
                return  # the user changed it: theirs now
            if was is not None:
                ini.put_back(*where, was)
            elif st.get("baseline") is not None:
                ini.set(*where, st["baseline"])     # from an earlier themer, which kept the value only
            else:
                ini.drop(*where)
        else:
            items = get_list(kf, *where)
            if s["value"] in items and not st.get("present_before"):
                rest = without_item(get(kf, *where), items.index(s["value"]))
                if rest:
                    ini.set(*where, rest)
                elif was is not None and not value_of(was):
                    ini.put_back(*where, was)       # it was there, with nothing in it
                else:
                    ini.drop(*where)
        if "new_group" in st or "line" not in st:   # an earlier themer took out any empty group
            ini.drop_group(s["group"], st.get("new_group", 1))
        save(s["file"], ini, st)
        drop_if_created_and_empty(s["file"], st)

    @classmethod
    def hand_over(cls, entry, others):
        """This one's change is out, and others in the same file stay: the last of them has to
        take out the file or the group this one brought, and leave the list as it was before
        this one."""
        s, st = entry["spec"], entry["state"]
        same = [o for o in others if o["kind"] == cls.kind and o["spec"]["file"] == s["file"]]
        group = [o for o in same if o["spec"]["group"] == s["group"]]
        later = [o for o in group if o["spec"]["key"] == s["key"] and o["seq"] > entry["seq"]]
        if same and st.get("created_file"):
            same[0]["state"]["created_file"] = True
        if group and "new_group" in st:
            group[0]["state"]["new_group"] = st["new_group"]
        if later and s["mode"] == "list-add" and "line" in st:
            min(later, key=lambda o: o["seq"])["state"]["line"] = st["line"]
