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
- [x] Modules: requires, extensions, shell, apps (gtk, qt, flatpak, single apps), icons (+ the pointer), fonts (+ fontconfig rules), dconf, env, home, launchers, wallpaper, scripts
- [x] Sources: hash-checked downloads, safe unpacking, store, extensions.gnome.org, git, declarative build steps
- [x] Doctor: ledger checks, drift, live extension state over D-Bus, requirements, GNOME upgrades, snaps, `--online` updates
- [x] install.sh, self-uninstall, deleted-folder watcher
- [x] Profile graphite (ported from pc-theme)
- [x] Sandbox: isolated HOME + D-Bus + headless GNOME Shell, byte-identical removal, real-desktop guard

## v0.2: see and choose every part ✓

- [x] Items: every module describes its parts (key, title, description, source)
      and tags its ops; the ledger remembers each entry's item
- [x] Switches: overlay.toml `[disable]`, applied before planning through five
      generic switch kinds; `themer lock` still pins everything
- [x] `themer show [area | item] [--json]`, `themer enable/disable <key> [--apply]`
- [x] `themer ui`: areas, items, details with every change checked live; Space,
      save, apply-with-preview, all without leaving the terminal
- [x] extensions.d/ takes .toml, matched to its extension by name prefix
- [x] Built downloads in the store are reused even when the download cache was
      cleared (offline re-apply works)
- [x] Sandbox phase F drives the real `themer ui` in a pseudo-terminal;
      `tests/sandbox/shell.sh` for trying things by hand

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
- **Switches belong before the planner, not in the executor.** Turning an item
  off is a manifest edit; the existing "not wanted any more → undo" rule does
  the rest, and removal stays exactly as safe as `themer remove`.
- **A view must not guess.** With a download cache cleared, offline planning
  missed the extensions' install links and the view called them "to undo".
  Builds already in the store are now reused, and an area that couldn't be
  planned fully reports its leftovers as unknown, never as removals.
- **Extension stylesheets outrank the theme**, even its `!important` rules.
  Blur My Shell painted Graphite's toggles with the system accent, which on
  Ubuntu is a Yaru colour (slate → sage) that no setting can make Graphite's.
  Only another extension stylesheet can win, so the profile ships one
  (`graphite-overrides`, now `graphite-bms-accent`). It's tested by resolving
  the widgets under several accents, which needs no reference colours.
- **GNOME Shell never reloads fonts.** mutter and St load fontconfig once per
  login; gsd-xsettings tells GTK and X11 apps when fonts change, but not the
  shell. `themer remove` deleted the profile's font files and the shell kept
  picking them by name and drawing boxes or nothing, until the next login. A
  probe in the sandbox's live shell showed it (the text vanished right after
  remove). Now font files are kept while that shell runs, hidden from new
  programs by a fontconfig `rejectfont` rule, and deleted at the next login
  (`engine/leaving.py`). The rule's globs start with `*`: an absolute one is
  canonicalized by fontconfig and then matches nothing.

## Direction: profiles first, your choices within them

Decided 2026-11-29, weighing it against making themer a bigger GNOME Tweaks,
where every area is a picker over whatever is installed and a profile is just
a saved set of picks.

**A profile is an authored, complete look, and everything it uses lives in
its folder.** Outside the folder themer only makes links to it and writes
settings. Its parts are tuned to each other. In Graphite, Blur My Shell's
pipelines match the shell CSS, `graphite-bms-accent` beats Blur My Shell's accent
colours, and slate is set for the shell, GTK 3 and GTK 4. That's why a profile
can be shared, and removed as one recorded bundle. themer doesn't list or
switch to themes that belong to no profile; Tweaks already does that.

**The person chooses within the profile**, and the choices are kept in the
overlay, so they survive `git pull`:

- switch parts off (`[disable]`, done)
- add their own extensions (`[add]`, done)
- **pick one of the profile's options** where GNOME uses only one: shell theme
  first, then possibly icon theme, cursor and fonts (`[choose]`, next)

People who want more fork the profile: `themer fork <profile> <new-id>` (planned)
copies it and writes the overlay's switches, additions and picks into the copy.

### Shell theme design (v0.3)

A profile can ship several shell themes; exactly one is in use. Every theme is
its own folder under `shell/`, laid out as a standard GNOME theme folder, with
no special case for the first one:

    shell/
      Graphite/
        gnome-shell/gnome-shell.css  (+ assets)
      Graphite-Solid/
        gnome-shell/gnome-shell.css

- **Applying is one link and one setting:** `~/.themes/<Name>` → the profile's
  `shell/<Name>`, and user-theme's `name`. There's no generated folder. When
  layers combine files for one theme, the link points at a folder of links,
  the only exception.
- **Each theme is linked even when another is picked**, so switching between
  them is instant. Picking another one switches straight away (user-theme
  reloads, no logout).
- **The profile's default** is `[shell] default = "<Name>"`, or the only theme
  when there's one.
- **The person's pick** is the overlay's `[choose] shell = "<Name>"`.
- **Themes the person adds for this profile** go in `shell/<Name>/` in the
  profile, or in the overlay's `shell/<Name>/` to keep them apart from the
  clone. Either way they're listed like the profile's own and marked as added.
  A downloaded theme folder can be dropped in as it is.
- **Only these are listed.** Themes elsewhere on the computer (`~/.themes`,
  `/usr/share/themes`) are not part of the profile and aren't shown. Neither are
  other profiles' themes: those appear only after switching to that profile.
  Switching the whole area off means "themer leaves the shell theme alone".
- **Shell themes are CSS and assets only, never scripts.** Code goes in an
  extension, or a hook that asks for consent.
- **A pick that names no theme any more** falls back to the default, with a
  notice; `doctor` warns.
- **A change made outside themer** (in Tweaks) shows as "changed by you", as
  for any setting; `reclaim` hands it back.
- `themer pick shell [<Name>] [--apply]`. `themer ui` shows `(•)` and `( )`,
  and Space picks. The sidebar shows a count, like every area.
- **Migration:** Graphite's `shell/*` moves to `shell/Graphite/gnome-shell/`.
  The `dev/` checks and README paths follow, and the item key becomes
  `shell/Graphite` (an overlay's old `shell/theme` switch is read as the area).

Not now: add-on CSS snippets layered over the picked theme (St's cascade makes
them unreliable), and following light/dark automatically between variants.

### Apps (v0.3)

GTK, Flatpak, Qt and single apps were separate areas, grouped by mechanism.
People think "every app should match" or "I want Ptyxis like this", so they're
one area now, Apps, in three groups:

- **Every app:** GTK 3 (its theme is `gtk-theme-name` in `gtk-3.0/settings.ini`,
  and themer sets GNOME's `gtk-theme` from it), GTK 4, Qt (`qt/`, which replaced
  `env/qt-xwayland.conf`).
- **Sandboxed apps:** Flatpak apps can see the theme. Snaps have nothing to set,
  so their row is a check (` i `): it says what reaches them, verified on this
  machine. They take GTK themes from the gtk-common-themes snap and can't read
  `~/.local/share/icons` or `~/.icons`.
- **Single apps:** `apps/<name>/`, one folder per app (`app.toml` with its
  launcher id, `dconf.ini`, `env.conf`, `config/`, a script). It's found however
  it was installed, and `config/` goes where each copy reads it: linked for one
  installed with the system, copied into a Flatpak's or snap's folder. Not
  installed: it changes nothing, and is shown as such. Yours go in the overlay.
- **Scripts** have a folder each, `scripts/<name>/` or an app's own, with an
  optional `check` (exit 1 means "needs repair"). Without `remove` they're
  marked "can't be undone". `hooks/` was replaced, with an error that says how.

Not now: `themer add app <name>` to make an app folder; picking between an
app's variants (`[choose]`); Launchers stays its own area.

### Icons (v0.3)

Packs overlap almost everywhere (Colloid and Numix-Circle share 4,649 app
icons), so a conflict list would be thousands of questions, and an overlap
breaks nothing. One rule instead: **for each icon, the first that has it
wins**. The area shows what that costs ("supplies 11,679 of 16,328", and who
took the rest).

- **themer decides every icon.** The old combined theme listed the packs in
  `Inherits=`, and GTK broke the rule twice (reproduced with GTK 3). It searched
  pack A's own fallback (Adwaita) before pack B, and it took A's 16px bitmap over
  B's SVG. Now the theme holds links to the winners only, a folder per pack with
  its folder settings, and the fallbacks last. GTK 3 and the shell's
  `St.IconTheme` were checked to show the same files (sandbox L).
- **Order:** the profile's own icons, then the packs. Packs added in the overlay
  come first; `[order] icons` changes it (`[` `]` in the ui, `themer icons order`).
- **Exceptions:** `[prefer] <icon> = "<pack>"` (`/` and a digit in the ui,
  `themer icons prefer`), for the few icons where you'd rather have another pack's.
- **Reported, not asked:** a pack that adds nothing, and app icons won only as a
  small bitmap that a later pack has scalable.
- **Variants** (Colloid's Dark and Light): build steps tagged `variant = …`, or
  one sub-folder per variant. Pick one; only it is built. Dark's steps are exactly
  the old ones, so its build was reused.
- **The pointer** is a pick (`[choose] cursor`), with "leave yours" for
  switching it off. Pointers are `kind = "cursor"` packs or `icons/cursors/<Name>/`.
- `icons/packs/<Name>/`: a downloaded theme folder used as it is.

Not now: following light/dark automatically between variants; a pointer size
per pointer.

## Fonts and Launchers (done)

**Fonts.** Each role (interface, documents, monospace, window titles) uses one
font, so each is a pick among the profile's fonts for it, with "Same as
interface" and "Leave mine"; text size and smoothing are picks too. Font
rendering (`fontconfig/`) became part of the area. Found and fixed on the way:

- GNOME 47+ ignores hinting and antialiasing unless `font-rendering` is
  `manual`, so Graphite's smoothing did nothing. Smoothing sets it now.
- Apps that ask for "sans-serif" or "monospace" (browsers, Electron, terminals
  on their defaults) got Noto Sans and DejaVu Sans Mono. "Every app uses these"
  writes a fontconfig rule from the picks.
- A fallback added after everything never won for emoji: DejaVu Sans draws
  some in black and white. Fallbacks now come right after the profile's font
  where one is put first.
- `titlebar-font` is ignored while `titlebar-uses-system-font` is on; window
  titles set both.

**Launchers** (was App launchers): the profile's own launchers (`{profile}` in
them is their folder), ones that start at login, hidden ones, the dock's
pinned apps, and the icon fix. System launchers are never edited.

Not now: default apps for file types (an Apps thing), keyboard shortcuts that
start commands.

## Wallpaper, Sounds, and Graphite's extensions named for what they do (done)

Looking for areas a profile was missing turned up two that fit the one-folder
pattern exactly, and one naming problem.

**Wallpaper** was a single on/off setting (`[wallpaper] file`, `dark`) that
Graphite didn't use, though its clear glass is tuned against a dark picture.
Now it's a pick like the shell theme: `wallpapers/<Name>/`, one picture or a
light/dark pair (`wallpaper.toml` for a description, fit, colour or other file
names), `[wallpaper] default`, `[choose] wallpaper`, and "yours" to keep your
own. Pictures are used where they are. The profile's wallpapers are also listed
in GNOME Settings → Appearance (`gnome-background-properties/themer-<id>.xml`).
The old keys are an error that says how to move them. Graphite ships one, made
by `dev/gen-wallpaper.py`.

**Adding is dropping in.** Checking every area by dropping one thing into an
overlay and applying found two that needed more: an `extensions/<uuid>/` folder
was ignored unless an `[[extension]]` listed it, and a wallpaper had to be a
folder even for one picture. Now a folder with a `metadata.json` is an
extension of the profile, and a picture straight in `wallpapers/` is a
wallpaper named after its file. Extensions and launchers from the overlay are
listed under "Added by you" like the other areas'.

- **There's no lock-screen wallpaper to set.** GNOME 50's unlock dialog makes
  its background with no settings schema, so it draws the desktop's picture,
  blurred; `org.gnome.desktop.screensaver picture-uri` is never read. The
  lock screen is the wallpaper, Blur My Shell's lock pipeline and a stylesheet.
- **An extension renamed under a running shell breaks User Themes.** Splitting
  `graphite-overrides` renamed its folder while the shell ran it. Switching it
  off made GNOME switch User Themes off and on ("rebasing" its order), and
  User Themes' theme reload re-read the old stylesheet, which no longer
  existed: User Themes was marked failed until the next login. Any `git pull`
  that renames an extension would do the same. Now the executor lets the shell
  go of such an extension first, with placeholder stylesheets in place, and
  waits before removing its link (`engine/stale.py`, sandbox phase O).
- **A pick that changes nothing until it's picked** (a wallpaper, unlike a
  linked shell theme) now also shows "in use, set outside themer" when you pick
  it in Settings.

**Sounds:** `sounds/<Name>/` are sound sets (freedesktop sound themes), and
each event GNOME 50 plays is a pick of its own, from any set with a sound for
it (`<name>-<variant>` files are more options). themer builds one theme,
`themer-<id>`, from the picks, and sets `theme-name` to it; "yours" keeps your
own. GNOME Settings keeps an alert sound you choose as a theme of its own
(`__custom`), so "yours" is what keeps it. Graphite ships six sets (Ocean,
Deepin, elementary, Yaru, Ubuntu Touch, Freedesktop), loudness-matched by
`dev/gen-sounds.py`; `p` in `themer ui` plays one.

**Graphite's own extensions** are named for what they do. `graphite-overrides`
did two unrelated things, so neither could be switched off alone. It's now
`graphite-lock-screen` (the lock screen, which the shell theme can't reach)
and `graphite-bms-accent` (slate over Blur My Shell's accent colours).
`crisp-icons` stays: it isn't Graphite's alone, and the name says what it does.

Not now: GNOME's slideshow (`.xml`) wallpapers, which name pictures by absolute
path; a wallpaper per light/dark that follows a shell-theme pick.

## Appearance stays in Settings (decided)

An Appearance area (light/dark style, the accent, window buttons) was proposed
and dropped. Every area is a kind of thing with a folder of its own; these are
three dconf keys sorted out by topic, and would give one key two homes
(`dconf/` and `[appearance]`) with no line between them (animations? the
clock?). Fonts are dconf keys too, but earned an area with choices to make and
files to install; Graphite has one style and one accent, and a pick with one
option is noise. **An area earns its place with a choice to make or files to
manage.**

The real problem was smaller: switching to light style half-breaks Graphite,
and themer only said "changed by you". Now:

- `[requires.settings]` names the settings a look depends on, and why (Graphite:
  `color-scheme`; the accent isn't one, its CSS draws slate itself). A changed
  one is still yours, but apply, status and doctor say what it breaks and how
  to hand it back, and the Settings area marks it (unit tests + sandbox phase A).
- The Settings area lists each file's keys with what they do: the comment above
  a key, else GNOME's schema summary.

If a profile ships real light and dark versions one day, the style becomes a
choice, but one that switches several areas together: a profile-wide variant
pick, not an area of dconf keys.

## Profiles from anywhere, and switching them in the ui (done)

themer already ran from any folder, but a profile had to be an id on the
search path or a profile folder. Pointing at a folder of profiles failed with
"no profile …", and a download had to be unpacked by hand.

- **One resolver for every command** (`commands/locate.py`, run by `cli.py`
  before the command): an id, a profile folder (used where it is, linked), a
  folder of profiles (the only one, or asked), an archive, a download URL, or
  a git URL. Archives and repositories are copied into
  `~/.local/share/themer/profiles/<id>`, because linking into `~/Downloads`
  would make tidying up take the look away. `imported.json` remembers where
  each came from, so fetching it again updates it, and a folder themer didn't
  fetch is never replaced. `themer add` uses the same code.
- **A loose folder is said once.** Applying a folder outside the search path
  says it's used where it is, and how to list it (`themer path add`).
- **Profiles is an area of `themer ui`**, the first one, but it isn't an area of
  the profile: the ui session adds it, and `themer show` doesn't list it.
  Space shows a profile in the other areas without applying it; `a` switches,
  through the same preview and question as any apply. Its rows are picks, so
  the applied one gets `(•)`, but Space never writes a `[choose]`. Only
  profiles are listed, never stray themes (see "Direction" above).
- **The ui starts on the profile's own areas**, even with nothing applied when
  a profile is named (sandbox phase H opens `themer ui graphite` before
  applying, to show its conflicts). Only with nothing applied and nothing named
  does it start on Profiles.

Not now: installing themer for every user (a `.deb`, then a PPA), which needs
a per-user rescue copy of the engine so `remove` still works after `apt
remove`, and a refresh at login after `apt upgrade` changes a profile's files.

## Next

- v0.3: [x] the shell-theme picker above (unit tests + sandbox phase J on a live shell);
  [x] the Apps area (unit tests + sandbox phase K); [x] the Icons area: order, exceptions,
  variants, the pointer as a pick (unit tests + sandbox phase L); [x] Fonts and Launchers
  below (unit tests + sandbox phase M); [x] Wallpaper and Sounds as picks (unit tests + sandbox
  phase N); [x] settings a look depends on, each key described (unit tests + sandbox
  phase A); `themer fork`; `themer add app`
- Port the live desktop from pc-theme to themer (uninstall pc-theme's links,
  `themer apply graphite`), and decide which personal extensions go in an overlay
- A doctor check for extension stylesheets that override the theme's accent
  (generalise `dev/check-accent.sh`: any profile, any enabled extension)
- Templated colours (one accent variable across shell/GTK CSS)
- GUI on top of `doctor --json` / `show --json`
- Per-key switches inside a settings file, and reclaiming released items from `themer ui`
- Root modules (GDM, Plymouth) behind an explicit opt-in (not in v1)
- Layered dconf database (theme values as defaults instead of writes)
- A second profile, to prove sharing a `base` profile in practice
