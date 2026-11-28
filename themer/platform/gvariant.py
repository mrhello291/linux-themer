"""GVariant text helpers: compare and edit dconf values by meaning, not by spelling.

dconf hands values back re-printed: `0.24` comes back as `0.23999999999999999`,
`'a'` as `"a"` in some tools, `uint32 0` vs `0`. Comparing text would call all
of those "changed by the user". Here both sides are parsed (the second with the
first one's type) and compared as values.
"""
from __future__ import annotations

from gi.repository import GLib


def parse(text: str, type_hint: str | None = None) -> GLib.Variant:
    vtype = GLib.VariantType.new(type_hint) if type_hint else None
    return GLib.Variant.parse(vtype, text, None, None)


def type_of(text: str) -> str:
    return parse(text).get_type_string()


def same(a: str | None, b: str | None) -> bool:
    """True if two GVariant texts are the same value (None = unset)."""
    if a is None or b is None:
        return a is None and b is None
    try:
        va = parse(a)
        vb = parse(b, va.get_type_string())
    except GLib.Error:
        try:
            vb = parse(b)
            va = parse(a, vb.get_type_string())
        except GLib.Error:
            return a.strip() == b.strip()
    return va.equal(vb)


def validate(text: str) -> None:
    """Raise ValueError if text isn't a GVariant."""
    try:
        parse(text)
    except GLib.Error as e:
        raise ValueError(f"not a valid GVariant value: {text!r} ({e.message})") from None


# --- string lists (enabled-extensions …) -------------------------------------
def str_list(text: str | None) -> list[str]:
    if not text:
        return []
    v = parse(text, "as")
    return list(v.unpack())


def format_str_list(items: list[str]) -> str:
    return GLib.Variant("as", items).print_(False) if items else "@as []"


# --- dictionaries (Blur My Shell pipelines …) --------------------------------
def dict_entries(text: str | None) -> tuple[str | None, list[tuple[str, str]]]:
    """Split a dictionary value into (type, [(key text, value text)])."""
    if not text:
        return None, []
    v = parse(text)
    if not v.get_type_string().startswith("a{"):
        raise ValueError(f"not a dictionary: {text[:60]}")
    out = []
    for i in range(v.n_children()):
        kv = v.get_child_value(i)
        out.append((kv.get_child_value(0).print_(False), kv.get_child_value(1).print_(True)))
    return v.get_type_string(), out


def key_text(key: str) -> str:
    return GLib.Variant("s", key).print_(False)


def dict_get(text: str | None, key: str) -> str | None:
    _, entries = dict_entries(text)
    k = key_text(key)
    for kt, vt in entries:
        if parse(kt).equal(parse(k)):
            return vt
    return None


def dict_set(text: str | None, key: str, value: str | None, dict_type: str | None = None) -> str | None:
    """Return the dictionary with key set to value (None deletes it)."""
    vtype, entries = dict_entries(text)
    vtype = vtype or dict_type
    k = key_text(key)
    kept = [(kt, vt) for kt, vt in entries if not parse(kt).equal(parse(k))]
    if value is not None:
        kept.append((k, value))
    if not kept:
        return f"@{vtype} {{}}" if vtype else "@a{sv} {}"
    body = "{" + ", ".join(f"{kt}: {vt}" for kt, vt in kept) + "}"
    return parse(body, vtype).print_(True) if vtype else body
