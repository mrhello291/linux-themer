# Using themer

Everyday use, task by task. Every command is in [commands.md](commands.md), what each area offers (Shell, Icons,
Fonts …) in [areas.md](areas.md), and extensions have their own page, [extensions.md](extensions.md).

- [Install](#install)
- [Apply a profile](#apply-a-profile)
- [Switch to another profile](#switch-to-another-profile)
- [Remove it](#remove-it)
- [When you change something yourself](#when-you-change-something-yourself)
- [See and choose every part](#see-and-choose-every-part)
- [Your own layer: the overlay](#your-own-layer-the-overlay)
- [Is everything healthy?](#is-everything-healthy)
- [Keeping a profile current](#keeping-a-profile-current)
- [Remove the theme when its folder is deleted](#remove-the-theme-when-its-folder-is-deleted)
- [Uninstall themer](#uninstall-themer)
- [Where things live](#where-things-live)

## Install

```console
$ git clone https://github.com/mrhello291/linux-themer && cd linux-themer
$ ./install.sh          # engine copied to ~/.local/share/themer/engine
$ ./install.sh --dev    # engine linked to the clone instead (for working on themer)
```

`install.sh` checks for Python 3.11+, PyGObject, `dconf` and `gsettings`, and
refuses to run as root (themer changes your own desktop). It puts `themer` in
`~/.local/bin` and adds the clone's `profiles/` to the folders themer searches
(`themer path list`). Nothing comes from pip.

One profile comes along: **Graphite**, the example. It's a repository of its own, so
`install.sh` fetches it into `profiles/graphite` when a plain `git clone` left that folder
empty. Other profiles are repositories too: `themer add <git URL>`, or clone them into
`profiles/`, which git ignores. ([why](design-decisions.md#every-profile-is-its-own-repository))

> **Why copy the engine?** If `themer` ran from the clone, deleting the clone
> would delete the only thing that can take the theme off again.
> ([decision](design-decisions.md#the-engine-lives-outside-the-clone))

## Apply a profile

```console
$ themer apply graphite --dry-run     # every change it would make, nothing changed
$ themer apply graphite
```

### Name it however you have it

Every command that takes a profile accepts any of these, from any folder:

```console
$ themer apply graphite                        # an id, from the folders themer searches
$ themer apply ~/themes/my-look                # a profile folder
$ themer apply ~/themes                        # a folder of profiles: its only one, or asks which
$ themer apply ~/Downloads/look.tar.gz         # an archive (.zip, .tar.*)
$ themer apply https://example.org/look.zip    # a download of one
$ themer apply https://github.com/you/look     # a git repository (git+…@v1.2 for one release)
```

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    A["A folder,<br/>or the name of one"]:::b1 --> B["Used where it is:<br/>your edits show at once"]:::eng --> E["Applied"]:::desk
    C["An archive, a link<br/>or a git repository"]:::b3 --> D["Copied in: you can<br/>delete the download"]:::eng --> E
    classDef b1 fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef b3 fill:#93c5fd,stroke:#1d4ed8,color:#172554
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
```

- **A name (id)** is looked for in the folders themer searches (`themer path list`).
- **A folder of profiles** with several in it: themer asks which one. With nobody to ask, such as in a script,
  it's an error.
- **A folder is used where it is.** themer links into it, so your edits show up
  live. If it isn't a folder themer searches, apply says so once: moving or
  deleting it takes the look away (`themer watch enable` then removes it
  cleanly), and `themer path add <its parent>` lists it in `themer list` and
  `themer ui`.
- **An archive or repository is copied in**, to `~/.local/share/themer/profiles/`, so tidying up Downloads doesn't take
  the look away. After that it's applied by its id. Fetching the same source again
  updates the copy when it changed (`… is already this commit` when it didn't).
  themer never replaces a folder there that it didn't fetch.
- **Nothing in a profile runs while it's fetched.** `themer add <source>` fetches
  without applying.

### Reading the output

Each line is one change, and the verb says what kind:

```console
$ themer apply graphite --dry-run
would apply Graphite (graphite)
  (linked) ~/.local/share/gnome-shell/extensions/blur-my-shell@aunetx → ~/.local/share/themer/store/extensions/blur-my-shell@aunetx/v78-…
  (listed) /org/gnome/shell/enabled-extensions += blur-my-shell@aunetx
  (listed) /org/gnome/shell/enabled-extensions -= ubuntu-dock@ubuntu.com
  (linked) ~/.themes/Graphite → ~/linux-themer/profiles/graphite/shell/Graphite
  (set)    /org/gnome/shell/extensions/user-theme/name = 'Graphite'
  (built)  ~/.local/share/themer/generated/graphite/icons/Graphite
  (set)    /org/gnome/desktop/interface/font-name = 'Mona Sans 10.5'
  (linked) ~/.config/gtk-4.0/gtk.css → ~/linux-themer/profiles/graphite/gtk-4.0/gtk.css
  (set)    ~/.local/share/flatpak/overrides/global [Context] filesystems += xdg-data/icons:ro
  …
✓ graphite: 137 applied
```

| verb | means | undone as |
|---|---|---|
| `linked` | a symlink into the profile (or themer's store) | `unlinked` |
| `copied` | a copy, where a link can't be followed (Flatpak, snap) | `removed` |
| `set` | a setting or a config key | `restored` |
| `listed` | an item added to (`+=`) or taken from (`-=`) a list setting | `unlisted` |
| `built` | something themer generates (the icon theme, a fontconfig rule) | `removed` |
| `wrote` | a marked block inside a file you also use | `removed` |
| `ran` | a profile's script, after you agreed | `undid` |

Run it again and everything is `unchanged`. Edit the profile and run it again,
and only what changed is updated.

### What takes effect when

| change | takes effect |
|---|---|
| wallpaper, icons, pointer, sounds, app colours (GTK, Qt), settings | at once |
| extensions: on, off, a new version, any of their settings | at your next login |
| the dock, a profile's shortcuts and desktop widgets (they belong to extensions) | at your next login |
| the shell theme | at your next login |
| font files and font rules, and the name of a font that isn't installed yet | at your next login |
| environment variables (`env/`, an app's `env.conf`, Qt's) | at your next login |

It's the same in `themer ui`, with `--apply`, and for `remove`. themer tells you what waits:

```console
$ themer apply graphite
…
• Fonts, extensions, the shell theme and extension settings change when you log in next.
```

- **Until then** you see a mix: the new wallpaper and icons, the old top bar and fonts.
- **Changed your mind?** Apply the old profile again. Nothing waits any more.
- **No desktop running** (a console, SSH)? Then everything changes at once.
- **If it didn't work at the login**, the desktop still starts. `themer status` says so, and
  `themer apply` tries again at the next one.

([why](design-decisions.md#fonts-and-extensions-wait-for-the-login))

## Switch to another profile

`themer apply other-profile` switches directly. Things both profiles share are
updated in place, things only the old one had are undone, and things only the new
one has are added.

**"Before" always means before themer.** Removing the second profile restores
your own settings, not the first profile's. Say your accent colour is blue:

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    B["blue<br/>your own"]:::you -->|"apply A"| S["slate"]:::src -->|"apply B"| T["teal"]:::src -->|"remove"| E["blue again"]:::you
    E ~~~~ pad[" "]:::pad
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef pad fill:none,stroke:none,color:transparent
```

themer writes your blue down once, at the first apply, and keeps it through every switch.

In `themer ui`, the Profiles area does the same with a preview
([more](themer-ui.md#switching-profiles-in-the-ui)).

## Remove it

```console
$ themer remove             # undo everything the applied profile changed
$ themer remove graphite    # the same, after checking Graphite is the one applied
$ themer remove --dry-run   # what it would undo
```

Only one profile is applied at a time, so there's nothing to choose: naming one
only checks it. To go from one profile to another, apply the other one;
switching undoes what the first changed and doesn't need a `remove` first.

This works from the ledger in `~/.local/state/themer/`, never from the profile
folder, so it also works after you deleted or moved the profile.
`~/.local/state/themer/uninstall.sh` does the same without the `themer` command.

Its fonts, extensions and shell theme go at your next login; the rest goes at once.
([details](design-decisions.md#fonts-and-extensions-wait-for-the-login))

## When you change something yourself

Change a setting the profile set, or replace a file it linked, and the next themer
command notices. That item is **released**: themer stops managing it, leaves it as
you set it on `remove`, and skips it on later applies.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    M["themer<br/>looks after it"]:::eng -->|"you change it"| Y["It's yours:<br/>themer leaves it alone"]:::you
    Y -->|"themer reclaim"| M
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
```

While themer looks after it, a re-apply keeps it, or repairs it if it went missing, and `remove` puts your original
back. Once it's yours, `remove` leaves it as you set it.

```console
$ themer status               # counts released items
$ themer doctor               # lists them, with their ids
$ themer reclaim              # give everything back to the profile
$ themer reclaim '<id>'       # or one
```

**Settings a look depends on.** A profile can name a few settings its look breaks
without (its `[requires.settings]`). Graphite is made for dark style, so switching
GNOME to light leaves its shell and GTK 3 themes dark. Change one of those and
it's still yours, but `apply`, `status` and `doctor` say what it breaks:

```console
$ themer status
  ! you changed color-scheme, which Graphite depends on: its shell and GTK 3 themes are
    dark only, so in light style they stay dark while … (`themer reclaim '…color-scheme'`)
```

**A file themer can't read.** themer sets single keys in some files of yours, such as
GTK's `settings.ini`. If one gets a mistake in it, or can't be opened, themer says so,
leaves that file as it is, and does everything else. Correct the file and apply again.
Nothing is released meanwhile, and `doctor` lists the file until then.
([why](design-decisions.md#a-file-themer-cant-read-stops-only-itself))

> **Why not just set it back?** Because then you couldn't change it at all. themer
> can't tell your change from an app's, and overwriting either would be worse.
> ([decision](design-decisions.md#you-win))

## See and choose every part

A profile is made of **areas** (Extensions, Shell, Apps, Icons, Fonts …), and each
area of **items**: one extension, one icon pack, one font, one app. `themer ui` shows
them all, what each one changes, and whether that's still in place. Space switches a part off or
picks another, and `a` shows what would change before it applies. Keys, marks and states:
**[themer-ui.md](themer-ui.md)**.

The same from the command line:

```console
$ themer show                                   # every area and item
$ themer show extensions                        # one area, with descriptions
$ themer show extensions/blur-my-shell@aunetx   # one item and everything it changes
$ themer show --json                            # for scripts
$ themer disable extensions/blur-my-shell@aunetx apps/ptyxis
$ themer disable apps                           # a whole area
$ themer enable extensions/blur-my-shell@aunetx --apply
$ themer pick shell                             # list the options where one is used
$ themer pick shell Graphite-Solid --apply      # pick one
$ themer shortcuts set toggle-power super+p     # other keys for a shortcut
$ themer cities add Lisbon --apply              # a city for the weather
```

Item keys are the last column of `themer show`; the full list is in
[profile-format.md](profile-format.md#item-keys).

**Switching changes nothing on the desktop until the next apply.** It only writes
to your overlay. At the next `themer apply`, whatever a switched-off item had done
is undone exactly like `themer remove` would: links removed, your earlier settings
restored. ([why it works that way](design-decisions.md#switching-off-happens-before-planning))

## Your own layer: the overlay

`~/.config/themer/overlay/<profile>/` is your layer on top of the profile, laid out
the same way. It lives outside the profile,
so a `git pull` of the theme never touches it.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    B["What the profile<br/>builds on"]:::b1 --> P["The profile"]:::b2 --> O["Your overlay"]:::b3 --> R["What you see"]:::desk
    R ~~~ pad[" "]:::pad
    classDef b1 fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef b2 fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef b3 fill:#93c5fd,stroke:#1d4ed8,color:#172554
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef pad fill:none,stroke:none,color:transparent
```

Each layer goes on top of the one before. For each file the top one wins, and the tables of `theme.toml` merge key by
key.

### Adding is dropping in

Put the thing in the folder for its area and run `themer apply`. It's listed under
"Added by you":

| drop in | becomes |
|---|---|
| `extensions/<uuid>/` (with `metadata.json`) | an extension, linked and switched on |
| `apps/<name>/` | an app's settings and files |
| `icons/packs/<Name>/` | an icon pack, at the top of the order |
| `fontconfig/*.conf` | your own font rules |
| `dconf/*.ini` | settings |
| `launchers/*.desktop`, `launchers/autostart/*.desktop` | launchers, ones started at login |
| `shell/<Name>/`, `wallpapers/<picture>`, `sounds/<Name>/` | an option to pick (`themer pick shell <Name> --apply`) |

To take one out, delete it (or switch it off, which keeps it) and apply again.

### overlay.toml

`themer ui`, `enable`, `disable`, `pick`, `shortcuts`, `cities`, `resolve` and `icons` write your choices
here. You can edit it by hand too: themer writes only the lines of what changed and keeps
your comments and other lines. A comment on an entry's own line goes when that entry goes.

```toml
[disable]                                   # items you switched off
items = ["extensions/blur-my-shell@aunetx", "apps/ptyxis"]

[add]                                       # installed extensions you added
extensions = ["caffeine@patapon.info"]

[choose]                                    # your pick, where GNOME uses one
shell = "Ember"                             # the shell theme
cursor = "yours"                            # leave the pointer as you have it
"icons/Graphite-Colloid" = "Light"          # a pack's variant
"fonts/monospace" = "Fira Code 10"          # a role's font
"fonts/size" = "1.25"                       # the text size
wallpaper = "Dusk"
"sounds/alert" = "Deepin"

[order]                                     # first first: the first that has it wins
icons = ["Numix-Circle", "Graphite-Colloid"]
fonts = ["Symbols Nerd Font", "Noto Color Emoji"]   # fallbacks

[prefer]                                    # one icon from a pack that wouldn't win it
firefox = "Graphite-Colloid"

[shortcuts]                                 # other keys for what the profile brings
"nova-power@linux-themer/toggle-power" = "<Super>p"

[cities]                                    # the weather's, in this order
Oslo = [59.91, 10.75]
Lisbon = [38.73, -9.15]

[resolve]                                   # your answers to extension conflicts
"dash-to-dock@micxgx.gmail.com" = "mine"    # or "profile"
"ubuntu-dock@ubuntu.com" = "off"            # or "keep"

# Anything theme.toml can hold, added on top:
[[extension]]
uuid = "clipboard-indicator@tudmotu.com"    # from extensions.gnome.org
source = "ego"

[settings]
"/org/gnome/desktop/interface/clock-show-seconds" = "true"
```

## Is everything healthy?

```console
$ themer status            # what's applied, and a quick health count
$ themer doctor            # problems only
$ themer doctor --all      # everything
$ themer doctor --online   # also ask extensions.gnome.org for newer extensions
$ themer doctor --fix      # re-apply to repair what can be repaired
$ themer doctor --json     # for scripts
```

`doctor` checks:

- every link, file and setting themer owns (missing, dangling, out of date)
- what you changed (released), and what that breaks if the look depends on it
- whether the profile changed since it was applied
- what the running GNOME Shell says about each extension (active, error with its
  message, out of date)
- whether fonts are visible to fontconfig and required themes are installed
- whether GNOME was upgraded since the theme was applied
- which snap apps can only partly follow the theme

## Keeping a profile current

```console
$ themer list                    # profiles themer can find
$ themer add <source>            # fetch a profile (git, archive, URL) without applying
$ themer path list|add|remove    # the folders themer searches
$ themer new my-look             # start a profile from a template
$ themer lock [profile]          # pin extension versions and download hashes in themer.lock
$ themer update [uuids]          # move extensions to their newest releases, then re-apply
```

Commit `themer.lock` with a profile and everyone gets exactly the same extensions
and downloads.

## Remove the theme when its folder is deleted

```console
$ themer watch enable
$ themer watch disable
```

This adds a systemd user path unit that watches the profile folder. When the
folder disappears, everything is removed.

## Uninstall themer

```console
$ themer self-uninstall          # removes the applied profile, then themer
$ themer self-uninstall --purge  # also your config, overlays and the download cache
```

A file of yours that themer had moved aside goes back to its place. If you've put something
newer there since, the older one stays in `~/.local/state/themer/backups/` (with `--purge`
too), and themer says where. Delete it if you don't need it.

## Where things live

| path | what |
|---|---|
| `~/.config/themer/config.toml` | the profile search path, modules turned off for every profile |
| `~/.config/themer/overlay/<profile>/` | your layer |
| `~/.local/share/themer/engine/` | the installed engine |
| `~/.local/share/themer/profiles/` | profiles themer fetched, and `themer new`'s |
| `~/.local/share/themer/store/` | unpacked downloads and builds (a cache) |
| `~/.local/share/themer/generated/` | the combined icon theme and other built folders |
| `~/.local/state/themer/` | the ledger, journal and backups of what themer moved aside |
| `~/.cache/themer/downloads/` | verified downloads, by sha256 |

To turn a module off for every profile, in `config.toml`:

```toml
[modules]
flatpak = false
```

The full layout, file by file, is in [architecture.md](architecture.md#files-on-disk).
