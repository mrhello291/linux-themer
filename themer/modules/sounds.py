"""sounds: the profile's sound sets, and the sound for each event GNOME plays, picked one by one.

Every sound set is its own folder under sounds/, laid out as a freedesktop sound
theme folder (a downloaded one can be dropped in as it is):

    sounds/
      Ocean/index.theme                   [Sound Theme] Name=…, Comment=…, Directories=stereo
      Ocean/stereo/bell.oga …             named as GNOME plays them
      Ocean/stereo/complete-outcome.oga   <name>-<variant>: another option for the same event

    [sounds]
    default = "Ocean"            # the set for everything else; default: the first set
    alert = "elementary"         # an event's default: a set, or "<set>/<variant>"

**Events.** EVENTS below are the sounds GNOME 50 plays, each a pick of its own
([choose] "sounds/alert" = "Deepin"). A set offers an event when it has a sound
for it: under one of the event's names, or as <name>-<variant> (the more specific
form of a name in the freedesktop spec), which is one more option. An event with
two sounds (a drive going in and out) is offered by sets that have both; an
optional second sound (mail, critical battery) falls back to the first. An event
nobody picked takes the set for everything else's own sound for it.

**Applying** builds one theme, ~/.local/share/sounds/themer-<id>/: a link for
each name of each event to the picked sound, links to the rest of the
everything-else set's sounds, and an index.theme that inherits freedesktop. Then
GNOME's sound theme (org.gnome.desktop.sound theme-name) is set to it.

The person picks the everything-else set with [choose] sounds = "<set>", or
"yours" to leave the sound theme as they have it (then events aren't set
either). That matters for an alert sound chosen in GNOME Settings: Settings makes
a theme of its own for it (__custom) and selects it, so applying the profile's
replaces that alert sound while the profile is applied. Sets the person adds go
in sounds/<Set>/ of their overlay; a file there with the name of one in a
profile's set replaces it.
"""
from __future__ import annotations

import configparser
import os
from dataclasses import dataclass, field
from pathlib import Path

from themer.modules.base import Finding, Item, Module
from themer.modules.common import fingerprint, gstr, tag
from themer.ops.dconf import DconfKeyOp
from themer.ops.generated import GeneratedOp
from themer.ops.link import LinkOp
from themer.platform import gvariant as gv

AREA = "sounds"
NAME_KEY = "/org/gnome/desktop/sound/theme-name"
YOURS = "yours"
CUSTOM = "__custom"                 # the theme GNOME Settings makes for an alert sound you pick
SETS, ADDED, MINE = "sets", "added", "yours"
INDEX = "index.theme"
EXTENSIONS = (".oga", ".ogg", ".wav")
OUT_DIR = "stereo"
SAMPLE = ("bell", "message-new-instant", "complete")       # what `p` plays for a whole set


@dataclass(frozen=True)
class Slot:
    label: str                       # "" for an event with one sound; "in", "out", "email" …
    names: tuple[str, ...]           # the names GNOME plays it by: each gets a link
    optional: bool = False           # a set without it uses the event's first sound


@dataclass(frozen=True)
class Event:
    key: str
    title: str
    when: str
    slots: tuple[Slot, ...]


def _one(*names):
    return (Slot("", names),)


EVENTS = (
    Event("alert", "Alert", "the beep: something can't be done, a terminal bell",
          _one("bell", "bell-window-system", "bell-terminal")),
    Event("notification", "Notification", "chat and mail apps that ask for a sound",
          (Slot("", ("message-new-instant", "message")), Slot("email", ("message-new-email",), optional=True))),
    Event("volume", "Volume change", "the volume keys and slider", _one("audio-volume-change")),
    Event("screenshot", "Screenshot", "when a screenshot is taken", _one("screen-capture", "camera-shutter")),
    Event("login", "Login", "once, when your session starts", _one("desktop-login")),
    Event("drive", "Drive connected / removed", "USB drives and SD cards",
          (Slot("in", ("device-added",)), Slot("out", ("device-removed",)))),
    Event("charger", "Charger connected / unplugged", "laptops",
          (Slot("in", ("power-plug",)), Slot("out", ("power-unplug",)))),
    Event("battery", "Battery low", "low and critical battery",
          (Slot("", ("battery-low",)), Slot("critical", ("battery-caution",), optional=True))),
    Event("done", "Done", "a break ends; Files finishes something", _one("complete")),
    Event("warning", "Warning", "Files asks before something risky", _one("dialog-warning")),
)
BY_KEY = {e.key: e for e in EVENTS}
SLOT_OF = {n: s for e in EVENTS for s in e.slots for n in s.names}
NAMES = sorted(SLOT_OF, key=len, reverse=True)          # longest first: the most specific match wins


@dataclass
class SoundTheme:
    name: str
    rel: str                        # "sounds/<Name>"
    added: bool
    title: str                      # its index.theme Name=
    comment: str
    inherits: str
    sounds: dict[str, Path] = field(default_factory=dict)     # {name without extension: file}

    @property
    def key(self) -> str:
        return f"{AREA}/{self.name}"


@dataclass
class Option:
    """One choice for an event: a set's sound(s) for it."""
    event: Event
    theme: SoundTheme
    variant: str                    # "" for the set's own, else the <variant> of <name>-<variant>
    files: tuple[Path, ...]         # one per slot

    @property
    def value(self) -> str:
        return self.theme.name + (f"/{self.variant}" if self.variant else "")

    @property
    def title(self) -> str:
        return self.theme.title + (f" · {self.variant.replace('-', ' ').capitalize()}" if self.variant else "")

    @property
    def key(self) -> str:
        return f"{AREA}/{self.event.key}/{self.value}"


def classify(stem: str) -> tuple[str, str] | None:
    """"complete-outcome" → ("complete", "outcome"); "bell-terminal" → ("bell-terminal", "");
    None for a sound no event plays."""
    for n in NAMES:
        if stem == n:
            return n, ""
        if stem.startswith(n + "-"):
            return n, stem[len(n) + 1:]
    return None


def _index(path) -> dict | None:
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    try:
        cp.read(path, encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError, OSError):
        return None
    return dict(cp["Sound Theme"]) if cp.has_section("Sound Theme") else None


def _sounds(profile, rel: str) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for f, p in sorted(profile.files(rel).items()):
        stem, ext = os.path.splitext(os.path.basename(f))
        if ext.lower() in EXTENSIONS and (stem not in out or f.startswith(OUT_DIR + "/")):
            out[stem] = p
    return out


def themes(profile, paths) -> list[SoundTheme]:
    """The profile's sound sets: its own first, then the ones added in the overlay."""
    overlay = str(paths.overlay(profile.id)) + os.sep
    out = []
    for name in profile.dirs(AREA):
        rel = f"{AREA}/{name}"
        index = profile.file(f"{rel}/{INDEX}")
        info = _index(index) if index else None
        if info is None or name in (YOURS, CUSTOM):
            continue
        added = all(str(p).startswith(overlay) for p in profile.providers(rel))
        out.append(SoundTheme(name, rel, added, info.get("Name", name), info.get("Comment", ""),
                              info.get("Inherits", ""), _sounds(profile, rel)))
    return sorted(out, key=lambda t: t.added)


def _find(t: SoundTheme, slot: Slot, variant: str) -> Path | None:
    for n in slot.names:
        p = t.sounds.get(f"{n}-{variant}" if variant else n)
        if p:
            return p
    return None


def options(event: Event, found: list[SoundTheme]) -> list[Option]:
    out = []
    for t in found:
        variants = {""}
        for stem in t.sounds:
            c = classify(stem)
            if c and c[1] and SLOT_OF[c[0]] in event.slots:
                variants.add(c[1])
        for v in sorted(variants, key=lambda v: (v != "", v)):
            first = _find(t, event.slots[0], v)
            files = []
            for slot in event.slots:
                f = _find(t, slot, v) or (first if slot.optional else None)
                if f is None:
                    break
                files.append(f)
            else:
                out.append(Option(event, t, v, tuple(files)))
    return out


def unusable(profile) -> list[str]:
    out = []
    for name in profile.dirs(AREA):
        rel = f"{AREA}/{name}"
        if name in (YOURS, CUSTOM):
            out.append(f"{rel}: {name!r} is taken (themer's \"leave yours\", or GNOME Settings' own alert-sound "
                       "theme); give the folder another name")
            continue
        index = profile.file(f"{rel}/{INDEX}")
        if not index:
            out.append(f"{rel}: no {INDEX}, so it isn't a sound set")
        elif _index(index) is None:
            out.append(f"{rel}/{INDEX}: no [Sound Theme] section")
    return out


def default_of(profile, found: list[SoundTheme]) -> str | None:
    names = [t.name for t in found]
    want = profile.section(AREA).get("default")
    if want in names:
        return want
    own = [t.name for t in found if not t.added]
    return (own or names or [None])[0]


def pick_of(profile, found: list[SoundTheme]) -> str | None:
    want = profile.chosen.get(AREA)
    return want if want == YOURS or want in [t.name for t in found] else default_of(profile, found)


def event_default(profile, found, event: Event, opts: list[Option] | None = None) -> str | None:
    opts = options(event, found) if opts is None else opts
    values = [o.value for o in opts]
    want = profile.section(AREA).get(event.key)
    if want in values:
        return want
    base = default_of(profile, found)
    own = [o.value for o in opts if o.theme.name == base]
    return (own or values or [None])[0]


def event_pick(profile, found, event: Event, opts: list[Option] | None = None) -> str | None:
    opts = options(event, found) if opts is None else opts
    want = profile.chosen.get(f"{AREA}/{event.key}")
    return want if want in [o.value for o in opts] else event_default(profile, found, event, opts)


def theme_dir_name(profile) -> str:
    return f"themer-{profile.id}"


class Sounds(Module):
    name = AREA
    title = "Sounds"
    summary = "The sound for each event (alerts, notifications, the volume …), from the profile's sound sets"
    triggers = (AREA,)

    def group_titles(self, profile, paths):
        out = {f"event:{e.key}": f"{e.title} · {e.when} · Space picks one" for e in EVENTS}
        out.update({SETS: "Everything else · the set for the other sounds, and each event's default · "
                          "Space picks one",
                    ADDED: "Added by you · in your overlay", MINE: "Or keep your own"})
        return out

    def items(self, profile, paths):
        found = themes(profile, paths)
        if not found:
            return []
        out = []
        for e in EVENTS:
            for o in options(e, found):
                where = paths.show(profile.file(o.theme.rel)) + "/" if o.theme.added else f"{o.theme.rel}/"
                files = " · ".join(f"{s.label + ': ' if s.label else ''}{os.path.basename(f)}"
                                   for s, f in zip(e.slots, o.files))
                out.append(Item(o.key, o.title, o.theme.comment or f"From {o.theme.title}",
                                f"{where} {files}", group=f"event:{e.key}", pick=o.value,
                                pick_group=f"{AREA}/{e.key}", preview=tuple(dict.fromkeys(map(str, o.files)))))
        default = default_of(profile, found)
        for t in found:
            n = len(t.sounds)
            where = paths.show(profile.file(t.rel)) if t.added else f"{t.rel}/"
            desc = t.comment or "A sound set" + (f"; the rest from {t.inherits}" if t.inherits else "")
            out.append(Item(t.key, t.title, desc,
                            f"{where} ({n} sound{'s' if n != 1 else ''})"
                            + (" · the profile's default" if t.name == default else ""),
                            group=ADDED if t.added else SETS, pick=t.name,
                            preview=tuple(str(t.sounds[n]) for n in SAMPLE if n in t.sounds)))
        out.append(Item(f"{AREA}/{YOURS}", "Leave the sounds as you have them",
                        "themer doesn't set the sound theme, so an alert sound you chose in Settings stays",
                        "", group=MINE, pick=YOURS))
        return out

    def picks(self, profile, paths):
        found = themes(profile, paths)
        if not found:
            return {}
        base = pick_of(profile, found)
        out = {AREA: (base, default_of(profile, found))}
        for e in EVENTS:
            opts = options(e, found)
            if opts:
                pick = None if base == YOURS else event_pick(profile, found, e, opts)
                out[f"{AREA}/{e.key}"] = (pick, event_default(profile, found, e, opts))
        return out

    def running(self, dconf, group):
        if group != AREA:
            return None
        text = dconf.effective(NAME_KEY)
        try:
            return gv.parse(text).get_string() if text else ""
        except Exception:
            return None

    def plan(self, pc):
        profile = pc.profile
        found = themes(profile, pc.paths)
        if not found:
            bad = unusable(profile)
            pc.notice("The profile has a [sounds] section but no sound sets (sounds/<Name>/index.theme)"
                      + (f": {bad[0]}" if bad else "."))
            return []
        for group, now in [(AREA, pick_of(profile, found))] + [
                (f"{AREA}/{e.key}", event_pick(profile, found, e)) for e in EVENTS]:
            want = profile.chosen.get(group)
            if want and want != now:
                pc.notice(f"The sound you picked for {group}, {want}, isn't in the profile any more: "
                          f"using {now} (`themer pick {group}` to choose another).")
        base_name = pick_of(profile, found)
        if base_name == YOURS:
            return []
        base = next(t for t in found if t.name == base_name)
        dest = pc.paths.sounds / theme_dir_name(profile)
        ops, taken = [], set()
        for e in EVENTS:
            opts = options(e, found)
            value = event_pick(profile, found, e, opts)
            o = next((o for o in opts if o.value == value), None)
            if o is None:
                continue
            for slot, f in zip(e.slots, o.files):
                for n in slot.names:
                    taken.add(n)
                    ops += tag([LinkOp(f, dest / OUT_DIR / f"{n}{f.suffix}")], o.key)
        rest = [LinkOp(f, dest / OUT_DIR / f"{stem}{f.suffix}") for stem, f in base.sounds.items()
                if classify(stem) is None and stem not in taken]
        text = (f"[Sound Theme]\nName={profile.name}\nComment=Made by themer from {profile.name}'s sound sets\n"
                f"Inherits=freedesktop\nDirectories={OUT_DIR}\n\n[{OUT_DIR}]\nOutputProfile=stereo\n")
        index = GeneratedOp(dest / INDEX, fingerprint(text), lambda out: out.write_text(text))
        return ops + tag(rest + [index, DconfKeyOp(NAME_KEY, gstr(theme_dir_name(profile)))], base.key)

    def checks(self, pc):
        profile = pc.profile
        out = [Finding(self.name, "warn", "sound set", bad) for bad in unusable(profile)]
        found = themes(profile, pc.paths)
        groups = [(AREA, pick_of(profile, found), [t.name for t in found])]
        for e in EVENTS:
            opts = options(e, found)
            groups.append((f"{AREA}/{e.key}", event_pick(profile, found, e, opts), [o.value for o in opts]))
        for group, now, values in groups:
            want = profile.chosen.get(group)
            if want and want != now:
                out.append(Finding(self.name, "warn", "sounds", f"you picked {want} for {group}, which isn't in "
                                   f"the profile any more; {now} is used", f"themer pick {group}"))
            key = "default" if group == AREA else group.split("/", 1)[1]
            default = profile.section(AREA).get(key)
            if default and default not in values:
                out.append(Finding(self.name, "warn", "sounds", f"[sounds] {key} = {default!r} names no "
                                   f"{'sound set' if group == AREA else 'option'} in {AREA}/"))
        return out
