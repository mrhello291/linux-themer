# Using themer

## Install

```console
$ ./install.sh          # engine copied to ~/.local/share/themer/engine
$ ./install.sh --dev    # engine linked to the clone instead (for working on themer)
```

`themer` lands in `~/.local/bin`, and the clone's `profiles/` folder is added
to the profile search path (`themer path list`).

## Applying

```console
$ themer apply graphite --dry-run
$ themer apply graphite
```

You can run it from any folder, and the profile can be named however you have it:

```console
$ themer apply graphite                        # an id, from the folders themer searches
$ themer apply ~/themes/my-look                # a profile folder: used where it is
$ themer apply ~/themes                        # a folder of profiles: its only one, or asks which
$ themer apply ~/Downloads/look.tar.gz         # an archive (.zip, .tar.*)
$ themer apply https://example.org/look.zip    # … or its download
$ themer apply https://github.com/you/look     # a git repository (git+…@v1.2 for one release)
```

- **A folder is used where it is.** themer links into it, so edits show up
  live. If the folder isn't one themer searches, apply says so once: moving or
  deleting it takes the look away (`themer watch enable` then removes it
  cleanly), and `themer path add <its parent>` lists it in `themer list` and
  `themer ui`.
- **An archive or a git repository is copied in**, to
  `~/.local/share/themer/profiles/<id>`, so tidying up Downloads doesn't take
  the look away. After that it's applied by its id. Getting the same source
  again updates the copy when it changed (`… is already this commit` when it
  didn't). themer never replaces a folder there that it didn't fetch.
- **Several profiles in one place** (a folder, an archive, a repository): on a
  terminal themer asks which; otherwise it's an error naming them. An archive
  or repository with several keeps its own tree, and its profile folders join
  the search path.
- Nothing in a profile runs while it's fetched. `themer add <source>` fetches
  without applying.

Each line of output is one change: `linked`, `set`, `built`, `listed` (an item
in a list setting such as enabled extensions). Run it again and everything is
`unchanged`. Edit the profile and run it again, and only what changed is
updated.

Some things only take effect after you log out and back in, and themer says
exactly which at the end:

- an extension installed during this session: GNOME loads extensions at login,
  so it starts after the next one. Switching an extension that was already
  installed on or off takes effect at once.
- a new version of an extension that's running: the old one runs until you log out
- environment variables (`env/`, an app's `env.conf`, such as Qt's)

Shell CSS and GTK 4 changes are picked up straight away: themer reloads the
shell theme and restarts the window-title-bar drawer for X11 apps.

## Switching

`themer apply other-profile` switches directly. Things both profiles share are
updated in place. Things only the old one had are undone, and things only the
new one has are added. "Before" always means before themer, so removing the
second profile still restores your original settings, not the first profile's.

## Removing

```console
$ themer remove
```

This works from the ledger in `~/.local/state/themer/`, not from the profile
folder, so it also works after you deleted or moved the profile.
`~/.local/state/themer/uninstall.sh` does the same thing without the `themer`
command.

**Fonts stay until you log out.** GNOME Shell loads its fonts once per login
and can't reload them, so deleting the profile's font files at once made it
draw boxes (or nothing) where it still used them. Removing a profile while you're
logged in keeps its font files where they are, for the programs already
running, and hides them from every program started afterwards (a fontconfig
rule, `conf.d/99-themer-leaving.conf`). They're deleted at your next login
(a one-time login entry), or by the next themer command after it. Applying a
profile with the same fonts takes them back at once.

## Switching between profiles in themer ui

The first area in `themer ui` is **Profiles**: every profile themer can find,
plus the applied one wherever it lives. `(•)` marks the applied one, and
"shown here" the one the other areas are showing.

- **Space** on a profile shows it in the other areas. Nothing changes yet, and
  the title bar says it isn't applied.
- **a** switches to the profile shown, after showing what changes (what the
  old one undoes, what the new one does) and asking.
- **Add a folder, archive or URL…** takes the same things as `themer apply`.
  A folder of profiles is added to the folders themer searches.

With unsaved switches, Space asks you to save or drop them first: the switches
belong to the profile shown. With nothing applied and no profile named,
`themer ui` starts on Profiles.

## Seeing what a profile does, and switching parts off

A profile is made of **areas** (extensions, shell theme, apps, icons,
fonts, settings …), and each area of **items**: one extension, one icon pack,
one font, one app. `themer ui` shows them all in one full-screen
view:

```
 themer · Graphite (graphite) · applied                                     ? help
┌─ Areas ─────────────┐┌─ Extensions · GNOME Shell extensions: installed, swi… ─┐
│ ● Extensions      6 ││ [x] User Themes            applied                     │
│ ● Shell           1 ││ [ ] Blur My Shell          off                         │
│ ● Apps            5 ││ [x] Dash to Dock           applied                     │
│ ● Icons           3 ││ [x] Crisp zoomed icons     applied                     │
│ ● Fonts          10 │└────────────────────────────────────────────────────────┘
│ ● Settings        1 │┌─ Dash to Dock ─────────────────────────────────────────┐
│ ● Launchers       1 ││ extensions/dash-to-dock@micxgx.gmail.com               │
│                     ││ The dock: clear glass over the wallpaper, a light lift │
│                     ││ from extensions.gnome.org v110 · settings in           │
│                     ││ state: applied                                         │
│                     ││ What it changes (21):                                  │
│                     ││ ok    link ~/.local/share/gnome-shell/extensions/dash… │
│                     ││ ok    set /org/gnome/shell/extensions/dash-to-dock/…   │
└─────────────────────┘└────────────────────────────────────────────────────────┘
 Space switch · Enter details · a apply · q quit
```

| key | |
|---|---|
| ↑ ↓ (j k) | move |
| → ← Tab | areas · items · details |
| Enter | what the item changes, every link and setting, each checked live |
| Space (x) | switch the area or item off / on |
| s | save the switches |
| a | save, show what an apply would change, ask, apply, come back |
| u | drop unsaved switches |
| q | quit (asks if something isn't saved) |

`[x]` is an item that's on, `[ ]` one you switched off, and ` - ` one that
belongs to its area and can't be switched alone (the icon theme themer builds
from the packs, say). ` i ` is a check, which changes nothing: Apps → Snap
apps shows how far the theme reaches apps installed as snaps. `?` in the view
lists these marks too.

Each item shows its state: `applied`, `out of date` (applied; the next apply
updates it), `not applied`, `partly applied` (some of its changes are in place,
some aren't), `needs repair`, `changed by you` (released, see below), `off`,
or `off, still applied` (switched off, undone at the next apply). Its changes
each say `ok`, `to apply`, `to update`, `to undo` or `yours`.

The same without the full screen:

```console
$ themer show                                   # every area and item
$ themer show extensions                        # one area, with descriptions
$ themer show extensions/blur-my-shell@aunetx   # one item and everything it changes
$ themer show --json
$ themer disable extensions/blur-my-shell@aunetx apps/ptyxis
$ themer disable apps                           # a whole area
$ themer enable extensions/blur-my-shell@aunetx --apply
```

Switching only writes a `[disable]` table into your overlay
(`~/.config/themer/overlay/<profile>/overlay.toml`, see below), so your choices
survive a `git pull` of the theme, and you can edit that table by hand too.
Nothing changes on the desktop until the next `themer apply`. Then whatever an
item had done is undone exactly like `themer remove` would: links removed,
your earlier settings restored. Switching an extension off takes its
`extensions.d/` settings with it.

Browsing changes nothing. It works offline from what's already downloaded;
an area whose downloads aren't cached yet says so.

## Picking the shell theme

A profile can ship more than one shell theme, and you can add your own for it.
GNOME uses one at a time, so the Shell area is a pick, not switches:
`(•)` is the one in use, Space on another picks it.

```console
$ themer pick shell
Shell · Graphite: one is used
  (•) Graphite        in use     (the profile's default)
  ( ) Graphite-Solid  ready
  ( ) Ember           ready      in your overlay
$ themer pick shell Ember --apply
```

The pick is kept in your overlay as `[choose] shell = "Ember"`; picking the
profile's default again takes that line out. It switches straight away when
applied, no logout. All the themes stay linked in `~/.themes`, so switching
back is instant too. To add a theme of your own, put its folder (laid out like
any GNOME theme: `<Name>/gnome-shell/gnome-shell.css`) in your overlay's
`shell/`; it's listed under "Added by you". Only the profile's themes and yours
are listed, never others installed on the computer. Switch the whole area off
if you want themer to leave the shell theme alone.

## When you change something yourself

Change a setting the profile set, or replace a file it linked, and the next
themer command notices. That item is **released**: themer stops managing it,
leaves it as you set it on `remove`, and skips it on later `apply` runs.
`themer status` counts released items and `themer doctor` lists them.

A few settings are ones a profile's look depends on (its `[requires]` names
them): Graphite is made for dark style, so switching GNOME to light leaves its
shell and GTK 3 themes dark. Change one of those and it's still yours, but
`apply`, `status` and `doctor` say what it breaks, and the Settings area marks
it:

```console
$ themer status
  ! you changed color-scheme, which Graphite depends on: its shell and GTK 3 themes are
    dark only, so in light style they stay dark while … (`themer reclaim '…color-scheme'`)
```

`themer show dconf` lists every setting the profile makes, with what each does.

```console
$ themer reclaim              # give everything back to the profile
$ themer reclaim '<id>'       # or one item (ids as doctor prints them)
```

## Apps

The Apps area has everything about how apps look, in three groups:

```
Every app
[x] GTK 3 apps                applied       gtk-3.0/, on Yaru-sage-dark
[x] GTK 4 / libadwaita apps   applied       gtk-4.0/
[x] Qt apps                   applied       qt/: through XWayland, so titlebars match
Sandboxed apps
[x] Flatpak apps              applied       they can see the theme's files
 i  Snap apps                 partly reaches them
Single apps
[x] Ptyxis                    applied       apps/ptyxis/
```

GTK 3's theme (Yaru-sage-dark in Graphite) is part of the GTK 3 row: the CSS
was made for it, so they're switched together. **Snap apps** is a check: snaps
have nothing themer can set, and the row says what reaches them (Graphite's
icons and cursor don't: snaps can't read `~/.local/share/icons`).

A **single app** is one folder, found however the app was installed, with the
system, as a Flatpak or as a snap. An app that isn't installed shows "not
installed here" and changes nothing until it is. To add an app of your own to a
profile, make its folder in your overlay; it's listed under "Added by you":

```
~/.config/themer/overlay/graphite/apps/notes/
  app.toml      name = "Notes", id = "org.example.Notes"   (its launcher's name)
  dconf.ini     its settings
  config/       files for ~/.config (a Flatpak's go in its sandbox, a snap's in ~/snap)
  apply, remove, check     a script, if it needs one (asked before it runs)
```

See [profile-format.md](profile-format.md#apps) for every part of an app folder.

## Icons

The Icons area is the one icon theme themer builds, and the pointer:

```
Order · the first that has an icon wins · [ ] moves a pack
 -  Icon theme Graphite            applied
[x] The profile's own icons        applied     10 icons, all used
[x] Numix-Circle      (yours)      applied     supplies 12,593 of 12,593
[x] Graphite-Colloid · Dark        applied     supplies 11,679 of 16,328
Graphite-Colloid · Space picks a variant
(•) Dark
( ) Light
Pointer · Space picks one
(•) Bibata-Modern-Ice              in use
( ) Leave the pointer as you have it
```

Packs overlap almost everywhere (Colloid and Numix-Circle share 4,649 app
icons), so there's no list of conflicts to answer. **For each icon, the first
that has it wins**, and the counts show what the order costs: Graphite-Colloid's
details say which packs above it took how many of its icons. themer decides
each icon itself and builds the theme from the winners, so every app and the
shell show the same one.

- **Order:** `[` and `]` move a pack in `themer ui`, or `themer icons order
  Numix-Circle Graphite-Colloid`. A pack you add starts at the top.
- **One icon from another pack:** `/` in `themer ui` finds an icon and shows
  which packs have it and which wins; a digit takes it from that pack. Or:

  ```console
  $ themer icons which firefox
    ✓ Numix-Circle        scalable          wins
      Graphite-Colloid    scalable
  $ themer icons prefer firefox Graphite-Colloid --apply
  $ themer icons prefer firefox --reset
  ```

- **Adding a pack:** put a downloaded icon theme folder in your overlay's
  `icons/packs/<Name>/` (as it is, with its `index.theme`).
- **A pack's variant:** `themer pick icons/Graphite-Colloid Light`. Only the
  variant in use is built.
- **The pointer:** `themer pick cursor Bibata-Modern-Ice`, or `themer pick cursor
  yours` to have themer leave it alone.

themer warns about a pack that adds nothing (everything it has is taken by the
ones above), and about app icons a pack wins only as a small bitmap that a pack
below has scalable.

## Fonts

Each role uses one font, so each is a pick among the fonts the profile offers
for it:

```
Interface · Space picks one
(•) Mona Sans 10.5                   in use
( ) Leave mine
Documents · Space picks one
(•) Same as interface                in use       Mona Sans 10.5
Monospace · Space picks one
(•) JetBrains Mono 10.5              in use
( ) Leave mine
Window titles · Space picks one
(•) Mona Sans Semi-Bold 10.5         in use
( ) Same as interface
( ) Leave mine
Text size · Space picks one
( ) 100%   ( ) 110%   ( ) 125%   ( ) 150%   (•) Leave mine
Smoothing · Space picks one
(•) Grayscale, slight hinting        in use
( ) Subpixel (RGB), slight hinting   ( ) Let GNOME decide   ( ) Leave mine
Beyond GNOME's own apps
[x] Every app uses these             applied      sans-serif → Mona Sans · monospace → JetBrains Mono
Fallbacks · for characters the fonts don't have, the first that has one wins · [ ] moves one
[x] Noto Color Emoji                 applied
Font files · installed for this profile only
[x] Mona Sans                        applied      used by interface, documents, window titles
[x] JetBrains Mono                   applied      used by monospace
```

(`themer ui` lists one option per line.)

- **A role's font:** `themer pick fonts/monospace "JetBrains Mono 10.5"`, or
  `yours` to leave that setting as you have it. The same for `fonts/size`
  (`1.25`) and `fonts/smoothing` (`subpixel`).
- **Every app uses these:** browsers, Electron apps and terminals left on their
  defaults ask for "sans-serif" or "monospace" instead of reading GNOME's
  settings; this makes those names mean the interface and monospace fonts.
  Switch it off (`themer disable fonts/every-app`) to leave them to fontconfig.
- **Fallbacks** give the characters the fonts don't have: emoji, symbols, other
  scripts. `themer fonts order` lists them; `[` `]` or `themer fonts order
  "Symbols Nerd Font"` changes the order.
- **What you get:** `themer fonts which` shows each role's font and what
  fontconfig actually gives for it, and for apps that ask for sans-serif or
  monospace. A font that isn't installed is reported there, in `themer show`
  and in `themer doctor`, instead of quietly becoming another one.
- **Your own rules:** fontconfig `.conf` files in the overlay's `fontconfig/`
  are listed under Fonts too, and switch off one by one.

## Wallpaper and sounds

Both are picks: the profile's options, yours added for it, or yours left alone.

```
In Graphite · Space picks one
(•) Graphite                         in use
Added by you · in your overlay
( ) Dusk
Or keep your own
( ) Leave the wallpaper as you have it
GNOME Settings
[x] Listed in Settings → Appearance  applied
```

**Sounds** are one pick per event: the alert, notifications, the volume,
screenshots, login, drives, the charger, the battery, "done" and warnings.
Each lists every set in the profile that has a sound for it; in `themer ui`,
`p` plays the selected one. `themer pick sounds/alert Deepin` picks from the
command line. The set picked under "Everything else" gives the sounds no
event lists, and each event's sound when the profile names none.

- **Keep your own:** `themer pick wallpaper yours` (or `sounds yours`). themer
  then doesn't set it at all, and puts back what you had if it set it before.
  For sounds this keeps an alert sound you chose in GNOME Settings.
- **Add your own:** drop pictures into your overlay's `wallpapers/`; each is
  a wallpaper named after its file. A folder `wallpapers/<Name>/` is for a pair
  (`light.jpg` and `dark.jpg`) or a `wallpaper.toml`. A sound set is a folder
  `sounds/<Name>/` with its `index.theme` and sounds (a downloaded sound theme
  as it is). It's listed under "Added by you", and its sounds under each event.
- **The lock screen** shows the wallpaper, blurred; there's no separate
  lock-screen picture in GNOME 50.
- **GNOME Settings** offers the profile's wallpapers too (switch that row off
  to stop it). Picking one there is like changing any setting yourself: the
  area shows "in use, set outside themer", and `themer reclaim` hands it back.

## Launchers

```
In Graphite
[x] Notes                            applied
[x] Pinned in the dock               applied      3 apps
[x] Themed launcher icons            applied
Start at login
[x] Sync                             applied
Hidden from the app grid · Space shows one again
[x] fortune                          applied
```

- **Your own launchers:** `.desktop` files in the profile's (or your overlay's)
  `launchers/` folder. `{profile}` in one is the folder it's in, so
  `Exec={profile}/notes.sh` starts a script next to it.
- **Start at login:** the same, in `launchers/autostart/`.
- **Hidden:** `[launchers] hide = ["fortune"]` keeps an installed app out of
  the grid and search without uninstalling it; switching the row off shows it
  again.
- **The dock:** `[launchers] dock = ["org.gnome.Nautilus", "firefox_firefox"]`
  pins those, in that order, and puts your own pins back when removed.
- **Themed launcher icons:** launchers that hard-code an image (snaps, some
  vendor apps) get the icon theme's icon.

System launchers are never edited: they get a marked copy in
`~/.local/share/applications` that wins over them, deleted with the profile.

## Your own additions (the overlay)

`~/.config/themer/overlay/<profile>/` is a layer on top of the profile, laid
out the same way (`shell/`, `gtk-4.0/`, `extensions/`, `icons/overrides/`,
`dconf/` …). For each file, the overlay's copy wins.

**Adding is dropping in.** Put the thing in the folder for its area and run
`themer apply`; it's listed under "Added by you" and switched on:

| Drop in | What it becomes |
|---|---|
| `extensions/<uuid>/` (with its `metadata.json`) | an extension, linked and switched on |
| `apps/<name>/` | an app's settings and files |
| `icons/packs/<Name>/` | an icon pack, at the top of the order |
| `fontconfig/*.conf` | your own font rules |
| `dconf/*.ini` | settings |
| `launchers/*.desktop`, `launchers/autostart/*.desktop` | launchers, ones started at login |
| `shell/<Name>/`, `wallpapers/<picture>`, `sounds/<Name>/` | an option to pick (one is used at a time): `themer pick shell <Name> --apply` |

To take one out, delete it (or switch it off, which keeps it) and apply again.

An `overlay.toml` there can add to the profile's `theme.toml`, for things
that aren't files, for example an extension from extensions.gnome.org or
settings:

```toml
[[extension]]
uuid = "caffeine@patapon.info"

[settings]
"/org/gnome/desktop/interface/clock-show-seconds" = "true"
```

The overlay lives outside the profile, so `git pull` on a theme never
overwrites it. Its `[disable]` table lists the items you switched off, and
`[add]` the extensions you added (both written by `themer ui`, `themer enable`
and `themer disable`):

```toml
[disable]
items = [
  "extensions/blur-my-shell@aunetx",
  "apps/ptyxis",
]

[add]
extensions = [
  "caffeine@patapon.info",
]

[choose]
shell = "Ember"                             # the shell theme in use (see above)
cursor = "yours"                            # the pointer: leave it as you have it
"icons/Graphite-Colloid" = "Light"          # a pack's variant
"fonts/monospace" = "Fira Code 10"          # a role's font ("yours": leave it as you have it)
"fonts/size" = "1.25"                       # the text size

[order]
icons = ["Numix-Circle", "Graphite-Colloid"]   # first first: the first that has an icon wins
fonts = ["Symbols Nerd Font", "Noto Color Emoji"]   # fallbacks, first first

[prefer]
firefox = "Graphite-Colloid"                # one icon from a pack that wouldn't win it

[resolve]
"dash-to-dock@micxgx.gmail.com" = "mine"    # or "profile"
"ubuntu-dock@ubuntu.com" = "off"            # or "keep"
"hidetopbar@mathieu.bidon.ca" = "off"       # yours, kept off while the profile is applied
```

## Health

```console
$ themer doctor            # problems only
$ themer doctor --all      # everything
$ themer doctor --online   # also check extensions.gnome.org for newer extensions
$ themer doctor --fix      # re-apply to repair what can be repaired
$ themer doctor --json     # for scripts
```

It checks:

- every owned link, file and setting
- whether the profile changed since it was applied
- what the running GNOME Shell says about each extension (active, error with
  its message, out of date)
- whether fonts are visible to fontconfig and required themes are installed
- whether GNOME was upgraded since the theme was applied
- which snap apps can only partly follow the theme

## Extensions

`themer lock` writes `themer.lock` next to `theme.toml`, with the exact
extension versions and download hashes. Commit it, and everyone gets the same
thing. `themer update` moves extensions to their newest release for your GNOME
version, then re-applies.

Everything else about extensions has its own page, **[extensions.md](extensions.md)**:

- the Extensions area: the profile's, everything installed here, and known
  incompatibilities
- adding your own installed extensions to the profile (`[add]`)
- conflicts you decide once: two versions of one extension, an extension the
  profile clashes with that's running (`themer resolve`, `[resolve]`)
- the check after switching extensions on: what fails, what breaks what,
  which one stays
- exactly when a logout is needed, and settings a version doesn't have

## Removing the theme automatically when its folder is deleted

```console
$ themer watch enable
```

This adds a systemd user path unit that watches the profile folder. When the
folder disappears, everything is removed. `themer watch disable` turns it off.

## Uninstalling themer

```console
$ themer self-uninstall          # removes the applied profile, then themer
$ themer self-uninstall --purge  # also config, overlays and the download cache
```

## Where things live

| path | what |
|---|---|
| `~/.config/themer/config.toml` | profile search path, modules turned off |
| `~/.config/themer/overlay/<profile>/` | your layer |
| `~/.local/share/themer/engine/` | the installed engine |
| `~/.local/share/themer/profiles/` | profiles themer fetched (archives, git), and `themer new`'s |
| `~/.local/share/themer/store/` | unpacked downloads and builds (a cache) |
| `~/.local/share/themer/generated/` | combined icon themes, theme folders |
| `~/.local/state/themer/` | ledger, journal, backups of what themer moved aside; `imported.json` (where fetched profiles came from) |
| `~/.cache/themer/downloads/` | verified downloads, by sha256 |

Turning a module off for every profile (in `config.toml`):

```toml
[modules]
flatpak = false
```
