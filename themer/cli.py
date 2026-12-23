"""Command-line entry point: `themer <command> …`."""
from __future__ import annotations

import argparse
import sys

from themer import __version__
from themer.commands import (apply, cities, doctor, fonts, icons, inspect, login, maintain, profiles, remove,
                             resolve, shortcuts, status, system)
from themer.core.errors import ThemerError


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="themer",
                                description="Apply and cleanly remove complete GNOME desktop themes.")
    p.add_argument("--version", action="version", version=f"themer {__version__}")
    p.add_argument("-v", "--verbose", action="count", default=0, help="say more")
    p.add_argument("-q", "--quiet", action="store_true", help="only print problems")
    sub = p.add_subparsers(dest="command", metavar="<command>")
    for mod in (apply, remove, status, doctor, login):
        mod.add_parser(sub)
    inspect.add_parsers(sub)
    icons.add_parsers(sub)
    fonts.add_parsers(sub)
    shortcuts.add_parsers(sub)
    cities.add_parsers(sub)
    resolve.add_parsers(sub)
    profiles.add_parsers(sub)
    maintain.add_parsers(sub)
    system.add_parsers(sub)
    return p


def main(argv: list[str] | None = None) -> int:
    p = parser()
    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help()
        return 2
    try:
        locate_profile(args)
        return args.func(args)
    except ThemerError as e:
        print(f"themer: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("themer: interrupted (state is consistent; run `themer status`)", file=sys.stderr)
        return 130


def locate_profile(args) -> None:
    """A profile named by a folder, an archive or a URL becomes a folder before the command
    runs (commands/locate.py), so every command takes them alike."""
    ref = getattr(args, "profile", None)
    if not ref:
        return
    from themer.commands.common import App
    from themer.commands import locate as profiles
    app = App(args)
    found = profiles.resolve(app, ref)
    args.profile, args.found = found.ref, found
    for note in found.notes:
        app.console.say(app.console.paint(note, "dim"))


if __name__ == "__main__":
    raise SystemExit(main())
