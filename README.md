# linux-themer

Theme a GNOME desktop from one folder, and take it all back off again.

A **profile** is a folder that holds everything a look needs: GNOME Shell CSS,
GTK 3/4 CSS, icon packs, cursors, fonts, shell extensions and their settings,
and per-app tweaks. `themer apply <profile>` puts it in place, mostly as
symlinks into the folder, so edits show up live. `themer remove` undoes every
change and restores whatever was there before, even after the profile folder
has been deleted.

```console
$ git clone https://github.com/mrhello291/linux-themer && cd linux-themer
$ ./install.sh
$ themer apply graphite --dry-run     # see what would change
$ themer apply graphite
$ themer ui                           # browse every part, switch parts off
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
- **Every extension on the machine, in one list.** `themer ui` / `themer show
  extensions` show the profile's extensions, everything else installed (left
  exactly as you have it), and known incompatibilities (a clash the profile
  declares, one not made for your GNOME, one that failed). Add any installed
  extension to your profile with Space or `themer enable extensions/<uuid>`.
- **Conflicts are yours to decide, once.** If the profile brings another version
  of an extension you already have, or would switch off one you're running
  (Ubuntu Dock), themer asks before applying, recommends an answer and says
  why, and remembers it (`themer resolve`). Your copy is kept and comes back
  on remove.
- **Checks what it switches on.** With GNOME running, apply asks the shell how
  each extension it just switched on is doing: one that fails to start, or
  breaks one you were running, is named with GNOME's error, and you choose
  which one stays. It says exactly which changes wait for a logout, and which
  of the profile's settings an installed version would ignore.
- **Icon packs that combine.** Packs are built from upstream sources with
  declarative steps (no third-party install scripts are run). The profile's own
  icons sit on top in a generated theme, and the packs fall back in order.
- **See and choose every part.** `themer ui` lists each area (extensions,
  icons, fonts, settings, scripts …) and each item in it, with a short
  description, everything it changes, and whether that's still in place.
  Switch any item or area off and the next apply undoes exactly what it did.
- **Your own layer.** Put extra extensions, icons, CSS or settings in
  `~/.config/themer/overlay/<profile>/`. They win over the profile and survive
  `git pull`.
- **Clean when the clone disappears.** The engine is installed outside the
  clone. `themer watch enable` even removes the theme automatically if its
  folder is deleted.

## Commands

| command | what it does |
|---|---|
| `themer apply [profile]` | apply a profile, switch to it, or refresh the current one (`--dry-run`, `--allow-hooks`, `--offline`) |
| `themer remove` | undo everything the applied profile changed |
| `themer status` | what's applied, and a quick health count |
| `themer ui [profile]` | browse a profile's areas and items full-screen, switch them off and on, apply |
| `themer show [area \| item]` | the same as text (`--json`) |
| `themer disable\|enable <key>…` | switch items or whole areas off / back on, or add an installed extension (`--apply`) |
| `themer resolve [uuid choice]` | the extension conflicts to decide: two versions, a clash that's running (`--forget`, `--apply`) |
| `themer doctor` | a full health report (`--fix`, `--json`, `--online` for extension updates) |
| `themer list` | profiles themer can find |
| `themer new <id>` | start a new profile from a template |
| `themer add <git-url \| folder>` | get a profile from git, or add a folder of profiles |
| `themer path list\|add\|remove` | the folders themer searches for profiles |
| `themer reclaim [ids]` | hand settings you changed back to the profile |
| `themer lock [profile]` | pin download hashes and extension versions in `themer.lock` |
| `themer update [uuids]` | move extensions to their newest releases, then re-apply |
| `themer watch enable\|disable` | remove the theme automatically if its folder is deleted |
| `themer self-uninstall [--purge]` | remove the profile, then themer itself |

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
- [Profile format](docs/profile-format.md): writing a profile
- [Architecture](docs/architecture.md): how it works inside
- [Testing](docs/testing.md): unit tests and the sandbox that runs a real headless GNOME Shell
- [Roadmap](docs/roadmap.md)

## License

GPL-3.0-or-later. Third-party assets a profile downloads keep their own
licenses.
