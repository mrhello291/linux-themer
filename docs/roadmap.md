# Roadmap

Status of the build. Updated as work lands, and revised when building
something teaches us the plan was wrong.

## v0.1: the engine and one real profile

- [ ] Core: XDG paths, console output, filesystem helpers, process runner
- [ ] State: ledger, journal, backups, lock
- [ ] Ops: link, copy, block
- [ ] Ops: keyfile, json
- [ ] Ops: dconf key / list item / dict item (+ GVariant-aware compare)
- [ ] Manifest: theme.toml, profile discovery, extends + overlay layers
- [ ] Engine: planner + executor + effects
- [ ] CLI: apply, remove, status
- [ ] Modules: requires, shell, gtk, env, fontconfig, dconf, home
- [ ] Sources: hash-checked downloads, archives, store, `themer lock`
- [ ] Modules: extensions (local, extensions.gnome.org, git, system)
- [ ] Modules: icons (packs + build steps + combined theme + cursors)
- [ ] Modules: fonts
- [ ] Modules: desktop entries, flatpak, wallpaper, hooks
- [ ] Doctor (+ `--fix`, `--json`)
- [ ] install.sh, `self-uninstall`, deleted-profile watcher
- [ ] Profile: graphite (from pc-theme)
- [ ] Sandbox: isolated apply → headless shell screenshot → remove → identical state

## Later

- GUI on top of `doctor --json`
- Templated colours (variables in CSS)
- Root modules (GDM, Plymouth) behind an explicit opt-in
- Layered dconf database (theme values as defaults instead of writes)
