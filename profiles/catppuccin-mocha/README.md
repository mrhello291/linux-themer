# Catppuccin Mocha (unofficial)

[Catppuccin](https://catppuccin.com)'s darkest flavour, Mocha, with its mauve
accent, across the whole desktop: the shell, GTK 3 and GTK 4 apps, icons, the
pointer, the terminal and Text Editor. Made for Ubuntu 26.04 / GNOME 50.

```console
$ themer apply catppuccin-mocha
```

> **Unofficial.** This isn't made or endorsed by the Catppuccin team. It uses
> their palette (MIT) and their cursors (GPL-2.0), downloaded from their own
> releases. Catppuccin's own GTK theme was archived in 2024; this is one way to
> have Mocha on GNOME without it.

![Catppuccin Mocha on GNOME 50: Files with mauve folders, Text Editor in Mocha's syntax colours and the terminal, over the Mocha wallpaper](../../docs/images/catppuccin-mocha-desktop.webp)

## The look

| Quick settings | Calendar and notifications |
|---|---|
| ![Quick settings: toggles that are on in mauve with dark text](../../docs/images/catppuccin-mocha-quick-settings.webp) | ![The calendar: today in mauve, notification cards on surface0](../../docs/images/catppuccin-mocha-calendar.webp) |
| GNOME's own quick settings, in base and surface0; the toggles that are on turn mauve, with crust text as Catppuccin does. | Notification cards on surface0, today in mauve, set in Inter. |

| Overview | App grid |
|---|---|
| ![The overview over crust](../../docs/images/catppuccin-mocha-overview.webp) | ![The app grid with Colloid's icons and mauve folders](../../docs/images/catppuccin-mocha-app-grid.webp) |
| The overview on crust, the darkest of Mocha's bases. | Colloid's icons; folders in mauve. |

<sub>Screenshots: a real GNOME Shell 50 running headless in themer's sandbox, with
the profile applied by `themer apply catppuccin-mocha` and the apps as Ubuntu ships them.</sub>

## What's in it

| area | what |
|---|---|
| **Shell** | `shell/Catppuccin-Mocha/gnome-shell/`: GNOME Shell 50.1's own stylesheet, compiled from its sources with only the colours swapped for Mocha's. Top bar and overview in crust, menus in base, cards in surface0, mauve accent. Ubuntu Dock's icons sit without GNOME's tiles |
| **Apps** | GTK 3 apps use `shell/Catppuccin-Mocha/gtk-3.0/`, adw-gtk3's dark theme (libadwaita's look for GTK 3) in Mocha's colours. GTK 4 and libadwaita apps get Mocha through `gtk-4.0/gtk.css`, which sets libadwaita's colour variables. The terminal uses Ptyxis's own Catppuccin Mocha palette; Text Editor gets a Mocha syntax scheme |
| **Icons** | Mocha-Colloid: Colloid's dark icons with mauve folders, built from source with build steps (its install script is never run) |
| **Pointer** | Catppuccin's Mocha cursors: Mauve, or Dark to pick in `themer ui` |
| **Fonts** | Inter (interface, documents, window titles) and JetBrains Mono (monospace), from their own releases; Noto Color Emoji as the emoji fallback |
| **Extensions** | User Themes only (Ubuntu's), to load the shell theme. Nothing else to install or conflict |
| **Wallpaper** | `wallpapers/Catppuccin-Mocha/`: soft mauve, blue and pink light over crust and base |
| **Settings** | `dconf/`: dark style; GNOME's purple accent for apps that read the system accent rather than the CSS; Ubuntu Dock in crust with mauve running dots |

## How the parts fit together

Every colour comes from one table, `dev/palette.py`. `dev/build.py` makes the
shell theme, the GTK 3 theme, the GTK 4 stylesheet and the Text Editor scheme
from it, so they can't drift apart:

```mermaid
flowchart LR
    P["dev/palette.py<br/>Catppuccin Mocha"]:::mauve
    P --> S["shell CSS<br/>GNOME's sources, recoloured"]:::surface
    P --> G3["GTK 3<br/>adw-gtk3, recoloured"]:::surface
    P --> G4["GTK 4<br/>libadwaita's variables"]:::surface
    P --> E["Text Editor<br/>syntax scheme"]:::surface
    P --> W["wallpaper<br/>dev/gen-wallpaper.py"]:::surface
    U["upstream, pinned:<br/>gnome-shell 50.1, adw-gtk3 v6.5"]:::base --> S & G3
    classDef mauve fill:#cba6f7,stroke:#11111b,color:#11111b
    classDef surface fill:#313244,stroke:#cba6f7,color:#cdd6f4
    classDef base fill:#1e1e2e,stroke:#6c7086,color:#cdd6f4
```

- **GNOME's own shapes, Mocha's colours.** The shell theme isn't a restyle: it's
  GNOME's stylesheet for this exact release, with the palette, the surfaces and
  the accent swapped. Every widget keeps GNOME's spacing, so nothing breaks
  that GNOME didn't change, and a new GNOME release is a new tarball and a rebuild.
- **The GTK 3 theme lives in the shell theme's folder.** A GNOME theme folder
  holds both `gnome-shell/` and `gtk-3.0/`, and themer links that folder to
  `~/.themes/Catppuccin-Mocha`. So the profile needs no GTK theme installed on
  the system. Switching the shell theme off takes GTK 3's theme with it.
- **Dark style is required.** Mocha is dark. Switch GNOME to light and themer
  tells you what that breaks (it's named in `[requires.settings]`).
- **The lock screen is GNOME's own.** User Themes is off while the screen is
  locked, so the shell theme can't reach it; it shows the wallpaper blurred.

## Authoring tools (`dev/`)

themer ignores `dev/`. These are for working on the profile itself.

| tool | use |
|---|---|
| `dev/palette.py` | Mocha's colours, GNOME's palette names mapped onto them, and the app colours both GTKs use |
| `dev/build.py [shell\|gtk3\|gtk4\|editor]` | regenerate the shell CSS, the GTK 3 theme, `gtk-4.0/gtk.css` and the Text Editor scheme (needs `sassc`; downloads are pinned and cached in `build/`) |
| `dev/gen-wallpaper.py` | regenerate `wallpapers/Catppuccin-Mocha/mocha.jpg` (`out.png 1280 720` for a preview) |

Graphite's `dev/check-shell-css.js` checks a stylesheet with St, GNOME Shell's own
CSS parser: run it with `gjs` and the library paths its `check-shell-css.sh` sets,
on `shell/Catppuccin-Mocha/gnome-shell/gnome-shell.css`.

## Credits

| part | from | licence |
|---|---|---|
| the palette | [catppuccin/palette](https://github.com/catppuccin/palette) v1.8.0 | MIT |
| cursors | [catppuccin/cursors](https://github.com/catppuccin/cursors) v2.0.0, downloaded | GPL-2.0 |
| shell stylesheet | [GNOME Shell](https://gitlab.gnome.org/GNOME/gnome-shell) 50.1's `data/theme`, recoloured | GPL-2.0-or-later |
| GTK 3 theme | [adw-gtk3](https://github.com/lassekongo83/adw-gtk3) v6.5, recoloured | LGPL-2.1 |
| icons | [Colloid](https://github.com/vinceliuice/Colloid-icon-theme), downloaded and built | GPL-3.0 |
| fonts | [Inter](https://github.com/rsms/inter) 4.1, [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono) 2.304, downloaded | OFL-1.1 |
| terminal palette | Ptyxis's built-in "Catppuccin Mocha" | |
