# Architecture

How themer is put together, seen from above. The steps in detail are in [engine.md](engine.md), and *why* each
part is built this way is in [design-decisions.md](design-decisions.md).

- [The whole picture](#the-whole-picture)
- [Code layout](#code-layout)
- [Desktop areas (modules)](#desktop-areas-modules)
- [Files on disk](#files-on-disk)
- [Safety rails](#safety-rails)

## The whole picture

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    P["The profile"]:::src --> R(["Read and merge"]):::eng
    Y["Your choices"]:::you --> R
    R --> W(["List what should<br/>be in place"]):::eng --> X(["Change what's<br/>different"]):::eng --> D["Your desktop"]:::desk
    L[("The record:<br/>what themer did, and<br/>what was there before")]:::rec <--> X
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef rec fill:#fde68a,stroke:#b45309,color:#451a03
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
```

| step | what happens | in the code |
|---|---|---|
| **Read and merge** | the profile, the profiles it builds on and your overlay become one. What you switched off is taken out here | `manifest/` |
| **List what should be in place** | each area (Icons, Fonts, Apps …) says which changes it wants, and the planner makes one list of them | `modules/`, `engine/planner.py` |
| **Change what's different** | the executor compares that list with the record and applies, updates or undoes | `engine/executor.py`, `ops/` |
| **The record** | the ledger (everything themer owns), the journal (the one change being made right now) and the backups (files that were moved aside) | `state/` |

`themer remove` starts at the record and never reads the profile.
Each step in detail: [engine.md](engine.md).

Three ideas carry the design:

1. **Modules describe, operations act.** A module reads the profile and returns
   *operations*. It never touches the desktop. Each operation kind knows how to
   apply, check and undo itself.
2. **The ledger is the truth.** Every operation that runs is stored with what was
   there before. Undo needs only that entry, so `remove` works after the profile
   folder is gone.
3. **One diff rule.** The planner's wanted ops are compared with the ledger by id.
   Re-applying, switching profiles, editing a profile and switching a part off are
   all the same comparison.

## Code layout

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    A["What you run<br/>commands, themer ui,<br/>doctor"]:::c1 --> B["The engine<br/>plans, changes,<br/>undoes"]:::c2 --> C["The areas<br/>icons, fonts,<br/>apps …"]:::c3 --> D["Building blocks<br/>files, settings,<br/>records"]:::c4
    D ~~~ pad[" "]:::pad
    classDef c1 fill:#cffafe,stroke:#0e7490,color:#083344
    classDef c2 fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef c3 fill:#67e8f9,stroke:#0e7490,color:#083344
    classDef c4 fill:#22d3ee,stroke:#155e75,color:#083344
    classDef pad fill:none,stroke:none,color:transparent
```

Each layer uses the ones to its right and never the ones to its left:

| layer | packages, from the top down |
|---|---|
| **What you run** | `cli`, then `commands`, then `doctor` and `ui` |
| **The engine** | `engine` and `inspect` |
| **The areas** | `modules` |
| **Building blocks** | `ops`, then `platform`, `state`, `manifest` and `sources`, then `core` |

So `ops` never imports `modules` (undo can't depend on a module), and `modules`
never import `engine` (they can't run anything themselves). `tests/unit/test_layers.py`
fails the build if an import goes the wrong way.

```
themer/
  cli.py          argument parsing; turns any profile reference into a folder first
  commands/       one file per sub-command; locate.py finds a profile wherever it is
  core/           XDG paths, errors, console output, filesystem and process helpers
  state/          ledger, journal, backups, lock; extensions.py (failed extensions,
                  the note left while switching some on)
  platform/       talking to the desktop: dconf, GVariant compare, GNOME Shell over
                  D-Bus, sessions, {placeholder} resolvers
  manifest/       theme.toml schema, profile discovery, layers and merging,
                  overlay.toml reader/writer, tables.py (changing one table of a TOML
                  file), toggles (switching parts off)
  sources/        hash-checked downloads, archives, extensions.gnome.org, git,
                  build steps, the content-addressed store
  ops/            the operation kinds: link, copy, block, keyfile, json, dconf-*,
                  generated, run; inplace.py (putting a finished copy in place),
                  initext.py (changing one line of an INI file)
  modules/        one file per desktop area; each turns a profile into ops and
                  describes its items. choices.py: the extension conflicts you decide
  engine/         planner, executor, effects; waiting.py (what waits for the login),
                  stale.py (extensions whose files vanished)
  inspect/        catalog (areas → items, your switches applied) and the view behind
                  `themer show` and `themer ui`
  ui/             `themer ui`: state.py (keys, cursor, unsaved switches), render.py,
                  app.py (the curses loop)
  doctor/         health checks built on op checks and module checks
```

## Desktop areas (modules)

| module | profile input | what it produces |
|---|---|---|
| `extensions` | `[[extension]]`, `extensions/<uuid>/`, `extensions.d/` | installs (store + link) or reuses your copy, enables via list items, keeps conflicting ones off, writes settings |
| `shortcuts` | the `schemas/` of the extensions it ships; overlay `[shortcuts]` | a dconf write per shortcut that isn't as it comes; an empty list for one that's off |
| `widgets` | `[[widget]]`; overlay `[cities]` | `false` for a widget that's off; the list of cities |
| `shell` | `shell/<Name>/` | a `~/.themes/<Name>` link per theme; User Themes' name set to the pick |
| `icons` | `[[icons.pack]]`, `icons/packs/`, `icons/cursors/`, `icons/overrides/`, `icons/aliases.txt`; overlay `[order]`, `[prefer]` | packs built into the store; one generated theme of links to each icon's winner; `icon-theme`; the picked pointer and `cursor-theme` |
| `fonts` | `[[font]]`, `fonts/`, `[fonts]`, `fontconfig/` | font files linked into `~/.local/share/fonts/themer/`, named after the font and its version ([why](design-decisions.md#a-font-stays-put-when-the-profile-changes)); each role's font, size and smoothing as dconf keys; `61-themer-fonts.conf`, one `62-themer-fallback-NN-*.conf` per fallback, the profile's rules as `60-themer-*.conf` |
| `dconf` | `dconf/*.ini`, `dconf/*.toml`, `[settings]`, `[dconf]` | one op per key, list item or dict entry; `{placeholders}` filled in at plan time |
| `env` | `env/*.conf`, `[env]` | `~/.config/environment.d/60-themer-*.conf` |
| `home` | `home/**` | each file linked to the same path under `$HOME` |
| `launchers` | `launchers/`, `[launchers]` | launchers linked into `~/.local/share/applications` and `~/.config/autostart`; marked copies of system launchers to hide one or fix its icon; `favorite-apps` |
| `wallpaper` | `wallpapers/`, `[wallpaper]`; overlay `[choose] wallpaper` | the pick's `picture-uri`, `picture-uri-dark`, `picture-options`; `gnome-background-properties/themer-<id>.xml` for GNOME Settings |
| `sounds` | `sounds/<Name>/`, `[sounds]`; overlay `[choose]` | one built theme `~/.local/share/sounds/themer-<id>/` from each event's pick; `theme-name` |
| `apps` | `gtk-3.0/`, `gtk-4.0/`, `[gtk]`, `qt/`, `[flatpak]`, `apps/<name>/` | `gtk.css` (link, or an inlined block), `settings.ini` keys, `gtk-theme`; Flatpak overrides; per app: settings, `environment.d`, `config/` linked or copied into its sandbox, `home/` linked, its script; the snap check |
| `scripts` | `scripts/<name>/` | a `run` op, with consent |
| `requires` | `[requires]` | checks only: GTK/icon/cursor themes, commands, fonts, GNOME version; `settings` the look depends on |

What each area offers you is in [areas.md](areas.md). How to write each part is
in [profile-format.md](profile-format.md).

## Files on disk

```
~/.config/themer/
  config.toml                      profile search path, modules off for every profile
  overlay/<profile>/               your layer: overlay.toml + any profile sub-folder

~/.local/share/themer/
  engine/                          the installed engine (survives deleting the clone)
  profiles/<id>/                   profiles fetched from archives and git, and `themer new`'s
  store/<kind>/<name>/<key>/       unpacked and built sources; key = hash of the recipe
  generated/<profile>/             the combined icon theme, folders of links, launcher copies

~/.local/state/themer/
  ledger.json                      what themer owns (atomic writes)
  journal.json                     the operation in flight (crash recovery)
  backups/<id>/                    anything moved aside, with origin.json saying where from
  lock                             one themer at a time (flock)
  uninstall.sh                     removal without the themer command
  imported.json                    where fetched profiles came from
  extension-failures.json          extensions switched off after they failed to start
  login-unit.json                  the folders made for the login step, while one waits

~/.cache/themer/downloads/<sha256>  verified downloads
```

Everything is derived from `HOME` and the XDG variables at start-up
(`themer/core/paths.py`), so a sandbox only has to point them elsewhere.

## Safety rails

| rail | how |
|---|---|
| one themer at a time | `flock` on `~/.local/state/themer/lock` |
| never as root | refused by `install.sh` and themer: it changes your own desktop |
| effects stay in our session | process signals only reach processes in themer's D-Bus session; `effects=False` in tests |
| downloads | sha256-checked; archives unpacked with path-traversal protection |
| code | scripts and git-built extensions are shown, confirmed and hashed |
| complete removal | the sandbox checks `dconf dump /` and the file tree are byte-identical after removal |
| the real desktop | after a sandbox run, `run.sh` checks no key or file themer could own changed on the real one |

Each of these has its reason in [design-decisions.md](design-decisions.md#undo-and-safety).
