# Profile format

A profile is a folder with a `theme.toml` and any of the sub-folders below.
Most of a theme is just files in the right place. `theme.toml` holds metadata,
plus anything that has to come from outside the folder.

```
my-theme/
  theme.toml            metadata, downloads, extensions, settings (below)
  themer.lock           written by `themer lock`: pinned versions and hashes
  shell/<Name>/         a shell theme, laid out as a GNOME theme folder:
                        shell/<Name>/gnome-shell/gnome-shell.css (+ assets); one or more
  gtk-3.0/  gtk-4.0/    gtk.css + assets → ~/.config/gtk-*; settings.ini keys
                        (gtk-3.0/settings.ini's gtk-theme-name is the GTK 3 theme)
  qt/                   Qt apps: an app folder (below) for every Qt app
  apps/<name>/          one app: app.toml, dconf.ini, env.conf, config/, scripts (below)
  icons/overrides/      your own icons, laid out like a theme: scalable/apps/foo.svg
  icons/aliases.txt     "app-icon-name  existing-icon-name" per line
  icons/packs/<Name>/   an icon pack as a folder (a downloaded theme, as it is), or one
                        folder per variant in it
  icons/cursors/<Name>/ a pointer as a folder
  extensions/<uuid>/    shell extensions shipped with the profile; a folder with a
                        metadata.json is enough (an [[extension]] only to set it up)
  extensions.d/         settings for extensions: <name>.ini (dconf dump format) or
                        <name>-anything.toml (like dconf/*.toml); <name> is the uuid
                        or the part before '@', and the settings belong to that extension
  dconf/*.ini           any other settings (dconf dump format)
  dconf/*.toml          dictionary entries and list items (see below)
  fonts/                font files shipped with the profile
  fontconfig/*.conf     your own fontconfig rules → ~/.config/fontconfig/conf.d/60-themer-*.conf
  launchers/*.desktop   launchers of the profile's own → ~/.local/share/applications
  launchers/autostart/*.desktop   started when you log in → ~/.config/autostart
  env/*.conf            → ~/.config/environment.d/ (read at login), not about one app
  home/                 mirrors $HOME: home/.foo → ~/.foo (an app's config is better in apps/)
  wallpapers/           wallpapers: a picture straight in it (named after the file), or a
                        <Name>/ folder for a light/dark pair or a wallpaper.toml
  sounds/<Name>/        a sound set, laid out as a freedesktop sound theme (index.theme + sounds)
  scripts/<name>/       a script for anything else: apply, remove, check (run only with consent)
  dev/                  your own authoring tools; themer ignores it
```

Any sub-folder can also come from a profile you `extend`, or from the user's
overlay (`~/.config/themer/overlay/<id>/`). For each file, the last layer wins.

## theme.toml

Unknown sections or keys are errors, so a typo can't silently do nothing.

### [theme]

```toml
[theme]
name = "Graphite"                 # required
id = "graphite"                   # default: the folder name
version = "1.0.0"
description = "…"
gnome-shell = ["50"]              # major versions it's made for (doctor warns otherwise)
extends = ["base"]                # profiles whose layers sit underneath this one
license = "GPL-3.0-or-later"
homepage = "https://…"
```

### [requires]

Things the profile needs but doesn't ship. Nothing is installed; `doctor`
reports anything missing, with an install hint.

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

Changing a setting named in `[requires.settings]` works like changing any
other: it's yours now, and themer leaves it. But `apply`, `status` and
`doctor` then say what it breaks and how to hand it back (`themer reclaim`),
and the Settings area marks it. Name only the settings the look really breaks
without, not every setting the profile has an opinion on. `doctor` warns about
one the profile doesn't set (a typo, or its file switched off).

### Shell

```toml
[shell]
default = "Graphite"              # used until the person picks another; default: the first
```

A profile can ship several shell themes, one folder each, named by the folder:

```
shell/
  Graphite/gnome-shell/gnome-shell.css         (+ the svgs it uses)
  Graphite-Solid/gnome-shell/gnome-shell.css
```

GNOME uses one at a time. Each is linked as it is (`~/.themes/Graphite` →
`shell/Graphite`, so edits are live), all of them, so switching is instant. The
one in use is the person's pick (`themer pick shell <Name>`, Space in `themer
ui`, kept in their overlay as `[choose] shell = "<Name>"`), else `[shell]
default`. People can add themes of their own for the profile: a theme folder
in their overlay's `shell/` (or in the profile's) is listed and linked the same
way, marked as added. Only these are listed; themes elsewhere on the computer
aren't the profile's. A shell theme is CSS and its assets, nothing that runs.

### Apps

`themer show` and `themer ui` list everything about apps in one area, Apps, in
three groups:

| group | what | from |
|---|---|---|
| Every app | GTK 3, GTK 4 / libadwaita, Qt | `gtk-3.0/`, `gtk-4.0/`, `qt/` |
| Sandboxed apps | Flatpak apps can see the theme; how far it reaches snap apps (a check) | `[flatpak]`; nothing to set for snaps |
| Single apps | one app each, yours from the overlay marked as added | `apps/<name>/` |

**GTK.** `gtk-3.0/` and `gtk-4.0/` are GTK's own folders. Their `gtk.css` is
**linked** when the user has none, so edits stay live. If they already have
their own, `auto` puts the profile's CSS in a marked block at the top of their
file. It's inlined, not `@import`-ed, because snap apps can't follow a relative
import out of their confinement. `settings.ini` keys are merged into the
user's, one by one. The GTK 3 theme is GTK's own setting there:

```ini
# gtk-3.0/settings.ini
[Settings]
gtk-theme-name=Yaru-sage-dark
```

GNOME doesn't read that line, so themer also sets GNOME's own setting
(`org.gnome.desktop.interface gtk-theme`) from it. The theme and the CSS made
for it are one item, switched together. The theme is installed by the system,
not shipped: list it in `[requires] gtk-themes`.

```toml
[gtk]
mode = "auto"                     # how gtk.css is placed: auto | link | block
settings = { gtk-hint-font-metrics = true }   # more keys, for both settings.ini files
```

**An app folder** (`apps/<name>/`, and `qt/` for every Qt app) holds any of:

```
apps/ptyxis/
  app.toml        name, description, and id: the app's launcher name(s)
  dconf.ini       its settings, dconf dump format ({placeholders} allowed)
  env.conf        session environment variables (environment.d, read at login)
  config/         files for ~/.config, put where each installed copy reads them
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

An app that isn't installed changes nothing and is shown as "not installed
here"; the next apply after it's installed sets it up. Without an id, an app
folder is set up as if installed with the system (that's how `qt/` works).
`dconf.ini` settings go to dconf whichever way it's installed. Folder names
`gtk-3.0`, `gtk-4.0`, `gtk-settings`, `qt`, `flatpak` and `snap` are taken.

**Snap apps** have nothing themer can set. Their row is a check: it shows which
snaps are installed and whether the theme reaches them. Snaps take GTK themes
from the gtk-common-themes snap, and can't read `~/.local/share/icons` or
`~/.icons`, so icon and cursor themes that aren't in that snap don't reach the
inside of their windows (their launchers still get the theme's icons).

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

**The order decides.** For each icon name, the first that has it wins: the
profile's own icons (`icons/overrides/`, `icons/aliases.txt`), then the packs in
order: `[[icons.pack]]` as written, then `icons/packs/` folders. Packs the person
adds in their overlay come first. Their `[order] icons = […]` changes the order,
and `[prefer]` takes single icons from a pack that wouldn't win them.

**themer decides every icon itself.** It builds one theme holding a link to each
winning icon, in a folder per pack that keeps that pack's folder settings
(sizes, scalable or not). The packs' own fallbacks go last. So GTK 3, GTK 4,
GNOME Shell and Qt all show the same icon. Left to their own lookup, they
don't: GTK searches a pack's own fallbacks (Adwaita) before the next pack, and
takes an icon a pack has only as a 16px bitmap over a later pack's scalable one.
themer reports both cases instead: a pack that supplies nothing, and app icons
won only as a small bitmap (`themer icons prefer` takes the other pack's).

Each pack is built once into the store and also linked to
`~/.local/share/icons/<name>`. A theme folder dropped into `icons/packs/<Name>/`
is used as it is. Only the folders its `index.theme` lists count, as for GTK.

**Variants** are versions of one pack (Colloid's Dark and Light). A build step
with `variant = "Dark"` (or a list) belongs only to that variant. In a folder
pack, each variant is a sub-folder with its own `index.theme`. The person picks
one (`themer pick icons/<pack> <Variant>`); only the picked variant is built.

**The pointer** isn't combined with anything: GNOME uses one. Pointers are
`[[icons.pack]]` with `kind = "cursor"`, or `icons/cursors/<Name>/` folders.
`[icons] cursor` names the default, and may name one the system has. The person
picks (`themer pick cursor <Name>`), or picks `yours`: themer leaves the pointer
as it is. (A pack named like `[icons] cursor` is a pointer even without `kind`.)

### Build steps

These assemble a download without running its install script:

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

`replace` edits regular files; with `follow = true` it also edits the files
that matched symlinks point to. `copy` paths are relative to the download, and
everything else is relative to the output. No step can reach outside those.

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

Each role (interface, documents, monospace, window titles) uses one font, so
each is a pick: the profile's options for it, "Same as interface" for documents
and window titles, and "Leave mine". The user's pick is kept in the overlay as
`[choose] "fonts/monospace" = "Fira Code 10"` (`"yours"` leaves the setting as
they have it). The text size (`"fonts/size"`) and smoothing
(`"fonts/smoothing"`) are picks the same way.

- **Smoothing** also sets `font-rendering` to `manual`: since GNOME 47, hinting and
  antialiasing are ignored unless it is. The older `hinting = "slight"` /
  `antialiasing = "grayscale"` keys still work and are read as the matching choice
  (another combination is offered as "The profile's: …").
- **Window titles** set `titlebar-uses-system-font` too: false with a font of
  their own (GNOME ignores `titlebar-font` otherwise), true for "Same as interface".
- **Every app.** Browsers, Electron apps and terminals left on their defaults
  don't read GNOME's settings; they ask fontconfig for `sans-serif` or
  `monospace`. A rule written from the picks
  (`~/.config/fontconfig/conf.d/61-themer-fonts.conf`) makes those names (and
  `system-ui`) mean the interface and monospace fonts. It comes after the
  profile's own rules (`60-themer-*`), so those can still change it.
- **Fallbacks** are for characters the fonts don't have: the first in the list
  that has one wins (`[order] fonts` in the overlay changes the order). Where
  "every app" put the profile's font first they come right after it, before
  the system's own fonts (some of which draw emoji in black and white);
  elsewhere after everything, since an emoji font first would draw the digits too.
- **Checks.** When a role's font isn't installed, fontconfig quietly gives
  another; `themer show`, `themer ui` and `themer doctor` say which. A `[[font]]`
  no role or fallback uses is marked "used by nothing".

### Wallpaper

```toml
[wallpaper]
default = "Graphite"              # used until the person picks another; default: the first
options = "zoom"                  # how pictures are fitted (zoom, centered, scaled, spanned …)
in-settings = true                # list them in GNOME Settings → Appearance (the default)
```

A profile can ship several wallpapers, one folder each, named by the folder.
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

A folder with several pictures and no `light.*`/`dark.*` (or `light`/`dark` in
`wallpaper.toml`) isn't listed: themer can't tell which to use, and `doctor`
says so. Pictures are used where they are, in the profile or the overlay, so an
edit shows at once. GNOME 50's lock screen draws the same picture, blurred;
there's no separate lock-screen picture to set.

GNOME uses one at a time: the person's pick (`themer pick wallpaper <Name>`,
Space in `themer ui`, `[choose] wallpaper = "<Name>"` in their overlay), else
`[wallpaper] default`. "Leave the wallpaper as you have it" (`themer pick
wallpaper yours`) keeps theirs. Wallpapers they add for the profile go in their
overlay's `wallpapers/`, the same way, and are listed as added. When a picture
and a folder have the same name, the folder is used. Pictures elsewhere on
the computer aren't the profile's and aren't listed.

The profile's wallpapers are also offered in GNOME Settings → Appearance
(`~/.local/share/gnome-background-properties/themer-<id>.xml`, removed with the
profile). Picking one there counts as changing the setting yourself, like
any setting changed outside themer.

The older form, `[wallpaper] file = …` and `dark = …`, is an error that says
how to move the pictures into a folder.

### Sounds

```toml
[sounds]
default = "Ocean"                 # the set for everything else; default: the first set
alert = "elementary"              # an event's default: a set, or "<set>/<variant>"
done = "Ocean/outcome"
```

A profile ships sound sets, one folder each, laid out as a freedesktop sound
theme (a downloaded one can be dropped in as it is):

```
sounds/
  Ocean/index.theme                 [Sound Theme] Name=, Comment=, Directories=stereo
  Ocean/stereo/bell.oga …           named as GNOME plays them (.oga, .ogg or .wav)
  Ocean/stereo/complete-outcome.oga <name>-<variant>: one more option for that event
  Ocean/CREDITS                     anything else in the folder is ignored
```

Each event GNOME 50 plays is a pick of its own (`themer pick sounds/alert
Deepin`, `[choose] "sounds/alert"`), offered by every set that has a sound for
it. A set's sound for an event can go under any of the event's names. A second
one goes under a name plus `-<variant>`, the more specific form of a name in
the freedesktop spec, which is picked as `<set>/<variant>`:

| event (`sounds/…`) | when GNOME plays it | names |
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
default in `[sounds]` takes the everything-else set's own sound for it, or the
first set that has one.

Applying builds one theme, `~/.local/share/sounds/themer-<id>/`: every name of
every event linked to its pick, the rest of the everything-else set's sounds,
and an `index.theme` that inherits freedesktop. GNOME's sound theme
(`org.gnome.desktop.sound theme-name`) is set to it. `themer pick sounds
yours` leaves the sound theme as the person has it (events included). That
matters for an alert sound chosen in GNOME Settings: Settings makes a theme of
its own for it (`__custom`), so the profile's sounds replace that alert sound
while the profile is applied. Sets added in the overlay's `sounds/<Name>/` are
offered like the profile's, and a file there with the name of one in a
profile's set replaces it. `__custom` and `yours` can't be used as folder names.
In `themer ui`, `p` plays the selected sound.

### Extensions

An `extensions/<uuid>/` folder with a `metadata.json`, in the profile or the
overlay, is an extension of the profile: dropping one in and applying is
enough to link it and switch it on. An `[[extension]]` entry is only needed for
one that comes from elsewhere (extensions.gnome.org, git, the system), or to set
one up (`enable = false`, a `description`):

```toml
[[extension]]
uuid = "blur-my-shell@aunetx"
source = "ego"                    # extensions.gnome.org, the release for this GNOME version
# source = "local"                # extensions/<uuid>/ in the profile (default when it exists)
# source = "system"               # installed by the distro: just enable it
# source = "git+https://github.com/x/y@<commit>"  with optional subdir = "…"
version = 78                      # optional: insist on a release
enable = true
prefer = "existing"               # the user has another version: recommend theirs (default),
                                  # or "pinned": recommend the profile's (theirs is backed up)
                                  # the user is asked once either way (`themer resolve`)

[conflicts]
disable-extensions = ["ubuntu-dock@ubuntu.com"]   # kept off while the profile is applied
```

A `[conflicts]` extension is listed under "Known incompatibilities"; say what
it clashes with in `[descriptions]` (`"extensions/off:ubuntu-dock@ubuntu.com" =
"Clashes with Dash to Dock …"`). If the profile, or the user's `[add]`, switches
the same extension on, the conflict is dropped.

`source = "installed"` (what a user's `[add]` turns into) installs nothing:
it switches on whatever copy is installed on the machine, and is skipped with a
warning where there's none.

Extension settings go in `extensions.d/<name>.ini` (or `<name>-….toml`), where
`<name>` is the uuid or the part before `@`: `blur-my-shell.ini`,
`blur-my-shell-pipelines.toml`. They belong to that extension, so switching it
off (`themer ui`, `themer disable`) takes its settings with it. Schemas are
compiled when an extension ships without `gschemas.compiled`.

### Settings (dconf)

The simplest way is a `dconf dump`-style file:

```ini
# dconf/desktop.ini: desktop-wide settings
[org/gnome/desktop/interface]
# Dark style
color-scheme='prefer-dark'
accent-color='slate'
```

`themer show dconf` and `themer ui` list each file's keys and what they do: a
`#` comment right above a key, in your words, or else GNOME's own summary of
the key ("Accent color"). The comment at the top of the file describes the
file.

Or inline:

```toml
[settings]
"/org/gnome/desktop/interface/clock-show-seconds" = "true"
```

Values are GVariant text, exactly as `dconf read` prints them. Every key is
owned separately, so the rest of dconf is untouched.

For one entry of a dictionary, or one item of a list, without taking over the
whole key (this can go in theme.toml under `[dconf]`, or in `dconf/*.toml`):

```toml
[dict."/org/gnome/shell/extensions/blur-my-shell/pipelines"]
pipeline_mine = "{'name': <'Mine'>, 'effects': <[]>}"

[list-add]
"/org/gnome/shell/favorite-apps" = ["org.gnome.Nautilus.desktop"]

[list-remove]
"/org/gnome/shell/favorite-apps" = ["yelp.desktop"]
```

#### Placeholders

Some settings live under per-machine paths. Write them with a placeholder and
themer fills it in:

| placeholder | value |
|---|---|
| `{ptyxis.default_profile}` | the default Ptyxis profile id |
| `{gnome-terminal.default_profile}` | the default GNOME Terminal profile (`:id`) |

If a placeholder can't be resolved (Ptyxis was never opened, say), that setting
is skipped and themer says why.

### Other sections

```toml
[env]                             # → a block in ~/.config/environment.d/60-themer-<id>.conf
QT_QPA_PLATFORM = "xcb;wayland"

[launchers]
fix-icons = true                  # launchers with hard-coded image paths get the theme's icon
hide = ["fortune", "snap-store_snap-store"]     # kept out of the app grid and search (by launcher name)
dock = ["org.gnome.Nautilus", "firefox_firefox", "org.gnome.Ptyxis"]   # pinned in the dock, in order

[flatpak]                         # Apps → Flatpak apps
enable = "auto"                   # let flatpak apps see the theme (when flatpak is installed)
expose = ["~/Pictures:ro"]        # extra paths
env = { }                         # [Environment] for every flatpak app

[scripts]
enable = true                     # false: never run this profile's scripts (yours or its apps')

[modules]                         # turn modules off for this profile
launchers = false
```

### Launchers

`launchers/<name>.desktop` files are the profile's own launchers: a web app,
an AppImage, a script with a name and an icon. They're linked into
`~/.local/share/applications`; one with the same name as an installed launcher
replaces it. `{profile}` in a launcher is the folder it's in, so it can start
a script shipped next to it:

```ini
[Desktop Entry]
Type=Application
Name=Notes
Exec={profile}/notes.sh
Icon=accessories-text-editor
```

`launchers/autostart/` holds launchers that start when you log in (linked into
`~/.config/autostart`).

Hiding (`hide`) and the icon fix (`fix-icons`) never change a system launcher:
it gets a copy in `~/.local/share/applications` (marked `X-Themer-Shadow=true`)
that wins over it, deleted again with the profile. A launcher of the user's own
there gets the one key changed instead (`NoDisplay=`, `Icon=`), and restored.
A launcher both hidden and fixed is only hidden. `dock` sets
`/org/gnome/shell/favorite-apps`, the dash's and Dash to Dock's pinned apps;
ones not installed are kept, and show up once they are.

## Items, keys and descriptions

`themer show` and `themer ui` list a profile as areas (one per module) and
items, each with a key. The key is what a user switches off (`themer disable
<key>`, or Space in `themer ui`), so keep keys stable between versions of a
profile:

| item | key |
|---|---|
| an `[[extension]]` (with its `extensions/<uuid>/` and `extensions.d/` settings) | `extensions/<uuid>` |
| a `[conflicts]` extension | `extensions/off:<uuid>` |
| a shell theme (one of `shell/<Name>/`; picked, not switched off) | `shell/<Name>` |
| `gtk-3.0/` (with its GTK theme), `gtk-4.0/`, `[gtk.settings]` | `apps/gtk-3.0`, `apps/gtk-4.0`, `apps/gtk-settings` |
| `qt/`, an `apps/<name>/` folder | `apps/qt`, `apps/<name>` |
| `[flatpak]`; the snap check (always on) | `apps/flatpak`; `apps/snap` |
| an icon pack (`[[icons.pack]]` or `icons/packs/<name>/`) | `icons/<name>` |
| a pack's variant (picked, `[choose] "icons/<name>"`) | `icons/<name>/<variant>` |
| `icons/overrides` + `icons/aliases.txt` | `icons/own` |
| a pointer (picked, `[choose] cursor`); leaving yours | `icons/cursor/<name>`; `icons/cursor/yours` |
| the theme themer builds, and the exceptions (always on with their area) | `icons/theme`, `icons/prefer` |
| a role's font (picked, `[choose] "fonts/<role>"`); text size; smoothing | `fonts/<role>/<font>`, `fonts/size/<n>`, `fonts/smoothing/<name>` |
| "every app", a fallback | `fonts/every-app`, `fonts/fallback/<name>` |
| a `[[font]]`, `fonts/`, a file in `fontconfig/` | `fonts/<family>`, `fonts/files`, `fonts/rules/<file>` |
| a file in `dconf/`, `env/`, `home/` | `dconf/desktop.ini`, `env/x.conf`, `home/.config/app/x` |
| an `extensions.d/` file of an extension the profile doesn't list | `dconf/extensions.d/<file>` |
| `[settings]`, `[dconf]`, `[env]` | `dconf/settings`, `dconf/table`, `env/variables` |
| a `launchers/` file; one in `launchers/autostart/` | `launchers/<name>.desktop`; `launchers/autostart/<name>.desktop` |
| `[launchers]` dock, fix-icons, a hidden one | `launchers/dock`, `launchers/fix-icons`, `launchers/hidden/<name>.desktop` |
| a wallpaper (picked, `[choose] wallpaper`); leaving yours | `wallpaper/<Name>`; `wallpaper/yours` |
| the wallpapers listed in GNOME Settings | `wallpaper/in-settings` |
| a sound set (picked, `[choose] sounds`); leaving yours; an event's sound (`[choose] "sounds/<event>"`) | `sounds/<Name>`; `sounds/yours`; `sounds/<event>/<set>[/<variant>]` |
| a `scripts/<name>/` | `scripts/<name>` |
| a whole area | its module name: `extensions`, `apps`, `icons` … |
| every item of a kind in an area | the start of their keys: `fonts/rules`, `fonts/fallback` |

An overlay's old `wallpaper/picture` switch is read as the Wallpaper area.
An overlay's old `icons/cursor` switch is read as `[choose] cursor = "yours"`,
and `fonts/choices` as "Leave mine" for every font pick. `desktop/…` keys
(App launchers) are read as `launchers/…`, and `fontconfig/…` (Font rendering)
as `fonts/rules/…`; `[desktop-entries]` is now `[launchers]`, and
`[modules] desktop` means `launchers`.
Keys from before Apps (`gtk/gtk-3.0`, `gtk/gtk-4.0`, `gtk/settings`, `gtk`,
`flatpak`, `flatpak/access`) in an overlay's `[disable]` are read as the new ones.

Each item gets a one-line description, from the first of:

1. `[descriptions]` in theme.toml: `"apps/gtk-4.0" = "libadwaita apps: translucent chrome"`
2. `description = "…"` on an `[[extension]]`, `[[font]]` or `[[icons.pack]]`, or in an app's `app.toml`
3. the first sentence of the file's top comment (`# …`, `/* … */`, `<!-- … -->`),
   so a profile's files describe themselves:
   ```ini
   # Ptyxis terminal: 90% opaque, so the frosted wallpaper glows faintly through.
   [org/gnome/Ptyxis/Profiles/{ptyxis.default_profile}]
   opacity=0.90
   ```
4. an extension's own `metadata.json` description

## Scripts

For what the folders above can't express. Each script has a folder: the
profile's own in `scripts/<name>/` (listed in the Scripts area), and an app's
in its app folder (listed with the app, run after its files and settings, and
only when the app is installed).

```
scripts/tidy/
  apply     runs when the profile is applied
  remove    its undo: runs on removal, or when the script is switched off
  check     optional: exit 0 if what apply did is still in place, 1 if not
```

A script is code, so it runs only with `--allow-scripts` or after the person
confirms, and again whenever it changes. Its `remove` and `check` are copied
into themer's state folder at apply time, so removal still works after the
profile folder is gone. themer can't see what a script changes: without a
`remove` script it can't be undone, and `themer show` says so. With a `check`
script, a change that's gone shows as "needs repair" and the next apply runs
the script again; without one, its state is "applied" once it has run.

Scripts get `THEMER_HOME`, `THEMER_DATA`, `THEMER_PROFILE` and `THEMER_DIR`
(their folder) in their environment, and an app's also `THEMER_APP` (its name),
`THEMER_APP_COPIES` (`system:<id> flatpak:<id> snap:<name>`) and
`THEMER_APP_CONFIG` (each copy's config folder, `:`-separated).

The old `hooks/apply` and `hooks/remove` are refused with a message: move them
to `scripts/<name>/apply` and `remove`.

## Pinning

`themer lock` writes `themer.lock`: extension versions (with their
extensions.gnome.org tag and sha256), download hashes and git commits. A
download with neither a `sha256` in theme.toml nor an entry in the lock still
works, but themer warns that it isn't pinned.
