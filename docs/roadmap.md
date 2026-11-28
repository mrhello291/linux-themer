# Roadmap

Status of the build. Updated as work lands, and revised when building
something showed the plan was wrong.

## v0.1: the engine and one real profile ✓

- [x] Core: XDG paths, console output, filesystem helpers, process runner
- [x] State: ledger, journal, backups, lock
- [x] Ops: link, copy, block, keyfile, json, generated, run
- [x] Ops: dconf key / list item / dict item, with GVariant-aware compare
- [x] Manifest: theme.toml schema, profile discovery, extends + overlay layers
- [x] Engine: planner, executor (recover → release → undo → apply), effects
- [x] CLI: apply, remove, status, doctor, list, new, add, path, reclaim, lock, update, watch, self-uninstall
- [x] Modules: requires, extensions, shell, gtk, icons (+ cursor), fonts, fontconfig, dconf, env, home, desktop entries, flatpak, wallpaper, hooks
- [x] Sources: hash-checked downloads, safe unpacking, store, extensions.gnome.org, git, declarative build steps
- [x] Doctor: ledger checks, drift, live extension state over D-Bus, requirements, GNOME upgrades, snaps, `--online` updates
- [x] install.sh, self-uninstall, deleted-folder watcher
- [x] Profile graphite (ported from pc-theme)
- [x] Sandbox: isolated HOME + D-Bus + headless GNOME Shell, byte-identical removal, real-desktop guard

## Learned while building (changes to the original plan)

- **Effects must be opt-in for tests.** A unit test's frames effect reached the
  real desktop's `mutter-x11-frames` through the shared session bus. Mutter
  respawned it (SIGINT), but now contexts carry `effects=False` in tests, and
  every helper command gets HOME/XDG from themer's Paths, not the parent
  environment.
- **Schema defaults, not `gsettings get`.** `gsettings get` returns the current
  value once a key is set, so emptied lists were left behind as `@as []`.
  Defaults are now read from the schema itself (extension schemas included).
- **No unrecorded side files.** `update-desktop-database` wrote a
  `mimeinfo.cache` nobody owned; it isn't needed and was dropped. The watcher
  now records the folders it creates.
- **Reclaim keeps the original baseline.** Otherwise removal restored the
  user's interim value instead of the pre-themer one.
- **"Requires" can be wrong about what's system-wide.** Bibata looked like an
  apt package but lived in `~/.icons`. The sandbox's fresh HOME caught it, and
  the profile now ships it.
- **Extension stylesheets outrank the theme**, even its `!important` rules.
  Blur My Shell painted Graphite's toggles with the system accent, which on
  Ubuntu is a Yaru colour (slate → sage) that no setting can make Graphite's.
  Only another extension stylesheet can win, so the profile ships one
  (`graphite-overrides`). It's tested by resolving the widgets under several
  accents, which needs no reference colours.

## Next

- Port the live desktop from pc-theme to themer (uninstall pc-theme's links,
  `themer apply graphite`), and decide which personal extensions go in an overlay
- A doctor check for extension stylesheets that override the theme's accent
  (generalise `dev/check-accent.sh`: any profile, any enabled extension)
- Templated colours (one accent variable across shell/GTK CSS)
- GUI on top of `doctor --json`
- Root modules (GDM, Plymouth) behind an explicit opt-in
- Layered dconf database (theme values as defaults instead of writes)
- A second profile, to prove sharing a `base` profile in practice
