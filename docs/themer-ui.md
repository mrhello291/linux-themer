# themer ui

The full-screen view of a profile: every part, what it changes, and whether that's still in place. Everything here also
works [from the command line](usage.md#see-and-choose-every-part).

- [Keys](#keys)
- [Marks](#marks)
- [States](#states)
- [Switching profiles in the ui](#switching-profiles-in-the-ui)

A profile is made of **areas** (Extensions, Shell, Apps, Icons, Fonts …), and each
area of **items**: one extension, one icon pack, one font, one app. `themer ui`
shows them all, what each one changes, and whether that's still in place:

```
 themer · Graphite (graphite) · applied                                         ? help
┌─ Areas ─────────┐┌─ Extensions · GNOME Shell extensions: installed, switched on and set up ─┐
│ ● Profiles    1 ││ In Graphite                                                               │
│ ● Extensions  6 ││ [x] User Themes                        applied                            │
│ ● Shell       1 ││ [ ] Blur My Shell                      off                                │
│ ● Apps        5 ││ [x] Dash to Dock                       applied                            │
│ ● Icons       3 ││ [x] Crisp zoomed icons                 applied                            │
│ ● Fonts      10 ││ [x] Graphite lock screen               applied                            │
│ ● Wallpaper   3 ││ [x] Graphite slate for Blur My Shell   applied                            │
│ ● Sounds     16 ││ Installed here · Space adds one to the profile                            │
│ ● Settings    1 ││  ·  Apps Menu                          off                                │
│ ● Launchers   1 ││  ·  Auto Move Windows                  off                                │
│                 │└───────────────────────────────────────────────────────────────────────────┘
│                 │┌─ User Themes ─────────────────────────────────────────────────────────────┐
│                 ││ extensions/user-theme@gnome-shell-extensions.gcampax.github.com           │
│                 ││ Loads the Graphite shell theme (ships with Ubuntu)                        │
│                 ││ from installed with the system                                            │
│                 ││ state: applied                                                            │
│                 ││                                                                           │
│                 ││ What it changes (2):                                                      │
│                 ││ ok   list /org/gnome/shell/enabled-extensions += user-theme@gnome-shell-… │
│                 ││ ok   list /org/gnome/shell/disabled-extensions -= user-theme@gnome-shell… │
└─────────────────┘└───────────────────────────────────────────────────────────────────────────┘
 Space switch · Enter details · a apply · ? keys and marks · q quit
```

(Captured from the sandbox, with Blur My Shell switched off.)

Nothing on your desktop changes until you say yes:

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    A["Look around"]:::ask --> B["Switch parts off,<br/>pick others"]:::you --> C["Press a:<br/>see what would<br/>change"]:::eng --> D["Say yes:<br/>it's applied"]:::desk
    D ~~~ pad[" "]:::pad
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef pad fill:none,stroke:none,color:transparent
```

## Keys

| key | does |
|---|---|
| ↑ ↓ (j k) | move |
| → ← Tab | areas · items · details |
| Enter | what the item changes: every link and setting, each checked live |
| Space (x) | switch the item or area off or on; on a pick, pick it |
| s | save the switches |
| a | save, show what an apply would change, ask, apply, come back |
| u | drop unsaved switches |
| r | read the profile and what's in place again (asks if something isn't saved) |
| q | quit (asks if something isn't saved) |
| `[` `]` | move an icon pack, a fallback font or a city up or down |
| `/` | find an icon (Icons) |
| `e` | type other keys for a shortcut (Shortcuts); Enter on an empty line: as it comes |
| `p` | play the selected sound (Sounds) |
| 1 2 | answer a conflict (Extensions → Conflicts) |
| ? | every key, mark and state |

## Marks

| mark | means |
|---|---|
| `[x]` / `[ ]` | an item that's on / that you switched off |
| `(•)` / `( )` | the pick in use / another option (where GNOME uses one: a shell theme, a pointer, a font) |
| ` - ` | part of its area, can't be switched alone (the icon theme themer builds) |
| ` i ` | a check that changes nothing (Apps → Snap apps) |
| ` · ` | installed here, not part of the profile (Space adds it) |
| ` ✗ ` | kept off, or can't run here |
| ` ? ` | a decision to make |
| ` + ` | adds something: Space or Enter, then type (Widgets → Add a city) |

## States

| an item is | means |
|---|---|
| `applied` | everything it does is in place |
| `out of date` | applied; the next apply updates it |
| `not applied` | none of it is in place |
| `partly applied` | some of its changes are in place |
| `needs repair` | something it did went missing |
| `changed by you` | released (see [usage.md](usage.md#when-you-change-something-yourself)) |
| `can't be read` | a file it's in can't be read; themer leaves it alone until it can ([more](usage.md#when-you-change-something-yourself)) |
| `off` | you switched it off |
| `off, still applied` | switched off; the next apply undoes it |
| `off at the next apply` | switched off; the next apply is what switches it off (a shortcut, a widget) |
| `as it comes`, `shown` | on, and there's nothing to change for it (a shortcut, a widget) |

Each of its changes says `ok`, `to apply`, `to update`, `to undo` or `yours`.

Browsing changes nothing, and works offline from what's already downloaded. An
area whose downloads aren't cached yet says so.

## Switching profiles in the ui

The first area, **Profiles**, lists every profile themer can find, plus the
applied one wherever it lives. `(•)` marks the applied one, and "shown here" the
one the other areas are showing.

- **Space** shows a profile in the other areas. Nothing changes yet, and the title
  bar says it isn't applied.
- **a** switches to the profile shown, after showing what changes and asking.
- **Add a folder, archive or URL…** takes anything `themer apply` takes. A folder
  of profiles is added to the folders themer searches.

With unsaved switches, Space asks you to save or drop them first: switches belong
to the profile shown. With nothing applied and no profile named, `themer ui`
starts on Profiles.
