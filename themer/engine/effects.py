"""Effects: what has to happen after ops ran, so the desktop picks the changes up.

Ops tag their ledger entries with effect names; the executor collects the tags
of everything it applied or undid and runs each effect once at the end.
"""
from __future__ import annotations

import signal

from themer.core import proc
from themer.ops.base import Context
from themer.platform import session


def _fonts(ctx: Context, notices: list[str]) -> None:
    if proc.which("fc-cache"):
        proc.run(["fc-cache"], check=False, timeout=300, env=ctx.env())


def _frames(ctx: Context, notices: list[str]) -> None:
    # X11 titlebars are drawn by mutter-x11-frames from the GTK4 CSS. Mutter respawns it
    # after SIGINT; after SIGTERM/SIGKILL it does NOT, and X11 windows lose their titlebars.
    session.signal_ours("mutter-x11-fram", signal.SIGINT)


def _desktop(ctx: Context, notices: list[str]) -> None:
    # GNOME Shell watches ~/.local/share/applications itself. update-desktop-database
    # isn't run: the launcher copies keep their MimeType lines, and its mimeinfo.cache
    # would be a file nobody recorded, left behind on removal.
    pass


def _env(ctx: Context, notices: list[str]) -> None:
    notices.append("Environment changes take effect after you log out and back in.")


EFFECTS = {
    "fonts": _fonts,
    "frames": _frames,
    "desktop": _desktop,
    "env": _env,
}
ORDER = ["fonts", "desktop", "frames", "env"]


def run(ctx: Context, tags: set[str]) -> list[str]:
    notices: list[str] = []
    if ctx.dry_run or not ctx.effects:
        return notices
    for name in ORDER:
        if name in tags:
            try:
                EFFECTS[name](ctx, notices)
            except Exception as e:  # an effect failing must not undo a finished apply
                ctx.console.warn(f"after-step {name!r} failed: {e}")
    return notices
