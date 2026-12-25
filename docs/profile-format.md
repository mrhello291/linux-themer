# Writing a profile

A profile is a folder with a `theme.toml` and any of the sub-folders below. Most of
a theme is just files in the right place. `theme.toml` holds metadata, plus
whatever has to come from outside the folder: downloads, extensions from
extensions.gnome.org, settings.

- [Your first profile in five minutes](#your-first-profile-in-five-minutes)
- [The folder](#the-folder)
- [Layers: extends and the overlay](#layers-extends-and-the-overlay)
- [theme.toml](#themetoml): [\[theme\]](#theme) · [\[requires\]](#requires) ·
  [Shell](#shell) · [Apps](#apps) · [Icons](#icons-and-the-pointer) ·
  [Build steps](#build-steps) · [Fonts](#fonts) · [Wallpaper](#wallpaper) ·
  [Sounds](#sounds) · [Extensions](#extensions) · [Settings](#settings-dconf) ·
  [Launchers](#launchers) · [Other sections](#other-sections)
- [Item keys](#item-keys)
- [Descriptions](#descriptions)
- [Scripts](#scripts)
- [Pinning](#pinning)
- [A repository of its own](#a-repository-of-its-own)
- [Before you share it](#before-you-share-it)

## Your first profile in five minutes

```console
$ themer new my-look --in ~/themes     # a skeleton, and ~/themes joins the search path
$ cd ~/themes/my-look
```

```
my-look/
  theme.toml                         name, version, GNOME version, and commented examples
  shell/My-Look/gnome-shell/         your shell theme goes here
  gtk-3.0/  gtk-4.0/                 GTK CSS
  icons/overrides/  extensions/  extensions.d/  dconf/
  README.md
```

1. **Write some CSS.** Put a `gnome-shell.css` in `shell/My-Look/gnome-shell/`
   (start from a copy of another theme's) and a `gtk.css` in `gtk-4.0/`.
2. **Add a setting.** `dconf/desktop.ini`:

   ```ini
   # Desktop-wide settings for My Look.
   [org/gnome/desktop/interface]
   # Dark style: the shell CSS is made for it
   color-scheme='prefer-dark'
   ```

3. **Add an extension.** In `theme.toml`:

   ```toml
   [[extension]]
   uuid = "blur-my-shell@aunetx"
   source = "ego"                   # extensions.gnome.org, the release for this GNOME
   ```

4. **Look before you leap**, then apply:

   ```console
   $ themer show my-look              # every area and item, with descriptions
   $ themer apply my-look --dry-run   # every change it would make
   $ themer apply my-look
   ```

5. **Edit live.** Shell themes, GTK CSS and most files are *linked* into the
   profile, so saving a file is enough for most changes. Run `themer apply` again
   after adding or removing files; only what changed is updated.
6. **Pin it.** `themer lock my-look` writes `themer.lock` with exact extension
   versions and download hashes. Commit it.
7. **Take it off** whenever you like: `themer remove` restores everything.

## The folder

```
my-theme/
  theme.toml            metadata, downloads, extensions, settings (below)
  themer.lock           written by `themer lock`: pinned versions and hashes
  shell/<Name>/         a shell theme, laid out as a GNOME theme folder:
                        shell/<Name>/gnome-shell/gnome-shell.css (+ assets); one or more
  gtk-3.0/  gtk-4.0/    gtk.css + assets; settings.ini keys
                        (gtk-3.0/settings.ini's gtk-theme-name is the GTK 3 theme)
  qt/                   Qt apps: an app folder (below) for every Qt app
  apps/<name>/          one app: app.toml, dconf.ini, env.conf, config/, home/, scripts;
                        or something for every app (every-app = true)
  icons/overrides/      your own icons, laid out like a theme: scalable/apps/foo.svg
  icons/aliases.txt     "app-icon-name  existing-icon-name" per line
  icons/packs/<Name>/   an icon pack as a folder (a downloaded theme, as it is), or one
                        folder per variant in it
  icons/cursors/<Name>/ a pointer as a folder
  extensions/<uuid>/    shell extensions shipped with the profile; a folder with a
                        metadata.json is enough
  extensions.d/         settings for extensions: <name>.ini or <name>-anything.toml,
                        where <name> is the uuid or the part before '@'
  dconf/*.ini           any other settings (dconf dump format)
  dconf/*.toml          dictionary entries and list items
  fonts/                font files shipped with the profile
  fontconfig/*.conf     your own fontconfig rules
  launchers/*.desktop   launchers of the profile's own
  launchers/autostart/  launchers started when you log in
  env/*.conf            session environment variables, not about one app
  home/                 mirrors $HOME: home/.foo → ~/.foo
  wallpapers/           a picture straight in it, or <Name>/ for a light/dark pair
  sounds/<Name>/        a sound set, laid out as a freedesktop sound theme
  scripts/<name>/       a script for anything else: apply, remove, check
  dev/                  your own authoring tools; themer ignores it
```

How it reaches the desktop:

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    F["Files<br/>themes, fonts, launchers,<br/>extensions"]:::src -->|"linked"| D["Your desktop"]:::desk
    S["Settings"]:::src -->|"written one by one"| D
    B["Icons and sounds,<br/>from several sources"]:::src -->|"built into one theme"| D
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
```

| from | how | to |
|---|---|---|
| `shell/<Name>/` | linked | `~/.themes/<Name>` |
| `gtk-4.0/gtk.css` | linked, or a marked block in yours | `~/.config/gtk-4.0/gtk.css` |
| `extensions/<uuid>/` | linked | `~/.local/share/gnome-shell/extensions/` |
| `launchers/` | linked | `~/.local/share/applications/` |
| `fonts/`, `[[font]]` | linked | `~/.local/share/fonts/themer/` |
| `icons/` and the packs | built, then linked | `~/.local/share/icons/` |
| `sounds/` | built from the picks | `~/.local/share/sounds/themer-<id>/` |
| `wallpapers/` | used where it is | a dconf setting |
| `dconf/*.ini` | one write per key | dconf |

Folder names `gtk-3.0`, `gtk-4.0`, `gtk-settings`, `qt`, `flatpak` and `snap` are
taken in `apps/`. `__custom` and `yours` can't be used as folder names in
`sounds/` or `wallpapers/`.

## Layers: extends and the overlay

A profile can `extend` other profiles, and each person has an overlay for it.
They stack, and the top one wins:

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    B["A profile<br/>it builds on"]:::b1 --> P["Your profile"]:::b2 --> O["The user's<br/>own choices"]:::b3 --> R["What they see"]:::desk
    R ~~~ pad[" "]:::pad
    classDef b1 fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef b2 fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef b3 fill:#93c5fd,stroke:#1d4ed8,color:#172554
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef pad fill:none,stroke:none,color:transparent
```

The profile it builds on is named in `extends = ["base"]`, and the user's choices are in
`~/.config/themer/overlay/<id>/`.

| | rule |
|---|---|
| **files** | layers are searched base → profile → overlay; for each file path, the last layer that has it wins |
| **theme.toml tables** | merge key by key |
| **arrays of tables** with `uuid`, `name`, `family` or `id` | merge item by item; `remove = true` deletes an inherited item |
| **anything else** | the later layer replaces it |

Extending is how two profiles can share a base. The overlay is the user's, not
yours: never ship one with a profile.

## theme.toml

Unknown sections or keys are errors, so a typo can't silently do nothing.
([why](design-decisions.md#typos-are-errors))

### [theme]

```toml
[theme]
name = "Graphite"                 # required
id = "graphite"                   # default: the folder name (lowercase, digits, . _ -)
version = "1.0.0"
description = "…"
gnome-shell = ["50"]              # major versions it's made for (doctor warns otherwise)
extends = ["base"]                # profiles whose layers sit underneath this one: found next to it, or on the search path
license = "GPL-3.0-or-later"
homepage = "https://…"
```

### [requires]

Things the profile needs but doesn't ship. Nothing is installed; `doctor` reports
anything missing, with an install hint.

```toml
[requires]
gtk-themes = ["Yaru-sage-dark"]
icon-themes = []
cursor-themes = []
fonts = []
commands = []
packages = ["yaru-theme-gtk"]     # shown as: sudo apt install …

# settings the profile sets (in dconf/ or [settings]) that its look depends on, and why
[requires.settings]
"/org/gnome/desktop/interface/color-scheme" = "the shell and GTK 3 themes are dark only"
```

Changing a setting named in `[requires.settings]` works like changing any other:
it's the user's now, and themer leaves it. But `apply`, `status` and `doctor` then
say what it breaks and how to hand it back, and the Settings area marks it.

> Name only the settings the look really breaks without, not every setting the
> profile has an opinion on, or the warnings become noise. `doctor` warns about
> one the profile doesn't set (a typo, or its file switched off).

### Shell

```toml
[shell]
default = "Graphite"              # used until the person picks another; default: the first
```

```
shell/
  Graphite/gnome-shell/gnome-shell.css         (+ the svgs it uses)
  Graphite-Solid/gnome-shell/gnome-shell.css
```

Each theme is linked as it is (`~/.themes/Graphite` → `shell/Graphite`), all of
them, so switching is instant and edits are live. The one in use is the person's
pick, else `[shell] default`. A shell theme is CSS and its assets, never code: put
code in an extension.

### Apps

| group | what | from |
|---|---|---|
| Every app | GTK 3, GTK 4 / libadwaita, Qt | `gtk-3.0/`, `gtk-4.0/`, `qt/` |
| Sandboxed apps | Flatpak apps can see the theme; a check for snaps | `[flatpak]`; nothing to set for snaps |
| Single apps | one app each | `apps/<name>/` |

**GTK.** `gtk-3.0/` and `gtk-4.0/` are GTK's own folders. Their `gtk.css` is
linked when the user has none, so edits stay live. If they already have their own,
the profile's CSS goes into a marked block at the top of their file, inlined
rather than `@import`-ed, because snap apps can't follow a relative import.
`settings.ini` keys are merged into the user's one by one. The GTK 3 theme is
GTK's own setting there:

```ini
# gtk-3.0/settings.ini
[Settings]
gtk-theme-name=Yaru-sage-dark
```

GNOME doesn't read that line, so themer also sets GNOME's `gtk-theme` from it. The
theme and the CSS made for it are one item. The theme itself comes from the
system (list it in `[requires] gtk-themes`), or from the profile: a GNOME theme
folder holds both `gnome-shell/` and `gtk-3.0/`, so a `gtk-3.0/` folder in a shell
theme's folder is a GTK 3 theme of the same name once that folder is linked to
`~/.themes/<Name>`. With a theme named Dusk that looks like this
([why](design-decisions.md#a-gtk-3-theme-can-ride-in-a-shell-theme-folder)):

```
shell/Dusk/
  gnome-shell/gnome-shell.css      the shell theme
  gtk-3.0/gtk.css                  the GTK 3 theme Dusk
gtk-3.0/settings.ini               gtk-theme-name=Dusk
```

```toml
[gtk]
mode = "auto"                     # how gtk.css is placed: auto | link | block
settings = { gtk-hint-font-metrics = true }   # more keys, for both settings.ini files
```

**An app folder** (`apps/<name>/`, and `qt/` for every Qt app):

```
apps/ptyxis/
  app.toml        name, description, and id: the app's launcher name(s)
  dconf.ini       its settings, dconf dump format ({placeholders} allowed)
  env.conf        session environment variables (read at login)
  config/         files for ~/.config, put where each installed copy reads them
  home/           files anywhere else in the home folder: home/.local/x → ~/.local/x
  apply, remove, check    its script (see Scripts), run after its files and settings
```

```toml
# apps/ptyxis/app.toml
name = "Ptyxis"
description = "The terminal at 90% opacity, so the frosted wallpaper glows faintly through"
id = ["org.gnome.Ptyxis"]         # launcher names, without .desktop
```

themer finds the app by its id, however it was installed, and sets up each copy:

| installed | `config/demo/x.json` goes to |
|---|---|
| with the system | `~/.config/demo/x.json` (linked: edits stay live) |
| as a Flatpak (the same id) | `~/.var/app/<id>/config/demo/x.json` (copied: the sandbox can't follow a link) |
| as a snap (the snap's name, or its launcher's) | `~/snap/<name>/current/.config/demo/x.json` (copied, once the snap has run once) |

An app that isn't installed changes nothing and shows "not installed here"; the
next apply after it's installed sets it up. Without an id, an app folder is set up
as if installed with the system (that's how `qt/` works). `dconf.ini` settings go
to dconf whichever way it's installed.

**Something for every app** gets a folder too, so its files, settings and variables are one row
with one switch. Say so in `app.toml`, without an `id`, and it's listed under "Every app" next to
GTK and Qt:

```toml
# apps/vertical-tabs/app.toml
name = "Vertical tabs"
description = "Tabs in GTK 4 apps are a list hidden in the window's right edge"
every-app = true
```

**Snap apps** have nothing themer can set. Snaps take GTK themes from the
gtk-common-themes snap and can't read `~/.local/share/icons` or `~/.icons`, so
icon and cursor themes outside that snap don't reach inside their windows (their
launchers still get the theme's icons).

### Icons and the pointer

```toml
[icons]
theme = "Graphite"                # the theme themer builds (the icon-theme setting)
inherits = ["Adwaita", "hicolor"] # fallbacks, after everything below
cursor = "Bibata-Modern-Ice"      # the pointer used until the person picks another
cursor-size = 24
prefer = { firefox = "Numix-Circle" }   # exceptions (rarely needed in a profile)

[[icons.pack]]
name = "Graphite-Colloid"
source = "https://api.github.com/repos/vinceliuice/Colloid-icon-theme/tarball/<commit>"
sha256 = "…"                      # or leave it to themer.lock
strip = 1                         # drop the archive's top folder
variants = ["Dark", "Light"]      # optional: one is used, the first unless the person picks
steps = [ …,                      # see "Build steps"; none = use the archive as is
  { copy = "dark/*.svg", to = "places/scalable", variant = "Dark" },   # only in Dark
]

[[icons.pack]]
name = "Bibata-Modern-Ice"
kind = "cursor"                   # a pointer, not an icon pack
source = "https://…/Bibata-Modern-Ice.tar.xz"
```

- **The order decides.** For each icon name, the first that has it wins: the
  profile's own icons (`icons/overrides/`, `icons/aliases.txt`), then the packs in
  order (`[[icons.pack]]` as written, then `icons/packs/` folders). Packs the person
  adds come first; their `[order]` and `[prefer]` change it.
- **themer decides every icon itself.** It builds one theme holding a link to each
  winning icon, in a folder per pack that keeps that pack's folder settings, with
  the packs' fallbacks last. So GTK 3, GTK 4, the shell and Qt all show the same
  icon. ([why](design-decisions.md#themer-decides-every-icon))
- **Packs** are built once into the store and linked to
  `~/.local/share/icons/<name>`. A folder in `icons/packs/<Name>/` is used as it is;
  only the folders its `index.theme` lists count, as for GTK.
- **Variants** are versions of one pack (Colloid's Dark and Light). A build step
  with `variant = "Dark"` (or a list) belongs only to that variant. In a folder
  pack, each variant is a sub-folder with its own `index.theme`. Only the picked
  variant is built.
- **The pointer** isn't combined with anything. Pointers are `kind = "cursor"`
  packs or `icons/cursors/<Name>/` folders. `[icons] cursor` names the default, and
  may name one the system has. (A pack named like `[icons] cursor` is a pointer
  even without `kind`.)

### Build steps

These assemble a download without running its install script
([why](design-decisions.md#downloads-are-pinned-install-scripts-never-run)):

```toml
steps = [
  { copy = "src", to = "." },                                 # folder contents, like cp -a src/. ./
  { copy = "dark/*.svg", to = "places/scalable" },            # files by glob
  { replace = ["#60c0f0", "#888888"], in = "places/scalable/*.svg", follow = true },
  { relink = ["blue", "grey"], in = "*/places/*" },           # re-point symlinks
  { index = { Name = "My-Icons", Inherits = "Adwaita,hicolor" } },  # edit index.theme
  { delete = "**/*.png" },
]
```

`replace` edits regular files; with `follow = true` it also edits the files that
matched symlinks point to. `copy` paths are relative to the download; everything
else is relative to the output. No step can reach outside those. The result is
stored under a hash of the recipe, so a changed recipe gets a new folder.

### Fonts

```toml
[[font]]
family = "JetBrains Mono"
source = "https://github.com/JetBrains/JetBrainsMono/releases/download/v2.304/JetBrainsMono-2.304.zip"
files = ["fonts/variable/*.ttf"]  # default: every .ttf/.otf
roles = ["monospace"]             # optional: offered for these roles, at the role's size
# source and sha256 can be lists, for families that ship as separate files

[fonts]
interface = "Mona Sans 10.5"      # a role: one font, or a list of options (the first is the default)
document = "interface"            # the interface's font, whichever is picked
monospace = ["JetBrains Mono 10.5", "JetBrainsMono Nerd Font 10.5"]
titlebar = "Mona Sans Semi-Bold 10.5"
scaling = 1.1                     # text size (left as the user has it when not given)
smoothing = "grayscale"           # grayscale / subpixel / automatic
fallbacks = ["Noto Color Emoji"]  # for characters the fonts don't have, first first
every-app = true                  # default: apps asking for sans-serif / monospace get these too
```

| | what themer writes |
|---|---|
| a role's font | the matching dconf key (`font-name`, `document-font-name`, `monospace-font-name`, `titlebar-font`) |
| window titles | also `titlebar-uses-system-font`: false with a font of their own, true for "Same as interface" |
| smoothing | `font-antialiasing`, `font-hinting`, and `font-rendering = manual` (GNOME 47+ ignores the others without it) |
| every app | `61-themer-fonts.conf`: `sans-serif`, `system-ui` and `monospace` mean the picked fonts; after the profile's own `60-themer-*` rules, so those can still change it |
| fallbacks | one `62-themer-fallback-NN-*.conf` each, in order; right after the profile's font where "every app" put it first, else after everything |

The older `hinting = "slight"` / `antialiasing = "grayscale"` keys still work and
are read as the matching smoothing. When a role's font isn't installed, fontconfig
quietly gives another; `themer show`, `themer ui` and `themer doctor` say which.
A `[[font]]` no role or fallback uses is marked "used by nothing".

### Wallpaper

```toml
[wallpaper]
default = "Graphite"              # used until the person picks another; default: the first
options = "zoom"                  # how pictures are fitted (zoom, centered, scaled, spanned …)
in-settings = true                # list them in GNOME Settings → Appearance (the default)
```

The section is optional; a `wallpapers/` folder is enough.

```
wallpapers/
  comet-night.jpg                   a picture straight in it: the wallpaper comet-night
  Graphite/graphite.jpg             a folder with one picture: the wallpaper Graphite
  Dusk/light.jpg                    a pair: GNOME shows the one for the style in use
  Dusk/dark.jpg
  Dusk/wallpaper.toml               optional, below
```

```toml
# wallpapers/Dusk/wallpaper.toml
description = "Dusk over the hills"     # shown by themer show / themer ui
options = "spanned"                     # this one's fit, over [wallpaper] options
color = "#101012"                       # the colour around a picture that doesn't fill the screen
light = "hills-day.jpg"                 # other file names than light.* and dark.*
dark = "hills-night.jpg"
```

A folder with several pictures and no `light`/`dark` isn't listed (themer can't
tell which to use), and `doctor` says so. When a picture and a folder have the same
name, the folder is used. Pictures are used where they are. The older
`[wallpaper] file = …` is an error that says how to move the picture into a folder.

### Sounds

```toml
[sounds]
default = "Ocean"                 # the set for everything else; default: the first set
alert = "elementary"              # an event's default: a set, or "<set>/<variant>"
done = "Ocean/outcome"
```

```
sounds/
  Ocean/index.theme                 [Sound Theme] Name=, Comment=, Directories=stereo
  Ocean/stereo/bell.oga …           named as GNOME plays them (.oga, .ogg or .wav)
  Ocean/stereo/complete-outcome.oga <name>-<variant>: one more option for that event
  Ocean/CREDITS                     anything else in the folder is ignored
```

A set's sound for an event can go under any of the event's names. A second one
goes under a name plus `-<variant>` (the freedesktop spec's more specific form), and
is picked as `<set>/<variant>`:

| event (`sounds/…`) | when GNOME plays it | file names |
|---|---|---|
| `alert` | the beep: something can't be done, a terminal bell | `bell`, `bell-window-system`, `bell-terminal` |
| `notification` | chat and mail apps that ask for a sound | `message-new-instant`, `message`; mail: `message-new-email` (optional) |
| `volume` | the volume keys and slider | `audio-volume-change` |
| `screenshot` | a screenshot is taken | `screen-capture`, `camera-shutter` |
| `login` | once, when the session starts | `desktop-login` |
| `drive` | USB drives and SD cards in / out | `device-added` + `device-removed` (both needed) |
| `charger` | the charger in / out | `power-plug` + `power-unplug` (both needed) |
| `battery` | low and critical battery | `battery-low`; critical: `battery-caution` (optional) |
| `done` | a break ends; Files finishes something | `complete` |
| `warning` | Files asks before something risky | `dialog-warning` |

An optional second sound falls back to the event's first. An event without a
default in `[sounds]` takes the everything-else set's sound, or the first set that
has one. Applying builds `~/.local/share/sounds/themer-<id>/` (every name of every
event linked to its pick, the rest of the everything-else set, an `index.theme`
that inherits freedesktop) and points GNOME's `theme-name` at it.

### Extensions

An `extensions/<uuid>/` folder with a `metadata.json`, in the profile or the
overlay, is an extension of the profile: dropping one in is enough. An
`[[extension]]` entry is only needed for one that comes from elsewhere, or to set
one up:

```toml
[[extension]]
uuid = "blur-my-shell@aunetx"
description = "Frosted glass behind the top bar, dock and overview"
source = "ego"                    # extensions.gnome.org, the release for this GNOME version
# source = "local"                # extensions/<uuid>/ in the profile (default when it exists)
# source = "system"               # installed by the distro: just enable it
# source = "git+https://github.com/x/y@v1.2"  with optional subdir = "…"
version = 78                      # optional: insist on a release
enable = true
prefer = "existing"               # the user has another version: recommend theirs (default),
                                  # or "pinned": recommend the profile's (theirs is backed up)

[conflicts]
disable-extensions = ["ubuntu-dock@ubuntu.com"]   # kept off while the profile is applied
```

- A `[conflicts]` extension is listed under "Known incompatibilities". Say what it
  clashes with in `[descriptions]`:
  `"extensions/off:ubuntu-dock@ubuntu.com" = "Clashes with Dash to Dock …"`. If the
  profile, or the user's `[add]`, switches the same extension on, the conflict is
  dropped.
- `source = "installed"` (what a user's `[add]` turns into) installs nothing: it
  switches on whatever copy is installed, and is skipped with a warning where
  there's none.
- **Settings** go in `extensions.d/<name>.ini` (or `<name>-….toml`), where `<name>`
  is the uuid or the part before `@`: `blur-my-shell.ini`,
  `blur-my-shell-pipelines.toml`. They belong to that extension, so switching it off
  takes its settings with it. Schemas are compiled when an extension ships without
  `gschemas.compiled`.

The whole extension story, from the user's side: [extensions.md](extensions.md).

**Shortcuts** need nothing here. A key of type `as` in the `schemas/` of an extension the profile
ships, with a shortcut as its default, is listed in the Shortcuts area. Its `<summary>` is the
title, so write one a person understands:

```xml
<key name="toggle-power" type="as">
  <default><![CDATA[['<Super>e']]]></default>
  <summary>Power screen</summary>
</key>
```

To have other keys in one profile, set them in `extensions.d/`. Users change theirs in the
overlay's `[shortcuts]`, which a profile can't use.

### Widgets

An extension that draws several things on the desktop can have a switch for each:

```toml
[[widget]]
name = "Weather"
extension = "nova-widgets@linux-themer"    # one of the profile's
key = "/org/gnome/shell/extensions/nova-widgets/show-weather"       # a boolean, true = shown
cities = "/org/gnome/shell/extensions/nova-widgets/cities"          # optional: an a(sdd) setting
description = "Now and the next five hours"
```

The extension builds only what's on, and follows the setting while it runs. `cities` is for a widget
that shows places: themer fills the setting with `(name, latitude, longitude)` from the list the user
keeps.

### Settings (dconf)

The simplest way is a `dconf dump`-style file:

```ini
# dconf/desktop.ini: desktop-wide settings
[org/gnome/desktop/interface]
# Dark style
color-scheme='prefer-dark'
accent-color='slate'
```

`themer show dconf` and `themer ui` list each file's keys and what they do: the `#`
comment right above a key, in your words, or GNOME's own summary of the key. The
comment at the top of the file describes the file. **Comment your keys**: it's the
documentation users see.

Or inline:

```toml
[settings]
"/org/gnome/desktop/interface/clock-show-seconds" = "true"
```

Values are GVariant text, exactly as `dconf read` prints them. Every key is owned
separately, so the rest of dconf is untouched.

For one entry of a dictionary, or one item of a list, without taking over the
whole key (in `theme.toml` under `[dconf]`, or in `dconf/*.toml`):

```toml
[dict."/org/gnome/shell/extensions/blur-my-shell/pipelines"]
pipeline_mine = "{'name': <'Mine'>, 'effects': <[]>}"

[list-add]
"/org/gnome/shell/favorite-apps" = ["org.gnome.Nautilus.desktop"]

[list-remove]
"/org/gnome/shell/favorite-apps" = ["yelp.desktop"]
```

**Placeholders.** Some settings live under per-machine paths. Write them with a
placeholder and themer fills it in:

| placeholder | value |
|---|---|
| `{ptyxis.default_profile}` | the default Ptyxis profile id |
| `{gnome-terminal.default_profile}` | the default GNOME Terminal profile (`:id`) |

If a placeholder can't be resolved (Ptyxis was never opened, say), that setting is
skipped and themer says why.

### Launchers

```toml
[launchers]
fix-icons = true                  # launchers with hard-coded image paths get the theme's icon
hide = ["fortune", "snap-store_snap-store"]     # kept out of the app grid and search
dock = ["org.gnome.Nautilus", "firefox_firefox", "org.gnome.Ptyxis"]   # pinned, in order
```

`launchers/<name>.desktop` files are the profile's own launchers, linked into
`~/.local/share/applications`; one with the same name as an installed launcher
replaces it. `{profile}` in a launcher is the folder it's in:

```ini
[Desktop Entry]
Type=Application
Name=Notes
Exec={profile}/notes.sh
Icon=accessories-text-editor
```

`launchers/autostart/` holds launchers that start at login. Hiding and the icon fix
never change a system launcher: it gets a marked copy (`X-Themer-Shadow=true`) that
wins over it, deleted with the profile. A user's own launcher gets just the one key
changed (`NoDisplay=`, `Icon=`), and restored. `dock` sets `favorite-apps`; ones not
installed are kept, and show up once they are.

### Other sections

```toml
[env]                             # a block in ~/.config/environment.d/60-themer-<id>.conf
QT_QPA_PLATFORM = "xcb;wayland"

[flatpak]                         # Apps → Flatpak apps
enable = "auto"                   # let flatpak apps see the theme (when flatpak is installed)
expose = ["~/Pictures:ro"]        # extra paths
env = { }                         # [Environment] for every flatpak app

[scripts]
enable = true                     # false: never run this profile's scripts (its own or its apps')

[modules]                         # turn areas off for this profile
launchers = false

[descriptions]                    # what show / ui say about items without a description
"apps/gtk-4.0" = "libadwaita apps: translucent chrome"
```

## Item keys

`themer show` and `themer ui` list a profile as areas and items, each with a key.
The key is what a user switches off (`themer disable <key>`), so **keep keys stable
between versions of a profile**: a renamed item loses the user's switch.

| item | key |
|---|---|
| an `[[extension]]` (with its folder and `extensions.d/` settings) | `extensions/<uuid>` |
| a `[conflicts]` extension | `extensions/off:<uuid>` |
| a shortcut | `shortcuts/<uuid>/<its setting>` |
| a `[[widget]]`; a city (in a list, not a switch) | `widgets/<name>`; `widgets/city/<name>` |
| a shell theme (picked) | `shell/<Name>` |
| `gtk-3.0/` (with its GTK theme), `gtk-4.0/`, `[gtk.settings]` | `apps/gtk-3.0`, `apps/gtk-4.0`, `apps/gtk-settings` |
| `qt/`, an `apps/<name>/` folder | `apps/qt`, `apps/<name>` |
| `[flatpak]`; the snap check (always on) | `apps/flatpak`; `apps/snap` |
| an icon pack | `icons/<name>` |
| a pack's variant (picked) | `icons/<name>/<variant>` |
| `icons/overrides` + `icons/aliases.txt` | `icons/own` |
| a pointer (picked); leaving yours | `icons/cursor/<name>`; `icons/cursor/yours` |
| the built theme, the exceptions (always on with their area) | `icons/theme`, `icons/prefer` |
| a role's font (picked); text size; smoothing | `fonts/<role>/<font>`, `fonts/size/<n>`, `fonts/smoothing/<name>` |
| "every app", a fallback | `fonts/every-app`, `fonts/fallback/<name>` |
| a `[[font]]`, `fonts/`, a file in `fontconfig/` | `fonts/<family>`, `fonts/files`, `fonts/rules/<file>` |
| a file in `dconf/`, `env/`, `home/` | `dconf/desktop.ini`, `env/x.conf`, `home/.config/app/x` |
| an `extensions.d/` file of an extension the profile doesn't list | `dconf/extensions.d/<file>` |
| `[settings]`, `[dconf]`, `[env]` | `dconf/settings`, `dconf/table`, `env/variables` |
| a launcher; one in `autostart/` | `launchers/<name>.desktop`; `launchers/autostart/<name>.desktop` |
| `[launchers]` dock, fix-icons, a hidden one | `launchers/dock`, `launchers/fix-icons`, `launchers/hidden/<name>.desktop` |
| a wallpaper (picked); leaving yours; listed in Settings | `wallpaper/<Name>`; `wallpaper/yours`; `wallpaper/in-settings` |
| a sound set (picked); leaving yours; an event's sound | `sounds/<Name>`; `sounds/yours`; `sounds/<event>/<set>[/<variant>]` |
| a `scripts/<name>/` | `scripts/<name>` |
| a whole area | its module name: `extensions`, `apps`, `icons` … |
| every item of a kind | the start of their keys: `fonts/rules`, `fonts/fallback` |

<details>
<summary>Old keys that still work in a user's overlay</summary>

| old | read as |
|---|---|
| `shell/theme` | the Shell area |
| `wallpaper/picture` | the Wallpaper area |
| `icons/cursor` | `[choose] cursor = "yours"` |
| `fonts/choices` | "Leave mine" for every font pick |
| `gtk`, `gtk/gtk-3.0`, `gtk/gtk-4.0`, `gtk/settings` | `apps/gtk-3.0`, `apps/gtk-4.0`, `apps/gtk-settings` |
| `flatpak`, `flatpak/access` | `apps/flatpak` |
| `desktop/…` | `launchers/…` |
| `fontconfig/…` | `fonts/rules/…` |
| `[desktop-entries]`, `[modules] desktop` | `[launchers]`, `[modules] launchers` |

</details>

## Descriptions

Each item gets a one-line description, from the first of:

1. `[descriptions]` in theme.toml: `"apps/gtk-4.0" = "libadwaita apps: translucent chrome"`
2. `description = "…"` on an `[[extension]]`, `[[font]]` or `[[icons.pack]]`, or in
   an app's `app.toml`
3. the first sentence of the file's top comment (`# …`, `/* … */`, `<!-- … -->`), so
   a profile's files describe themselves:
   ```ini
   # Ptyxis terminal: 90% opaque, so the frosted wallpaper glows faintly through.
   [org/gnome/Ptyxis/Profiles/{ptyxis.default_profile}]
   opacity=0.90
   ```
4. an extension's own `metadata.json` description

## Scripts

For what the folders can't express. Each script has a folder: the profile's own in
`scripts/<name>/` (the Scripts area), or an app's in its app folder (listed with the
app, run after its files and settings, only when the app is installed).

```
scripts/tidy/
  apply     runs when the profile is applied
  remove    its undo: runs on removal, or when the script is switched off
  check     optional: exit 0 if what apply did is still in place, 1 if not
```

| | |
|---|---|
| consent | runs only with `--allow-scripts` or after the person confirms, and again whenever it changes |
| removal | `remove` and `check` are copied into themer's state folder at apply time, so removal works after the profile is gone |
| no `remove` | it can't be undone, and `themer show` says so |
| with `check` | a change that's gone shows as "needs repair", and the next apply runs it again |
| environment | `THEMER_HOME`, `THEMER_DATA`, `THEMER_PROFILE`, `THEMER_DIR` (its folder); an app's also `THEMER_APP`, `THEMER_APP_COPIES` (`system:<id> flatpak:<id> snap:<name>`), `THEMER_APP_CONFIG` (each copy's config folder, `:`-separated) |

themer can't see what a script changes, so prefer files and settings wherever they
can do the job. The old `hooks/apply` and `hooks/remove` are refused with a message
saying how to move them.

## Pinning

`themer lock` writes `themer.lock`: extension versions (with their
extensions.gnome.org tag and sha256), download hashes and git commits. A download
with neither a `sha256` in theme.toml nor an entry in the lock still works, but
themer warns that it isn't pinned. `themer update` moves extensions to their newest
release for the running GNOME and re-applies; `themer lock --update` re-pins.

## A repository of its own

Keep a profile in its own git repository, with `theme.toml` at the top. That's all
`themer add <git URL>` needs, and its history is only about the look.

```console
$ themer new my-look --in ~/linux-themer/profiles      # or any folder
$ cd ~/linux-themer/profiles/my-look && git init
```

- **Where:** themer's clone ignores everything in `profiles/` but Graphite, so a repository
  in there never gets mixed up with themer's. `themer path add` makes any other folder as good.
- **`id`:** set it in `[theme]` when the repository has another name than the profile. themer
  names what it fetches after the id: `nova` becomes `nova`.
- **Pictures, notes and tools:** `images/`, `docs/` and `dev/` are fine names. themer only
  reads the folders it knows.
- **Built on another profile?** Say in the README where to get that one. themer looks for it
  next to yours and on the search path, and doesn't download it by itself.

## Before you share it

- [ ] `themer apply <id> --dry-run` shows nothing you didn't mean
- [ ] `themer lock <id>`, and `themer.lock` is committed
- [ ] `themer doctor --all` is clean, including `[requires]`
- [ ] every item has a description (`themer show <id>`), and every dconf key a comment
- [ ] `[requires.settings]` names the settings the look breaks without, and only those
- [ ] each third-party asset's licence is in the folder (a `CREDITS` or `README`)
- [ ] item keys from the last version still exist, or users lose their switches
- [ ] `themer remove` puts everything back (the sandbox proves it byte for byte:
      [testing.md](testing.md))
