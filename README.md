# linux-themer

**Theme a whole GNOME desktop from one folder, and take it all back off again.**

A *profile* is a folder holding everything a look needs: the shell theme, GTK and
Qt styling, icons, the pointer, fonts, wallpapers, sounds, shell extensions and
their settings, and per-app tweaks. `themer apply` puts it in place. `themer remove`
puts back exactly what you had, even after the profile folder is gone.

![The Graphite profile on GNOME 50: Files, Text Editor and a terminal on frosted glass, with the clear-glass dock and top bar](docs/images/graphite-desktop.webp)

<sub>**Graphite**, the example profile that comes with themer: neutral greys on frosted glass, one slate accent everywhere, and a top bar and dock of clear glass that let the wallpaper through. More in [its gallery](https://github.com/mrhello291/graphite#the-look). A second look, [**Nova**](#profiles), is one command away.</sub>

```mermaid
flowchart LR
    P["a profile folder<br/>theme.toml + files"]:::src --> A(["themer apply"]):::eng
    O["your overlay<br/>your choices, kept apart"]:::you --> A
    A -->|"links and settings"| D["your desktop"]:::desk
    A -->|"every change, with what<br/>was there before"| L[("ledger")]:::rec
    L --> R(["themer remove"]):::eng
    R -->|"exactly as it was"| D
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef rec fill:#fde68a,stroke:#b45309,color:#451a03
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
```

```console
$ git clone https://github.com/mrhello291/linux-themer && cd linux-themer
$ ./install.sh
$ themer apply graphite --dry-run     # see every change first
$ themer apply graphite
$ themer ui                           # browse every part, switch parts off, pick options
$ themer doctor                       # is everything healthy?
$ themer remove                       # back to exactly how it was
```

**Contents:** [Why themer](#why-themer) · [What a profile is](#what-a-profile-is) ·
[How it works](#how-it-works) · [The areas](#the-areas) · [themer ui](#themer-ui) ·
[Your choices](#your-choices-kept-apart) · [Extensions](#extensions) ·
[Commands](#commands) · [Words themer uses](#words-themer-uses) ·
[Design](#why-its-built-this-way) · [Profiles](#profiles) ·
[Requirements](#requirements) · [Docs](#docs)

## Why themer


https://github.com/user-attachments/assets/9cd6c9ec-43b1-4196-bf1b-72e61e411c2a



Theming GNOME by hand means copying files into half a dozen folders, setting dozens
of keys, installing extensions, and then never quite knowing how to undo it.
themer turns that into one folder and four promises:

| promise | what it means for you |
|---|---|
| **Nothing changes without a record** | every link, setting and list item is recorded with what was there before. `remove` replays that record backwards |
| **You win** | change something the profile set (in GNOME Settings, say) and themer stops managing it and leaves your value alone. `themer reclaim` hands it back |
| **Every part can be seen and switched off** | `themer ui` lists each part with what it changes and whether that's still in place. Switch one off and the next apply undoes exactly what it did |
| **When something goes wrong, your files stay** | a full disk, a file it can't read or a run that was cut off: themer names it, leaves your file alone and goes on with the rest. Files come back byte for byte |

And because the record is all removal needs, it works after you `rm -rf` the
clone, after a crash mid-apply, and after a `git pull` renamed half the profile.

| `themer apply graphite` | `themer remove` |
|---|---|
| ![The same desktop with Graphite applied](docs/images/graphite-desktop.webp) | ![The same desktop after themer remove: stock Ubuntu again](docs/images/stock-ubuntu.webp) |
| shell, apps, icons, fonts, terminal, dock: about 150 changes, each recorded | every one undone: Yaru, Ubuntu's dock and wallpaper, as before |

<sub>The same session and the same windows, a minute apart. Apps were reopened after each step, since a running app keeps the CSS it started with.</sub>

## What a profile is

A folder, mostly made of files in well-known places:

```
graphite/
  theme.toml           name, downloads, extensions, settings that aren't files
  themer.lock          pinned extension versions and download hashes
  shell/Graphite/      a GNOME Shell theme (one folder per theme)
  gtk-3.0/ gtk-4.0/    GTK styling            qt/   Qt apps
  apps/ptyxis/         one app's settings     icons/   own icons, packs, pointers
  extensions/          bundled extensions     extensions.d/   their settings
  dconf/               other settings         fonts/  fontconfig/
  wallpapers/          pictures               sounds/  sound sets
  launchers/           .desktop files         scripts/  anything else (with consent)
```

Most of it is **linked** into place, not copied, so editing a file in the profile
shows up live. `theme.toml` only holds what can't be a file: downloads, extensions
from extensions.gnome.org, settings. → [Writing a profile](docs/profile-format.md)

## How it works

```mermaid
flowchart LR
    subgraph plan["1 · plan"]
        L["layers merged:<br/>base → profile → overlay"]:::src --> M["each area's module<br/>lists the changes it wants"]:::eng
    end
    subgraph diff["2 · diff"]
        W{"against the<br/>ledger, by id"}:::ask --> N["new → apply"]:::eng
        W --> C["changed → update"]:::eng
        W --> G["gone → undo"]:::eng
        W --> S["same → keep"]:::ask
    end
    subgraph run["3 · run, crash-safe"]
        J[("journal: intent")]:::rec --> X["make the change"]:::desk --> LG[("ledger: result")]:::rec
    end
    M --> W
    N & C & G --> J
    style plan fill:#64748b10,stroke:#94a3b8
    style diff fill:#64748b10,stroke:#94a3b8
    style run fill:#64748b10,stroke:#94a3b8
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef rec fill:#fde68a,stroke:#b45309,color:#451a03
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
```

- **Modules describe, operations act.** Each area (Shell, Icons, Fonts …) only
  *describes* what it wants. Ten kinds of operation (link, copy, setting, list
  item …) know how to apply, check and undo themselves.
- **One comparison does everything.** Applying, re-applying, editing a profile,
  switching profiles and switching a part off are all the same diff against the
  ledger.
- **"Before" means before themer.** Switch from profile A to B and remove B: you get
  *your* settings back, not A's.

→ [Architecture](docs/architecture.md)

## The areas

| area | the profile brings | you choose |
|---|---|---|
| **Extensions** | extensions from extensions.gnome.org (pinned, hash-checked), git, bundled, or the system's | switch any off; add your own installed ones; answer conflicts once |
| **Shortcuts** | the keys that open what its extensions bring | other keys, or off; it says when something else has them |
| **Widgets** | what's drawn on the desktop | switch any off; the weather's cities, by name |
| **Shell** | one or more shell themes | which one is used |
| **Apps** | GTK 3, GTK 4, Qt, Flatpak; one folder per app, found however it's installed | switch any off; add your own apps |
| **Icons** | icon packs built from upstream (no install scripts run), its own icons, pointers | pack order, single icons from another pack, a pack's variant, the pointer |
| **Fonts** | font files and a font per role | each role's font, text size, smoothing, fallback order |
| **Wallpaper** | pictures and light/dark pairs | which one, or keep yours |
| **Sounds** | sound sets | a sound per event, from any set (`p` plays it) |
| **Settings** | dconf files, each key described | switch a file off |
| **Launchers** | its own launchers, hidden apps, the dock, icon fixes | switch any off |

Areas only offer the **profile's own options plus ones you add for it**. They never
list every theme installed on your computer: that's GNOME Tweaks' job.
([why](docs/design-decisions.md#profiles-first-not-a-bigger-tweaks))
→ [Every area in detail](docs/areas.md)

## themer ui

![themer ui running in a terminal on the Graphite desktop, on the Fonts area: one pick per role, each showing the setting it writes](docs/images/themer-ui.webp)

`[x]` a part that's on · `(•)` the one in use where GNOME uses one · Enter shows
every link and setting a part makes, each checked live · `a` previews and applies.
The first area, **Profiles**, switches between profiles. Everything here also works
from the command line (`themer show`, `enable`, `disable`, `pick`).
→ [Using themer](docs/usage.md#see-and-choose-every-part-themer-ui)

## Your choices, kept apart

Everything you decide goes into **your overlay**,
`~/.config/themer/overlay/<profile>/`, never into the profile. It's a layer on top,
laid out the same way, so a `git pull` of the theme never overwrites it.

```mermaid
flowchart LR
    B["base profiles"]:::b1 --> P["the profile<br/>(a git clone, say)"]:::b2 --> O["your overlay<br/>switches, picks, additions"]:::b3 --> R["what's applied"]:::desk
    classDef b1 fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef b2 fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef b3 fill:#93c5fd,stroke:#1d4ed8,color:#172554
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
```

- **Adding is dropping in:** put an extension folder, an icon pack, a wallpaper, a
  shell theme or an app folder into the overlay and apply. It's listed under "Added
  by you".
- **Choices are plain TOML** (`overlay.toml`): written by `themer ui` and friends,
  editable by hand, comments kept.

<details>
<summary>An overlay.toml with everything in it</summary>

```toml
[disable]                                   # parts you switched off
items = ["extensions/blur-my-shell@aunetx", "apps/ptyxis"]

[add]                                       # installed extensions you added
extensions = ["caffeine@patapon.info"]

[choose]                                    # your pick where GNOME uses one
shell = "Ember"
cursor = "yours"                            # leave the pointer as you have it
"fonts/monospace" = "Fira Code 10"
wallpaper = "Dusk"

[order]
icons = ["Numix-Circle", "Graphite-Colloid"]   # the first that has an icon wins

[prefer]
firefox = "Graphite-Colloid"                # one icon from a pack that wouldn't win it

[resolve]                                   # your answers to extension conflicts
"dash-to-dock@micxgx.gmail.com" = "mine"
"ubuntu-dock@ubuntu.com" = "off"
```

</details>

→ [The overlay](docs/usage.md#your-own-layer-the-overlay)

## Extensions

Profiles bring their own extensions, and your machine has its own. themer lists
them all, never touches yours unless you add them, and asks you **once** where they
disagree:

```console
$ themer resolve
Dash to Dock  dash-to-dock@micxgx.gmail.com  needs your choice
  Dash to Dock: yours v1 is installed; Graphite brings v110. Yours isn't made for GNOME 50.
    1  mine     use yours (v1)
    2  profile  use Graphite's (v110)  (recommended)

Ubuntu Dock  ubuntu-dock@ubuntu.com  needs your choice
  Ubuntu Dock is on, and Graphite keeps it off. Clashes with Dash to Dock: two docks would show.
    1  off      switch Ubuntu Dock off while Graphite is applied  (recommended)
    2  keep     keep Ubuntu Dock on (both run)
```

Extensions, fonts and the shell theme **change at your next login**, before GNOME starts:
swapping them under a running desktop can freeze GNOME or crash your terminal. themer says
what waits, and `themer status` names an extension that failed to start. Everything else
changes at once.
→ [Extensions](docs/extensions.md)

## Commands

**Everyday**

| command | does |
|---|---|
| `themer apply [profile]` | apply a profile, switch to it, or refresh the current one (`--dry-run`, `-y`, `--allow-scripts`, `--offline`) |
| `themer remove [profile]` | undo everything the applied profile changed; naming a profile checks it's the applied one (`--dry-run`) |
| `themer status` | what's applied, and a quick health count |
| `themer ui [profile]` | the full-screen view: switch profiles, browse, switch off, pick, apply |
| `themer doctor` | a full health report (`--all`, `--fix`, `--online`, `--json`) |

**Choosing within a profile**

| command | does |
|---|---|
| `themer show [area \| item]` | every area and item as text (`--json`) |
| `themer disable \| enable <key>…` | switch items or areas off / on; `enable` also adds an installed extension (`--apply`) |
| `themer pick <what> [name]` | the one in use: `shell`, `cursor`, `icons/<pack>`, `wallpaper`, `sounds`, `sounds/<event>`, `fonts/<role>`; `yours` leaves yours (`--apply`) |
| `themer shortcuts [set \| reset]` | the keys that open what the profile brings, and what else uses them; change them (`--apply`) |
| `themer cities [add \| remove \| order]` | the cities the weather shows (`--apply`) |
| `themer icons which \| prefer \| order` | which pack an icon comes from; take one from another pack; the packs' order |
| `themer fonts which \| order` | what fontconfig really gives for each role; the fallback order |
| `themer resolve [uuid choice]` | the extension conflicts to decide (`--forget`, `--apply`) |
| `themer reclaim [ids]` | hand settings you changed back to the profile |

**Profiles and upkeep**

| command | does |
|---|---|
| `themer list` | profiles themer can find |
| `themer add <source>` | fetch a profile (git, archive, URL) without applying it, or add a folder of profiles |
| `themer path list \| add \| remove` | the folders themer searches |
| `themer new <id>` | start a profile from a template |
| `themer lock [profile]` | pin extension versions and download hashes in `themer.lock` |
| `themer update [uuids]` | move extensions to their newest releases, then re-apply |
| `themer watch enable \| disable` | remove the theme automatically if its folder is deleted |
| `themer self-uninstall [--purge]` | remove the profile, then themer itself |

Every command that takes a profile accepts an id, a folder, a folder of profiles, an
archive, or a download or git URL, from any folder. Folders are used where they
are; archives and repositories are copied into themer's own profiles folder.

## Words themer uses

| word | means |
|---|---|
| **profile** | a folder with a `theme.toml`: one complete look |
| **area** | one part of the desktop (Shell, Icons, Fonts …), handled by one module |
| **item** | one thing in an area you can see and switch: an extension, a pack, a settings file |
| **pick** | an item where GNOME uses exactly one (a shell theme, a pointer): `(•)` |
| **overlay** | your layer on top of a profile, with your choices; outside the profile |
| **ledger** | themer's record of everything it changed and what was there before |
| **released** | something you changed yourself, which themer now leaves alone |
| **reclaim** | handing a released thing back to the profile |

## Why it's built this way

Every design choice has a written reason in **[design-decisions.md](docs/design-decisions.md)**.
A few that shape everything:

- [**Profiles first, not a bigger Tweaks**](docs/design-decisions.md#profiles-first-not-a-bigger-tweaks):
  a profile's parts are tuned to each other, so you choose within it.
- [**Removal never reads the profile**](docs/design-decisions.md#removal-never-reads-the-profile):
  people delete clones; removal must still work.
- [**You win**](docs/design-decisions.md#you-win): overwriting your change would be
  worse than leaving it.
- [**themer decides every icon**](docs/design-decisions.md#themer-decides-every-icon):
  GTK's own lookup shows different icons than the shell does.
- [**Fonts and extensions wait for the login**](docs/design-decisions.md#fonts-and-extensions-wait-for-the-login):
  changing them under a running desktop can crash or freeze it.
- [**Code runs only with consent**](docs/design-decisions.md#code-runs-only-with-consent):
  themes come from strangers; install scripts never run.

## Profiles

Every profile is a git repository of its own. Yours is too, if you make one: git ignores
what's in this repository's `profiles/` folder, except for Graphite, the example.
([why](docs/design-decisions.md#every-profile-is-its-own-repository))

| [**Graphite**](https://github.com/mrhello291/graphite), the example | [**Nova**](https://github.com/mrhello291/nova), Graphite taken further |
|---|---|
| ![Graphite: Files, Text Editor and a terminal on frosted glass, with a clear-glass dock and top bar](docs/images/graphite-desktop.webp) | ![Nova: the notch's three parts along the top, a clock, the weather, a song and system rings on the wallpaper](docs/images/nova-desktop.webp) |
| Neutral graphite shell and apps on light frosted glass, with a slate accent | Cooler, deeper glass, a notch for a top bar, desktop widgets, and panels a shortcut away |
| `themer apply graphite` | `themer apply nova` |
| GNOME 50 · [gallery](https://github.com/mrhello291/graphite#the-look) | GNOME 50 · [demo](https://github.com/mrhello291/nova#see-it-move) · [gallery](https://github.com/mrhello291/nova#the-look) · [what it costs](https://github.com/mrhello291/nova#what-it-costs) |

Graphite comes along. Nova is fetched first: `themer add https://github.com/mrhello291/nova`.

[![Nova's notch: it comes out when the pointer nears the top edge, quick settings pour out of it, and a notification drips from the edge](https://github.com/mrhello291/nova/raw/main/images/demo-notch.webp)](https://github.com/mrhello291/nova#see-it-move)

<sub>Nova's notch, which stays away until the pointer comes close.</sub>

`themer new my-look` starts one of your own. → [Writing a profile](docs/profile-format.md)

## Requirements

GNOME Shell (built and tested on Ubuntu 26.04 / GNOME 50), Python 3.11+ and
PyGObject (`python3-gi`, preinstalled on Ubuntu). Nothing to install from pip.

**Tested** by 380+ fast unit tests and a sandbox that runs a real headless GNOME
Shell in an isolated home, proves removal leaves dconf and files byte-identical,
and checks your real desktop wasn't touched. → [Testing](docs/testing.md)

## Docs

<details>
<summary>Reading the diagrams: what the colours mean</summary>

```mermaid
flowchart LR
    A["the profile<br/>and its files"]:::src ~~~ B["you: your overlay,<br/>your choices"]:::you ~~~ C["themer<br/>doing something"]:::eng ~~~ D[("themer's<br/>records")]:::rec
    E["your desktop<br/>and GNOME"]:::desk ~~~ F{"a question"}:::ask ~~~ G["a failure"]:::bad ~~~ H1[" "]:::b1 --> H2[" "]:::b2 --> H3["deeper shade:<br/>wins more"]:::b3
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef rec fill:#fde68a,stroke:#b45309,color:#451a03
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef bad fill:#fecaca,stroke:#b91c1c,color:#450a0a
    classDef b1 fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef b2 fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef b3 fill:#93c5fd,stroke:#1d4ed8,color:#172554
```

Where a diagram is about one thing (layers, an order, the package layers), it uses shades of one colour instead: the deeper the shade, the more it wins, or the deeper it sits. Graphite's own diagram uses Graphite's colours.

</details>

| I want to… | read |
|---|---|
| use themer day to day | [usage.md](docs/usage.md) |
| know what each area does and what I can choose | [areas.md](docs/areas.md) |
| understand extensions, conflicts and logouts | [extensions.md](docs/extensions.md) |
| write or share a profile | [profile-format.md](docs/profile-format.md) |
| know why it works the way it does | [design-decisions.md](docs/design-decisions.md) |
| understand the code | [architecture.md](docs/architecture.md) |
| run or add tests | [testing.md](docs/testing.md) |
| make the screenshots or the demo video | [testing.md](docs/testing.md#screenshots-and-the-demo-video) |
| see what's done and next | [roadmap.md](docs/roadmap.md) |

## License

GPL-3.0-or-later. Third-party assets a profile downloads or ships keep their own
licenses.
