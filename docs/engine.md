# The engine, step by step

What happens between `themer apply` and a changed desktop, and how it's undone. [architecture.md](architecture.md) shows
the same from above, and [design-decisions.md](design-decisions.md) says why.

- [Loading a profile](#loading-a-profile)
- [Planning](#planning)
- [Executing](#executing): [the phases](#the-phases-of-an-apply), [one operation](#one-operation-crash-safe)
- [Operations](#operations)
- [Checks](#checks)
- [Items and switches](#items-and-switches)
- [Effects](#effects)
- [Around the executor: `themer apply`](#around-the-executor-themer-apply)

## Loading a profile

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    F["Find<br/>the folder"]:::eng --> B["What it<br/>builds on"]:::b1 --> P["The profile<br/>itself"]:::b2 --> O["Your<br/>overlay"]:::b3 --> R["One complete<br/>profile"]:::desk
    R ~~~~ pad[" "]:::pad
    classDef b1 fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef b2 fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef b3 fill:#93c5fd,stroke:#1d4ed8,color:#172554
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef pad fill:none,stroke:none,color:transparent
```

Each layer goes on top of the one before. In `themer/manifest/loader.py`:

1. **Find it.** `commands/locate.py` turns an id, a folder, an archive or a URL into a profile folder.
2. **Read `theme.toml`.** An unknown key is an error.
3. **Load what it `extends`** the same way, depth first, and merge: the bases, then this profile.
4. **Put your overlay on top.** `overlay.toml`'s own tables (`[disable]`, `[add]`, `[resolve]`, `[choose]`, `[order]`,
   `[prefer]`) are taken out and kept apart; the rest, `[shortcuts]` and `[cities]` too, is merged like another
   `theme.toml`.
5. **Add the extensions that are only folders.** Each `extensions/<uuid>/`, in any layer, becomes an `[[extension]]` entry,
   and each one you listed in `[add]` becomes one that uses the installed copy.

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

`themer/engine/executor.py` turns the plan into changes. It goes through everything the profile wants now, and
everything themer did before:

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    Q(["Each change"]):::eng
    Q -->|"new or different"| A["Put it in place"]:::desk
    Q -->|"no longer wanted"| C["Put yours back"]:::desk
    Q -->|"changed by you"| D["Leave it alone"]:::you
    Q -->|"the same"| E["Nothing to do"]:::ask
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
```

That one rule covers a fresh apply, a re-apply, an edited profile, switching
profiles, and switching a part off. Changes are matched by id:

| in the ledger? | wanted? | then |
|---|---|---|
| no | yes | **apply** |
| yes | no | **undo** |
| yes | yes, with another spec | **update**, keeping the original value from the first apply |
| yes | yes, with the same spec | [check](#checks) it: **keep** it when it's fine or can't be told, **repair** it when it's missing, dangling or stale |
| released earlier | either | **skip**: it's yours |

### The phases of an apply

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    A["Settle<br/>what a cut-off run<br/>left behind"]:::rec --> B["Let go<br/>of what you<br/>changed"]:::you --> C["Undo<br/>what's no<br/>longer wanted"]:::eng --> D["Apply<br/>what's new<br/>or different"]:::eng
    D ~~~ pad[" "]:::pad
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef rec fill:#fde68a,stroke:#b45309,color:#451a03
    classDef pad fill:none,stroke:none,color:transparent
```

1. **Recover.** If a run died in the middle of a change, settle that one change.
2. **Sweep** fonts that were kept for a session that's over.
3. **Reconcile.** Check every entry. One that's `replaced`, `foreign`, `modified` or `released` was changed by
   someone else, so it's released.
4. **Let the shell go** of running extensions whose files vanished.
5. **Undo** the entries that are no longer wanted, newest first.
6. **Apply** the wanted ones in plan order: keep, repair, update or apply.
7. **Save** the profile's info.
8. **Run each effect once**, such as `fc-cache` ([below](#effects)).

`remove` is the same without a plan: recover, let stale extensions go, undo every
entry newest first, clear the released list and the profile info, run effects.

### One operation, crash-safe

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    A["Write down<br/>what's about<br/>to change"]:::rec --> B["Change it"]:::desk --> C["Write down<br/>that it's done"]:::rec
    B -. "cut off here?" .-> D["The next run<br/>finds the note, and<br/>settles it"]:::eng
    D ~~~ pad[" "]:::pad
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef rec fill:#fde68a,stroke:#b45309,color:#451a03
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef pad fill:none,stroke:none,color:transparent
```

1. `prepare(prev)` reads what's there and chooses a backup id. It changes nothing.
2. The journal notes the operation: `begin("apply", entry)`.
3. `apply(state, prev)` makes the change.
4. The entry goes into the ledger, which is saved.
5. The journal is cleared.

So the journal holds at most one operation, and the next run looks there first:

| in the journal | then |
|---|---|
| nothing | nothing to do |
| an apply that fully landed (`Kind.recover`) | keep it: add it to the ledger |
| an apply that didn't | roll it back |
| an undo | finish it. Undoing twice does no harm |
| it can't be told, or finishing fails | say so, keep the entry in the ledger, go on |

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

Every change themer made can be looked at again, and nearly always the answer is one of three:

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    A["As themer left it"]:::desk --> A2["Kept"]:::ask
    B["Gone or broken"]:::bad --> B2["Repaired by the<br/>next apply"]:::eng
    C["Changed by you"]:::you --> C2["Yours now:<br/>themer lets go"]:::you
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef bad fill:#fecaca,stroke:#b91c1c,color:#450a0a
```

| status | means | then |
|---|---|---|
| `ok` | as themer left it | kept |
| `missing` | themer's thing is gone | repaired by the next apply, or `doctor --fix` |
| `dangling` | the link's target is gone | repaired |
| `stale` | generated output is older than its inputs | repaired |
| `replaced` | a real file sits where themer's link was | released |
| `foreign` | someone else's link sits there | released |
| `modified` | a copy's or block's content was edited | released |
| `released` | a value themer set was changed | released |
| `unreadable` | the file it's in can't be read | left alone, and said, until it can be read |
| `unknown` | can't tell, such as a script with no check | kept |

`Kind.check(entry)` answers this from the ledger entry alone.

## Items and switches

Every module also describes its area as **items**: one extension, one icon pack,
one settings file, one app. That's what `themer show` and `themer ui` list, and
what you switch off.

**Switching off happens before planning**, so there's no special way to undo it: the planner never sees the
part, and the next apply undoes it like anything else that's no longer wanted.

1. `module.items()` gives each item a key, a title, a description and its switches.
2. `toggles.restrict(profile)` applies the switches of every key in your overlay's `[disable]`.
3. The planner plans what's left. Each op is tagged with its item's key, and the ledger entry remembers it.
4. `themer show` and `themer ui` use that key to list an item's changes, each with its live check.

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

1. **Ask** about conflicts that aren't decided yet (two versions of an extension, a running clash). The answers
   are saved in `[resolve]`.
2. **Plan**, then hand the plan to the executor.
3. **Change what's safe.** While a GNOME Shell is running, the rest is only noted in the ledger as waiting.
4. **Write the login step**, or delete it when nothing waits, and say what changes at the next login.
5. **At the login**, `themer at-login` plans again and applies only what waited, before the shell starts.

There's a picture of it in [extensions.md](extensions.md#at-your-next-login).

`remove` does the same with an empty plan. What counts as risky is one function,
`risky()` in `themer/engine/waiting.py`. The unit and the step are in
`themer/commands/login.py`: a `oneshot` that `graphical-session-pre.target` *wants*, so a
step that fails or hangs never blocks the login.
([why](design-decisions.md#fonts-and-extensions-wait-for-the-login))

The details, with real output, are in [extensions.md](extensions.md).
