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
$ tests/sandbox/run.sh graphite --quick   # skip the live-shell phase
```

`run.sh` points HOME and every XDG folder into `.sandbox/home`, then runs
`scenario.py` inside `dbus-run-session`. That gives it a private session bus,
and with it a private dconf. `XDG_CONFIG_HOME` is exported *before*
`dbus-run-session`, because the private dconf-service reads it at start.

The scenario seeds a lived-in desktop: an older theme already linked at
`~/.themes/Graphite`, the user's own `gtk.css` and `settings.ini`, their own
enabled extension, and a Ptyxis profile. Then it runs:

| phase | what it proves |
|---|---|
| A | `install.sh`, `themer lock`, apply, re-apply changes nothing, a user change is released and survives, reclaim, then remove leaves dconf and the files **byte-identical** to before |
| B | a real `gnome-shell --headless --mode=ubuntu` on the result: `doctor` asks it over D-Bus about each extension; a self-test extension (`tests/sandbox/selftest@themer-sandbox`) reports extension states, the loaded stylesheet and icon theme, and takes screenshots |
| C | apply a copy of the profile, enable the watcher, delete the copy: `themer watch run` removes everything |
| E | a hand-made profile: `themer new`, overlay precedence, hooks (and their undo), wallpaper, `home/` files, `--dry-run` |
| F | `themer disable` an extension, a settings file and the cursor, apply: each is undone exactly and shown as off; then the real `themer ui`, driven in a pseudo-terminal (`tests/sandbox/terminal.py`), switches the extension back on, saves, shows the apply preview, applies and returns; `enable` the rest; remove leaves everything identical |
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
