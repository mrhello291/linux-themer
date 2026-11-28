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
- environment variables (`env/`)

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

## Seeing what a profile does, and switching parts off

A profile is made of **areas** (extensions, shell theme, GTK apps, icons,
fonts, settings …), and each area of **items**: one extension, one icon pack,
one font, one settings file. `themer ui` shows them all in one full-screen
view:

```
 themer · Graphite (graphite) · applied                                     ? help
┌─ Areas ─────────────┐┌─ Extensions · GNOME Shell extensions: installed, swi… ─┐
│ ● Extensions      6 ││ [x] User Themes            applied                     │
│ ● Shell theme     1 ││ [ ] Blur My Shell          off                         │
│ ● GTK apps        3 ││ [x] Dash to Dock           applied                     │
│ ● Icons & cursor  5 ││ [x] Crisp zoomed icons     applied                     │
│ ● Fonts           3 │└────────────────────────────────────────────────────────┘
│ ● Font rendering  1 │┌─ Dash to Dock ─────────────────────────────────────────┐
│ ● Settings        2 ││ extensions/dash-to-dock@micxgx.gmail.com               │
│ ● Environment     1 ││ The dock: clear glass over the wallpaper, a light lift │
│ ● App launchers   1 ││ from extensions.gnome.org v110 · settings in           │
│ ● Flatpak apps    1 ││ state: applied                                         │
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
from the packs, say). `?` in the view lists these marks too.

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
$ themer disable extensions/blur-my-shell@aunetx dconf/ptyxis.ini
$ themer disable flatpak                        # a whole area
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

## When you change something yourself

Change a setting the profile set, or replace a file it linked, and the next
themer command notices. That item is **released**: themer stops managing it,
leaves it as you set it on `remove`, and skips it on later `apply` runs.
`themer status` counts released items and `themer doctor` lists them.

```console
$ themer reclaim              # give everything back to the profile
$ themer reclaim '<id>'       # or one item (ids as doctor prints them)
```

## Your own additions (the overlay)

`~/.config/themer/overlay/<profile>/` is a layer on top of the profile, laid
out the same way (`shell/`, `gtk-4.0/`, `extensions/`, `icons/overrides/`,
`dconf/` …). For each file, the overlay's copy wins. An `overlay.toml` there
can add to the profile's `theme.toml`, for example more extensions or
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
  "dconf/ptyxis.ini",
]

[add]
extensions = [
  "caffeine@patapon.info",
]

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

### Conflicts: what themer asks you

Some things are yours to decide, so themer asks, once, before it changes
anything. In `themer show` / `themer ui` they're at the top of the Extensions
area, under **Conflicts**:

- **Two versions of an extension.** The profile brings Dash to Dock v110 and
  you already have v57 (in your home folder, or the system's). Use yours, or
  the profile's? The recommendation: yours if it runs on this GNOME and is the
  same or newer; yours, with a warning that some of the profile's settings may
  not apply, if it's older; the profile's if yours isn't made for this GNOME
  (or the profile says `prefer = "pinned"`). Choosing the profile's keeps yours
  in themer's backups; choosing yours later, or removing the theme, puts it back
  exactly. The same version on both sides is no question: yours is used.
- **An extension the profile clashes with that's running.** Graphite keeps
  Ubuntu Dock off; if it's on, switch it off while Graphite is applied, or keep
  both? If it's off already, nothing is asked.

`themer apply` asks these in the terminal (`-y` takes the recommendations; with
no terminal to ask on it follows them without saving, so you're asked next
time). `themer resolve` lists them and what you chose; `themer resolve <uuid>
<choice>` (or 1 / 2) decides one, `--forget` asks again. In `themer ui`, 1 / 2
or Space choose, s saves. Answers go in your overlay's `[resolve]`.

A third kind shows up only while applying: an extension that was running
stops working when the profile's extensions start (GNOME reports it as an
error). themer asks which should stay: the one that was there (the new ones go
back off), the new ones (the old one is kept off while the profile is applied,
and listed under known incompatibilities), or both as they are.

themer also compares the profile's settings for an extension with the
settings that extension's installed version actually has (its schema), and
says which ones it would ignore, instead of saving them for nothing.

### Every extension on this machine

`themer show extensions` and the Extensions area of `themer ui` list three groups:

- **In the profile**: the profile's extensions, and the ones you added.
- **Installed here**: everything else that's installed, on or off. themer
  leaves these exactly as you have them. `themer enable extensions/<uuid>` (or
  Space in `themer ui`) adds one to your profile, whether it's on already or
  not: the next apply switches it on, `themer disable` takes it out again, and
  `themer remove` puts it back the way it was before you added it. Since it's
  in your overlay, it comes along wherever you apply the profile; on a machine
  where it isn't installed it's skipped with a warning.
- **Known incompatibilities**: extensions the profile keeps off because they
  clash with it (Graphite's Ubuntu Dock: two docks), ones not made for your
  GNOME version (GNOME won't run them; they can't be added), and ones that
  failed when themer switched them on, with GNOME's error.

### When an extension is switched on

Extensions you add are other people's code. themer switches them on and off
for you but can't vouch for them: check they support your GNOME version and
don't overlap with what you already run.

When a GNOME Shell is running, `themer apply` checks the extensions it just
switched on, using what the shell reports over D-Bus:

| what goes wrong | how it shows | what themer does |
|---|---|---|
| it isn't made for this GNOME | its metadata | refuses to add it |
| it throws while starting | the shell marks it ERROR, with the message | names it, asks to switch it back off |
| it breaks another extension | that one goes from active to ERROR | names both, asks to switch the new one back off |
| it errors later, while running | JS errors in the journal from its folder | warns; it stays on |
| it crashes the shell | the session ends | the next themer run says which extensions it was switching on |
| two docks, overlapping panels | nothing reports it | nothing; switch it off yourself |

Switching one back off takes it out of your `[add]` (or puts a profile
extension in `[disable]`), applies that, and lists it under known
incompatibilities with the error. Switching it off can't undo changes the
extension made on its own while it ran. If an extension doesn't look right
after switching it on, log out and back in once: some only set themselves up
at login.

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
| `~/.local/share/themer/store/` | unpacked downloads and builds (a cache) |
| `~/.local/share/themer/generated/` | combined icon themes, theme folders |
| `~/.local/state/themer/` | ledger, journal, backups of what themer moved aside |
| `~/.cache/themer/downloads/` | verified downloads, by sha256 |

Turning a module off for every profile (in `config.toml`):

```toml
[modules]
flatpak = false
```
