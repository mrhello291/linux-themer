# linux-themer

Theme a GNOME desktop from one folder, and take it all back off again.

A **profile** is a folder that holds everything a look needs: GNOME Shell CSS,
GTK 3/4 CSS, icon packs, cursors, fonts, wallpapers, sounds, shell extensions
and their settings, and per-app tweaks. `themer apply <profile>` puts it in place, mostly as
symlinks into the folder, so edits show up live. `themer remove` undoes every
change and restores whatever was there before, even after the profile folder
has been deleted.

```console
$ git clone https://github.com/mrhello291/linux-themer && cd linux-themer
$ ./install.sh
$ themer apply graphite --dry-run     # see what would change
$ themer apply graphite
$ themer apply ~/Downloads/look.zip   # or a folder, a git URL … from any folder
$ themer ui                           # switch profiles, browse every part, switch parts off
$ themer doctor                       # is everything healthy?
$ themer remove                       # back to exactly how it was
```

## What it does for you

- **Keeps a ledger.** Every link, copy, setting and list item it changes is
  recorded with what was there before. Removing a profile replays the ledger
  backwards, so your own files and settings come back exactly as they were.
- **You win.** If you change a setting the profile set (in GNOME Settings, say),
  themer notices, stops managing it, and leaves your value alone from then on.
  `themer reclaim` hands it back to the profile.
- **Extensions included.** Profiles list extensions from extensions.gnome.org
  (pinned versions, hash-checked), git, or bundled in the profile. themer
  installs and enables them, applies their settings, and `doctor` asks the
  running shell whether each one is actually working.
- **Your extensions too.** Every installed extension in one list; add yours to
  the profile, decide conflicts once, and get told when one fails or breaks
  another (see [Extensions](#extensions) below).
- **Icon packs that combine.** Packs are built from upstream sources with
  declarative steps (no third-party install scripts are run), or dropped in as
  folders. For each icon the first that has it wins, and themer decides each one
  itself, so GTK, the shell and Qt agree. Reorder packs, take single icons from
  another pack, pick a pack's variant (Dark, Light) and the pointer.
- **Point it at any profile.** `themer apply` (and every command that names a
  profile) takes an id, a folder, a folder of profiles, an archive, or a git or
  download URL, from any folder. Folders are used where they are; archives
  and repositories are copied into themer's own profiles folder.
- **See and choose every part.** `themer ui` lists each area (extensions,
  apps, icons, fonts, settings, scripts …) and each item in it, with a short
  description, everything it changes, and whether that's still in place.
  Switch any item or area off and the next apply undoes exactly what it did.
- **Your own layer.** Put extra extensions, icons, CSS, shell themes, wallpapers or settings
  in `~/.config/themer/overlay/<profile>/`. They win over the profile and
  survive `git pull`.
- **Apps in one place.** GTK 3 and 4, Qt, Flatpak and snap apps, and single
  apps, each in a folder of its own (`apps/<name>/`: settings, config files,
  a script). An app is found however it was installed; a Flatpak's or snap's
  config goes where its sandbox reads it. The snap row says honestly what
  reaches snaps.
- **Several shell themes, one in use.** A profile ships each in its own
  `shell/<Name>/` folder; add yours beside them and `themer pick shell` switches
  between them, live, no logout.
- **Wallpapers and sounds, or yours.** Drop pictures into `wallpapers/` (a
  folder for a light and dark pair) and sound themes into `sounds/`. Pick a
  wallpaper, and a sound for each event from any of the sets (`p` plays it in
  `themer ui`); add your own, or keep what you have with `themer pick wallpaper yours`. The profile's
  wallpapers show up in GNOME Settings too.
- **Clean when the clone disappears.** The engine is installed outside the
  clone. `themer watch enable` even removes the theme automatically if its
  folder is deleted.

## Commands

| command | what it does |
|---|---|
| `themer apply [profile]` | apply a profile, switch to it, or refresh the current one; an id, a folder, an archive or a git or download URL (`--dry-run`, `--allow-scripts`, `--offline`) |
| `themer remove` | undo everything the applied profile changed |
| `themer status` | what's applied, and a quick health count |
| `themer ui [profile]` | switch between profiles, browse a profile's areas and items full-screen, switch them off and on, apply |
| `themer show [area \| item]` | the same as text (`--json`) |
| `themer disable\|enable <key>…` | switch items or whole areas off / back on, or add an installed extension (`--apply`) |
| `themer pick <what> [name]` | the one in use where there are several: `shell`, `cursor`, `icons/<pack>` (a variant), `wallpaper`, `sounds`, `sounds/<event>`, `fonts/<role>`; `yours` leaves yours; lists them without a name (`--apply`) |
| `themer icons which\|prefer\|order` | which pack an icon comes from; take one from another pack; the packs' order (`--apply`) |
| `themer resolve [uuid choice]` | the extension conflicts to decide: two versions, a clash that's running (`--forget`, `--apply`) |
| `themer doctor` | a full health report (`--fix`, `--json`, `--online` for extension updates) |
| `themer list` | profiles themer can find |
| `themer new <id>` | start a new profile from a template |
| `themer add <source>` | get a profile (git URL, archive or its URL) without applying it, or add a folder of profiles |
| `themer path list\|add\|remove` | the folders themer searches for profiles |
| `themer reclaim [ids]` | hand settings you changed back to the profile |
| `themer lock [profile]` | pin download hashes and extension versions in `themer.lock` |
| `themer update [uuids]` | move extensions to their newest releases, then re-apply |
| `themer watch enable\|disable` | remove the theme automatically if its folder is deleted |
| `themer self-uninstall [--purge]` | remove the profile, then themer itself |

## Extensions

Profiles bring their own extensions, but your machine has its own too.
`themer ui` shows them all in one list: the profile's, everything else
installed (left exactly as you have it), and known incompatibilities. Add any
of yours to the profile with Space or `themer enable extensions/<uuid>`.

When the profile and your machine disagree, you decide, once:

```console
$ themer resolve
Dash to Dock  dash-to-dock@micxgx.gmail.com  needs your choice
  Dash to Dock: yours v1 is installed; Graphite brings v110. Yours isn't made for GNOME 50.
    1  mine     use yours (v1)
    2  profile  use Graphite's (v110)  (recommended)

Ubuntu Dock  ubuntu-dock@ubuntu.com  needs your choice
  Ubuntu Dock is on, and Graphite keeps it off. Clashes with Dash to Dock: two docks would show.
    1  off      switch Ubuntu Dock off while Graphite is applied  (recommended)
    2  keep     keep Ubuntu Dock on (both run)
```

`themer apply` asks these before changing anything. Afterwards it asks the
running shell about every extension it switched on: one that fails to start,
or breaks one you were running, is named with GNOME's error, and you choose
which one stays. It also says exactly which changes wait for a logout.

All of it, with examples: [docs/extensions.md](docs/extensions.md).

## Profiles

| profile | description |
|---|---|
| [graphite](profiles/graphite) | Neutral graphite shell and apps on light frosted glass, slate accent (GNOME 50) |

Writing your own: [docs/profile-format.md](docs/profile-format.md).

## Requirements

GNOME Shell (built and tested on Ubuntu 26.04 / GNOME 50), Python 3.11+ and
PyGObject (`python3-gi`, preinstalled on Ubuntu). There's nothing to install
from pip.

## Docs

- [Usage](docs/usage.md): everyday use, what happens when you change things
- [Extensions](docs/extensions.md): adding yours, conflicts you decide, the check after switching on, logouts
- [Profile format](docs/profile-format.md): writing a profile
- [Architecture](docs/architecture.md): how it works inside
- [Testing](docs/testing.md): unit tests and the sandbox that runs a real headless GNOME Shell
- [Roadmap](docs/roadmap.md)

## License

GPL-3.0-or-later. Third-party assets a profile downloads keep their own
licenses.
