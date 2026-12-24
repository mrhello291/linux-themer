# Using themer

Everyday use, task by task. What each area offers (Shell, Icons, Fonts …) is in
[areas.md](areas.md), and extensions have their own page,
[extensions.md](extensions.md).

- [Install](#install)
- [Apply a profile](#apply-a-profile)
- [Switch to another profile](#switch-to-another-profile)
- [Remove it](#remove-it)
- [When you change something yourself](#when-you-change-something-yourself)
- [See and choose every part: `themer ui`](#see-and-choose-every-part-themer-ui)
- [The same from the command line](#the-same-from-the-command-line)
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
flowchart LR
    ID["an id"]:::b1 --> SP["found on the search path"]:::eng
    FO["a profile folder"]:::b1 --> USE
    FP["a folder of profiles"]:::b1 --> ASK{"one profile?"}:::ask
    ASK -->|yes| USE
    ASK -->|"several: asks which<br/>(an error with no terminal)"| USE
    AR["an archive"]:::b3 --> COPY
    URL["a download URL"]:::b3 --> COPY
    GIT["a git repository"]:::b3 --> COPY
    USE["used where it is:<br/>linked, edits show live"]:::eng
    COPY["copied into<br/>~/.local/share/themer/profiles/id"]:::eng --> SP
    classDef b1 fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef b3 fill:#93c5fd,stroke:#1d4ed8,color:#172554
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
```

- **A folder is used where it is.** themer links into it, so your edits show up
  live. If it isn't a folder themer searches, apply says so once: moving or
  deleting it takes the look away (`themer watch enable` then removes it
  cleanly), and `themer path add <its parent>` lists it in `themer list` and
  `themer ui`.
- **An archive or repository is copied in**, so tidying up Downloads doesn't take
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
your own settings, not the first profile's:

```mermaid
sequenceDiagram
    box rgba(14,116,144,0.12) themer
    participant T as themer
    end
    box rgba(21,128,61,0.12) your desktop
    participant S as the accent setting
    end
    box rgba(180,83,9,0.12) themer's records
    participant L as ledger
    end
    Note over S: blue (yours)
    T->>L: apply A: record the original, blue
    T->>S: slate
    T->>L: apply B: keep the original, still blue
    T->>S: teal
    T->>L: remove: read the original
    T->>S: blue again
```

In `themer ui`, the Profiles area does the same with a preview
([below](#switching-profiles-in-the-ui)).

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
stateDiagram-v2
    direction LR
    [*] --> Managed: apply
    Managed --> Released: you change it
    Released --> Managed: themer reclaim
    Managed --> [*]: remove (your original back)
    Released --> [*]: remove (left as you set it)
    classDef managed fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef yours fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    class Managed managed
    class Released yours
```

While it's managed, a re-apply keeps it, or repairs it if it went missing.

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

## See and choose every part: `themer ui`

A profile is made of **areas** (Extensions, Shell, Apps, Icons, Fonts …), and each
area of **items**: one extension, one icon pack, one font, one app. `themer ui`
shows them all, what each one changes, and whether that's still in place:

```
 themer · Graphite (graphite) · applied                                         ? help
┌─ Areas ─────────┐┌─ Extensions · GNOME Shell extensions: installed, switched on and set up ─┐
│ ● Profiles    1 ││ In Graphite                                                               │
│ ● Extensions  6 ││ [x] User Themes                        applied                            │
│ ● Shell       1 ││ [ ] Blur My Shell                      off                                │
│ ● Apps        5 ││ [x] Dash to Dock                       applied                            │
│ ● Icons       3 ││ [x] Crisp zoomed icons                 applied                            │
│ ● Fonts      10 ││ [x] Graphite lock screen               applied                            │
│ ● Wallpaper   3 ││ [x] Graphite slate for Blur My Shell   applied                            │
│ ● Sounds     16 ││ Installed here · Space adds one to the profile                            │
│ ● Settings    1 ││  ·  Apps Menu                          off                                │
│ ● Launchers   1 ││  ·  Auto Move Windows                  off                                │
│                 │└───────────────────────────────────────────────────────────────────────────┘
│                 │┌─ User Themes ─────────────────────────────────────────────────────────────┐
│                 ││ extensions/user-theme@gnome-shell-extensions.gcampax.github.com           │
│                 ││ Loads the Graphite shell theme (ships with Ubuntu)                        │
│                 ││ from installed with the system                                            │
│                 ││ state: applied                                                            │
│                 ││                                                                           │
│                 ││ What it changes (2):                                                      │
│                 ││ ok   list /org/gnome/shell/enabled-extensions += user-theme@gnome-shell-… │
│                 ││ ok   list /org/gnome/shell/disabled-extensions -= user-theme@gnome-shell… │
└─────────────────┘└───────────────────────────────────────────────────────────────────────────┘
 Space switch · Enter details · a apply · ? keys and marks · q quit
```

(Captured from the sandbox, with Blur My Shell switched off.)

### Keys

| key | does |
|---|---|
| ↑ ↓ (j k) | move |
| → ← Tab | areas · items · details |
| Enter | what the item changes: every link and setting, each checked live |
| Space (x) | switch the item or area off or on; on a pick, pick it |
| s | save the switches |
| a | save, show what an apply would change, ask, apply, come back |
| u | drop unsaved switches |
| r | read the profile and what's in place again (asks if something isn't saved) |
| q | quit (asks if something isn't saved) |
| `[` `]` | move an icon pack, a fallback font or a city up or down |
| `/` | find an icon (Icons) |
| `e` | type other keys for a shortcut (Shortcuts); Enter on an empty line: as it comes |
| `p` | play the selected sound (Sounds) |
| 1 2 | answer a conflict (Extensions → Conflicts) |
| ? | every key, mark and state |

### Marks

| mark | means |
|---|---|
| `[x]` / `[ ]` | an item that's on / that you switched off |
| `(•)` / `( )` | the pick in use / another option (where GNOME uses one: a shell theme, a pointer, a font) |
| ` - ` | part of its area, can't be switched alone (the icon theme themer builds) |
| ` i ` | a check that changes nothing (Apps → Snap apps) |
| ` · ` | installed here, not part of the profile (Space adds it) |
| ` ✗ ` | kept off, or can't run here |
| ` ? ` | a decision to make |
| ` + ` | adds something: Space or Enter, then type (Widgets → Add a city) |

### States

| an item is | means |
|---|---|
| `applied` | everything it does is in place |
| `out of date` | applied; the next apply updates it |
| `not applied` | none of it is in place |
| `partly applied` | some of its changes are in place |
| `needs repair` | something it did went missing |
| `changed by you` | released (see [above](#when-you-change-something-yourself)) |
| `can't be read` | a file it's in can't be read; themer leaves it alone until it can ([above](#when-you-change-something-yourself)) |
| `off` | you switched it off |
| `off, still applied` | switched off; the next apply undoes it |
| `off at the next apply` | switched off; the next apply is what switches it off (a shortcut, a widget) |
| `as it comes`, `shown` | on, and there's nothing to change for it (a shortcut, a widget) |

Each of its changes says `ok`, `to apply`, `to update`, `to undo` or `yours`.

Browsing changes nothing, and works offline from what's already downloaded. An
area whose downloads aren't cached yet says so.

### Switching profiles in the ui

The first area, **Profiles**, lists every profile themer can find, plus the
applied one wherever it lives. `(•)` marks the applied one, and "shown here" the
one the other areas are showing.

- **Space** shows a profile in the other areas. Nothing changes yet, and the title
  bar says it isn't applied.
- **a** switches to the profile shown, after showing what changes and asking.
- **Add a folder, archive or URL…** takes anything `themer apply` takes. A folder
  of profiles is added to the folders themer searches.

With unsaved switches, Space asks you to save or drop them first: switches belong
to the profile shown. With nothing applied and no profile named, `themer ui`
starts on Profiles.

## The same from the command line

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
the same way. For each file, the overlay's copy wins. It lives outside the profile,
so a `git pull` of the theme never touches it.

```mermaid
flowchart LR
    B["base profiles (extends)"]:::b1 --> P["the profile"]:::b2 --> O["your overlay"]:::b3 --> R["what's applied:<br/>for each file, the top layer wins;<br/>tables merge key by key"]:::desk
    classDef b1 fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef b2 fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef b3 fill:#93c5fd,stroke:#1d4ed8,color:#172554
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
```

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
