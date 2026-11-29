# Architecture

linux-themer applies a **profile**: a folder that holds everything a desktop
look needs, from shell CSS, GTK CSS, icons, fonts and extensions to their
settings and per-app tweaks. It can remove that profile again without leaving
anything behind. This document is the design. `docs/roadmap.md` tracks what's
built.

## Principles

1. **Nothing changes without a record.** Every change is an *operation*.
   Before an operation runs, the engine writes its intent to a journal. After
   it runs, the engine stores the result in the ledger. Removing a profile
   replays the ledger backwards and never reads the profile folder, so removal
   still works after that folder is deleted.
2. **The user always wins.** If a setting or managed file no longer matches
   what we wrote, the user (or an app) changed it. That entry is *released*:
   it's dropped from the ledger, left alone on removal, and skipped by later
   applies until the user reclaims it (`themer reclaim`).
3. **Folder layout over configuration.** A profile is mostly files in
   well-known sub-folders (`shell/`, `gtk-4.0/`, `extensions/`, `dconf/`,
   `home/` …). `theme.toml` holds metadata plus anything that has to come from
   outside the folder: downloads, extensions from extensions.gnome.org, and
   requirements.
4. **Layers.** A profile can `extend` other profiles, and the user can put an
   **overlay** in `~/.config/themer/overlay/<profile>/` with the same layout.
   Later layers win file by file, so the user's own extensions, icons, CSS
   and settings survive a `git pull` of the theme.
5. **Every part can be seen and switched off.** Each module describes its
   area as *items* (an extension, an icon pack, a settings file) with a
   description, and tags every op with the item it belongs to. Switching an
   item off is a manifest edit made before planning, never a special case in
   the executor: the planner simply doesn't want it any more, so the usual
   undo takes it away.
6. **Six operations, many modules.** Modules (shell, apps, icons …) know
   *what* a desktop needs. They only emit operations, and the operations know
   *how* to apply, check and undo themselves. Undo needs only the ledger
   entry, never the module or the manifest.

## Code layout

```
themer/
  cli.py              argument parsing → commands/
  commands/           one file per sub-command (apply, remove, status, doctor …);
                      locate.py: a profile named by a folder, a folder of profiles,
                      an archive or a URL becomes a folder before any command runs
  core/               paths (XDG), errors, console output, filesystem and process helpers
  state/              ledger (what we own), journal (crash safety), backups, lock,
                      extensions.py (extensions that failed; the note left while
                      switching some on, to spot a shell crash)
  ops/                the operations: link, copy, block, keyfile, json, dconf*, run
  platform/           talking to the desktop: dconf backend, GVariant compare,
                      GNOME Shell (version, D-Bus), sessions, placeholder resolvers
  manifest/           theme.toml model, profile discovery, layers + merging
  sources/            downloads (hash-checked cache), archives, extensions.gnome.org,
                      git, the content-addressed store
  modules/            one file per desktop area; each turns a manifest into ops,
                      and describes its items. choices.py: the extension conflicts
                      a person decides (two versions, a running clash), their
                      recommendations, and the settings a version doesn't have
  engine/             planner (wanted vs owned → steps), executor (journal, ledger,
                      effects such as fc-cache and shell reload), health.py (what the
                      running shell says about extensions before and after an apply),
                      stale.py (extensions whose files went away under a running shell),
                      leaving.py (font files kept until logout: the shell never reloads fonts)
  inspect/            catalog (areas → items, the user's switches applied) and the
                      view behind `themer show` / `themer ui` (per item: its changes
                      and their live state)
  ui/                 `themer ui`: state.py (keys, cursor, unsaved switches),
                      render.py (draws on any screen), app.py (the curses loop)
  doctor/             health checks built on ops.check + module checks
profiles/graphite/    the first profile
tests/unit/           fast tests, fake HOME + in-memory dconf
tests/sandbox/        full runs in an isolated HOME + D-Bus session + headless gnome-shell
```

Dependencies only go one way, down these layers (enforced by
`tests/unit/test_layers.py`):

```
cli
commands
doctor · ui
engine · inspect
modules
ops
platform · state · manifest · sources
core
```
`ops` never imports `modules`, and `modules` never change anything themselves:
they read the profile and emit ops.

## Operations

| kind | what it does | undo |
|---|---|---|
| `link` | symlink `dest → src`; anything already at `dest` is moved to backups first | remove the link only if it still points at `src`, then restore the backup and remove folders we created if they're empty |
| `copy` | copy a file or folder (for consumers that can't follow symlinks) | delete only if the content hash still matches, then restore the backup |
| `block` | a marked region inside a shared text file | remove the region; delete the file if we created it and it's now empty |
| `keyfile` | set one key, or add one item to a string list, in an INI/keyfile (comments kept) | restore the original value, if the live value is still ours |
| `json` | set one key path in a JSON file | same as `keyfile` |
| `dconf-key` | write one dconf key | restore the original value (or reset), if the live value is still ours |
| `dconf-list` | add/remove one item in a dconf string list | flip it back, if it's still in the state we left it |
| `dconf-dict` | set one entry in a dconf dictionary (e.g. Blur My Shell pipelines) | restore or delete that entry |
| `generated` | a folder or file the engine builds (combined icon theme, merged CSS, launcher copies) | delete it; it lives only in themer's data folder or carries our marker |
| `run` | a profile's script (code: always shown and confirmed); its check script, if any, tells whether it's still in place | its remove script (none: can't be undone, and shown so) |

An operation has an **id**: what it owns, e.g. `link:~/.config/gtk-4.0/gtk.css`.
It also has a **spec**: what it wants. The planner compares wanted ops against
ledger entries by id:

- same id, same spec → keep (it's still re-checked)
- same id, different spec → update, keeping the *original* value from the
  first time we touched it
- in the ledger, not wanted → undo
- wanted, not in the ledger → apply

That one rule covers re-applying, switching profiles and upgrading a theme.

## Items and switches

```
theme.toml + folders ──► modules.items() ──► catalog: areas → items (key, description, switches)
                                                   │
overlay.toml [disable] keys ─────────────────────► restrict(profile)   (manifest/toggles.py)
                                                   │
                                     planner ◄─────┘   ops tagged with their item key
                                        │
                     executor ──► ledger entries remember their item ──► view: per item,
                                                                          its changes + live checks
```

Some areas use one of several items instead of switching each (the shell
theme: GNOME loads one). Their items carry `pick`, the module says which is
picked (`picked()`: the overlay's `[choose]` entry, else `pick_default()`),
and the view and `themer ui` draw them as `(•)`/`( )`. Planning simply reads
the pick; nothing is restricted.

A switch is one of five kinds, all generic: drop an array entry
(`[[extension]]` with that uuid), drop a value from a list, drop a key or
section, hide a file or folder in every layer, turn a module off. A module
says which switches make up each item (an extension = its `[[extension]]`
entry + its `extensions/<uuid>/` folder + its `extensions.d/` files), and
`manifest/toggles.py` applies them without knowing what they mean. A
`[disable]` key that matches nothing any more (the profile changed) is
ignored when planning and reported by `themer show`.

The ledger's item label is only a label: ops are still matched by id and
spec, so relabelling never re-applies anything.

## Checks (statuses)

`ok` · `missing` (our thing is gone) · `dangling` (link target gone) ·
`replaced` (a real file where our link was) · `foreign` (someone else's
link) · `modified` (copy/block content changed) · `released` (the user
changed a value) · `stale` (generated output is older than its inputs) ·
`unknown`.

## Desktop areas (modules)

In planning order: extensions come before dconf, because settings need the extension's schema installed. Icons come before launchers, which need the icon names. Scripts run last. `themer show` lists them in another order (`AREAS` in `themer/modules/__init__.py`), with Apps after Shell, and Wallpaper and Sounds after Fonts.

| module | profile input | output |
|---|---|---|
| `shell` | `shell/<Name>/` | a `~/.themes/<Name>` link per theme, user-theme name (the pick), user-theme enabled |
| `icons` | `[[icons.pack]]`, `icons/packs/`, `icons/cursors/`, `icons/overrides/`, `icons/aliases.txt`; the overlay's `[order]`, `[prefer]` | packs built into the store (the picked variant) and linked; themer decides every icon (the first that has it wins, exceptions on top) and generates one theme of links to the winners, a folder per pack with its folder settings, then the packs' fallbacks; `icon-theme`; the picked pointer linked, `cursor-theme` |
| `fonts` | `[[font]]`, `fonts/`, `[fonts]`, `fontconfig/*.conf`; the overlay's `[choose] "fonts/…"`, `[order] fonts` | font files linked into `~/.local/share/fonts/themer-<profile>`, `fc-cache`; each role's pick (interface, documents, monospace, window titles), the text size and smoothing as dconf keys (`font-rendering` manual with hinting); `61-themer-fonts.conf` (sans-serif, system-ui, monospace mean the picked fonts), one `62-themer-fallback-NN-*.conf` per fallback in order, the profile's own rules as `60-themer-*.conf` |
| `extensions` | `[[extension]]`, `extensions/<uuid>/`, `extensions.d/<uuid>.ini` | install (store + link) or reuse the user's own copy, enable via a list item, conflicting extensions disabled, settings |
| `dconf` | `dconf/*.ini`, `dconf/*.toml`, `[settings]` | per-key / list-item / dict-item ops; `{placeholders}` filled in at plan time; each file's keys listed with what they do (the comment above a key, else the schema's summary) |
| `env` | `env/*.conf` | `~/.config/environment.d/60-themer-*.conf` (takes effect after logging out) |
| `home` | `home/**` | mirrors `$HOME`: each file linked to the same path (an app's config is better in `apps/<name>/config/`) |
| `launchers` | `launchers/*.desktop`, `launchers/autostart/`, `[launchers]` | the profile's launchers linked into `~/.local/share/applications` (a copy when `{profile}` is filled in), autostart ones into `~/.config/autostart`; hidden ones and ones with a hard-coded image get a marked copy of the system launcher (`NoDisplay=true`, the theme's `Icon=`) or a key edit of the user's own; `favorite-apps` for the dock |
| `wallpaper` | `wallpapers/<picture>`, `wallpapers/<Name>/` (+ `wallpaper.toml`), `[wallpaper]`; the overlay's `[choose] wallpaper` | the pick's pictures where they are: `picture-uri`, `picture-uri-dark`, `picture-options` (`primary-color` when it has one), nothing for "yours"; `~/.local/share/gnome-background-properties/themer-<id>.xml` so GNOME Settings offers them |
| `sounds` | `sounds/<Name>/` (sound sets, laid out as freedesktop sound themes), `[sounds]`; the overlay's `[choose] sounds` and `"sounds/<event>"` | `~/.local/share/sounds/themer-<id>/`: a link per name of each event to its pick, the rest of the everything-else set, a generated `index.theme`; `theme-name`; nothing for "yours" |
| `apps` | `gtk-3.0/`, `gtk-4.0/`, `[gtk]` (`gtk.py`); `qt/`; `[flatpak]` (`flatpak.py`); `apps/<name>/` | GTK: `gtk.css` link (or an inlined block if the user has their own), other assets linked, `settings.ini` keys, and `gtk-theme` from `gtk-3.0/settings.ini`'s `gtk-theme-name`. Flatpak: `~/.local/share/flatpak/overrides/global`, read-only access to the theme folders so symlinks resolve inside the sandbox. App folders (`qt/`, `apps/<name>/`): settings, an environment.d file, `config/` files linked (installed with the system) or copied (into a Flatpak's `~/.var/app/<id>/` or a snap's `~/snap/<name>/current/`), then the app's script; an app that isn't installed is skipped. The snap row is a check (`Module.status`), with no ops |
| `scripts` | `scripts/<name>/apply`, `remove`, `check` | `run` op, needs `--allow-scripts` or a confirmation |
| `requires` | `[requires]` | checks only: GTK/icon/cursor themes, commands, fonts, GNOME version (runs last, so it knows what the icons module builds); `settings` the look depends on, kept in the ledger's profile info so apply, status and doctor can explain a changed one |

What reaches snap apps is the Apps area's snap check (and `doctor` reports its warnings). Root-level changes (GDM,
patching app bundles under `/usr`) are out of scope for v1.

## Files on disk

```
~/.config/themer/config.toml            profile search path, options
~/.config/themer/overlay/<profile>/     the user's own layer (overlay.toml: [disable] switched-off items,
                                        [add] extensions, [resolve] answers, [choose] picks)
~/.local/share/themer/engine/           installed engine (survives deleting the clone)
~/.local/share/themer/store/            downloads unpacked, by kind/name/hash
~/.local/share/themer/generated/        combined icon themes, merged CSS, launcher copies
~/.local/share/themer/profiles/         profiles added from git URLs
~/.local/state/themer/ledger.json       what we own (atomic writes)
~/.local/state/themer/journal.json      in-flight operation (crash recovery)
~/.local/state/themer/backups/          anything we moved out of the way
~/.local/state/themer/leaving-fonts.json  font links kept until logout (+ remove-leaving-fonts.sh,
                                        run once at the next login by ~/.config/autostart/)
~/.cache/themer/downloads/<sha256>      verified download cache
```

## Safety rails

- One themer at a time (`flock` on `~/.local/state/themer/lock`).
- Refuses to run as root.
- Effects that touch processes (restarting `mutter-x11-frames`, `systemctl
  --user`) only affect processes in **our** D-Bus session. A sandboxed run can
  never reach the real desktop.
- `mutter-x11-frames` is restarted with SIGINT: Mutter doesn't respawn it after
  SIGTERM, and X11 windows lose their titlebars.
- Archives are unpacked with path-traversal protection, and every download is
  checked against its sha256.
- Hooks and git-built extensions are code: shown and confirmed, and their
  hash is recorded.
- Removing everything a profile created must leave `dconf dump /` and the
  file tree byte-identical (tested in `tests/sandbox`).
