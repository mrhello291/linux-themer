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
  icons/overrides/      your own icons, laid out like a theme: scalable/apps/foo.svg
  icons/aliases.txt     "app-icon-name  existing-icon-name" per line
  extensions/<uuid>/    shell extensions shipped with the profile
  extensions.d/         settings for extensions: <name>.ini (dconf dump format) or
                        <name>-anything.toml (like dconf/*.toml); <name> is the uuid
                        or the part before '@', and the settings belong to that extension
  dconf/*.ini           any other settings (dconf dump format)
  dconf/*.toml          dictionary entries and list items (see below)
  fonts/                font files shipped with the profile
  fontconfig/*.conf     → ~/.config/fontconfig/conf.d/60-themer-*.conf
  env/*.conf            → ~/.config/environment.d/ (read at login)
  home/                 mirrors $HOME: home/.config/foo/bar → ~/.config/foo/bar
  wallpapers/           referenced from [wallpaper]
  hooks/apply, hooks/remove   scripts for anything else (run only with consent)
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
```

### Shell, GTK

```toml
[shell]
default = "Graphite"              # used until the person picks another; default: the first

[gtk]
theme = "Yaru-sage-dark"          # org.gnome.desktop.interface gtk-theme
mode = "auto"                     # how gtk.css is placed: auto | link | block
settings = { gtk-hint-font-metrics = true }   # keys for both settings.ini files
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

`gtk.css` is **linked** when the user has none, so edits stay live. If they
already have their own, `auto` puts the profile's CSS in a marked block at the
top of their file. It's inlined, not `@import`-ed, because snap apps can't
follow a relative import out of their confinement.

### Icons and cursor

```toml
[icons]
theme = "Graphite"                # the combined theme's name (icon-theme setting)
inherits = ["Adwaita", "hicolor"] # fallbacks after the packs
cursor = "Bibata-Modern-Ice"
cursor-size = 24

[[icons.pack]]
name = "Graphite-Colloid"
source = "https://api.github.com/repos/vinceliuice/Colloid-icon-theme/tarball/<commit>"
sha256 = "…"                      # or leave it to themer.lock
strip = 1                         # drop the archive's top folder
steps = [ … ]                     # see "Build steps"; none = use the archive as is
```

Each pack is built once into the store and linked to `~/.local/share/icons/<name>`.
If there are `icons/overrides/`, `icons/aliases.txt` or an `[icons] theme`,
a combined theme is generated:

- its own folders hold the overrides and aliases
- `Inherits=` lists the packs in order, then `inherits`

So several packs work together: the first that has an icon wins.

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
# source and sha256 can be lists, for families that ship as separate files

[fonts]                           # the font settings
interface = "Mona Sans 10.5"
document = "Mona Sans 10.5"
monospace = "JetBrains Mono 10.5"
titlebar = "Mona Sans Semi-Bold 10.5"
hinting = "slight"
antialiasing = "grayscale"
scaling = 1.0
```

### Extensions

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
# dconf/desktop.ini
[org/gnome/desktop/interface]
color-scheme='prefer-dark'
accent-color='slate'
```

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

[desktop-entries]
fix-icons = true                  # launchers with hard-coded image paths get the theme's icon

[flatpak]
enable = "auto"                   # let flatpak apps see the theme (when flatpak is installed)
expose = ["~/Pictures:ro"]        # extra paths
env = { }                         # [Environment] for every flatpak app

[wallpaper]
file = "wallpapers/day.jpg"
dark = "wallpapers/night.jpg"
options = "zoom"

[hooks]
enable = true                     # hooks/apply and hooks/remove (with consent)

[modules]                         # turn modules off for this profile
desktop = false
```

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
| `gtk-3.0/`, `gtk-4.0/`, `[gtk] theme`, `[gtk.settings]` | `gtk/gtk-3.0`, `gtk/gtk-4.0`, `gtk/theme`, `gtk/settings` |
| an `[[icons.pack]]` | `icons/<name>` |
| `icons/overrides` + `icons/aliases.txt` | `icons/own` |
| `[icons] cursor` | `icons/cursor` |
| the combined icon theme (always on with its area) | `icons/theme` |
| `[fonts]`, a `[[font]]`, `fonts/` | `fonts/choices`, `fonts/<family>`, `fonts/files` |
| a file in `dconf/`, `fontconfig/`, `env/`, `home/` | `dconf/desktop.ini`, `fontconfig/x.conf`, `env/x.conf`, `home/.config/app/x` |
| an `extensions.d/` file of an extension the profile doesn't list | `dconf/extensions.d/<file>` |
| `[settings]`, `[dconf]`, `[env]` | `dconf/settings`, `dconf/table`, `env/variables` |
| `[desktop-entries]`, `[flatpak]`, `[wallpaper]`, `hooks/` | `desktop/fix-icons`, `flatpak/access`, `wallpaper/picture`, `hooks/scripts` |
| a whole area | its module name: `extensions`, `icons`, `flatpak` … |

Each item gets a one-line description, from the first of:

1. `[descriptions]` in theme.toml: `"gtk/gtk-4.0" = "libadwaita apps: translucent chrome"`
2. `description = "…"` on an `[[extension]]`, `[[font]]` or `[[icons.pack]]`
3. the first sentence of the file's top comment (`# …`, `/* … */`, `<!-- … -->`),
   so a profile's files describe themselves:
   ```ini
   # Ptyxis terminal: 90% opaque, so the frosted wallpaper glows faintly through.
   [org/gnome/Ptyxis/Profiles/{ptyxis.default_profile}]
   opacity=0.90
   ```
4. an extension's own `metadata.json` description

## Hooks

`hooks/apply` runs after everything else, and `hooks/remove` when the profile
is removed. A hook is code, so it runs only with `--allow-hooks` or after the
person confirms. The remove script is copied into themer's state folder at
apply time, so it still runs after the profile folder is gone. Hooks get
`THEMER_HOME` and `THEMER_DATA` in their environment. Use a hook only for what
the folders above can't express.

## Pinning

`themer lock` writes `themer.lock`: extension versions (with their
extensions.gnome.org tag and sha256), download hashes and git commits. A
download with neither a `sha256` in theme.toml nor an entry in the lock still
works, but themer warns that it isn't pinned.
