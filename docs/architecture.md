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
        P["profile folder<br/>theme.toml + files"]:::src
        B["base profiles<br/>(extends)"]:::src
        O["your overlay<br/>~/.config/themer/overlay/id"]:::you
    end
    subgraph engine["themer"]
        L["loader<br/>layers merged"]:::eng
        T["toggles<br/>switched-off parts removed"]:::eng
        M["modules<br/>one per area"]:::eng
        PL["planner<br/>wanted ops"]:::eng
        X["executor"]:::eng
    end
    subgraph state["What themer keeps"]
        J[("journal<br/>one op in flight")]:::rec
        LG[("ledger<br/>everything owned")]:::rec
        BK[("backups<br/>what was moved aside")]:::rec
    end
    D["your desktop<br/>links · dconf · config files"]:::desk

    B --> L
    P --> L
    O --> L
    L --> T --> M -- ops --> PL --> X
    X <--> J
    X <--> LG
    X <--> BK
    X --> D
    LG -. "remove: ledger only,<br/>never the profile" .-> X
    style in fill:#1d4ed814,stroke:#1d4ed8
    style engine fill:#0e749014,stroke:#0e7490
    style state fill:#b4530914,stroke:#b45309
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef rec fill:#fde68a,stroke:#b45309,color:#451a03
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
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
                  overlay.toml reader/writer, tables.py (changing one table of a TOML
                  file), toggles (switching parts off)
  sources/        hash-checked downloads, archives, extensions.gnome.org, git,
                  build steps, the content-addressed store
  ops/            the operation kinds: link, copy, block, keyfile, json, dconf-*,
                  generated, run; inplace.py (putting a finished copy in place),
                  initext.py (changing one line of an INI file)
  modules/        one file per desktop area; each turns a profile into ops and
                  describes its items. choices.py: the extension conflicts you decide
  engine/         planner, executor, effects; waiting.py (what waits for the login),
                  stale.py (extensions whose files vanished)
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
    cli:::c1 --> commands:::c2
    commands --> doctor:::c3 & ui:::c3
    doctor & ui --> engine:::c4 & inspect:::c4
    engine & inspect --> modules:::c5
    modules --> ops:::c6
    ops --> platform:::c7 & state:::c7 & manifest:::c7 & sources:::c7
    platform & state & manifest & sources --> core:::c8
    classDef c1 fill:#ecfeff,stroke:#0e7490,color:#083344
    classDef c2 fill:#cffafe,stroke:#0e7490,color:#083344
    classDef c3 fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef c4 fill:#67e8f9,stroke:#0e7490,color:#083344
    classDef c5 fill:#22d3ee,stroke:#155e75,color:#083344
    classDef c6 fill:#06b6d4,stroke:#155e75,color:#042f2e
    classDef c7 fill:#0891b2,stroke:#164e63,color:#ffffff
    classDef c8 fill:#0e7490,stroke:#164e63,color:#ffffff
```

So `ops` never imports `modules` (undo can't depend on a module), and `modules`
never import `engine` (they can't run anything themselves).

## Loading a profile

`themer/manifest/loader.py` builds one `Profile` from up to three kinds of layer.

```mermaid
flowchart TB
    R["a reference: id, folder, archive, URL"]:::src -->|"commands/locate.py"| F["a profile folder"]:::src
    F --> C["read theme.toml<br/>(schema checked: unknown keys are errors)"]:::eng
    C --> E{"extends?"}:::ask
    E -->|"yes, depth first"| C2["load each base the same way"]:::eng
    C2 --> MB["merge: bases, then this profile"]:::eng
    E -->|no| MB
    MB --> OV{"overlay folder?"}:::ask
    OV -->|yes| OT["overlay.toml: take out [disable] [add]<br/>[resolve] [choose] [order] [prefer],<br/>merge the rest on top"]:::you
    OV -->|no| FX
    OT --> FX["extensions/uuid folders in any layer<br/>become [[extension]] entries"]:::eng
    FX --> AD["[add] uuids become<br/>source = installed entries"]:::you
    AD --> PR["Profile: manifest + layers + lock<br/>+ your switches and picks"]:::c4
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef c4 fill:#67e8f9,stroke:#0e7490,color:#083344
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
    EX[extensions]:::eng -->|"their schemas are installed"| DC[dconf]:::eng
    IC[icons]:::eng -->|"the icon names are known"| LA[launchers]:::eng
    ALL["every other area"]:::ask --> SC[scripts]:::eng -->|"what was built"| RQ[requires]:::eng
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
```


- **extensions before dconf**: settings need the extension's schema installed
- **shortcuts and widgets before dconf**: they claim the keys they set, so a settings file that also
  has one doesn't set it a second time
- **icons before launchers**: the launcher fix needs the icon names
- **scripts late**: they may use anything the others set up
- **requires last**: it checks what the others produced (the icon theme it built)

`themer show` lists areas in another order (`AREAS` in `themer/modules/__init__.py`),
the one people think in: Extensions, Shortcuts, Widgets, Shell, Apps, Icons, Fonts, Wallpaper, Sounds,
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
    S(["for each op id"]):::ask --> Q1{"in the ledger?"}:::ask
    Q1 -->|"no, but wanted"| AP["apply"]:::eng
    Q1 -->|"yes, not wanted"| UN["undo"]:::eng
    Q1 -->|"yes, and wanted"| Q2{"same spec?"}:::ask
    Q2 -->|no| UP["update<br/>(keeps the original value<br/>from the first apply)"]:::eng
    Q2 -->|yes| Q3{"check"}:::ask
    Q3 -->|"ok / unknown"| KP["keep"]:::ask
    Q3 -->|"missing / dangling / stale"| RP["repair: apply again"]:::eng
    Q1 -->|"released earlier"| SK["skip: it's yours"]:::you
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
```

That one rule covers a fresh apply, a re-apply, an edited profile, switching
profiles, and switching a part off.

### The phases of an apply

```mermaid
sequenceDiagram
    autonumber
    box rgba(14,116,144,0.12) themer
    participant X as executor
    end
    box rgba(180,83,9,0.12) themer's records
    participant J as journal
    participant L as ledger
    end
    box rgba(21,128,61,0.12) your desktop
    participant D as desktop
    end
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
    box rgba(14,116,144,0.12) themer
    participant X as executor
    participant O as op
    end
    box rgba(180,83,9,0.12) themer's records
    participant J as journal
    participant L as ledger
    end
    X->>O: prepare(prev): read what's there, choose a backup id. No changes.
    X->>J: begin("apply", entry)
    X->>O: apply(state, prev): make the change
    X->>L: put(entry) and save
    X->>J: clear
```

The journal holds at most one operation. If themer dies, the next run finds it:

```mermaid
flowchart LR
    J{"journal at start-up"}:::rec -->|empty| OK["nothing to do"]:::ask
    J -->|"apply in flight"| C{"did it fully land?<br/>(Kind.recover)"}:::ask
    C -->|yes| K["keep: add to the ledger"]:::eng
    C -->|no| RB["roll back"]:::bad
    J -->|"undo in flight"| U["finish the undo<br/>(undo is idempotent)"]:::eng
    C -->|"it can't be told"| S["say so, stay in the ledger,<br/>go on"]:::bad
    U -->|"it fails"| S
    classDef rec fill:#fde68a,stroke:#b45309,color:#451a03
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef bad fill:#fecaca,stroke:#b91c1c,color:#450a0a
```

Either way it's tried once and the journal is cleared, so one change that can't be
settled never stops the commands after it. `remove` tries it again with the rest.
A `--dry-run` only says that there's something to settle.

`copy` and `generated` tell the journal once more, through `ctx.record(state)`: the
hash of the finished copy, just before it's moved in. After a crash that hash says
whose file is there ([why](design-decisions.md#a-copy-is-moved-in-whole)).

The ledger, the journal and `overlay.toml` are written atomically (a temporary
file, then a rename). Backups are moved under an id chosen in `prepare` and
recorded in the journal first, so a crash in the middle never loses track of
one.

## Operations

| kind | what it does | undo |
|---|---|---|
| `link` | symlink `dest → src`; anything already at `dest` goes to backups first | remove the link only if it still points at `src`, restore the backup, remove folders it created if they're empty |
| `copy` | copy a file or folder (for consumers that can't follow links: Flatpak, snap) | delete only if the content hash still matches, restore the backup |
| `block` | a marked region inside a shared text file (with that file's line ends) | remove the region; delete the file if themer created it and it's now empty |
| `keyfile` | one key, or one item of a string list, in an INI/keyfile (only that line is written) | put the original line back, if the value is still themer's |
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

Everything that goes through the ledger calls `check(ctx, entry)` in `ops/base.py`,
which asks the kind and turns a file that can't be read into the status `unreadable`.

## Checks

```mermaid
flowchart LR
    C["Kind.check(entry)"]:::eng --> OK["ok"]:::desk
    C --> UK["unknown<br/>(a script with no check)"]:::ask
    C --> R["missing · dangling · stale"]:::bad
    C --> T["replaced · foreign · modified · released"]:::you
    C --> X["unreadable"]:::bad
    OK --> KP(["kept"]):::ask
    UK --> KP
    R --> RP(["repaired by the next apply<br/>or doctor --fix"]):::eng
    T --> RL(["released: you changed it,<br/>themer lets go"]):::you
    X --> LV(["left alone, and said,<br/>until it can be read"]):::ask
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef bad fill:#fecaca,stroke:#b91c1c,color:#450a0a
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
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
    PR["Profile"]:::src --> IT["module.items()<br/>key, title, description, switches"]:::c2
    OV["overlay [disable] keys"]:::you --> RS
    IT --> RS["toggles.restrict(profile)<br/>applies each item's switches"]:::c3
    RS --> PLN["planner<br/>never sees what's off"]:::c3
    PLN --> OPS["ops, each tagged with its item key"]:::c4
    OPS --> EX["executor: ledger entries<br/>remember their item"]:::c4
    EX --> VW["view: per item,<br/>its changes and their live checks"]:::c2
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef c2 fill:#cffafe,stroke:#0e7490,color:#083344
    classDef c3 fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef c4 fill:#67e8f9,stroke:#0e7490,color:#083344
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
| `fonts` | `fc-cache` | font links, fontconfig rules |
| `desktop` | nothing: GNOME Shell watches the launcher folder itself | launchers |
| `frames` | SIGINT to `mutter-x11-frames` in this session (Mutter respawns it) | GTK 4 CSS, `gtk-theme` |
| `env` | a notice: environment changes need a logout | `env/`, an app's `env.conf` |

Effects never run in a dry run or in unit tests (`Context.effects = False`).

## Around the executor: `themer apply`

The executor is the core. `themer apply` (`themer/commands/apply.py`) asks about conflicts
before it, and sets up the login after it. `themer ui` and every `--apply` come through here.

```mermaid
sequenceDiagram
    box rgba(109,40,217,0.12) you
    actor You
    end
    box rgba(14,116,144,0.12) themer
    participant A as themer apply
    participant X as executor
    participant L as at-login
    end
    box rgba(21,128,61,0.12) the desktop
    participant S as GNOME Shell
    end
    A->>You: ask undecided conflicts (two versions, a running clash)
    You-->>A: answers, saved in [resolve]
    A->>A: plan
    A->>X: apply
    X->>S: is a shell running?
    X->>X: change what's safe, note the rest in the ledger (waiting)
    A->>A: write the login step, or delete it when nothing waits
    A->>You: what changes at the next login
    Note over S: you log out and in
    L->>L: plan again
    L->>X: apply only what waited: no shell runs yet
    S->>S: starts with all of it in place
```

`remove` does the same with an empty plan. What counts as risky is one function,
`risky()` in `themer/engine/waiting.py`. The unit and the step are in
`themer/commands/login.py`: a `oneshot` that `graphical-session-pre.target` *wants*, so a
step that fails or hangs never blocks the login.
([why](design-decisions.md#fonts-and-extensions-wait-for-the-login))

The details, with real output, are in [extensions.md](extensions.md).

## Desktop areas (modules)

| module | profile input | what it produces |
|---|---|---|
| `extensions` | `[[extension]]`, `extensions/<uuid>/`, `extensions.d/` | installs (store + link) or reuses your copy, enables via list items, keeps conflicting ones off, writes settings |
| `shortcuts` | the `schemas/` of the extensions it ships; overlay `[shortcuts]` | a dconf write per shortcut that isn't as it comes; an empty list for one that's off |
| `widgets` | `[[widget]]`; overlay `[cities]` | `false` for a widget that's off; the list of cities |
| `shell` | `shell/<Name>/` | a `~/.themes/<Name>` link per theme; User Themes' name set to the pick |
| `icons` | `[[icons.pack]]`, `icons/packs/`, `icons/cursors/`, `icons/overrides/`, `icons/aliases.txt`; overlay `[order]`, `[prefer]` | packs built into the store; one generated theme of links to each icon's winner; `icon-theme`; the picked pointer and `cursor-theme` |
| `fonts` | `[[font]]`, `fonts/`, `[fonts]`, `fontconfig/` | font files linked into `~/.local/share/fonts/themer/`, named after the font and its version ([why](design-decisions.md#a-font-stays-put-when-the-profile-changes)); each role's font, size and smoothing as dconf keys; `61-themer-fonts.conf`, one `62-themer-fallback-NN-*.conf` per fallback, the profile's rules as `60-themer-*.conf` |
| `dconf` | `dconf/*.ini`, `dconf/*.toml`, `[settings]`, `[dconf]` | one op per key, list item or dict entry; `{placeholders}` filled in at plan time |
| `env` | `env/*.conf`, `[env]` | `~/.config/environment.d/60-themer-*.conf` |
| `home` | `home/**` | each file linked to the same path under `$HOME` |
| `launchers` | `launchers/`, `[launchers]` | launchers linked into `~/.local/share/applications` and `~/.config/autostart`; marked copies of system launchers to hide one or fix its icon; `favorite-apps` |
| `wallpaper` | `wallpapers/`, `[wallpaper]`; overlay `[choose] wallpaper` | the pick's `picture-uri`, `picture-uri-dark`, `picture-options`; `gnome-background-properties/themer-<id>.xml` for GNOME Settings |
| `sounds` | `sounds/<Name>/`, `[sounds]`; overlay `[choose]` | one built theme `~/.local/share/sounds/themer-<id>/` from each event's pick; `theme-name` |
| `apps` | `gtk-3.0/`, `gtk-4.0/`, `[gtk]`, `qt/`, `[flatpak]`, `apps/<name>/` | `gtk.css` (link, or an inlined block), `settings.ini` keys, `gtk-theme`; Flatpak overrides; per app: settings, `environment.d`, `config/` linked or copied into its sandbox, `home/` linked, its script; the snap check |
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
  extension-failures.json          extensions switched off after they failed to start
  login-unit.json                  the folders made for the login step, while one waits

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
