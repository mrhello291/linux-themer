# The areas

A profile is split into **areas**, one per part of the desktop. This page goes
through them one by one: what each area does, what you can choose in it, the
commands for it, and why it works that way.

How to *write* each part of a profile is in [profile-format.md](profile-format.md).
How `themer ui` works in general is in [themer-ui.md](themer-ui.md).

## At a glance

| area | what it covers | you choose by | "leave mine"? |
|---|---|---|---|
| [Extensions](#extensions) | GNOME Shell extensions, theirs and yours | switches, conflicts you answer | n/a: yours are never touched |
| [Shortcuts](#shortcuts) | the keys that open what the profile brings | other keys, or off, per shortcut | switch the area off |
| [Widgets](#widgets) | what's on the desktop, behind the windows | switches; a list of cities for the weather | switch a widget off |
| [Shell](#shell) | the top bar, menus, quick settings, overview | a pick: one shell theme | switch the area off |
| [Apps](#apps) | GTK 3, GTK 4, Qt, Flatpak, snaps, what's in every app, single apps | switches | switch a row off |
| [Icons](#icons) | one icon theme built from packs, and the pointer | order, exceptions, a pick per variant and pointer | pointer: yes |
| [Fonts](#fonts) | a font per role, size, smoothing, fallbacks | a pick per role, order of fallbacks | yes, per role |
| [Wallpaper](#wallpaper) | the desktop picture (and so the lock screen) | a pick | yes |
| [Sounds](#sounds) | a sound per event | a pick per event | yes |
| [Settings](#settings) | any other dconf settings | switches per file | switch a file off |
| [Launchers](#launchers) | your launchers, hidden apps, the dock, icon fixes | switches | switch a row off |
| [Environment and Home files](#environment-and-home-files) | session variables, dotfiles | switches per file | switch a file off |
| [Scripts](#scripts) | anything the folders can't express | switches, with consent | switch it off |
| [Requirements](#requirements) | what the profile needs but doesn't ship | nothing: checks only | n/a |

**Switches or picks?** Where you can have any number of something (extensions,
apps, settings files), each one is a switch, `[x]`. Where GNOME uses exactly one
(a shell theme, a pointer, a wallpaper, a font per role), the area shows picks,
`(•)`. ([why](design-decisions.md#picks-where-gnome-uses-one))

**Only the profile's options, and yours.** No area lists themes installed
elsewhere on your computer. To use one, drop it into the profile's overlay and
it's listed under "Added by you". ([why](design-decisions.md#profiles-first-not-a-bigger-tweaks))

---

## Extensions

GNOME Shell extensions: the profile's own, the ones already on your machine, the
ones you add, and conflicts between them.

```
In Graphite
[x] User Themes                  applied
[x] Blur My Shell                applied
Installed here · Space adds one to the profile
 ·  Clipboard Indicator          on
Known incompatibilities
 ✗  Ubuntu Dock                  kept off
```

- **Switch one of the profile's off:** Space, or `themer disable extensions/<uuid>`.
  Its settings go with it.
- **Add one you have installed:** Space under "Installed here", or
  `themer enable extensions/<uuid> --apply`.
- **Answer a conflict** (two versions of one extension, or a clash that's running):
  asked once by `themer apply`, or `themer resolve`.
- **Installed here** extensions are never touched unless you add them.

This area has its own page with the whole story: **[extensions.md](extensions.md)**.

---

## Shortcuts

The keys that open what a profile's extensions bring. A profile without any doesn't have this
area.

```console
$ themer shortcuts
Shortcuts in Nova
  Side deck       Super+C        toggle-deck
  Power screen    Super+Shift+E  toggle-power  ! also "Power Off" (your own shortcut)
  Shortcut sheet  off            toggle-keys
$ themer shortcuts set toggle-power super+p --apply
```

- **Other keys:** `e` in `themer ui`, then write them out, like `super+shift+e`. Or
  `themer shortcuts set <shortcut> <keys>`. It works after your next login.
- **Back to the profile's:** `e` and Enter on an empty line, or `themer shortcuts reset <shortcut>`.
- **Switch one off:** Space, or `themer disable shortcuts/<key>`. What it opened stays; only the
  keys go.
- **Taken already?** While you type, and in the list, it says what else has the keys: GNOME's
  shortcuts, your own from Settings → Keyboard, other extensions' and the profile's.
  `themer apply` and `themer doctor` say it too. Only one of the two would get the keys.

**Nothing is declared.** themer reads the shortcuts from the extensions' own settings, so an
extension you drop in brings its shortcuts along. Extensions from extensions.gnome.org keep theirs
in their own preferences. ([why](design-decisions.md#shortcuts-are-found-not-declared))

---

## Widgets

What a profile draws on the desktop, behind the windows, and the cities its weather shows.

```
On the desktop
[x] Clock         shown
[x] Weather       applied
[ ] Rings         off
Weather: cities · [ ] moves one, Space takes it out
[x] Oslo          in the list               59.91° N, 10.75° E
[x] Lisbon        in the list               38.73° N, 9.15° W
 +  Add a city…
```

- **Switch one off:** Space, or `themer disable widgets/<name>`. The others stay as they are.
- **Add a city:** "Add a city…", or `themer cities add Lisbon`. If the name can be several places
  you choose one.
- **Order:** `[` and `]`, or `themer cities order Lisbon Oslo`. A click on the weather goes
  through them in this order.
- **Take one out:** Space, or `themer cities remove Oslo`.

The name you type goes to Open-Meteo, where the weather comes from too, and nowhere else. With the
position in it, as in `themer cities add "Oslo, 59.91, 10.75"`, nobody is asked. Your cities are in
your overlay, never in the profile. ([why](design-decisions.md#cities-are-looked-up-once))

---

## Shell

GNOME Shell's own look: the top bar, menus, quick settings, the overview.

```console
$ themer pick shell
Shell · Graphite: one is used
  (•) Graphite        in use     (the profile's default)
  ( ) Graphite-Solid  ready
  ( ) Ember           ready      in your overlay
$ themer pick shell Ember --apply
```

- **Pick one:** Space in `themer ui`, or `themer pick shell <Name> --apply`. It
  switches at your next login.
- **Add your own:** put a theme folder (`<Name>/gnome-shell/gnome-shell.css` and
  its assets) in your overlay's `shell/`. It's listed under "Added by you".
- **Leave the shell theme alone:** switch the whole area off.

**How it works.** Every theme is linked into `~/.themes/<Name>`, all of them, so
switching back and forth is instant. The pick is User Themes' `name` setting.
Picking the profile's default again takes the `[choose]` line out of your overlay.

**Changed outside themer?** Picking another theme in Tweaks shows as "changed by
you", like any setting; `themer reclaim` hands it back.

---

## Apps

Everything about how apps look, in three groups:

```
Every app
[x] GTK 3 apps                applied
[x] GTK 4 / libadwaita apps   applied
[x] Qt apps                   applied
[x] Vertical tabs             applied
Sandboxed apps
[x] Flatpak apps              applied
 i  Snap apps                 partly reaches them
Single apps
[x] Ptyxis                    applied
Added by you · in your overlay
[x] Notes                     applied
[x] Ghost                     not installed here
```

| row | what it does |
|---|---|
| **GTK 3 apps** | the profile's `gtk-3.0/gtk.css` and its GTK 3 theme (Graphite: Yaru-sage-dark), switched together because the CSS was made for that theme. The theme comes from the system, or from the profile's shell theme folder (`shell/<Name>/gtk-3.0/`) |
| **GTK 4 / libadwaita apps** | `gtk-4.0/gtk.css`; also the titlebars of X11 apps |
| **Qt apps** | `qt/`: Graphite runs Qt apps through XWayland so their titlebars match |
| **more for every app** | a folder in `apps/` that isn't about one app: [Nova](https://github.com/mrhello291/nova)'s vertical tabs, a file and a session variable behind one switch |
| **Flatpak apps** | lets every Flatpak read the theme's files (read-only) |
| **Snap apps** | a check, ` i `: what reaches snaps. Snaps can't read `~/.local/share/icons`, so Graphite's icons and pointer don't reach inside their windows |
| **a single app** | one app's settings, config files and script, in `apps/<name>/` |

**A single app is found however it was installed**, and its config files go where
that copy reads them:

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    A["One app's<br/>settings"]:::src --> F(["themer looks how the<br/>app is installed"]):::eng
    F -->|"normally"| L["Linked: your edits<br/>show at once"]:::desk
    F -->|"Flatpak or snap"| C["Copied into<br/>its sandbox"]:::desk
    F -->|"not at all"| N["Skipped"]:::ask
    N ~~~ pad[" "]:::pad
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef pad fill:none,stroke:none,color:transparent
```

A file `config/notes/x.json` in the profile's `apps/notes/` ends up here:

| installed | goes to | how |
|---|---|---|
| with the system | `~/.config/notes/x.json` | linked |
| as a Flatpak | `~/.var/app/<id>/config/notes/x.json` | copied: a sandbox can't follow the link |
| as a snap | `~/snap/<name>/current/.config/notes/x.json` | copied |
| not at all | nowhere | the row says *not installed here* |

**Add an app of your own** by making its folder in your overlay:

```
~/.config/themer/overlay/graphite/apps/notes/
  app.toml      name = "Notes", id = "org.example.Notes"   (its launcher's name)
  dconf.ini     its settings
  config/       files for ~/.config
  apply, remove, check     a script, if it needs one (asked before it runs)
```

**Why the GTK CSS isn't `@import`-ed.** If you already have your own `gtk.css`,
the profile's goes into a marked block at the top of it. Snap apps can't follow an
import out of their confinement. ([decision](design-decisions.md#gtk-css-is-inlined-not-imported))

---

## Icons

themer builds **one** icon theme from the profile's own icons and its packs, and
handles the pointer.

```
Order · the first that has an icon wins · [ ] moves a pack
 -  Icon theme Graphite                applied
 -  Exceptions                         1 icon
[x] The profile's own icons            applied     10 icons, all used
[x] Graphite-Colloid · Dark            applied     supplies 16,327 of 16,328
[x] Sandbox-Pack                       applied     supplies 1 of 2
Graphite-Colloid · Space picks a variant
(•) Dark                               picked
( ) Light
Pointer · Space picks one
(•) Bibata-Modern-Ice                  in use
( ) Leave the pointer as you have it
```

**For each icon, the first that has it wins.** themer decides every icon itself:

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    subgraph turn["for each icon, the first that has it wins"]
        direction LR
        Y["Your<br/>exceptions"]:::you --> O["The profile's<br/>own icons"]:::b3 --> P["Its icon packs,<br/>in your order"]:::b2 --> S["The system's<br/>icons"]:::b1
    end
    turn --> T["One<br/>icon theme"]:::eng --> D["Every app,<br/>and the shell"]:::desk
    style turn fill:#1d4ed814,stroke:#1d4ed8
    D ~~~~ pad[" "]:::pad
    classDef b1 fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef b2 fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef b3 fill:#93c5fd,stroke:#1d4ed8,color:#172554
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef pad fill:none,stroke:none,color:transparent
```

The result is a theme of links, one per icon, to the winner. (The system's icons are Adwaita and hicolor.) So GTK 3,
GTK 4, Qt and the shell all show the same file. Left to themselves, GTK and the
shell disagree: GTK searches a pack's own fallbacks before the next pack, and takes
a 16px bitmap over a later pack's SVG. ([decision](design-decisions.md#themer-decides-every-icon))

- **Change the order:** `[` and `]` in `themer ui`, or
  `themer icons order Numix-Circle Graphite-Colloid`. A pack you add starts at the top.
- **One icon from another pack:** `/` in `themer ui` finds an icon and shows which
  packs have it; a digit takes it from that pack. Or:

  ```console
  $ themer icons which firefox
    ✓ Numix-Circle        scalable          wins
      Graphite-Colloid    scalable
  $ themer icons prefer firefox Graphite-Colloid --apply
  $ themer icons prefer firefox --reset
  ```

- **Add a pack:** put a downloaded icon theme folder in your overlay's
  `icons/packs/<Name>/`, as it is.
- **A pack's variant:** `themer pick icons/Graphite-Colloid Light`. Only the variant
  in use is built.
- **The pointer:** `themer pick cursor Bibata-Modern-Ice`, or `themer pick cursor
  yours` to leave yours alone.

The counts show what the order costs: a pack's details say which packs above it
took how many of its icons. themer warns about a pack that adds nothing, and about
app icons a pack wins only as a small bitmap when a pack below has them scalable.

---

## Fonts

Each role uses one font, so each role is a pick among the fonts the profile offers
for it.

```
Interface · Space picks one
(•) Mona Sans 10.5                   in use
( ) Leave mine
Documents · Space picks one
(•) Same as interface                in use       Mona Sans 10.5
Monospace · Space picks one
(•) JetBrains Mono 10.5              in use
Window titles · Space picks one
(•) Mona Sans Semi-Bold 10.5         in use
( ) Same as interface
Text size · Space picks one
( ) 100%   ( ) 110%   ( ) 125%   ( ) 150%   (•) Leave mine
Smoothing · Space picks one
(•) Grayscale, slight hinting        in use
Beyond GNOME's own apps
[x] Every app uses these             applied      sans-serif → Mona Sans · monospace → JetBrains Mono
Fallbacks · for characters the fonts don't have, the first that has one wins
[x] Noto Color Emoji                 applied
Font files · installed for this profile only
[x] Mona Sans                        applied      used by interface, documents, window titles
[x] JetBrains Mono                   applied      used by monospace
```

(`themer ui` lists one option per line.)

Fonts reach apps two ways, and themer sets both:

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    Y["Your pick<br/>for each job"]:::you --> G["GNOME's own<br/>font settings"]:::eng --> A["GNOME's apps"]:::desk
    Y --> F["A font rule for<br/>everything else"]:::eng --> B["Browsers, terminals<br/>and other apps"]:::desk
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
```

- **GNOME's settings** are the keys GTK apps read, such as `font-name` and `monospace-font-name`.
- **The rule** is for fontconfig, which other apps ask. It says that "sans-serif", "system-ui" and "monospace" mean the
  fonts you picked, and lists the fallbacks in order.
- **A role's font:** `themer pick fonts/monospace "JetBrains Mono 10.5"`, or `yours`
  to leave that setting as you have it. The same for `fonts/size` (`1.25`) and
  `fonts/smoothing` (`subpixel`).
- **Every app uses these:** apps that ask fontconfig for "sans-serif" or
  "monospace" instead of reading GNOME's settings get the picked fonts too. Switch
  it off with `themer disable fonts/every-app`.
- **Fallbacks** cover what the fonts don't have: emoji, symbols, other scripts.
  `themer fonts order` lists them; `[` `]` or `themer fonts order "Symbols Nerd Font"`
  reorders them.
- **What you actually get:** `themer fonts which` shows each role's font and what
  fontconfig really gives for it. A font that isn't installed is reported there, in
  `themer show` and in `themer doctor`, instead of quietly becoming another one.
- **Your own rules:** fontconfig `.conf` files in the overlay's `fontconfig/` are
  listed here too, and switch off one by one.

**Why smoothing sets more than one key**, and why the fallbacks go where they do:
[Font settings that GNOME ignores on their own](design-decisions.md#font-settings-that-gnome-ignores-on-their-own),
["Every app" and where fallbacks go](design-decisions.md#every-app-and-where-fallbacks-go).
Font files change at your next login, on `remove` too:
[why](design-decisions.md#fonts-and-extensions-wait-for-the-login).

---

## Wallpaper

The desktop picture. GNOME 50's lock screen shows the same picture, blurred, so
this is the lock screen's too. ([why there's no separate one](design-decisions.md#theres-no-lock-screen-wallpaper))

```
In Graphite · Space picks one
(•) Graphite                             in use
Added by you · in your overlay
( ) Dusk
Or keep your own
( ) Leave the wallpaper as you have it
GNOME Settings
[x] Listed in Settings → Appearance      applied
```

- **Pick one:** Space, or `themer pick wallpaper <Name> --apply`.
- **Keep your own:** `themer pick wallpaper yours`. themer then doesn't set it,
  and puts back what you had if it set it before.
- **Add your own:** drop a picture into the overlay's `wallpapers/` (named after
  its file), or a folder `wallpapers/<Name>/` for a light/dark pair (`light.jpg`,
  `dark.jpg`).
- **GNOME Settings** offers the profile's wallpapers too (switch that row off to
  stop it). Picking one there counts as changing the setting yourself: the area
  shows "in use, set outside themer", and `themer reclaim` hands it back.

Pictures are used where they are, so editing one shows at once.

---

## Sounds

One pick **per event**, from any of the profile's sound sets.

| event | when GNOME plays it |
|---|---|
| alert | something can't be done; a terminal bell |
| notification | chat and mail apps that ask for a sound |
| volume | the volume keys and slider |
| screenshot | a screenshot is taken |
| login | once, when the session starts |
| drive | USB drives and SD cards in and out |
| charger | the charger in and out |
| battery | low and critical battery |
| done | a break ends; Files finishes something |
| warning | Files asks before something risky |

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    S["The profile's<br/>sound sets"]:::src --> P["Your pick<br/>for each event"]:::you --> T["One<br/>sound theme"]:::eng --> G["GNOME<br/>plays it"]:::desk
    G ~~~ pad[" "]:::pad
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef pad fill:none,stroke:none,color:transparent
```

So the alert can come from elementary, the screenshot sound from Deepin, and everything else from Ocean. GNOME uses one
sound theme at a time, so themer builds one out of your picks and sets it.

- **Pick an event's sound:** Space (and `p` plays it), or
  `themer pick sounds/alert Deepin`.
- **Everything else:** the set picked under "Everything else" gives the sounds no
  event lists, and each event's sound when the profile names none.
- **Keep your own:** `themer pick sounds yours`. This is what keeps an alert sound
  you chose in GNOME Settings. ([why](design-decisions.md#sounds-are-built-into-one-theme))
- **Add a set:** a folder `sounds/<Name>/` in the overlay with its `index.theme`
  and sounds (a downloaded sound theme as it is). Its sounds appear under each event.

---

## Settings

Any other dconf settings, from the profile's `dconf/` files and `[settings]`. Each
file is an item, and each of its keys is listed with what it does: the comment
above it in the file, or GNOME's own description of the key.

```console
$ themer show dconf
$ themer disable dconf/desktop.ini --apply
```

A setting the profile's look depends on is marked here when you've changed it
([why](design-decisions.md#settings-a-look-depends-on-warn-they-dont-enforce)).

---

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

- **Your own launchers:** `.desktop` files in the profile's or the overlay's
  `launchers/`. `{profile}` in one is the folder it's in, so
  `Exec={profile}/notes.sh` starts a script shipped next to it.
- **Start at login:** the same, in `launchers/autostart/`.
- **Hidden apps:** kept out of the grid and search without uninstalling them;
  switching the row off shows one again.
- **The dock:** the profile's pinned apps, in order. Your own pins come back on
  removal.
- **Themed launcher icons:** launchers that hard-code an image (snaps, some vendor
  apps) get the icon theme's icon. One you deleted with `Hidden=true` in
  `~/.local/share/applications` stays deleted: it isn't fixed, or brought back.

**System launchers are never edited.** A hidden or fixed one gets a marked copy in
`~/.local/share/applications` that wins over it, and that copy goes with the
profile.

---

## Environment and Home files

- **Environment:** `env/*.conf` and `[env]`, session variables written to
  `~/.config/environment.d/`. They take effect after you log out and back in.
- **Home files:** `home/` mirrors your home folder, and each file is linked to the
  same path. An app's config is better in `apps/<name>/config/`, where it's found
  however the app is installed.

Each file is an item you can switch off.

---

## Scripts

For what the folders can't express: `scripts/<name>/apply`, with an optional
`remove` (its undo) and `check` (is it still in place?).

- A script runs only with `--allow-scripts` or after you confirm, and again
  whenever it changes. ([why](design-decisions.md#code-runs-only-with-consent))
- Without a `remove` script it can't be undone, and `themer show` says so.
- With a `check` script, a change that's gone shows as "needs repair" and the next
  apply runs the script again.

An app's script lives in its app folder and is listed with the app.

---

## Requirements

What the profile needs but doesn't ship: GTK, icon and cursor themes, commands,
fonts, packages, a GNOME version, and settings its look depends on. Nothing is
installed. `themer doctor` reports what's missing with an install hint
(`sudo apt install …`).
