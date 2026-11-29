# Extensions

How themer handles GNOME Shell extensions: the profile's own, the ones already on
your machine, the ones you add, conflicts between them, and what it checks when it
switches one on.

- [The short version](#the-short-version)
- [The Extensions area](#the-extensions-area)
- [Adding your own extensions](#adding-your-own-extensions)
- [Known incompatibilities](#known-incompatibilities)
- [Conflicts you decide](#conflicts-you-decide)
- [After switching extensions on: the check](#after-switching-extensions-on-the-check)
- [When a logout is needed](#when-a-logout-is-needed)
- [An extension whose files went away](#an-extension-whose-files-went-away)
- [Settings a version doesn't have](#settings-a-version-doesnt-have)
- [Disclaimer](#disclaimer)
- [Where it's all kept](#where-its-all-kept)
- [Edge cases covered by the tests](#edge-cases-covered-by-the-tests)

## The short version

```mermaid
flowchart TB
    subgraph yours["on your machine"]
        IN["installed extensions"]:::desk
    end
    subgraph prof["the profile"]
        PE["its extensions<br/>(extensions.gnome.org, git, bundled, the system's)"]:::src
        CL["[conflicts]: ones it keeps off"]:::src
    end
    PE --> Q1{"you have another<br/>version of it?"}:::ask
    Q1 -->|no| ON["installed, switched on, set up"]:::eng
    Q1 -->|yes| A1["you decide once:<br/>yours or the profile's"]:::you
    CL --> Q2{"is it running?"}:::ask
    Q2 -->|no| OFF["kept off"]:::eng
    Q2 -->|yes| A2["you decide once:<br/>switch it off or keep both"]:::you
    IN --> Q3{"you added it?"}:::ask
    Q3 -->|yes| ON
    Q3 -->|no| LEAVE["never touched"]:::ask
    ON --> CK["themer asks the shell:<br/>did it start? did it break anything?"]:::eng
    style yours fill:#15803d14,stroke:#15803d
    style prof fill:#1d4ed814,stroke:#1d4ed8
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
```

- themer only switches on and off what's part of the profile, what you added, and
  what a decision says to keep off. Everything else is left exactly as you have it.
- Two kinds of conflict are yours to decide, once, before anything changes.
- After switching extensions on, themer asks the running shell how they're doing,
  and how the ones you were already running are doing.
- It tells you exactly which changes wait for a logout.

## The Extensions area

`themer ui` (and `themer show extensions` as text) lists every extension on the
machine, in four groups:

```
┌─ Extensions · GNOME Shell extensions: installed, switched on and set up ──────
│ Conflicts · 1 / 2 to choose, s to save
│  ?  Dash to Dock                 choose 1-2 (2 recommended)
│  ?  Ubuntu Dock                  choose 1-2 (1 recommended)
│ In Graphite
│ [x] User Themes                  applied
│ [x] Blur My Shell                applied
│ [x] Caffeine                     applied
│ Installed here · Space adds one to the profile
│  ·  Clipboard Indicator          on
│  ·  Hide Top Bar                 off
│ Known incompatibilities
│  ✗  Disconnect Wifi              can't run here
```

| group | what's in it | what Space does |
|---|---|---|
| **Conflicts** | decisions waiting for you ([below](#conflicts-you-decide)); only shown while something is undecided | flips between the two answers (or press 1 / 2) |
| **In &lt;profile&gt;** | the profile's extensions, and the ones you added | switches it off (`[disable]`), or takes an added one out (`[add]`) |
| **Installed here** | everything else installed, in your home folder or the system's, with whether it's on | adds it to the profile |
| **Known incompatibilities** | extensions kept off, or that can't run here | flips a kept-off one between "keep off" and "leave as you have it" |

Marks: `[x]` on, `[ ]` switched off, ` · ` installed but not part of the profile,
`[+]` added (not saved yet), ` ✗ ` kept off or can't run, ` ? ` a decision to make.

## Adding your own extensions

**From a folder** (one you wrote, or unpacked from a zip): put it in your
overlay's `extensions/<uuid>/` and run `themer apply`. It's linked and switched on
like the profile's own, and listed under "Added by you".

**One that's already installed**, on or off:

```console
$ themer enable extensions/caffeine@patapon.info --apply
  switched extensions/caffeine@patapon.info on
✓ saved in ~/.config/themer/overlay/graphite/overlay.toml
applying Graphite (graphite)
Adding Caffeine. Extensions you add are other people's code. …
  listed   /org/gnome/shell/enabled-extensions += caffeine@patapon.info
✓ graphite: 2 applied, 100 unchanged
✓ switched on and running: Caffeine
```

In `themer ui`, select it under **Installed here** and press Space. It moves up to
the profile's group once saved.

| | |
|---|---|
| what's written | the uuid, in your overlay's `[add]` table. Nothing is installed or copied: themer switches on the copy that's already there |
| `themer apply` | switches it on, and [checks it](#after-switching-extensions-on-the-check) |
| taking it out | `themer disable extensions/<uuid>`, or Space again |
| `themer remove` | puts it back as it was before you added it: one that was off goes back off; one that was already on stays on |
| on another machine | your overlay goes where you apply the profile; where the extension isn't installed it's skipped with a warning |

Refused, with the reason:

- an extension not made for your GNOME version (GNOME wouldn't run it)
- one the profile keeps off because of a clash (`themer resolve <uuid> keep` first,
  if you want both)
- `themer disable` on an installed extension that isn't part of the profile
  (themer leaves it as you have it)

## Known incompatibilities

Three kinds, each listed with why:

1. **A clash the profile declares.** Graphite keeps Ubuntu Dock off, because two
   docks would show. It's switched off while the profile is applied and put back
   as it was on removal. Space (or `themer resolve ubuntu-dock@ubuntu.com keep`)
   leaves it as you have it instead.
2. **Not made for this GNOME.** Its `metadata.json` doesn't list your GNOME version,
   so GNOME won't run it: *"Not made for GNOME 50 (it lists 46, 47, 48, 49)"*. It
   can't be added; it's listed so you know why it isn't working.
3. **Failed when themer switched it on**, or **kept off by your choice** after it
   broke (or was broken by) another one. GNOME's error is shown. Adding it again is
   allowed: the check runs again.

## Conflicts you decide

Two situations have no single right answer. themer asks once, recommends one and
says why, and remembers your answer in the overlay's `[resolve]` table.
([why ask at all](design-decisions.md#conflicts-are-asked-once-before-anything-changes))

### Two versions of the same extension

The profile brings its own copy of an extension that's already installed in
another version, in your home folder or the system's:

```console
$ themer resolve
Dash to Dock  dash-to-dock@micxgx.gmail.com  needs your choice
  Dash to Dock: yours v1 is installed; Graphite brings v110. Yours isn't made for GNOME 50.
    1  mine     use yours (v1)
    2  profile  use Graphite's (v110)  (recommended)
```

How the recommendation is made:

```mermaid
flowchart LR
    S{"same<br/>version?"}:::ask -->|yes| U["nothing asked:<br/>yours is used"]:::ask
    S -->|no| A{"yours runs<br/>here?"}:::ask
    A -->|"no, but the profile's does"| RP["recommend the profile's"]:::src
    A -->|"yes (or neither does)"| B{"prefer =<br/>pinned?"}:::ask
    B -->|"yes, and the profile's runs here"| RP
    B -->|otherwise| C{"yours<br/>older?"}:::ask
    C -->|"yes, and the profile's runs here"| RYW["recommend yours, warning that<br/>some of the profile's settings<br/>may not apply"]:::youwarn
    C -->|otherwise| RY["recommend yours"]:::you
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef youwarn fill:#ddd6fe,stroke:#c2410c,stroke-width:2px,stroke-dasharray:5 3,color:#2e1065
```

- **Use the profile's:** yours is moved into themer's backups and the profile's
  copy is linked in its place. GNOME prefers a copy in your home folder over the
  system's, so this also works over a system copy.
- **Use yours** (now or later): themer's copy is removed and yours is put back from
  the backups, exactly as it was.
- `themer remove` always leaves yours in place.

The decision stays visible after you answer: the row says which copy runs
("yours (v57) runs (your choice)"), and themer still knows your copy's version
while it's in the backups.

### An extension the profile clashes with, that's running

```console
Ubuntu Dock  ubuntu-dock@ubuntu.com  needs your choice
  Ubuntu Dock is on, and Graphite keeps it off. Clashes with Dash to Dock: two docks would show.
    1  off      switch Ubuntu Dock off while Graphite is applied  (recommended)
    2  keep     keep Ubuntu Dock on (both run)
```

Asked only if it's actually running: if it's off already there's nothing to
decide, and it's simply kept off. "Running" comes from the shell itself when it can
be asked, because Ubuntu's session mode runs Ubuntu Dock without listing it in
`enabled-extensions`.

### How you're asked

```mermaid
flowchart LR
    A["themer apply"]:::eng --> P{"undecided<br/>conflicts?"}:::ask
    P -->|no| GO["apply"]:::eng
    P -->|yes| D{"how was it run?"}:::ask
    D -->|"--dry-run"| W["says: would ask …<br/>saves nothing"]:::ask
    D -->|"-y"| R["takes the recommendations,<br/>saves them"]:::eng --> GO
    D -->|"no terminal"| N["follows the recommendations,<br/>doesn't save: asked next time"]:::eng --> GO
    D -->|"a terminal"| Q["asks you"]:::you --> S["saves your answers<br/>in [resolve]"]:::you --> GO
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
```

Or decide ahead of time:

- **`themer resolve`** lists every decision, and what you chose.
  `themer resolve <uuid> <choice>` takes the choice by name (`mine`, `profile`,
  `off`, `keep`) or number; choosing against the recommendation says so.
  `--forget` makes it ask again; `--apply` applies right away.
- **`themer ui`**: the **Conflicts** group at the top. 1 / 2 (or Space) choose,
  `s` saves; the details pane shows the question, why, and the choices.

**Changing your mind:** `themer resolve <uuid> <other choice> --apply`. Everything
a choice did is undone by the next apply: a link removed and your copy restored,
an extension switched back on.

## After switching extensions on: the check

When GNOME Shell is running, `themer apply` asks it about every extension, before
and after switching some on (over D-Bus, `org.gnome.Shell.Extensions`):

```mermaid
sequenceDiagram
    box rgba(109,40,217,0.12) you
    actor You
    end
    box rgba(14,116,144,0.12) themer
    participant T as themer apply
    end
    box rgba(21,128,61,0.12) GNOME
    participant S as GNOME Shell
    end
    T->>S: state of every extension (before)
    T->>T: note: switching on A, B (in case the shell crashes)
    T->>S: switch on A, B (enabled-extensions)
    S->>S: starts A, B and restarts the ones loaded after them
    T->>S: wait until nothing is activating, ask again (after)
    T->>T: compare: what failed? what was active and isn't now?
    alt everything started
        T->>You: switched on and running: A, B
    else A failed
        T->>You: A didn't start (GNOME's error). Switch it back off?
    else C was working and isn't now
        T->>You: C stopped when themer switched on B. Which should stay?
    end
    T->>T: clear the note
```

| what goes wrong | how GNOME shows it | what themer does |
|---|---|---|
| it isn't made for this GNOME | its metadata | refuses to add it; one switched on anyway is reported as not starting |
| GNOME can't load it (`metadata.json` missing `uuid`, `name`, `description` or `shell-version`, or a uuid that isn't its folder's) | the shell doesn't list it | reported as not starting, with which field is missing |
| it throws while starting | ERROR, with the message | names it with the error, asks to switch it back off |
| it breaks one you were running | that one goes from active to ERROR | asks which should stay ([below](#when-one-breaks-another)) |
| it errors later, while running | JS errors in the journal from its folder | a warning; it stays on |
| it crashes the shell | the session ends | the next themer run says which extensions it was switching on |
| two docks, overlapping panels | nothing reports it | nothing; switch it off yourself |

### When one breaks another

```console
✗ Broken Two didn't start: Error: broken two
✗ Victim One was working and isn't now: Error: broken by Breaker Test
✗ Victim Two was working and isn't now: Error: broken by Breaker Test
Switch Broken Two back off? [y/N] y
Victim One stopped working when themer switched on Breaker Test, Good Two. Which should stay?
  1) keep Victim One: switch Breaker Test, Good Two back off   (recommended)
  2) keep Breaker Test, Good Two: switch Victim One off while Graphite is applied
  3) keep both as they are (log out and back in: it may have been a hiccup while starting)
Choose 1-3 [Enter: keep Victim One: switch Breaker Test, Good Two back off] 2
Victim Two stopped working when themer switched on Breaker Test, Good Two. Which should stay?
  …
Choose 1-3 [Enter: …] 3
✓ Broken Two switched back off
✓ Victim One switched off
! Victim Two still isn't working: log out and back in
```

| answer | what happens |
|---|---|
| **keep the old one** (the default) | the new ones go back off. That settles the other broken ones too, so themer stops asking: *"Breaker Test going back off answers the others too (Victim Two); nothing more to ask."* |
| **keep the new ones** | the old one is kept off while the profile is applied (`[resolve]` uuid = `"off"`), listed under known incompatibilities, and back on when the profile is removed |
| **keep both** | nothing changes |
| `-y`, or no terminal | keep the old one, and switch back off what failed |

- An extension that failed to start itself isn't blamed for breaking others.
- What's switched back off is recorded with its error and listed under known
  incompatibilities: an added one leaves `[add]`, a profile extension goes into
  `[disable]`.
- One GNOME limit: an extension in ERROR can't be switched on again until you log
  out and back in. themer says so.

Why "keep the old one" by default: you knew it worked.
([decision](design-decisions.md#extensions-are-checked-after-switching-on))

## When a logout is needed

GNOME loads extensions at login. themer tells you exactly which changes wait for
one, instead of a blanket "log out":

| change | takes effect |
|---|---|
| switching on or off an extension that was installed before you logged in | at once |
| an extension installed during this session | at the next login: *"Blur my Shell … start after you log out and back in"* |
| a new version of an extension that's running | the old one runs until you log out: *"Dash to Dock v110 replaces v57 after you log out and back in"* |
| the profile's copy replacing yours while the shell runs yours | at the next login, and it's checked then |
| `themer remove` | its extensions are switched off at once |

Some extensions only fully set themselves up at login. If one doesn't look right
after switching it on, log out and back in once.

## An extension whose files went away

A profile update can rename or delete an extension the shell is running (a
`git pull` that moves `extensions/old@x` to `extensions/new@x`). The shell keeps
the old one, and its stylesheet, loaded. Switching it off the plain way breaks
User Themes until the next login:

```mermaid
sequenceDiagram
    box rgba(14,116,144,0.12) themer
    participant T as themer
    end
    box rgba(21,128,61,0.12) GNOME
    participant S as GNOME Shell
    participant U as User Themes
    end
    rect rgba(185,28,28,0.10)
    Note over T,U: without the fix
    T->>S: remove old@x's link, switch it off
    S->>U: restart the extensions started after old@x
    U->>U: reload the theme: re-read every loaded stylesheet
    U--xU: old@x's stylesheet is gone: ERROR until the next login
    end
    rect rgba(21,128,61,0.10)
    Note over T,U: what themer does instead
    T->>T: point old@x's link at a placeholder with empty stylesheets
    T->>S: switch old@x off
    S->>U: restart, reload: placeholders read fine
    T->>S: wait until the shell has let go of old@x
    T->>T: remove the link, then the placeholders
    end
```

If the mark appears anyway (a shell slower than the wait), the check after applying
names the real cause instead of offering to switch extensions off. Logging out
clears it. ([decision](design-decisions.md#an-extension-whose-files-vanished-is-let-go-of-first))

## Settings a version doesn't have

A profile's settings for an extension (`extensions.d/`) are written for a
particular version. themer reads the installed version's schema
(`schemas/*.gschema.xml`, child schemas included) and reports any setting it
doesn't have, instead of saving it for nothing:

```
• Blur my Shell v57 has no setting corner-radius from extensions.d/blur-my-shell.ini: saved, but this version ignores it
```

The extension's row in `themer show` and `themer ui` says the same. Settings
outside the extension's own path, and ones using `{placeholders}`, aren't checked.

## Disclaimer

Extensions you add are other people's code. themer switches them on and off for
you but can't vouch for them: check they support your GNOME version and don't
overlap with what you already run. If one fails to start or breaks another,
themer says so and offers to switch it back off. It can't spot visual clashes, or
undo changes an extension makes on its own while it runs.

## Where it's all kept

Your choices, in `~/.config/themer/overlay/<profile>/overlay.toml`:

```toml
[disable]                       # parts of the profile you switched off
items = ["extensions/blur-my-shell@aunetx"]

[add]                           # installed extensions you added
extensions = ["caffeine@patapon.info"]

[resolve]                       # your answers
"dash-to-dock@micxgx.gmail.com" = "mine"     # or "profile"
"ubuntu-dock@ubuntu.com" = "off"             # or "keep"
"hidetopbar@mathieu.bidon.ca" = "off"        # yours, kept off while the profile is applied
```

themer's own notes, in `~/.local/state/themer/`:

| file | what |
|---|---|
| `extension-failures.json` | extensions switched back off after failing, with the error and the date (shown under known incompatibilities; adding one again clears it) |
| `switching-on.json` | written just before extensions are switched on, removed after the check. Still there with a different shell running means the session ended in between: a crash, most likely |

In a profile's `theme.toml` ([profile-format.md](profile-format.md#extensions)):
`[[extension]]` (with `prefer`), `[conflicts]`, and `[descriptions]`, whose
`"extensions/off:<uuid>"` entry gives the reason shown for a clash.

## Edge cases covered by the tests

The unit tests (`tests/unit/test_extensions.py`, `test_choices.py`) and sandbox
phases G, H, I and O (a real headless GNOME Shell, see [testing.md](testing.md))
cover, among others:

- the same version on both sides; yours newer, older, or not made for this GNOME;
  the profile's not made for it; `prefer = "pinned"`
- the system's copy instead of yours; the same version there
- use the profile's → use yours → use the profile's → remove: yours byte-identical
- your copy's version still known while it's in themer's backups
- a clash running only by Ubuntu's session mode; a clash that's off (not asked);
  one themer switched off before (not asked again)
- `-y`, no terminal, dry run, typed answers (an invalid one asked again), three
  decisions answered differently in one go
- an extension added while already on stays on after remove
- an added extension that isn't installed here
- three extensions switched on at once: one fails, one breaks three running ones,
  each answered differently; "keep the old one" ends the questions
- the shell still running your old copy after the profile's replaced it: not judged
  by the stale state
- an extension GNOME can't load (bad `metadata.json`), or that's out of date
- a crash note from an earlier shell
- an extension with a stylesheet renamed in the profile while the shell runs it,
  started before User Themes (phase O, which reproduces the failure without the fix)
- versions reported as `78.0` by the shell and `78` in metadata
