# Architecture

How themer works inside: how a profile becomes a list of changes, how those
changes are applied and recorded, and how they're undone. For *why* each part is
built this way, see [design-decisions.md](design-decisions.md).

- [The whole picture](#the-whole-picture)
- [Code layout](#code-layout)
- [Loading a profile](#loading-a-profile)
- [Planning](#planning)
- [Executing](#executing)
- [Operations](#operations)
- [Checks](#checks)
- [Items and switches](#items-and-switches)
- [Effects](#effects)
- [Around the executor: `themer apply`](#around-the-executor-themer-apply)
- [Desktop areas (modules)](#desktop-areas-modules)
- [Files on disk](#files-on-disk)
- [Safety rails](#safety-rails)

## The whole picture

```mermaid
flowchart LR
    subgraph in["What you have"]
        P["profile folder<br/>theme.toml + files"]
        B["base profiles<br/>(extends)"]
        O["your overlay<br/>~/.config/themer/overlay/id"]
    end
    subgraph engine["themer"]
        L["loader<br/>layers merged"]
        T["toggles<br/>switched-off parts removed"]
        M["modules<br/>one per area"]
        PL["planner<br/>wanted ops"]
        X["executor"]
    end
    subgraph state["What themer keeps"]
        J[("journal<br/>one op in flight")]
        LG[("ledger<br/>everything owned")]
        BK[("backups<br/>what was moved aside")]
    end
    D["your desktop<br/>links · dconf · config files"]

    B --> L
    P --> L
    O --> L
    L --> T --> M -- ops --> PL --> X
    X <--> J
    X <--> LG
    X <--> BK
    X --> D
    LG -. "remove: ledger only,<br/>never the profile" .-> X
```

Three ideas carry the design:

1. **Modules describe, operations act.** A module reads the profile and returns
   *operations*. It never touches the desktop. Each operation kind knows how to
   apply, check and undo itself.
2. **The ledger is the truth.** Every operation that runs is stored with what was
   there before. Undo needs only that entry, so `remove` works after the profile
   folder is gone.
3. **One diff rule.** The planner's wanted ops are compared with the ledger by id.
   Re-applying, switching profiles, editing a profile and switching a part off are
   all the same comparison.

## Code layout

```
themer/
  cli.py          argument parsing; turns any profile reference into a folder first
  commands/       one file per sub-command; locate.py finds a profile wherever it is
  core/           XDG paths, errors, console output, filesystem and process helpers
  state/          ledger, journal, backups, lock; extensions.py (failed extensions,
                  the note left while switching some on)
  platform/       talking to the desktop: dconf, GVariant compare, GNOME Shell over
                  D-Bus, sessions, {placeholder} resolvers
  manifest/       theme.toml schema, profile discovery, layers and merging,
                  overlay.toml reader/writer, toggles (switching parts off)
  sources/        hash-checked downloads, archives, extensions.gnome.org, git,
                  build steps, the content-addressed store
  ops/            the operation kinds: link, copy, block, keyfile, json, dconf-*,
                  generated, run
  modules/        one file per desktop area; each turns a profile into ops and
                  describes its items. choices.py: the extension conflicts you decide
  engine/         planner, executor, effects; health.py (extension checks),
                  stale.py (extensions whose files vanished), leaving.py (fonts kept
                  until logout)
  inspect/        catalog (areas → items, your switches applied) and the view behind
                  `themer show` and `themer ui`
  ui/             `themer ui`: state.py (keys, cursor, unsaved switches), render.py,
                  app.py (the curses loop)
  doctor/         health checks built on op checks and module checks
```

Imports only go down these layers. `tests/unit/test_layers.py` fails the build
if one goes up.

```mermaid
flowchart TB
    cli --> commands
    commands --> doctor & ui
    doctor & ui --> engine & inspect
    engine & inspect --> modules
    modules --> ops
    ops --> platform & state & manifest & sources
    platform & state & manifest & sources --> core
```

So `ops` never imports `modules` (undo can't depend on a module), and `modules`
never import `engine` (they can't run anything themselves).

## Loading a profile

`themer/manifest/loader.py` builds one `Profile` from up to three kinds of layer.

```mermaid
flowchart TB
    R["a reference: id, folder, archive, URL"] -->|"commands/locate.py"| F["a profile folder"]
    F --> C["read theme.toml<br/>(schema checked: unknown keys are errors)"]
    C --> E{"extends?"}
    E -->|"yes, depth first"| C2["load each base the same way"]
    C2 --> MB["merge: bases, then this profile"]
    E -->|no| MB
    MB --> OV{"overlay folder?"}
    OV -->|yes| OT["overlay.toml: take out [disable] [add]<br/>[resolve] [choose] [order] [prefer],<br/>merge the rest on top"]
    OV -->|no| FX
    OT --> FX["extensions/uuid folders in any layer<br/>become [[extension]] entries"]
    FX --> AD["[add] uuids become<br/>source = installed entries"]
    AD --> PR["Profile: manifest + layers + lock<br/>+ your switches and picks"]
```

Two things layer, by different rules:

| what | rule |
|---|---|
| **`theme.toml` tables** (`manifest/merge.py`) | tables merge key by key. Arrays of tables with an identity key (`uuid`, `name`, `family`, `id`) merge item by item, and `remove = true` deletes an inherited item. Anything else: the later layer replaces it. |
| **Files** (`shell/`, `dconf/`, `icons/` …) | layers are searched base → profile → overlay. For each file path, the last layer that has it wins. |

The `Profile` carries the merged manifest, the list of layer folders (for file
lookups), the merged `themer.lock`, and your overlay's switches and picks, kept
separate so the view can show what's yours.

## Planning

`themer/engine/planner.py` asks every active module for its ops, in a fixed
order, and checks that no two modules want the same thing differently.

```
extensions → shell → icons → fonts → dconf → env → home → launchers → wallpaper → sounds → apps → scripts → requires
```

The order matters where one area builds on another:

```mermaid
flowchart LR
    EX[extensions] -->|"their schemas are installed"| DC[dconf]
    IC[icons] -->|"the icon names are known"| LA[launchers]
    ALL["every other area"] --> SC[scripts] -->|"what was built"| RQ[requires]
```


- **extensions before dconf**: settings need the extension's schema installed
- **icons before launchers**: the launcher fix needs the icon names
- **scripts late**: they may use anything the others set up
- **requires last**: it checks what the others produced (the icon theme it built)

`themer show` lists areas in another order (`AREAS` in `themer/modules/__init__.py`),
the one people think in: Extensions, Shell, Apps, Icons, Fonts, Wallpaper, Sounds,
Settings, Environment, Home files, Launchers, Scripts, Requirements.

Every op has an **id** (what it owns, such as `link:~/.config/gtk-4.0/gtk.css`)
and a **spec** (what it wants there). Two modules may want the same id only with
the same spec.

Modules may prepare **sources** while planning (download, unpack, build into the
store), because the store is a cache, not desktop state.

## Executing

`themer/engine/executor.py` turns the plan into changes. The diff is by id:

```mermaid
flowchart TB
    S(["for each op id"]) --> Q1{"in the ledger?"}
    Q1 -->|"no, but wanted"| AP["apply"]
    Q1 -->|"yes, not wanted"| UN["undo"]
    Q1 -->|"yes, and wanted"| Q2{"same spec?"}
    Q2 -->|no| UP["update<br/>(keeps the original value<br/>from the first apply)"]
    Q2 -->|yes| Q3{"check"}
    Q3 -->|"ok / unknown"| KP["keep"]
    Q3 -->|"missing / dangling / stale"| RP["repair: apply again"]
    Q1 -->|"released earlier"| SK["skip: it's yours"]
```

That one rule covers a fresh apply, a re-apply, an edited profile, switching
profiles, and switching a part off.

### The phases of an apply

```mermaid
sequenceDiagram
    autonumber
    participant X as executor
    participant J as journal
    participant L as ledger
    participant D as desktop
    X->>J: recover: a run died mid-op? settle that one op
    X->>D: sweep fonts kept for a session that is over
    X->>L: reconcile: check every entry
    Note over X,L: replaced / foreign / modified / released means someone else changed it, so it's released
    X->>D: let the shell go of running extensions whose files vanished
    X->>L: undo entries no longer wanted, newest first
    X->>L: apply wanted ops in plan order (keep, repair, update or apply)
    X->>L: save the profile info
    X->>D: run each collected effect once (fc-cache, shell reload ...)
```

`remove` is the same without a plan: recover, let stale extensions go, undo every
entry newest first, clear the released list and the profile info, run effects.

### One operation, crash-safe

```mermaid
sequenceDiagram
    participant X as executor
    participant O as op
    participant J as journal
    participant L as ledger
    X->>O: prepare(prev): read what's there, choose a backup id. No changes.
    X->>J: begin("apply", entry)
    X->>O: apply(state, prev): make the change
    X->>L: put(entry) and save
    X->>J: clear
```

The journal holds at most one operation. If themer dies, the next run finds it:

```mermaid
flowchart LR
    J{"journal at start-up"} -->|empty| OK["nothing to do"]
    J -->|"apply in flight"| C{"did it fully land?<br/>(Kind.recover)"}
    C -->|yes| K["keep: add to the ledger"]
    C -->|no| RB["roll back"]
    J -->|"undo in flight"| U["finish the undo<br/>(undo is idempotent)"]
```

The ledger, the journal and `overlay.toml` are written atomically (a temporary
file, then a rename). Backups are moved under an id chosen in `prepare` and
recorded in the journal first, so a crash in the middle never loses track of
one.

## Operations

| kind | what it does | undo |
|---|---|---|
| `link` | symlink `dest → src`; anything already at `dest` goes to backups first | remove the link only if it still points at `src`, restore the backup, remove folders it created if they're empty |
| `copy` | copy a file or folder (for consumers that can't follow links: Flatpak, snap) | delete only if the content hash still matches, restore the backup |
| `block` | a marked region inside a shared text file | remove the region; delete the file if themer created it and it's now empty |
| `keyfile` | one key, or one item of a string list, in an INI/keyfile (comments kept) | restore the original value, if the live value is still themer's |
| `json` | one key path in a JSON file | the same as `keyfile` |
| `dconf-key` | one dconf key | restore the original value, or reset to the schema default, if still themer's |
| `dconf-list` | add or remove one item in a dconf string list | flip it back, if it's still as themer left it |
| `dconf-dict` | one entry in a dconf dictionary (Blur My Shell's pipelines) | restore or delete that entry |
| `generated` | a file or folder themer builds (the combined icon theme, launcher copies, fontconfig rules) | delete it; it lives in themer's data folder or carries themer's marker |
| `run` | a profile's script, shown and confirmed; its `check` tells whether it's still in place | its `remove` script, copied into themer's state at apply time (none: can't be undone, and shown so) |

Each kind implements the same protocol (`themer/ops/base.py`):

```
prepare(ctx, prev) -> state       read only; carries prev's original values forward
apply(ctx, state, prev) -> state  make the change
check(ctx, entry) -> Check        from the stored entry alone
undo(ctx, entry)                  from the stored entry alone; idempotent
recover(ctx, entry) -> bool       after a crash: did the change land?
```

`check`, `undo` and `recover` are class methods that take only the ledger entry.
That's what lets removal work without the profile.

## Checks

```mermaid
flowchart LR
    C["Kind.check(entry)"] --> OK["ok"]
    C --> UK["unknown<br/>(a script with no check)"]
    C --> R["missing · dangling · stale"]
    C --> T["replaced · foreign · modified · released"]
    OK --> KP(["kept"])
    UK --> KP
    R --> RP(["repaired by the next apply<br/>or doctor --fix"])
    T --> RL(["released: you changed it,<br/>themer lets go"])
```

| status | means |
|---|---|
| `ok` | as themer left it |
| `missing` | themer's thing is gone |
| `dangling` | the link's target is gone |
| `stale` | generated output is older than its inputs |
| `replaced` | a real file sits where themer's link was |
| `foreign` | someone else's link sits there |
| `modified` | a copy's or block's content was edited |
| `released` | a value themer set was changed |
| `unknown` | can't tell |

## Items and switches

Every module also describes its area as **items**: one extension, one icon pack,
one settings file, one app. That's what `themer show` and `themer ui` list, and
what you switch off.

```mermaid
flowchart TB
    PR["Profile"] --> IT["module.items()<br/>key, title, description, switches"]
    OV["overlay [disable] keys"] --> RS
    IT --> RS["toggles.restrict(profile)<br/>applies each item's switches"]
    RS --> PLN["planner<br/>never sees what's off"]
    PLN --> OPS["ops, each tagged with its item key"]
    OPS --> EX["executor: ledger entries<br/>remember their item"]
    EX --> VW["view: per item,<br/>its changes and their live checks"]
```

A switch is one of six generic kinds. A module says which switches make up an
item, and `manifest/toggles.py` applies them without knowing what they mean:

| kind | example | effect |
|---|---|---|
| `entry` | `("extension", uuid=…)` | drop that `[[extension]]` table |
| `value` | `conflicts.disable-extensions`, `ubuntu-dock@ubuntu.com` | drop one value from a list |
| `key` | `icons.cursor`, `fonts` | drop a key, or a whole section |
| `file` | `dconf/ptyxis.ini` | hide a file or folder in every layer |
| `module` | `flatpak` | turn a whole module off |
| `flag` | `fonts.every-app` | set a key to false |

An extension is three switches: its `[[extension]]` entry, its `extensions/<uuid>/`
folder and its `extensions.d/` files. So switching it off takes its settings with
it.

Some items are **picks** instead (`Item.pick`): one of several, of which GNOME
uses one. The module says which is picked (`picked()`: the overlay's `[choose]`,
else its default), and planning simply reads the pick. Nothing is restricted.

The item key on a ledger entry is only a label. Ops are matched by id and spec,
so relabelling never re-applies anything. A `[disable]` key that matches nothing
any more is ignored when planning and reported by `themer show`.

## Effects

Ops tag their entries with effects. The executor collects the tags of everything
it applied or undid, and runs each effect once at the end. An effect that fails
is a warning, never a reason to undo a finished apply.

| effect | what it does | tagged by |
|---|---|---|
| `fonts` | `fc-cache -f` | font links, fontconfig rules |
| `desktop` | nothing: GNOME Shell watches the launcher folder itself | launchers |
| `shell-theme` | sets User Themes' name to `''` and back, so it reloads | shell theme links |
| `frames` | SIGINT to `mutter-x11-frames` in this session (Mutter respawns it) | GTK 4 CSS, `gtk-theme` |
| `extensions` | a notice, replaced by exact ones when the shell can be asked | extension links and list items |
| `env` | a notice: environment changes need a logout | `env/`, an app's `env.conf` |

Effects never run in a dry run or in unit tests (`Context.effects = False`).

## Around the executor: `themer apply`

The executor is the core, but `themer apply` (`themer/commands/apply.py`) does
more around it, mostly for extensions:

```mermaid
sequenceDiagram
    actor You
    participant A as themer apply
    participant X as executor
    participant S as GNOME Shell (D-Bus)
    A->>A: take the lock, note a crash from last time
    A->>You: ask undecided conflicts (two versions, a running clash)
    You-->>A: answers, saved in [resolve]
    A->>A: plan
    A->>S: snapshot every extension's state
    A->>A: leave a note: switching on X, Y
    A->>X: apply
    A->>S: wait until they settle, ask again
    A->>You: what failed, what broke, which should stay?
    A->>X: switch back off what you chose, apply again
    A->>A: clear the note, print exact logout notices
```

The details, with real output, are in [extensions.md](extensions.md).

## Desktop areas (modules)

| module | profile input | what it produces |
|---|---|---|
| `extensions` | `[[extension]]`, `extensions/<uuid>/`, `extensions.d/` | installs (store + link) or reuses your copy, enables via list items, keeps conflicting ones off, writes settings |
| `shell` | `shell/<Name>/` | a `~/.themes/<Name>` link per theme; User Themes' name set to the pick |
| `icons` | `[[icons.pack]]`, `icons/packs/`, `icons/cursors/`, `icons/overrides/`, `icons/aliases.txt`; overlay `[order]`, `[prefer]` | packs built into the store; one generated theme of links to each icon's winner; `icon-theme`; the picked pointer and `cursor-theme` |
| `fonts` | `[[font]]`, `fonts/`, `[fonts]`, `fontconfig/` | font files linked into `~/.local/share/fonts/themer-<id>`; each role's font, size and smoothing as dconf keys; `61-themer-fonts.conf`, one `62-themer-fallback-NN-*.conf` per fallback, the profile's rules as `60-themer-*.conf` |
| `dconf` | `dconf/*.ini`, `dconf/*.toml`, `[settings]`, `[dconf]` | one op per key, list item or dict entry; `{placeholders}` filled in at plan time |
| `env` | `env/*.conf`, `[env]` | `~/.config/environment.d/60-themer-*.conf` |
| `home` | `home/**` | each file linked to the same path under `$HOME` |
| `launchers` | `launchers/`, `[launchers]` | launchers linked into `~/.local/share/applications` and `~/.config/autostart`; marked copies of system launchers to hide one or fix its icon; `favorite-apps` |
| `wallpaper` | `wallpapers/`, `[wallpaper]`; overlay `[choose] wallpaper` | the pick's `picture-uri`, `picture-uri-dark`, `picture-options`; `gnome-background-properties/themer-<id>.xml` for GNOME Settings |
| `sounds` | `sounds/<Name>/`, `[sounds]`; overlay `[choose]` | one built theme `~/.local/share/sounds/themer-<id>/` from each event's pick; `theme-name` |
| `apps` | `gtk-3.0/`, `gtk-4.0/`, `[gtk]`, `qt/`, `[flatpak]`, `apps/<name>/` | `gtk.css` (link, or an inlined block), `settings.ini` keys, `gtk-theme`; Flatpak overrides; per app: settings, `environment.d`, `config/` linked or copied into its sandbox, its script; the snap check |
| `scripts` | `scripts/<name>/` | a `run` op, with consent |
| `requires` | `[requires]` | checks only: GTK/icon/cursor themes, commands, fonts, GNOME version; `settings` the look depends on |

What each area offers you is in [areas.md](areas.md). How to write each part is
in [profile-format.md](profile-format.md).

## Files on disk

```
~/.config/themer/
  config.toml                      profile search path, modules off for every profile
  overlay/<profile>/               your layer: overlay.toml + any profile sub-folder

~/.local/share/themer/
  engine/                          the installed engine (survives deleting the clone)
  profiles/<id>/                   profiles fetched from archives and git, and `themer new`'s
  store/<kind>/<name>/<key>/       unpacked and built sources; key = hash of the recipe
  generated/<profile>/             the combined icon theme, folders of links, launcher copies

~/.local/state/themer/
  ledger.json                      what themer owns (atomic writes)
  journal.json                     the operation in flight (crash recovery)
  backups/<id>/                    anything moved aside, with origin.json saying where from
  lock                             one themer at a time (flock)
  uninstall.sh                     removal without the themer command
  imported.json                    where fetched profiles came from
  extension-failures.json          extensions switched back off after failing
  switching-on.json                written just before extensions are switched on
  leaving-fonts.json               font links kept until logout (+ remove-leaving-fonts.sh)

~/.cache/themer/downloads/<sha256>  verified downloads
```

Everything is derived from `HOME` and the XDG variables at start-up
(`themer/core/paths.py`), so a sandbox only has to point them elsewhere.

## Safety rails

| rail | how |
|---|---|
| one themer at a time | `flock` on `~/.local/state/themer/lock` |
| never as root | refused by `install.sh` and themer: it changes your own desktop |
| effects stay in our session | process signals only reach processes in themer's D-Bus session; `effects=False` in tests |
| downloads | sha256-checked; archives unpacked with path-traversal protection |
| code | scripts and git-built extensions are shown, confirmed and hashed |
| complete removal | the sandbox checks `dconf dump /` and the file tree are byte-identical after removal |
| the real desktop | after a sandbox run, `run.sh` checks no key or file themer could own changed on the real one |

Each of these has its reason in [design-decisions.md](design-decisions.md#undo-and-safety).
