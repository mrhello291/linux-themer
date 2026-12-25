# linux-themer

**Theme a whole GNOME desktop from one folder, and take it all back off again.**

A *profile* is a folder holding everything a look needs: the shell theme, GTK and
Qt styling, icons, the pointer, fonts, wallpapers, sounds, shell extensions and
their settings, and per-app tweaks. `themer apply` puts it in place. `themer remove`
puts back exactly what you had, even after the profile folder is gone.

![The Graphite profile on GNOME 50: Files, Text Editor and a terminal on frosted glass, with the clear-glass dock and top bar](docs/images/graphite-desktop.webp)

<sub>**Graphite**, the example profile that comes with themer: neutral greys on frosted glass, one slate accent everywhere, and a top bar and dock of clear glass that let the wallpaper through. More in [its gallery](https://github.com/mrhello291/graphite#the-look). A second look, [**Nova**](#profiles), is one command away.</sub>

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    B["Your desktop<br/>today"]:::desk --> A(["themer apply"]):::eng --> N["Your desktop<br/>with the new look"]:::desk --> R(["themer remove"]):::eng --> O["Your desktop<br/>as it was before"]:::desk
    P["A profile:<br/>one folder, one look"]:::src --> A
    A -. "writes down<br/>what was there" .-> L[("themer's<br/>record")]:::rec -. "puts it back" .-> R
    O ~~~~ pad[" "]:::pad
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef rec fill:#fde68a,stroke:#b45309,color:#451a03
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef pad fill:none,stroke:none,color:transparent
```

```console
$ git clone https://github.com/mrhello291/linux-themer && cd linux-themer
$ ./install.sh
$ themer apply graphite --dry-run     # see every change first
$ themer apply graphite
$ themer ui                           # browse every part, switch parts off, pick options
$ themer remove                       # back to exactly how it was
```

**Contents:** [Why themer](#why-themer) · [How it works](#how-it-works) · [What a profile is](#what-a-profile-is) ·
[What you can change](#what-you-can-change) · [Your choices](#your-choices-kept-apart) · [Commands](#commands) ·
[Profiles](#profiles) · [Requirements](#requirements) · [Docs](#docs)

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

## How it works

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    A["<b>1. Read</b><br/>the profile<br/>and your choices"]:::src --> B["<b>2. Compare</b><br/>with what's<br/>in place now"]:::eng --> C["<b>3. Change</b><br/>only what's<br/>different"]:::desk --> D["<b>4. Write down</b><br/>what was<br/>there before"]:::rec
    D ~~~ pad[" "]:::pad
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef rec fill:#fde68a,stroke:#b45309,color:#451a03
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef pad fill:none,stroke:none,color:transparent
```

- **It's always the same four steps:** a first apply, an edited profile, another profile, or a part you
  switched off. Only the difference is touched.
- **What's written down** is what the next run compares with, and all that `themer remove` needs.
- **"Before" means before themer.** Go from profile A to B, then remove B: you get *your* settings back, not A's.
- **Cut off halfway?** Each change is noted before it's made, so the next run finishes it or takes it back.
- **Most of it shows at once.** Extensions, fonts and the shell theme change at your next login, because swapping them
  under a running desktop can freeze GNOME or crash your terminal. themer says what waits.

→ [Architecture](docs/architecture.md) · [Why it's built this way](docs/design-decisions.md)

## What a profile is

A folder of files in well-known places:

```
graphite/
  theme.toml               its name, and what can't be a file: downloads, settings
  shell/  gtk-*/  qt/      the shell theme and app styling
  icons/  fonts/  sounds/  wallpapers/
  extensions/  dconf/      GNOME extensions and settings
  apps/                    single apps, a folder each
```

Most of it is **linked** into place, so editing a file in the profile shows up live.
→ [Every folder, and how to write one](docs/profile-format.md)

## What you can change

![themer ui running in a terminal on the Graphite desktop, on the Fonts area: one pick per role, each showing the setting it writes](docs/images/themer-ui.webp)

`themer ui` shows every part of a profile, what it changes, and whether that's still in place:

| area | a profile brings | you can |
|---|---|---|
| **Extensions** | GNOME extensions, installed and set up | switch any off, add your own |
| **Shortcuts** | the keys that open what its extensions bring | use other keys, or none |
| **Widgets** | what's drawn on the desktop | switch any off, name the weather's cities |
| **Shell** | the top bar, menus and overview | pick one |
| **Apps** | styling for GTK, Qt, Flatpak and single apps | switch any off, add your own |
| **Icons** | icon packs, its own icons, pointers | change their order, take one icon from another pack |
| **Fonts** | a font for each job | pick each one, the text size and the fallbacks |
| **Wallpaper** | pictures, light and dark pairs | pick one, or keep yours |
| **Sounds** | sound sets | pick a sound per event |
| **Settings** | other GNOME settings, each explained | switch a file off |
| **Launchers** | its launchers, and what's in the dock | switch any off |

It only offers what the profile brings and what you add to it, never every theme on your computer.
([why](docs/design-decisions.md#profiles-first-not-a-bigger-tweaks))

**Your own extensions are never touched** unless you add them. Where the profile and your computer disagree, such
as two versions of one extension, themer asks once, recommends an answer and remembers yours.

→ [themer ui](docs/themer-ui.md) · [Every area](docs/areas.md) · [Extensions](docs/extensions.md)

## Your choices, kept apart

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    U["An update<br/>of the profile"]:::ask -.-> P["The profile<br/>as its author made it"]:::src --> Y["Your choices<br/>on top, so they win"]:::you --> D["Your desktop"]:::desk
    D ~~~ pad[" "]:::pad
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef pad fill:none,stroke:none,color:transparent
```

What you switch off, pick or add goes into **your overlay**, a folder of your own outside the profile. So updating a
profile never overwrites your choices, and switching something back on is one key.

To add something, such as an icon pack, a wallpaper or an extension, drop it into the overlay and apply.
→ [The overlay](docs/usage.md#your-own-layer-the-overlay)

## Commands

| command | does |
|---|---|
| `themer apply [profile]` | apply a profile, switch to it, or refresh the current one (`--dry-run` only shows what would change) |
| `themer remove` | undo everything the profile changed |
| `themer ui` | see, switch and pick every part, full screen |
| `themer status` | what's applied, and a quick health count |
| `themer doctor` | what needs attention (`--fix` repairs it) |
| `themer add <source>` | fetch a profile from git, an archive or a link |

→ [All commands](docs/commands.md) · [Everyday use](docs/usage.md)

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

**Tested** by 380+ unit tests, and by a sandbox that runs a real GNOME Shell in a home of its own and checks that
removal leaves everything byte for byte as it was. → [Testing](docs/testing.md)

## Docs

| I want to… | read |
|---|---|
| use themer day to day | [usage.md](docs/usage.md), [commands.md](docs/commands.md), [themer-ui.md](docs/themer-ui.md) |
| know what each area does and what I can choose | [areas.md](docs/areas.md), [extensions.md](docs/extensions.md) |
| write or share a profile | [profile-format.md](docs/profile-format.md) |
| know why it works the way it does | [design-decisions.md](docs/design-decisions.md) |
| understand the code | [architecture.md](docs/architecture.md), then [engine.md](docs/engine.md) |
| run the tests, or make the screenshots | [testing.md](docs/testing.md) |
| see what's done and next | [roadmap.md](docs/roadmap.md) |

[docs/README.md](docs/README.md) lists them all, with the words themer uses and what the diagrams' colours mean.

## License

GPL-3.0-or-later. Third-party assets a profile downloads or ships keep their own
licenses.
