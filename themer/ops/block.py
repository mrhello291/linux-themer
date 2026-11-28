"""block: own one marked region inside a text file somebody else also edits.

    /* >>> themer:gtk >>> managed by themer, edits here are overwritten */
    ...
    /* <<< themer:gtk <<< */
"""
from __future__ import annotations

import re

from themer.core.fs import sha256_bytes
from themer.ops.base import MISSING, MODIFIED, OK, RELEASED, Check, Op, register
from themer.ops.textfile import drop_if_created_and_empty, read_text, write_text

COMMENTS = {"#": ("# ", ""), "css": ("/* ", " */"), "xml": ("<!-- ", " -->"), "//": ("// ", "")}


def markers(name: str, style: str) -> tuple[str, str]:
    a, b = COMMENTS[style]
    return (f"{a}>>> themer:{name} >>> managed by themer; edits inside are overwritten{b}",
            f"{a}<<< themer:{name} <<<{b}")


def find(text: str, name: str, style: str):
    start, end = markers(name, style)
    m = re.search(re.escape(start) + r"\n(.*?)" + re.escape(end) + r"\n?", text, re.S)
    return m


def without(text: str, name: str, style: str) -> str:
    m = find(text, name, style)
    return text if not m else text[:m.start()] + text[m.end():]


@register
class BlockOp(Op):
    kind = "block"

    def __init__(self, file, name, content, style="#", position="bottom", **kw):
        if not content.endswith("\n"):
            content += "\n"
        super().__init__(file=str(file), name=name, content=content, style=style,
                         position=position, **kw)

    def ident(self):
        return f"{self.spec['file']}#{self.spec['name']}"

    def apply(self, ctx, state, prev):
        s = self.spec
        text = read_text(s["file"]) or ""
        if prev:  # our earlier block may have used a different comment style
            text = without(text, prev["spec"]["name"], prev["spec"]["style"])
        text = without(text, s["name"], s["style"])
        start, end = markers(s["name"], s["style"])
        block = f"{start}\n{s['content']}{end}\n"
        if s["position"] == "top":
            text = block + text
        else:
            text = text + ("" if not text or text.endswith("\n") else "\n") + block
        write_text(s["file"], text, state)
        state["hash"] = sha256_bytes(s["content"])
        return state

    @classmethod
    def check(cls, ctx, entry):
        s = entry["spec"]
        text = read_text(s["file"])
        if text is None:
            return Check(MISSING, "file is gone")
        m = find(text, s["name"], s["style"])
        if not m:
            return Check(RELEASED, "our block was removed")
        if sha256_bytes(m.group(1)) != entry["state"].get("hash"):
            return Check(MODIFIED, "our block was edited")
        return Check(OK)

    @classmethod
    def undo(cls, ctx, entry):
        s = entry["spec"]
        text = read_text(s["file"])
        if text is None:
            return
        m = find(text, s["name"], s["style"])
        if m and sha256_bytes(m.group(1)) != entry["state"].get("hash"):
            ctx.console.warn(f"removing themer's block from {ctx.paths.show(s['file'])} although it was edited")
        new = without(text, s["name"], s["style"])
        if new != text:
            write_text(s["file"], new, entry["state"])
        drop_if_created_and_empty(s["file"], entry["state"])

    @classmethod
    def recover(cls, ctx, entry):
        # the block is written in one atomic step: either it's there or not
        text = read_text(entry["spec"]["file"]) or ""
        m = find(text, entry["spec"]["name"], entry["spec"]["style"])
        if m:
            entry["state"]["hash"] = sha256_bytes(m.group(1))
            return True
        return False
