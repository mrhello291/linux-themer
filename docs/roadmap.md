# Roadmap

What's built, what's next, and what's deliberately left for later. The reasoning
behind each piece is in [design-decisions.md](design-decisions.md).

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    A["The engine<br/>apply, and take it<br/>all back"]:::done --> B["Every part<br/>seen and<br/>switched"]:::done --> C["Choices<br/>in every area"]:::done --> D["Next:<br/>a faster, simpler<br/>themer"]:::next --> E["Later:<br/>new things"]:::next
    E ~~~~ pad[" "]:::pad
    classDef done fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef next fill:#f1f5f9,stroke:#64748b,stroke-dasharray:4 3,color:#0f172a
    classDef pad fill:none,stroke:none,color:transparent
```

Green is done (v0.1, v0.2 and v0.3 below).

## Done

### v0.1: the engine and one real profile

- Core: XDG paths, console output, filesystem helpers, process runner
- State: ledger, journal, backups, lock
- Operations: link, copy, block, keyfile, json, generated, run, and dconf key / list
  item / dict item with a GVariant-aware compare
- Manifest: `theme.toml` schema, profile discovery, `extends` and overlay layers
- Engine: planner, executor (recover → release → undo → apply), effects
- Commands: apply, remove, status, doctor, list, new, add, path, reclaim, lock,
  update, watch, self-uninstall
- Sources: hash-checked downloads, safe unpacking, the store, extensions.gnome.org,
  git, declarative build steps
- Doctor: ledger checks, drift, live extension state over D-Bus, requirements, GNOME
  upgrades, snaps, `--online` updates
- `install.sh`, `self-uninstall`, the deleted-folder watcher
- Graphite, ported from pc-theme
- The sandbox: isolated HOME + D-Bus + headless GNOME Shell, byte-identical removal,
  the real-desktop guard

### v0.2: see and choose every part

- Items: every module describes its parts and tags its ops; the ledger remembers each
  entry's item
- Switches: `[disable]` in the overlay, applied before planning through generic switch
  kinds ([why](design-decisions.md#switching-off-happens-before-planning))
- `themer show`, `themer enable` / `disable`, and `themer ui`: areas, items, every
  change checked live, apply with a preview
- Builds in the store reused even when the download cache was cleared
- Sandbox phase F drives the real `themer ui` in a pseudo-terminal

### v0.3: areas with choices

| piece | what | proven by |
|---|---|---|
| Extensions | every installed one listed, yours added, conflicts decided once; one that failed to start is named | unit tests, sandbox G, H, I |
| Shell | one folder per theme, the profile's and yours; a pick | sandbox J |
| Apps | one area: every app, sandboxed apps, single apps in `apps/<name>/`; scripts in folders | sandbox K |
| Icons | themer decides every icon; order, exceptions, variants; the pointer as a pick | sandbox L |
| Fonts, Launchers | a pick per role, size, smoothing, every app, fallbacks; launchers of your own, at login, hidden, the dock | sandbox M |
| Wallpaper, Sounds | picks; a sound per event from any set; adding is dropping in | sandbox N |
| Extensions renamed under a running shell | keep running until the login | sandbox O |
| Settings | each key described; settings a look depends on explain themselves | sandbox A |
| Pinned extensions | GNOME's own updater can't replace a pinned release; one it already replaced is put back | unit tests, a headless shell with a real update waiting |
| [Nova](https://github.com/mrhello291/nova) | a second look on top of Graphite, with extensions of its own | a headless shell: every panel, locking, switching off and on |
| A repository per profile | Graphite is the one example that comes along; the rest is fetched, or cloned into `profiles/` | a headless shell: a desktop switched from the old folders to the new ones |
| Profiles from anywhere | one resolver for every command; Profiles in `themer ui` | sandbox P |
| Fonts, extensions, the shell theme | change at the next login, before GNOME starts | sandbox G to J, `login.sh` |

## Next

### Improving themer itself

From a review of the whole code in December 2026. In the order to do them: what helps
most day to day first, what's only easier to read last.

1. **Read the settings once.** themer starts a `dconf read` for every setting it looks up:
   `status` does that 219 times for 67 different settings. Reading them all once gave
   the same output, with `status` down from about 1.5 s to 0.5 s, and `themer ui` would
   reload faster after each save. `apply` needs more care: it has to see its own writes.
2. **Add `themer gc`.** `sources/store.py` mentions it, but it doesn't exist. On one desktop
   254 of the store's 312 MB weren't used by the applied profile. Some of that is used
   again when you switch back, so it should say what it would delete.
3. **Accept short names.** `themer disable blur-my-shell` fails without a hint, because it
   wants `extensions/blur-my-shell@aunetx`. Short names, "did you mean" and Tab completion.
4. **Use one planning path.** `show` and `themer ui` have their own copy of the planner's loop
   (`build` in `inspect/view.py`). It skips the check for two areas that want the same
   setting, so they can look fine when `apply` would refuse.
5. **Keep your choices in one object.** Picks, order, shortcuts and the rest are passed around
   one by one, with about 80 lines of saved and wanted copies in `ui/state.py` alone.
   Each new kind of choice means editing many files.
6. **Share one "save, then apply".** Commands call each other by making up command-line
   arguments, and the copies have drifted: `pick` says a change waits for your next
   login, `resolve` doesn't.
7. **Split the three oversized functions, remove dead code.** `build` in `inspect/view.py`, `key` in
   `ui/state.py` and the details panel in `ui/render.py`. For reading only.

### New things

- **`themer fork <profile> <new-id>`**: copy a profile with the overlay's switches,
  additions and picks written into the copy
- **`themer add app <name>`**: make an app folder
- **Port the live desktop from pc-theme** to themer (uninstall pc-theme's links, `themer apply graphite`),
  and decide which personal extensions go in an overlay
- **A doctor check for extension stylesheets that override the theme's accent**:
  generalise Graphite's `dev/check-accent.sh` to any profile and any enabled extension
- **Templated colours**: one accent variable across shell and GTK CSS
- **A GUI** on top of `doctor --json` and `show --json`
- **Per-key switches** inside a settings file, and reclaiming released items from
  `themer ui`
- **A layered dconf database**: the theme's values as defaults instead of writes
- **Two profiles sharing a `base`**, to prove it in practice (Nova builds on Graphite; no two profiles build on the same one yet)
- **Root modules** (GDM, Plymouth) behind an explicit opt-in, after v1

## Not now

| idea | why |
|---|---|
| picking between an app's variants | no app needs it yet |
| default apps for file types, keyboard shortcuts that start commands | not part of a look |
| a pointer size per pointer | one size setting covers it so far |
| following light/dark automatically between variants | needs a profile-wide variant pick |
| changing the *whole* look at login, not just fonts and extensions | tried, too many complications: [the design and what the trial showed](changes-at-login.md) |
| more, with reasons | [design-decisions.md](design-decisions.md#not-doing-yet) |

## Learned while building

Things that changed the plan. Each has its full entry in the decision log.

| what broke or surprised | now |
|---|---|
| a unit test reached the real desktop's `mutter-x11-frames` | [effects stay in our session](design-decisions.md#effects-stay-in-our-session) |
| `gsettings get` returned the current value, so emptied lists were left behind | [schema defaults](design-decisions.md#schema-defaults-not-gsettings-get) |
| `update-desktop-database` left a file nobody owned | [no side files](design-decisions.md#no-side-files-nobody-recorded) |
| reclaim then remove restored your interim value, not your original | ["before" means before themer](design-decisions.md#before-means-before-themer) |
| Bibata looked system-wide but lived in `~/.icons`; the sandbox's fresh HOME caught it | Graphite ships it |
| switching off as an executor special case | [a manifest edit before planning](design-decisions.md#switching-off-happens-before-planning) |
| an offline view called installed extensions "to undo" | [a view never guesses](design-decisions.md#a-view-never-guesses) |
| Blur My Shell painted Graphite's toggles with Yaru's accent | [extension stylesheets outrank the theme](design-decisions.md#extension-stylesheets-outrank-the-theme) |
| GTK's own lookup broke "first wins" between icon packs | [themer decides every icon](design-decisions.md#themer-decides-every-icon) |
| Graphite's smoothing did nothing on GNOME 47+ | [font settings GNOME ignores](design-decisions.md#font-settings-that-gnome-ignores-on-their-own) |
| browsers and terminals got Noto Sans and DejaVu Sans Mono | ["every app"](design-decisions.md#every-app-and-where-fallbacks-go) |
| an extension renamed by a split broke User Themes until login | [let go of first](design-decisions.md#an-extension-whose-files-vanished-is-let-go-of-first) |
| the shell drew boxes after `remove` deleted its fonts | [fonts wait for the login](design-decisions.md#fonts-and-extensions-wait-for-the-login) |
| a dropped-in extension folder or single picture was ignored | [adding is dropping in](design-decisions.md#adding-is-dropping-in) |
| `screensaver picture-uri` is never read on GNOME 50 | [no lock-screen wallpaper](design-decisions.md#theres-no-lock-screen-wallpaper) |
| light style half-broke Graphite and themer only said "changed by you" | [settings a look depends on](design-decisions.md#settings-a-look-depends-on-warn-they-dont-enforce) |
| an Appearance area would give keys two homes | [an area earns its place](design-decisions.md#an-area-earns-its-place) |
