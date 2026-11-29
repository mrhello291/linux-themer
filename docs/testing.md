# Testing

## Unit tests

```console
$ python3 -m unittest discover -s tests/unit -t .
```

They run in under a second, with a temporary HOME and an in-memory dconf, and
never start or signal any process (`Context.effects = False`). They cover:

- every operation: apply, check, undo, crash recovery
- the GVariant-aware compare
- manifest layering
- an end-to-end cycle through planner and executor: apply, re-apply, a user
  change being released, switching profiles, removal back to an identical file
  tree and dconf, and removal after the profile folder is deleted
- items and switches (`test_inspect.py`): switch kinds and path masking, the
  overlay's `[disable]` writer (keeps the rest of the file, round-trips),
  every op tagged with an item, a switch-off → apply → switch-on → apply →
  remove cycle back to identical files and dconf, the states `themer show`
  reports, and the `themer ui` state machine and drawing at several sizes

## The sandbox

```console
$ tests/sandbox/run.sh            # graphite, with a live headless GNOME Shell
$ tests/sandbox/run.sh graphite --quick   # skip the live-shell phases (B, G, H, I, J, O)
$ tests/sandbox/run.sh graphite --only=F,J  # A (installs themer), then just these phases, then D
```

`run.sh` points HOME and every XDG folder into `.sandbox/home`, then runs
`scenario.py` inside `dbus-run-session`. That gives it a private session bus,
and with it a private dconf. `XDG_CONFIG_HOME` is exported *before*
`dbus-run-session`, because the private dconf-service reads it at start.

The scenario seeds a lived-in desktop: an older theme already linked at
`~/.themes/Graphite`, the user's own `gtk.css` and `settings.ini`, their own
enabled extension, a Ptyxis profile, their own wallpaper, and an alert sound
picked in GNOME Settings (its `__custom` sound theme). Then it runs:

| phase | what it proves |
|---|---|
| A | `install.sh`, `themer lock`, apply, re-apply changes nothing, a user change is released and survives, reclaim, then remove leaves dconf and the files **byte-identical** to before |
| B | a real `gnome-shell --headless --mode=ubuntu` on the result: `doctor` asks it over D-Bus about each extension; a self-test extension (`tests/sandbox/selftest@themer-sandbox`) reports extension states, the loaded stylesheet and icon theme, and takes screenshots |
| C | apply a copy of the profile, enable the watcher, delete the copy: `themer watch run` removes everything |
| E | a hand-made profile: `themer new`, overlay precedence, a script (and its remove script), a wallpaper folder with no `[wallpaper]` section, `home/` files, `--dry-run` |
| F | `themer disable` an extension and a settings file, and the pointer left as yours, apply: each is undone exactly and shown as off; then the real `themer ui`, driven in a pseudo-terminal (`tests/sandbox/terminal.py`), switches the extension back on, saves, shows the apply preview, applies and returns; `enable` the rest; remove leaves everything identical |
| G | a live headless shell: every installed extension listed in its group; `themer enable` adds a good test extension (it runs) and a broken one (caught with its error, switched back off, listed as failed); one made for an old GNOME is refused; a crash note from an earlier shell is reported; remove puts the added one back off |
| H | a live shell in Ubuntu session mode (Ubuntu Dock runs without being listed): your out-of-date Dash to Dock and the running Ubuntu Dock are asked about before applying (dry run, `-y`, saved answers, `themer resolve`, the UI's Conflicts group); each answer is checked both ways; an extension that breaks a running one: `-y` keeps the old one, and "keep the new one" (typed in a pseudo-terminal) keeps the old one off; remove puts everything back |
| I | many at once, answered by hand in a pseudo-terminal: two decisions against the recommendation, plus the health check's question about your old Dash to Dock that follows; three extensions switched on together, one failing and one breaking three running ones, each answered differently; "keep the old one" ends the questions; remove leaves enabled-extensions as at the start, and keeps the fonts for the running shell (hidden from new programs) until the next themer command after it's gone |
| J | shell themes: Ember, a theme added in the overlay, sits next to Graphite, and a decoy in `~/.themes` isn't listed; each is one link (no generated folder); on a live shell, `themer pick shell Ember --apply` switches the loaded stylesheet with no restart (screenshots of both); a switch made outside themer shows as yours; `themer ui` picks Graphite again in a pseudo-terminal, leaving no `[choose]`; remove restores the original theme name and files |
| K | the Apps area: GTK 3's theme set from `gtk-3.0/settings.ini` and part of the GTK 3 row; three apps added in the overlay, one installed with the system (config linked into `~/.config`), one as a Flatpak (config copied into `~/.var/app/<id>/`), one not installed (changes nothing, "not installed here"); an app's script told how the app is installed, its check script failing → "needs repair" → run again; the snap check present exactly when snap apps are, reporting that Graphite's icons don't reach them; Qt switched off and on; remove leaves dconf and files byte-identical, `~/.var` included |
| L | icons: a pack dropped into the overlay comes first; for each icon the first that has it wins, checked by asking GTK 3 and a live shell (`St.IconTheme`, from the self-test extension) which file they show; the counts and the small-bitmap note; `themer icons order`, `prefer`, `which`; the Light variant built from the same download and picked; the pointer left as yours and back; `themer ui` finds an icon and moves a pack; remove leaves dconf and files identical |
| M | fonts and launchers: each role's font in GNOME's settings (window titles with `titlebar-uses-system-font`, `font-rendering` manual with the smoothing); `fc-match` giving Mona Sans for sans-serif and system-ui and JetBrains Mono for monospace, 😀 from the Noto Color Emoji fallback but digits from Mona Sans; picks for monospace ("leave mine" takes it out of fontconfig's monospace too), the text size, and window titles in `themer ui`; "every app" switched off; a launcher of your own with `{profile}` filled in, one that starts at login, a system launcher hidden (GIO agrees it isn't shown, and shows it again after remove), the dock's pinned apps; re-apply changes nothing; remove leaves dconf and files identical, the folders a rule file made included |
| N | wallpaper and sounds: Graphite's wallpaper for both styles, with its options and colour, as `gsettings` reads them; the list GNOME Settings is offered (parsed); Graphite's sounds in use, each event linked from the set its default names; a light/dark pair and a sound set added in the overlay, its bell picked as the alert (linked under every name GNOME plays it by); a wallpaper picked in Settings shows as yours; "yours" puts back the user's own wallpaper and `__custom` alert sound while the Settings list stays, until it's switched off; remove leaves dconf and files identical |
| O | an extension renamed under a live shell: a hand-made profile's extension with a stylesheet, started before User Themes, is renamed in the profile (as a `git pull` would) while the shell runs it; the next apply lets the shell go of it first (placeholder stylesheets, then the link), so User Themes stays active and the shell logs no error about the missing files. Without the fix this phase fails exactly as on a real desktop |
| P | profiles from anywhere, run from `/`: a folder of profiles applied where it is (linked, and said so), and listed though it's on no search path; two profiles in one folder with nobody to ask is an error naming them; an archive unpacked into themer's profiles (still there after the download is deleted); `themer add git+file://…` cloned without `.git`, and the same commit left alone; `themer ui` shows Look C from Profiles and switches to it in a pseudo-terminal, adds a typed folder, and starts on Profiles with nothing applied; remove leaves dconf and files identical and the search path as it was |
| D | `self-uninstall --purge` leaves no themer files |

Afterwards `run.sh` checks the **real** desktop:

- none of the dconf keys themer wrote in the sandbox changed in your real dconf
- nothing in the folders themer could own (`~/.themes`, `~/.config/gtk-*`,
  `~/.local/share/{icons,fonts,themer}` …) was modified

Other apps keep writing their own keys while it runs; those are listed, not
counted as failures.

Output goes to `.sandbox/out/`:

- `log.txt`
- `report.json`
- `doctor.json`
- `gnome-shell.log`
- screenshots in `shots/`
- `ui-snapshot.txt` and `ui-session.txt` (what `themer ui` drew)

Downloads go to `.sandbox/cache`; phase D's `--purge` clears it, so every full
run downloads afresh.

## Trying things by hand

```console
$ tests/sandbox/shell.sh themer apply graphite -y
$ tests/sandbox/shell.sh themer ui
$ tests/sandbox/shell.sh --fresh bash        # an empty sandbox home
```

`shell.sh` runs any command with the same isolation as `run.sh` (shared in
`tests/sandbox/env.sh`), in `.sandbox/dev-home`, which is kept between runs.
themer is installed there, linked to the checkout, on first use.
