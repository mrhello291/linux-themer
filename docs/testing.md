# Testing

themer changes a live desktop, so it's tested at two levels: fast unit tests with
nothing real underneath, and a sandbox that runs a real headless GNOME Shell in an
isolated home, then checks your real desktop wasn't touched.

```mermaid
flowchart LR
    subgraph unit["Unit tests · a few seconds"]
        U1["fake HOME in a temp folder"]:::c1
        U2["in-memory dconf"]:::c1
        U3["effects off: no process is<br/>started or signalled"]:::c1
    end
    subgraph sandbox["The sandbox · minutes"]
        S1["HOME and every XDG folder<br/>in .sandbox/home"]:::c3
        S2["a private D-Bus session,<br/>so a private dconf"]:::c3
        S3["a real gnome-shell --headless"]:::c3
        S4["themer installed with install.sh,<br/>run as a user would"]:::c3
    end
    subgraph guard["After the sandbox"]
        G1["your real dconf: no key<br/>themer wrote has changed"]:::desk
        G2["your real files: nothing<br/>themer could own was modified"]:::desk
    end
    unit --> sandbox --> guard
    style unit fill:#0e74900c,stroke:#67e8f9
    style sandbox fill:#0e749026,stroke:#0e7490
    style guard fill:#15803d14,stroke:#15803d
    classDef c1 fill:#ecfeff,stroke:#0e7490,color:#083344
    classDef c3 fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
```

- [Unit tests](#unit-tests)
- [The sandbox](#the-sandbox)
- [Trying things by hand](#trying-things-by-hand)
- [Screenshots and the demo video](#screenshots-and-the-demo-video)
- [Adding a test](#adding-a-test)

## Unit tests

```console
$ python3 -m unittest discover -s tests/unit -t .
```

They need no profile: they make their own. They use a temporary HOME and an in-memory dconf, and never start or signal a
process (`Context.effects = False`). ([why that matters](design-decisions.md#effects-stay-in-our-session))

| file | covers |
|---|---|
| `test_ops.py` | every operation kind: apply, check, undo; INI files and `gtk.css` are back byte for byte, whatever order the changes go in |
| `test_recovery.py` | a run killed mid-operation is settled by the next run; a full disk; a file that can't be read, or a change that can't be undone, doesn't stop the rest; a dry run settles nothing |
| `test_state.py` | ledger (a damaged or newer one too), journal, backups, lock |
| `test_shell_calls.py` | GNOME's extension helper quits while it's asked: asked again, up to a point |
| `test_manifest.py` | schema, layering, merging |
| `test_engine.py` | end to end through planner and executor: apply, re-apply, a change you made released, switching profiles, removal back to an identical file tree and dconf, removal after the profile folder is deleted |
| `test_inspect.py` | items and switches, the overlay writer (keeps your comments and the rest of the file), every op tagged with an item, switch off → apply → on → apply → remove back to identical, the states `themer show` reports, the `themer ui` state machine and drawing at several sizes |
| `test_layers.py` | imports only go down the package layers ([architecture](architecture.md#code-layout)) |
| `test_locate.py` | a profile named by a folder, a folder of profiles, an archive or a git URL |
| `test_drop_in.py` | adding to a profile is dropping a file or folder in and applying |
| `test_extensions.py`, `test_choices.py` | installed extensions, `[add]`, incompatibilities, failures; versions, clashes, answers, settings a version lacks |
| `test_stale.py` | an extension the shell runs whose folder went away is let go of first |
| `test_shortcuts.py`, `test_widgets.py` | shortcuts found, typed, changed, switched off, compared with others in use; widgets, cities and looking them up; both in the ui |
| `test_shell.py`, `test_apps.py`, `test_icons.py`, `test_fonts.py`, `test_wallpaper.py`, `test_sounds.py`, `test_launchers.py` | one area each |
| `test_waiting.py` | what waits for the login and what doesn't: apply, switch and switch back, remove, and changes made in `themer ui`; the login step, one that fails or is killed |
| `test_uninstall.py` | `self-uninstall` keeps a file of yours that couldn't go back |
| `test_ui_loop.py` | saving or reading fails in `themer ui`: it says so, stays open and keeps what you switched; refreshing asks first |
| `test_hangup.py` | the terminal themer runs in closes: the changes are finished first |
| `test_needs.py` | the Settings area's key descriptions, and settings a look depends on |

## The sandbox

```console
$ tests/sandbox/run.sh                       # graphite, with a live headless GNOME Shell
$ tests/sandbox/run.sh graphite --quick      # skip the live-shell phases (B, G, H, I, J, O)
$ tests/sandbox/run.sh graphite --only=F,J   # A (installs themer), just these, then D
```

It needs Graphite in `profiles/graphite` (`git submodule update --init`).

### How it's isolated

```mermaid
sequenceDiagram
    box rgba(100,116,139,0.10) the runner
    participant R as run.sh
    end
    box rgba(14,116,144,0.12) the sandbox
    participant E as env.sh
    participant B as dbus-run-session
    participant S as scenario.py
    end
    box rgba(21,128,61,0.12) your real desktop
    participant Real as dconf and files
    end
    R->>Real: record your dconf and files (before)
    R->>E: HOME, XDG_* into .sandbox/home, unset DISPLAY and the session bus
    Note over E: XDG_CONFIG_HOME is set BEFORE the bus starts:<br/>its dconf-service reads it once, at start
    R->>B: start a private session bus
    B->>S: run the phases (scenario.py refuses to run outside it)
    S->>S: gnome-shell --headless, themer, pseudo-terminals ...
    R->>Real: compare your dconf and files (after)
```

`scenario.py` refuses to run unless `THEMER_SANDBOX=1` and HOME ends in
`.sandbox/home`.

### The lived-in desktop it starts from

Before any phase, the scenario seeds what a real user would have: an older theme
already linked at `~/.themes/Graphite`, their own `gtk.css` and `settings.ini`,
their own enabled extension, a Ptyxis profile, their own wallpaper, and an alert
sound picked in GNOME Settings (its `__custom` sound theme). Every phase that
removes must leave *that* byte-identical.

### The phases

They run in this order: A, B, C, E, F, K, L, M, N, P, then the live-shell phases
G, H, I, J, O, then D.

**The core promise**

| phase | what it proves |
|---|---|
| **A** | `install.sh`, `themer lock`, apply; re-apply changes nothing; a user change is released and survives; reclaim; then remove leaves dconf and the files **byte-identical** to before |
| **C** | apply a copy of the profile, enable the watcher, delete the copy: `themer watch run` removes everything |
| **E** | a hand-made profile: `themer new`, overlay precedence, a script and its remove script, a wallpaper folder with no `[wallpaper]` section, `home/` files, `--dry-run` |
| **F** | `themer disable` an extension, a settings file and the pointer, apply: each undone exactly and shown as off; then the real `themer ui`, driven in a pseudo-terminal, switches the extension back on, saves, previews, applies; remove → identical |
| **P** | profiles from anywhere, run from `/`: a folder of profiles applied where it is; two profiles and nobody to ask is an error; an archive unpacked into themer's profiles (still there after the download is deleted); `themer add git+file://…`; `themer ui` switches profiles in a pseudo-terminal; remove → identical, search path as it was |
| **D** | `self-uninstall --purge` leaves no themer files |

**On a live headless GNOME Shell**

| phase | what it proves |
|---|---|
| **B** | `gnome-shell --headless --mode=ubuntu` on the result: `doctor` asks it about each extension over D-Bus; a self-test extension (`tests/sandbox/selftest@themer-sandbox`) reports extension states, the loaded stylesheet and icon theme, and takes screenshots |
| **G** | every installed extension listed in its group; `themer enable` a good test extension and a broken one: neither under the running shell, both after the login, where the broken one is named with its error; one made for an old GNOME is refused |
| **H** | Ubuntu session mode (Ubuntu Dock runs without being listed): your out-of-date Dash to Dock and the running Ubuntu Dock are asked about before applying (dry run, `-y`, saved answers, `themer resolve`, the ui); each answer in place after a login |
| **I** | answers typed in a pseudo-terminal, against the recommendations; no font file or rule changes under the running shell, on apply or on remove |
| **J** | shell themes: one added in the overlay next to Graphite, a decoy in `~/.themes` that isn't listed; `themer pick shell Ember --apply` and `themer ui` switch it at the login; a switch made outside themer shows as yours |
| **O** | an extension with a stylesheet renamed in the profile while the shell runs it: it runs on until the login, and User Themes keeps working |

**One area each**

| phase | what it proves |
|---|---|
| **K** | Apps: GTK 3's theme from `settings.ini`; apps in the overlay installed with the system (linked), as a Flatpak (copied into `~/.var/app/`), and not at all; an app's check script failing → "needs repair" → run again; the snap check; remove → identical, `~/.var` included |
| **L** | Icons: a pack dropped into the overlay comes first; the winner of each icon checked by asking GTK 3 **and** the live shell's `St.IconTheme` which file they show; counts; `order`, `prefer`, `which`; the Light variant built and picked; the pointer left as yours |
| **M** | Fonts and launchers: each role in GNOME's settings; `fc-match` giving Mona Sans for sans-serif and JetBrains Mono for monospace, 😀 from the emoji fallback but digits from Mona Sans; picks in the ui; launchers with `{profile}`, at login, hidden (GIO agrees), the dock |
| **N** | Wallpaper and sounds: the wallpaper as `gsettings` reads it; the list GNOME Settings is offered; each event's sound linked from its set; a pair and a set added in the overlay; a pick made in Settings shows as yours; "yours" puts back the user's own wallpaper and `__custom` alert sound |

In these phases a "login" is: stop the shell, run `themer at-login`, start a new shell.

### A real login

```console
$ tests/sandbox/login.sh             # every part, side by side: about a minute
$ tests/sandbox/login.sh switch      # just this one
```

Does systemd really run themer's step before GNOME Shell? Each part starts a systemd user
manager of its own with GNOME's real session units, and a headless shell.

| part | what it proves |
|---|---|
| `switch` | a first profile, another one, there and back, and remove, all on a running desktop: no font file, extension or shell theme changes until the login; the step ends before the shell starts; every extension runs after that one login |
| `breaks` | a profile that breaks after it was applied: the desktop starts, `themer status` says so, applying again works |
| `hangs` | a step that never ends: stopped after 30 seconds, the desktop starts, the login after that isn't held up |
| `uninstall` | `self-uninstall --purge` on a running desktop: gone at once, the shell still answers |

### The real-desktop guard

After the scenario, `run.sh` checks the **real** desktop:

- none of the dconf keys themer wrote in the sandbox changed in your real dconf
- nothing in the folders themer could own (`~/.themes`, `~/.config/gtk-*`,
  `~/.local/share/{icons,fonts,themer}` …) was modified

Other apps keep writing their own keys while it runs; those are listed, not counted
as failures.

### Output

Everything goes to `.sandbox/out/`: `log.txt`, `report.json`, `doctor.json`,
`gnome-shell.log`, screenshots in `shots/`, and what `themer ui` drew
(`ui-snapshot.txt`, `ui-session.txt`, one file per ui check). Downloads are cached
in `.sandbox/cache`; phase D's `--purge` clears it, so every full run downloads
afresh.

## Trying things by hand

```console
$ tests/sandbox/shell.sh themer apply graphite -y
$ tests/sandbox/shell.sh themer ui
$ tests/sandbox/shell.sh --fresh bash        # an empty sandbox home
```

`shell.sh` runs any command with the same isolation as `run.sh` (shared in
`tests/sandbox/env.sh`), in `.sandbox/dev-home`, which is kept between runs. themer
is installed there, linked to the checkout, on first use.

## Screenshots and the demo video

```console
$ tests/sandbox/showcase/showcase.sh shots --docs   # the README's screenshots, and Graphite's own gallery
$ tests/sandbox/showcase/showcase.sh video          # the demo: apply, log out, delete the folder, remove
$ tests/sandbox/showcase/showcase.sh all --profile nova --docs   # another profile in profiles/, and its loops
```

`--docs` writes a profile's pictures into its own `images/` folder. The ones in themer's README
(`docs/images/`) come from Graphite, one of them from Nova, and only change with those.

Every picture in the docs comes from this, never from a real desktop
([why](design-decisions.md#screenshots-come-from-a-sandbox)). It's the sandbox again,
in `.sandbox/showcase-home`, with a headless GNOME Shell on a 1920×1080 virtual
monitor that a script drives over D-Bus: windows placed, keys typed, the screen
shot or recorded.

```mermaid
flowchart TB
    subgraph shots["shots"]
        direction LR
        A1(["themer apply"]):::eng --> L1["log in<br/>again"]:::desk --> S1["six shots<br/>and themer ui"]:::desk --> R1(["themer<br/>remove"]):::eng --> L2["log in<br/>again"]:::desk --> S2["the same<br/>windows, stock"]:::desk
    end
    subgraph video["video"]
        direction LR
        T1["take 1:<br/>themer apply"]:::eng --> K["card: log out<br/>and back in"]:::ask --> T2["take 2: rm -rf<br/>the folder,<br/>themer remove"]:::eng --> E["captions,<br/>end card"]:::ask
    end
    shots ~~~ video
    style shots fill:#64748b10,stroke:#94a3b8
    style video fill:#64748b10,stroke:#94a3b8
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
```

| file | does |
|---|---|
| `showcase.sh` | seeds the home, then the scenes and the video's edit |
| `lib.sh` | the bus and the shell (started, stopped by PID after checking HOME), Eval, screenshots, keys, the pointer, typing, recording |
| `profiles/<id>/dev/showcase/scenes.sh` | a profile's own scenes, if it has some (below) |
| `driver@themer-showcase/` | switches on GNOME's unsafe mode so Eval and Screenshot work, only in this sandbox |

**A profile's own scenes.** The scenes here show what every profile has. One with parts of its own, like
Nova's notch, brings `dev/showcase/scenes.sh`. It's read last, so what it defines is used instead:

| function | does |
|---|---|
| `scene_home` | adds to the sandbox home before the first scene: files, an overlay, applying the profile |
| `shots`, `clips`, `video` | replace the ones here. `clips` are short loops for a README, and only exist where a profile has them |

It can use everything in `lib.sh`: `point` and `click` for the pointer, `combo Super_L c` for shortcuts,
`rec_start` with `SHOW_POINTER=true` and `SHOW_BANNERS=1`. Two runs go side by side when each has a
`THEMER_SANDBOX_ROOT` of its own.

**What keeps your desktop out of the pictures**

| would show | kept out by |
|---|---|
| your installed apps (app grid, search, themer's launcher fixes) | every launcher but Ubuntu's own gets `Hidden=true` in the sandbox home |
| your partitions (Files, the dock) | `GIO_USE_VOLUME_MONITOR=unix` for the bus and the shell |
| your Wi-Fi network's name | quick settings is shot with the subtitle blanked |
| `user@host` in a terminal | the sandbox's `.bashrc` sets the title to the folder |
| your name | the lock screen is shot on its clock, never the unlock dialog, and no scene opens GNOME's Log Out dialog, which has it in its title |
| your home folder in paths | themer prints every path in `$HOME` as `~`; the pointer never rests on a tab, whose tooltip is the whole path |
| this repository's branch in a prompt | the folder a terminal shows is a repository of its own |
| your terminals' memory, in Nova's side deck | no terminal is open in that scene |
| the recording dot, unsafe mode's icon | hidden while recording |

Extensions, fonts and the shell theme change at a login, so a scene "logs in" by starting a new shell. The
video is two takes with a card between them for that. A full run takes about four
minutes and needs `ffmpeg` and the apps in the scenes: Files, Text Editor, Ptyxis.
Output: full-size PNGs and `themer-demo.mp4` in `.sandbox/showcase-shots/`.

## Adding a test

| you changed | add |
|---|---|
| an operation kind | `test_ops.py`, and `test_recovery.py` if it has its own `recover` |
| an area (module) | its `test_<area>.py`: plan, apply, the item list, switch off, remove back to identical (see `tests/unit/helpers.py`) |
| something that has to wait for the login | `risky()` in `themer/engine/waiting.py`, and `test_waiting.py` |
| something only a running shell does (extension states, stylesheets, icons as St sees them) | a sandbox phase, or a check in an existing one |
| a fix for a bug found on the real desktop | a sandbox check that fails without the fix |
