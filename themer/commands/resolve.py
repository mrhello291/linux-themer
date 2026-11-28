"""themer resolve: the extension conflicts a profile needs you to decide.

    themer resolve                                   what needs deciding, and what you decided
    themer resolve dash-to-dock@micxgx.gmail.com mine       use your copy (profile: the profile's)
    themer resolve ubuntu-dock@ubuntu.com keep              leave it on (off: switch it off)
    themer resolve ubuntu-dock@ubuntu.com --forget          ask again next time
    … --apply                                        and apply the profile right away

`themer apply` asks the same questions (once) before changing anything; with
-y it takes the recommended answer. Answers go into the overlay's [resolve].
"""
from __future__ import annotations

import argparse

from themer.commands.common import App
from themer.core.errors import ThemerError
from themer.inspect import catalog
from themer.manifest import loader, overlay
from themer.modules import choices
from themer.platform import shell
from themer.sources.store import Store
from themer.state.ledger import Ledger


def add_parsers(sub):
    p = sub.add_parser("resolve", help="decide the extension conflicts a profile has with this machine")
    p.add_argument("extension", nargs="?", help="the extension's uuid (or its item key)")
    p.add_argument("choice", nargs="?", help="mine, profile, off or keep (or the letter `themer resolve` shows)")
    p.add_argument("-p", "--profile", help="profile (default: the applied one)")
    p.add_argument("--forget", action="store_true", help="forget the answer: it's asked again")
    p.add_argument("--apply", action="store_true", help="apply the profile right away")
    p.add_argument("-y", "--yes", action="store_true", help="answer yes to questions")
    p.set_defaults(func=run)


def decisions(app: App, profile) -> list[choices.Decision]:
    ledger = app.ledger or Ledger.load(app.paths.ledger)
    ask_shell = getattr(app, "extension_states", None)
    return choices.decisions(catalog.restrict(profile, app.paths), app.paths, ledger, app.dconf, shell.major(),
                             Store(app.paths).path, ask_shell() if ask_shell else None)


def save(app: App, profile_id: str, answers: dict[str, str | None]) -> None:
    """Merge answers into [resolve] (None forgets one)."""
    f = app.paths.overlay(profile_id) / loader.OVERLAY_MANIFEST
    current = overlay.read_resolve(f)
    for uuid, choice in answers.items():
        if choice is None:
            current.pop(uuid, None)
        else:
            current[uuid] = choice
    overlay.update(f, resolve=current)


def ask(app: App, profile, pending: list[choices.Decision], assume: bool) -> dict[str, str]:
    """Ask each pending decision; {uuid: answer} for the ones answered (with assume:
    the recommendations). Nothing is returned for questions nobody could answer."""
    out = {}
    for d in pending:
        app.console.say()
        opts = [(v, f"{label}") for v, _, label in d.choices]
        answer = app.console.choose(f"{d.question}. {d.why}.", opts, d.recommended, assume)
        if answer is None:
            app.console.say(app.console.paint(
                f"  (no terminal to ask on: {d.label(d.recommended)} for now; "
                f"`themer resolve {d.uuid} <choice>` to decide)", "dim"))
            continue
        out[d.uuid] = answer
    return out


def run(args) -> int:
    app = App(args)
    profile = app.load_profile(args.profile or None, switched=False)
    found = {d.uuid: d for d in decisions(app, profile)}
    c = app.console
    if not args.extension:
        if not found:
            c.ok(f"nothing to decide for {profile.name}")
            return 0
        for d in found.values():
            state = c.paint("needs your choice", "warn") if d.pending else f"you chose: {d.label(d.chosen)}"
            c.say(f"{c.paint(d.title, 'bold')}  {c.paint(d.uuid, 'dim')}  {state}")
            c.say(f"  {d.question}. {d.why}.")
            for v, key, label in d.choices:
                rec = "  (recommended)" if v == d.recommended else ""
                c.say(f"    {key}  {v:<8} {label}{rec}")
            c.say()
        c.say(c.paint("`themer resolve <uuid> <choice>` to decide, --forget to be asked again.", "dim"))
        return 0
    uuid = args.extension.split("/", 1)[-1].removeprefix("off:")
    d = found.get(uuid)
    if args.forget:
        save(app, profile.id, {uuid: None})
        c.ok(f"forgot the answer for {uuid}")
        return 0
    if not d:
        d = choices.any_clash(profile, app.paths, uuid)
    if not d:
        raise ThemerError(f"nothing to decide about {uuid} in {profile.name} (see `themer resolve`)")
    if not args.choice:
        raise ThemerError(f"choose one of: {', '.join(v for v, _, _ in d.choices)}")
    choice = next((v for v, key, _ in d.choices if args.choice in (v, key)), None)
    if not choice:
        raise ThemerError(f"{args.choice!r} isn't a choice for {d.title}: "
                          f"{', '.join(f'{v} ({k})' for v, k, _ in d.choices)}")
    save(app, profile.id, {uuid: choice})
    c.ok(f"{d.title}: {d.label(choice)}")
    if choice != d.recommended:
        c.warn(f"not what themer recommends ({d.label(d.recommended)}): {d.why}")
    if args.apply:
        from themer.commands import apply as apply_cmd
        return apply_cmd.run(argparse.Namespace(profile=profile.id, dry_run=False, allow_hooks=False,
                                                yes=args.yes, offline=False,
                                                verbose=getattr(args, "verbose", 0),
                                                quiet=getattr(args, "quiet", False)))
    c.say(f"Run `themer apply {profile.id}` to put it into effect.")
    return 0
