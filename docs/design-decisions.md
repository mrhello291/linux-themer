# Design decisions

Why themer works the way it does. Each entry gives the decision, the reason,
what it costs, and where it lives in the code. Many of them came from something
that broke on a real desktop or in the sandbox; those say what broke.

New decisions go here when they're made. [roadmap.md](roadmap.md) tracks what's
built and what's next.

**Contents**

| | decision | in one line |
|---|---|---|
| **The product** | [Profiles first, not a bigger Tweaks](#profiles-first-not-a-bigger-tweaks) | a profile is an authored look; you choose within it |
| | [Your choices live in your overlay](#your-choices-live-in-your-overlay) | so `git pull` never overwrites them |
| | [One folder pattern for everything](#one-folder-pattern-for-everything) | no special case for the first or default one |
| | [Adding is dropping in](#adding-is-dropping-in) | a folder in the right place is enough |
| | [An area earns its place](#an-area-earns-its-place) | why there's no Appearance area |
| | [Picks where GNOME uses one](#picks-where-gnome-uses-one) | `(•)` instead of `[x]` for the shell theme, the pointer, fonts … |
| | [Shortcuts are found, not declared](#shortcuts-are-found-not-declared) | an extension's settings already say what they are |
| | [One place decides a setting](#one-place-decides-a-setting) | a shortcut you change isn't also under Settings |
| | [Cities are looked up once](#cities-are-looked-up-once) | the weather service gets a name, never where you are |
| **Undo and safety** | [Every change is a recorded operation](#every-change-is-a-recorded-operation) | the ledger is the source of truth |
| | [Removal never reads the profile](#removal-never-reads-the-profile) | delete the folder, `remove` still works |
| | ["Before" means before themer](#before-means-before-themer) | the original value is carried forward |
| | [You win](#you-win) | a value you change is yours from then on |
| | [Switching off happens before planning](#switching-off-happens-before-planning) | no special undo path |
| | [A crash leaves one operation to settle](#a-crash-leaves-one-operation-to-settle) | the write-ahead journal |
| | [The engine lives outside the clone](#the-engine-lives-outside-the-clone) | uninstall works after `rm -rf` |
| | [Effects stay in our session](#effects-stay-in-our-session) | a test can't touch your real desktop |
| | [Screenshots come from a sandbox](#screenshots-come-from-a-sandbox) | a real desktop leaks its owner into every shot |
| | [No side files nobody recorded](#no-side-files-nobody-recorded) | removal really is complete |
| | [Code runs only with consent](#code-runs-only-with-consent) | scripts, git extensions |
| | [Downloads are pinned; install scripts never run](#downloads-are-pinned-install-scripts-never-run) | build steps instead |
| | [Typos are errors](#typos-are-errors) | unknown keys in `theme.toml` fail loudly |
| | [A view never guesses](#a-view-never-guesses) | unknown is shown as unknown, not as a removal |
| **Where profiles come from** | [Folders are used where they are; downloads are copied in](#folders-are-used-where-they-are-downloads-are-copied-in) | live edits vs. tidy Downloads |
| | [One resolver for every command](#one-resolver-for-every-command) | every command takes a folder, archive or URL |
| | [Profiles belong to the ui, not to a profile](#profiles-belong-to-the-ui-not-to-a-profile) | why `themer show` doesn't list them |
| **Working with GNOME** | [themer decides every icon](#themer-decides-every-icon) | GTK's own lookup breaks "first wins" |
| | [GTK CSS is inlined, not imported](#gtk-css-is-inlined-not-imported) | snaps can't follow the import |
| | [A GTK 3 theme can ride in a shell theme folder](#a-gtk-3-theme-can-ride-in-a-shell-theme-folder) | a GNOME theme folder holds both |
| | [Fonts stay until you log out](#fonts-stay-until-you-log-out) | the shell never reloads fonts |
| | [An extension whose files vanished is let go of first](#an-extension-whose-files-vanished-is-let-go-of-first) | or User Themes breaks until login |
| | [Exact logout notices](#exact-logout-notices) | ask the shell instead of "log out to be safe" |
| | [Conflicts are asked once, before anything changes](#conflicts-are-asked-once-before-anything-changes) | with a recommendation and why |
| | [Extensions are checked after switching on](#extensions-are-checked-after-switching-on) | "keep the old one" by default |
| | [Schema defaults, not `gsettings get`](#schema-defaults-not-gsettings-get) | emptied lists were left behind |
| | [Font settings that GNOME ignores on their own](#font-settings-that-gnome-ignores-on-their-own) | `font-rendering`, `titlebar-uses-system-font` |
| | ["Every app" and where fallbacks go](#every-app-and-where-fallbacks-go) | browsers and terminals ask fontconfig |
| | [Sounds are built into one theme](#sounds-are-built-into-one-theme) | one pick per event |
| | [There's no lock-screen wallpaper](#theres-no-lock-screen-wallpaper) | GNOME 50 doesn't read one |
| | [Settings a look depends on warn; they don't enforce](#settings-a-look-depends-on-warn-they-dont-enforce) | you still win |
| | [Snap apps are a check, not a setting](#snap-apps-are-a-check-not-a-setting) | nothing reaches inside a snap |
| | [Extension stylesheets outrank the theme](#extension-stylesheets-outrank-the-theme) | so a profile fixes them with another extension |
| **Not done, on purpose** | [Not doing (yet)](#not-doing-yet) | what was considered and left out |

---

## The product

### Profiles first, not a bigger Tweaks

**Decision.** A profile is an authored, complete look, and everything it uses
lives in its folder. Outside the folder themer only makes links and writes
settings. A profile lists only its own options and the ones you add for it.
themer never lists themes installed elsewhere (`~/.themes`, `/usr/share/themes`),
and never offers a "GNOME default" row.

**Why.** A profile's parts are tuned to each other. In Graphite, Blur My Shell's
pipelines match the shell CSS, `graphite-bms-accent` covers Blur My Shell's accent
colours, and slate is set for the shell, GTK 3 and GTK 4 together. That tuning is
why a profile can be shared, and why it can be removed as one recorded bundle.
A picker over everything installed already exists: GNOME Tweaks.

**Trade-off.** To use a shell theme from somewhere else, you drop it into the
profile's overlay first. People who want a different look altogether fork the
profile (`themer fork`, planned).

**Weighed against.** Making every area a picker over the whole machine, with a
profile as a saved set of picks (decided 2026-11-29).

### Your choices live in your overlay

**Decision.** Everything you decide (parts switched off, extensions added,
conflict answers, picks, icon order) is written to
`~/.config/themer/overlay/<profile>/overlay.toml`, never into the profile.

**Why.** Profiles are often git clones. Writing into them would make every
`git pull` a merge conflict, and would make your choices travel with a profile you
share. The overlay sits outside the clone, survives updates, and is plain TOML
you can edit by hand. Writes touch only themer's own tables and keep every other
line and comment.

**Trade-off.** Two places to look. `themer show` and `themer ui` mark what came
from the overlay ("Added by you", "your choice").

**Where.** `themer/manifest/overlay.py` (the writer re-parses before saving, so
a write can't leave a broken file).

### One folder pattern for everything

**Decision.** Every option of an area is a folder of its own, laid out the way
the desktop expects it, with no special case for the first or only one:
`shell/<Name>/gnome-shell/`, `wallpapers/<Name>/`, `sounds/<Name>/`,
`icons/packs/<Name>/`, `extensions/<uuid>/`, `apps/<name>/`.

**Why.** One rule to learn. A downloaded theme folder can be dropped in as it is.
The profile's own options and yours look identical, so the code has one path for
both. Graphite's shell theme used to live directly in `shell/`; it moved to
`shell/Graphite/` so it isn't special.

**Trade-off.** One extra folder level for a profile with a single theme.

### Adding is dropping in

**Decision.** A folder with a `metadata.json` in `extensions/` is an extension of
the profile. A picture straight in `wallpapers/` is a wallpaper named after its
file. A theme folder in `icons/packs/` is a pack. No `theme.toml` entry is needed
to add something that's a file.

**Why.** Checking every area by dropping one thing into an overlay and applying
found two that needed more: an extension folder was ignored unless an
`[[extension]]` listed it, and a wallpaper had to be a folder even for one picture.
Both were fixed. `theme.toml` is for what can't be a file: downloads, things from
extensions.gnome.org, settings.

### An area earns its place

**Decision.** An area exists when it has a choice to make or files to manage.
Light/dark style, the accent and window buttons stay plain settings (`dconf/`),
not an "Appearance" area.

**Why.** An Appearance area would give one key two homes (`dconf/` and
`[appearance]`) with no clear line between them (animations? the clock?). Fonts
are dconf keys too, but they have choices and files to install. Graphite has one
style and one accent, and a pick with one option is noise.

**What was done instead.** The real problem was that switching to light style
half-breaks Graphite and themer only said "changed by you". Now a profile names
such settings in `[requires.settings]` and themer explains them (see
[Settings a look depends on](#settings-a-look-depends-on-warn-they-dont-enforce)).
If a profile ever ships real light and dark versions, that becomes a profile-wide
variant pick that switches several areas together.

### Picks where GNOME uses one

**Decision.** Where GNOME uses exactly one thing (a shell theme, a pointer, a
wallpaper, a font per role, a sound per event, a pack's variant), the area shows
picks, `(•)`/`( )`, instead of switches, `[x]`/`[ ]`. Most picks also offer
"Leave mine" / `yours`.

**Why.** Switching shell themes on and off one by one has no meaning when only
one loads. `yours` is how you tell themer to leave a setting alone without
switching the whole area off, and it puts back what you had if themer set it
before. Planning reads the pick; nothing is restricted.

**Where.** `Item.pick` in `themer/modules/base.py`; `[choose]` in the overlay.

---

### Shortcuts are found, not declared

**Decision.** The Shortcuts area lists every setting that holds a shortcut in the extensions a
profile ships. There's no list of them in `theme.toml`. In the ui you write the keys out
(`super+shift+e`) instead of pressing them.

**Why.** The extension's schema already has the name, the default and the type. A second list would
be forgotten the first time a shortcut is added. Pressing the keys can't work: a terminal never
sees the Super key, because GNOME takes it.

Extensions from extensions.gnome.org aren't listed. They have a preferences window for this, and
some have dozens of shortcuts that have nothing to do with the look.

**Off is an empty list.** That's how GNOME itself stores "no shortcut", and what's behind it can
still be opened in other ways. Switching the whole area off therefore switches every shortcut off,
instead of leaving them at their defaults.

**In code:** `themer/modules/shortcuts.py`, `themer/platform/keybindings.py` (what's in use).

### One place decides a setting

**Decision.** A shortcut or widget you change is kept in `overlay.toml` and set by its own area.
If a settings file has the same key, the file's line says how it comes, and Settings marks it as not
used. Nothing is written for one that's left as it comes.

**Why.** Two areas setting one key would undo each other. Before, a clash with a shortcut of your
own could only be fixed with a hand-written settings file, and nothing told you about the clash.
Fewer writes also mean less work for the shell during a live switch.

**In code:** `claim` in `themer/modules/dconf.py`.

### Cities are looked up once

**Decision.** Adding a city sends the name you typed to Open-Meteo's place search, once, when you
ask. The position is rounded to about a kilometre and kept in your overlay. With the position typed
in, nothing is sent.

**Why.** Before, you had to find out latitude and longitude yourself. Open-Meteo gets the positions
for the forecast anyway, so nobody new learns anything. The list is in the overlay because where you
live doesn't belong in a profile you may share.

**In code:** `themer/sources/cities.py`, `themer/modules/widgets.py`.

---

## Undo and safety

### Every change is a recorded operation

**Decision.** Modules never change the machine. They describe what they want as
*operations* (link, copy, block, keyfile, json, dconf-key, dconf-list,
dconf-dict, generated, run), and only the executor runs them. Each one that runs
is stored in the ledger with what was there before.

**Why.** With one place that changes things, there is one place to record them,
and undo can be written once per kind of change instead of once per area.
Adding an area never adds a new way to leave something behind.

**Where.** `themer/ops/`, `themer/state/ledger.py`. See
[architecture.md](architecture.md#operations).

### Removal never reads the profile

**Decision.** Undo uses only the ledger entry: no module, no manifest, no profile
folder.

**Why.** People delete clones. A profile can be renamed by a `git pull`. Removal
must work in exactly those cases. `~/.local/state/themer/uninstall.sh` does the
same without themer installed, and `themer watch enable` removes the theme
automatically when its folder disappears.

**Trade-off.** Everything undo needs must be saved at apply time: backups, the
original value, the folders an op created, a script's `remove` (copied into
themer's state folder).

### "Before" means before themer

**Decision.** When an operation is applied again with a new spec (the profile
changed, or you switched profiles), it keeps the *original* value from the first
time themer touched that thing.

**Why.** Switching from profile A to B and then removing B must give back your
settings, not A's. The same goes for `themer reclaim`: handing a value back keeps
the pre-themer baseline, not the value you had set in between. That second case
was a real bug: removal restored the interim value.

**Where.** `prev` in `Op.prepare`; `reclaimed` in `themer/engine/executor.py`.

### You win

**Decision.** If something themer set no longer matches what it wrote, someone
changed it on purpose. That entry is *released*: dropped from the ledger, left
alone on `remove`, and skipped by later applies until you run `themer reclaim`.

**Why.** themer can't tell your change from an app's, and overwriting either
would be worse than leaving it. Most of the time it's you in GNOME Settings, and
you'd be annoyed to see it reverted on the next apply.

**Trade-off.** An app that rewrites a setting on its own also releases it. `themer
status` counts released items and `themer doctor` lists them, so nothing goes
quietly.

**Where.** `TAKEN_OVER` in `themer/ops/base.py`; `Executor.reconcile`.

### Switching off happens before planning

**Decision.** Switching an item off is an edit to the loaded manifest (drop an
`[[extension]]`, hide a folder, drop a key), made before the planner runs. The
executor has no notion of "switched off".

**Why.** The planner already has the rule "in the ledger, not wanted → undo".
Making the item not wanted reuses that rule, so switching something off is
exactly as safe as `themer remove`. There are six generic switch kinds, and
`manifest/toggles.py` applies them without knowing what any section means.

**Weighed against.** A special case in the executor that skips some ops. It would
have needed its own undo path, its own tests and its own bugs.

### A crash leaves one operation to settle

**Decision.** Before each operation runs, its intent goes into a journal file.
After the ledger is saved, the journal is cleared. At start-up, a non-empty journal
means the last run died mid-operation, and that one operation is settled: kept if
it fully landed, rolled back if not.

**Why.** Ctrl-C, a power cut or a logout can stop themer at any point. With one
operation in flight at a time, there's never more than one thing to reason about.
The ledger and journal are written atomically (write a temporary file, then rename).

**Where.** `themer/state/journal.py`, `Executor.recover`; tested in `test_recovery.py`.

### The engine lives outside the clone

**Decision.** `install.sh` copies the engine to `~/.local/share/themer/engine`
(`--dev` links it instead, for working on themer).

**Why.** If `themer` ran from the clone, deleting the clone would delete the only
thing that can remove the theme.

### Effects stay in our session

**Decision.** Effects that touch processes (restarting `mutter-x11-frames`,
`systemctl --user`) only reach processes in themer's own D-Bus session. Tests run
with `effects=False`, and every helper command gets HOME and XDG folders from
themer's paths, never from the parent environment.

**Why.** A unit test once reached the real desktop's `mutter-x11-frames` through
the shared session bus. Mutter respawned it that time, but a test must never be
able to touch the desktop it runs on.

**Also.** `mutter-x11-frames` is restarted with SIGINT. Mutter doesn't respawn it
after SIGTERM, and X11 windows lose their titlebars.

### Screenshots come from a sandbox

**Decision.** The README's screenshots and the demo video are made by
`tests/sandbox/showcase/`: a headless GNOME Shell in its own home and its own D-Bus
session, driven over D-Bus. Only Ubuntu's own apps are left in its app grid, and
themer prints every path in `$HOME` as `~`, link targets and `file://` values
included.

**Why.** A real desktop leaks its owner into every shot: the Wi-Fi network's name
in quick settings, partitions in the dock, every installed app in the app grid
(and in themer's output, which names each launcher it fixes), `user@host` in a
terminal's title, the user's name on the unlock dialog, the home folder in every
path. The first screenshots were taken half by hand in a sandbox and still showed
two partitions in the dock and some installed apps. A script also makes every shot
again when a profile's look changes.

**Cost.** Driving the shell needs GNOME's unsafe mode, which lets any program on
that session bus run code in the shell. The driver extension switches it on only
when HOME is the showcase's and `THEMER_SANDBOX=1`, and the scripts only ever stop
processes whose HOME is the sandbox's. New extensions need a login, so the video
is two takes with a "log out and back in" card between them, which is also what a
user sees.

**Where.** `tests/sandbox/showcase/`; `show_home` in `themer/core/paths.py`.

### No side files nobody recorded

**Decision.** Anything themer creates is an operation in the ledger, including
folders it had to make.

**Why.** `update-desktop-database` used to write a `mimeinfo.cache` that nothing
owned, so it stayed after removal. It isn't needed (GNOME Shell watches the
launcher folder itself) and was dropped. The watcher now records the folders it
creates. A folder two entries share is handed to the one that's left when the
first is undone, so the last one out removes it.

**How it's held.** The sandbox checks that removing everything leaves `dconf
dump /` and the file tree byte-identical to before.

### Code runs only with consent

**Decision.** Scripts (`scripts/<name>/`, an app's script) and extensions built
from git are code. They run only with `--allow-scripts` or after you confirm, are
shown first, and run again only when they change (their hash is recorded).
A profile can say `[scripts] enable = false`. Shell themes are CSS and assets,
never code.

**Why.** A theme is something people download from strangers. Nothing in a
profile runs while it's fetched, and nothing runs without you seeing it.

**Trade-off.** themer can't see what a script changes. Without a `remove` script
it can't be undone, and `themer show` says "can't be undone".

### Downloads are pinned; install scripts never run

**Decision.** Every download is checked against its sha256 (`themer lock`
writes them to `themer.lock`). Icon packs are assembled with declarative build
steps (`copy`, `replace`, `relink`, `index`, `delete`) instead of running the
pack's own `install.sh`. Archives are unpacked with path-traversal protection.

**Why.** Upstream install scripts write wherever they like, often with `sudo`,
and nothing records what they did. Build steps can't reach outside the download
and the output folder, and their result goes into a content-addressed store, so
the same recipe gives the same folder.

**Where.** `themer/sources/`; Graphite's `[[icons.pack]]` is Colloid's install
script rewritten as steps.

### Typos are errors

**Decision.** Unknown sections or keys in `theme.toml` or `overlay.toml` are
errors. Old forms that changed meaning (`hooks/`, `[wallpaper] file`) are errors
that say how to move to the new one. Old item keys in an overlay's `[disable]`
keep working.

**Why.** A misspelled key that silently does nothing is the hardest bug a theme
author can have. Your saved switches, though, should never break because a key was
renamed.

**Where.** `themer/manifest/schema.py`; `RENAMED_KEYS` in `themer/manifest/loader.py`.

### A view never guesses

**Decision.** When `themer show` or `themer ui` can't plan an area fully (a
download isn't cached, you're offline), what it can't account for is shown as
unknown, never as "to undo". Builds already in the store are reused even when the
download cache was cleared.

**Why.** With the cache cleared, offline planning once missed the extensions'
install links, and the view called them "to undo". A view that says it will
remove things it won't is worse than one that says "I don't know".

---

## Where profiles come from

### Folders are used where they are; downloads are copied in

**Decision.** A profile folder is linked where it is. An archive, a download URL
or a git repository is copied into `~/.local/share/themer/profiles/<id>`.

**Why.** Linking into your own folder keeps edits live, which is what you want
while authoring. Linking into `~/Downloads` would make tidying up take the look
away. `imported.json` remembers where each copy came from, so fetching it again
updates it, and themer never replaces a folder there that it didn't fetch.

**Trade-off.** A loose folder (one themer doesn't search) is said once on apply:
moving it takes the look away (`themer watch enable` then removes it cleanly).

### One resolver for every command

**Decision.** `cli.py` turns whatever names a profile (an id, a folder, a folder of
profiles, an archive, a URL, a git URL) into a folder before the command runs.

**Why.** Every command (`apply`, `show`, `ui`, `lock`, `add` …) gets the same
behaviour for free, and no command has its own idea of what a profile reference
is.

**Where.** `themer/commands/locate.py`.

### Profiles belong to the ui, not to a profile

**Decision.** `themer ui`'s first area, Profiles, is added by the ui session. It
isn't an area of the profile, and `themer show` doesn't list it. Space there shows
a profile without applying it and never writes a `[choose]`.

**Why.** Every other area describes one profile's parts. Switching profiles is a
different act: an apply with a preview. The ui starts on the profile's own areas
when a profile is named, even if nothing is applied, so you can see a profile's
conflicts before applying.

---

## Working with GNOME

These are places where GNOME (or GTK, or fontconfig) behaves in a way that a
simple approach got wrong. Most were found on a live shell in the sandbox.

### themer decides every icon

**Decision.** themer builds one icon theme holding a link to the winning file for
every icon name: the profile's own icons first, then the packs in order. The
packs' fallbacks (Adwaita, hicolor) go last.

**Why.** The first version listed the packs in the combined theme's `Inherits=`
and let GTK search. GTK broke "first wins" twice (reproduced with GTK 3). It
searched pack A's own fallback (Adwaita) before pack B, and it took A's 16px
bitmap over B's SVG. Deciding each icon in themer means GTK 3, GTK 4, the shell's
`St.IconTheme` and Qt all show the same file. The sandbox checks GTK 3 and the
shell against each other.

**Why no conflict list.** Packs overlap almost everywhere (Colloid and
Numix-Circle share 4,649 app icons), and an overlap breaks nothing. A list would
be thousands of questions. One rule, with counts that show its cost ("supplies
11,679 of 16,328") and exceptions for the few icons you care about, is enough.

### GTK CSS is inlined, not imported

**Decision.** `gtk.css` is linked when you have none. If you already have your
own, the profile's CSS goes into a marked block at the top of your file, inlined
rather than `@import`-ed.

**Why.** Snap apps can't follow a relative import out of their confinement, so
an `@import` would silently do nothing in them.

### A GTK 3 theme can ride in a shell theme folder

**Decision.** A profile can ship its own GTK 3 theme as `shell/<Name>/gtk-3.0/`,
next to the shell theme's `gnome-shell/`, and name it in `gtk-3.0/settings.ini`.
There's no separate "GTK themes" folder in a profile.

**Why.** Ubuntu packages few GTK 3 themes, and Catppuccin Mocha's (adw-gtk3,
recoloured) isn't one of them. Asking people to install a theme by hand breaks
"one folder". A GNOME theme folder already holds both parts (`Yaru-dark`,
downloaded themes), the shell module already links the whole folder to
`~/.themes/<Name>`, and that's where GTK 3 looks. So it needed no code, and a
downloaded theme folder still drops in as it is
([one folder pattern](#one-folder-pattern-for-everything)).

**Trade-off.** Switching that shell theme off in `themer ui` takes the GTK 3
theme with it: GTK 3 apps fall back to Adwaita until it's back on. The profile's
`[descriptions]` and README say so.

### Fonts stay until you log out

**Decision.** When a profile is removed while you're logged in, its font links
stay where they are. A fontconfig rule (`99-themer-leaving.conf`) hides them from
every program started afterwards. They're deleted at the next login (a one-time
autostart entry), or by the next themer command after it.

**Why.** GNOME Shell (mutter and St) loads fontconfig once per login and never
reloads it. `gsd-xsettings` tells GTK and X11 apps when fonts change, but not the
shell. Deleting the files made the shell keep picking them by name and draw boxes
or nothing until the next login. A probe in the sandbox's live shell showed the
text vanishing right after `remove`.

**Detail.** The rule's globs start with `*`: an absolute glob is canonicalized by
fontconfig and then matches nothing. Applying a profile with the same fonts again
takes them back at once.

**Where.** `themer/engine/leaving.py`.

### An extension whose files vanished is let go of first

**Decision.** Before `apply` or `remove` undoes anything, an extension the shell
is running whose files are gone has its link pointed at a placeholder with empty
stylesheets. It's switched off, and themer waits for the shell to let go of it
before the link goes.

**Why.** Splitting `graphite-overrides` into two extensions renamed its folder
while the shell ran it. Switching it off made GNOME switch off and back on every
extension started after it. User Themes reloaded the theme each time, re-read
every loaded stylesheet, and failed on the missing one. GNOME then marks User
Themes failed until the next login. Any `git pull` that renames an extension
would do the same.

**The same, by themer's own hand.** Switching profiles (or removing one) while
the shell runs the old profile's extensions removed their links a moment before
the shell got round to switching them off: Graphite to Catppuccin Mocha after a
login left User Themes failed until the next one. So extensions the run is
about to remove are let go of first too, while their files are still there.

**In one write.** GNOME handles each change to `enabled-extensions` as one
batch: it switches off what left, newest first, so nothing else is restarted.
themer's undo writes the key once per extension (and `disabled-extensions` too),
and each write started a batch of its own. Written quickly, the batches overlapped:
Blur My Shell and Graphite's crisp-icons failed inside their own `disable()`, and
Dash to Dock was restarted halfway ("already initialized"). Written one at a time,
waiting for the shell between them, GNOME Shell sometimes froze for good (about
one removal in four, in the sandbox). So the undos run against a buffer and reach
dconf as one write of `enabled-extensions`; `disabled-extensions` follows once the
shell has let go.

**Where.** `themer/engine/stale.py` (`find`, `leaving`); sandbox phase O
reproduces the first failure without the fix.

### A pinned extension stays the pinned release

**Decision.** The folders of releases from extensions.gnome.org are read-only in
themer's store. If one holds a different release than the profile pins, themer
leaves that folder alone and builds the pinned release beside it (`v78-…-2`).

**Why.** GNOME checks for extension updates by itself and installs them at the
next login, by emptying the extension's folder and moving the new files in. It
follows themer's link into the store while doing it. Blur My Shell 80 went over the
pinned 78 that way, in a folder still called `v78-…`: it changed the popup style
Graphite's slate rules look for, and quick settings turned sage green. Dash to Dock
had been replaced the same way without anyone noticing.

**How it holds.** GNOME can't delete anything in a read-only folder. It logs
"Failed to install extension updates", drops the download and starts the release
that's there. The replaced folder isn't repaired in place because the running shell
has loaded it, and a new folder also makes the usual logout notice right.

**Cost.** GNOME offers the same update again later, so its "Extension Updates
Available" notification comes back. Newer releases arrive with the profile, through
`themer update` and `themer lock`. Deleting the store by hand needs
`chmod -R u+w` first; `themer self-uninstall` does that itself.

**Where.** `lock_tree` in `themer/core/fs.py`; `release_folder` in
`themer/modules/extensions.py`.

### Exact logout notices

**Decision.** With a shell to ask, themer says exactly which changes wait for a
logout (an extension installed this session, a new version of a running one,
environment variables) instead of a blanket "log out and back in".

**Why.** Switching an already-installed extension on or off takes effect at once
on GNOME 50. "Log out to be safe" trains people to ignore the notice. The shell
says which extensions it knows about over D-Bus, so themer can be exact.

### Conflicts are asked once, before anything changes

**Decision.** Two situations are yours to decide: two versions of one extension
(yours and the profile's), and an extension the profile clashes with that is
running. themer asks before changing anything, recommends one answer and says why,
and saves the answer in `[resolve]`.

**Why.** Either answer can be right, so themer shouldn't pick silently. Asking
halfway through an apply would leave the desktop half-changed. With `-y` or no
terminal, the recommendation is followed. Without a terminal it isn't saved, so
you're asked next time.

**Detail.** "Running" comes from the shell itself when it can be asked: Ubuntu's
session mode runs Ubuntu Dock without listing it in `enabled-extensions`.

### Extensions are checked after switching on

**Decision.** After switching extensions on, themer asks the shell how each one is
doing, and how the ones you were already running are doing. One that fails is
named with GNOME's error; one that broke another makes themer ask which should
stay. The default is to keep the old one.

**Why.** Extensions are other people's code, and the only real signals GNOME
gives are an ERROR state and an error message. Keeping what already worked is
the safe default: you knew it worked. A note left before switching on lets the
next run say which extensions were involved if the shell crashed.

**Not a failure.** One that ran earlier in this login and was switched off (the
shell reports it DISABLED, not INITIALIZED) often fails when switched on again:
GNOME imports an extension's code once per login. Going from Graphite to another
profile and back without logging out did that to Dash to Dock ("already
initialized"), and themer switched it off for good in the overlay. Now it's
reported as starting after the next login, and nothing is switched off.

**Limit.** Visual clashes (two docks) give no signal at all, and an extension in
ERROR can't be switched on again until you log out.

**Where.** `themer/engine/health.py`, `check()` in `themer/commands/apply.py`.

### Schema defaults, not `gsettings get`

**Decision.** A key's default is read from its schema (extension schemas
included), not from `gsettings get`.

**Why.** `gsettings get` returns the current value once a key is set, so emptied
lists were "restored" as `@as []` and left behind instead of being reset.

### Font settings that GNOME ignores on their own

**Decision.** Picking a smoothing also sets `font-rendering` to `manual`. A window
title font of its own also sets `titlebar-uses-system-font` to false ("Same as
interface" sets it true).

**Why.** Since GNOME 47, hinting and antialiasing are ignored unless
`font-rendering` is `manual`, so Graphite's smoothing setting did nothing.
`titlebar-font` is ignored while `titlebar-uses-system-font` is on.

### "Every app" and where fallbacks go

**Decision.** A fontconfig rule written from the picks (`61-themer-fonts.conf`)
makes `sans-serif`, `system-ui` and `monospace` mean the interface and monospace
fonts. Fallback fonts (emoji, symbols) come right after the profile's font where
it's put first, before the system's own.

**Why.** Browsers, Electron apps and terminals left on their defaults ask
fontconfig for `sans-serif` or `monospace` and never read GNOME's settings; they
got Noto Sans and DejaVu Sans Mono. A fallback added after everything never won
for emoji, because DejaVu Sans draws some in black and white. Elsewhere
fallbacks go after everything, since an emoji font first would draw the digits
too. The profile's own rules (`60-themer-*`) come first, so they can still change
it.

### Sounds are built into one theme

**Decision.** Each event GNOME plays (alert, notification, volume, screenshot …)
is a pick of its own, from any sound set the profile ships. themer builds one
sound theme, `themer-<id>`, with each event's names linked to its pick, and points
GNOME at it.

**Why.** GNOME uses one sound theme, but sets are good at different things.
Building one theme from the picks lets you take one set's alert and another's
screenshot. GNOME Settings keeps an alert sound you choose as a theme of its own
(`__custom`), which any sound theme replaces, so `yours` is what keeps it.

### There's no lock-screen wallpaper

**Decision.** themer sets no separate lock-screen picture.

**Why.** GNOME 50's unlock dialog makes its background with no settings schema:
it draws the desktop's picture, blurred. `org.gnome.desktop.screensaver
picture-uri` is never read. A profile styles the lock screen through the
wallpaper, Blur My Shell's lock pipeline, and an extension stylesheet (Graphite's
`graphite-lock-screen`).

### Settings a look depends on warn; they don't enforce

**Decision.** `[requires.settings]` names the settings a look breaks without, and
why. A changed one is still yours, but `apply`, `status` and `doctor` say what it
breaks and how to hand it back, and the Settings area marks it.

**Why.** "Changed by you" didn't tell anyone that light style half-breaks Graphite.
Re-applying the setting would break [You win](#you-win). An explanation keeps
both.

**Trade-off.** Profiles must name only settings the look really breaks without,
or the warnings become noise. `doctor` warns about one the profile doesn't set.

### Snap apps are a check, not a setting

**Decision.** Apps → Snap apps is an ` i ` row that reports how far the theme
reaches snaps. It changes nothing.

**Why.** Snaps take GTK themes from the gtk-common-themes snap and can't read
`~/.local/share/icons` or `~/.icons`, so there is nothing themer can set for them.
Saying so honestly beats a switch that does nothing. Their launchers still get the
theme's icons (Launchers → themed launcher icons).

### Extension stylesheets outrank the theme

**Decision.** When an extension's stylesheet paints over the shell theme, the fix
is another extension stylesheet, not more `!important` in the theme.

**Why.** In St, extension stylesheets outrank the shell theme whatever the
specificity, even its `!important` rules. Blur My Shell painted Graphite's toggles
with the system accent, which on Ubuntu is a Yaru colour that no setting can make
Graphite's slate. Graphite ships `graphite-bms-accent` for that, tested by
resolving the widgets under several accents (no reference colours needed). See
[Graphite's README](../profiles/graphite/README.md#accent-over-blur-my-shell).

---

## Graphite Nova

### A profile of its own, generated from Graphite

**Decision.** Nova extends Graphite instead of changing it, and its styling is
generated from Graphite's by `dev/build.py`, which cools the dark neutral greys and
leaves slate and light text as they are.

**Why.** Going back has to be one command. Copying the stylesheets by hand would
leave Nova behind at Graphite's next fix; this way both get it.

### Each extension carries a copy of what it shares

**Decision.** Code several extensions use lives in `dev/shared/`, and the build
copies it into each extension that lists it in `uses-shared`.

**Why.** An extension can only import from its own folder and GNOME's. A common
extension the others depend on would break them all when it's switched off, and
every part is meant to be a switch.

### The power screen confirms, GNOME decides

**Decision.** Log out, restart and power off need a second press. That press stands
in for GNOME's countdown dialog only when no app asks to wait and no update is
waiting to be installed. Otherwise GNOME's dialog opens as always.

**Why.** Two confirmations in a row are one too many, but GNOME's dialog is the
place that lists apps with unsaved work. Skipping it then would lose that work.

### One glass, and one place for its numbers

**Decision.** The notch, menus, the dock, dialogs and Nova's panels are the same glass. Its colour,
frost and tint are written down once, in `dev/shared/glass.js`. The notch and the panels use
that file directly, and `dev/build.py` turns it into Blur My Shell's pipelines for the menus and
the dock.

**Why.** Every surface had numbers of its own, and they had drifted apart. On one wallpaper the
notch came out 27% light, the panels 12 to 17%, dialogs 10% and the dock 60%. Now they're all
between 19 and 30%, depending on what part of the wallpaper is behind them. Blur My Shell takes
colour away towards the brightest channel and the shader towards grey, so the pipelines need
slightly different numbers to look the same.

In Power Saver Blur My Shell pauses. Menus and the dock then get a flat colour about as light as
the glass, because the notch next to them keeps its own.

### Menus have no gradient

**Decision.** Graphite's menus are one flat colour.

**Why.** Blur My Shell makes a menu's background transparent, but that only clears its colour. A
gradient stays, and what was left of it faded the glass to near-black at the lower end. The top
bar had the same problem once.

### Dialogs bring their own card

**Decision.** `nova-dialogs` puts GNOME's dialogs on a sheet of the glass and dims the desktop
evenly, by 42%. Blur My Shell's two layers for dialogs are off.

**Why.** Blur My Shell blurs and tints the whole screen behind a dialog and puts the dialog's own
blur below GNOME's dimming. GNOME then darkens all of it again towards the edges, and the dialog
was lost on a screen that was nearly black. If the sheet can't be made, the dialog opens anyway,
on a flat colour: it may be asking for a password.

### Panels draw whole frames while they're open

**Decision.** While a panel with a live blur is open (the shortcut sheet, the radial menu), GNOME's partial
redraws are switched off (`DISABLE_CLIPPED_REDRAWS`), and on again when the last one has closed. The blur's
strength is animated too.

**Why.** GNOME repaints only what changed, such as a button under the pointer. A live blur
reads the screen around that spot, which already holds the blurred panel, so it was blurred
and darkened again: a dark box around everything you hovered. GNOME's own screenshots repaint
everything and never show this, so check it by reading the compositor's buffer. Drawing whole
frames cost 0.2% CPU with the side deck open, when that still had a live blur, and nothing while
no panel is. The panel's opacity doesn't reach a live blur, which is why it needs an animation of
its own. The side deck, the power screen and dialogs lie on a kept picture of the wallpaper
instead, like the notch, and need none of this.

### Widgets step back for windows

**Decision.** A widget fades out while any window is over it, opaque or not.

**Why.** Graphite's Files window is see-through, and the clock showed right through
its sidebar. An extension can't tell which windows are see-through, and a clock with
a corner cut off by an opaque one isn't worth keeping either.

### The weather never sends your position

**Decision.** With GNOME's location switch on, the desktop's weather only picks which of your
cities to show. It asks for a position once per update, compares it with the cities on the
computer itself, and always asks the forecast service for the same cities.

**Why.** A forecast for where you are would send your whereabouts to someone else's server every
half hour. Asking once, instead of following, also keeps GNOME's "location in use" sign from
staying on. A city you click on stays until you're in another one: otherwise the next update
would take it away again.

### Old weather is better than none

**Decision.** The last reading stays on the desktop however old it is, and says when it's from.
All cities come in one request.

**Why.** A widget that vanishes without internet looks broken, and one that shows yesterday's
temperature as today's is wrong. With all cities in the file, clicking through them works
offline too. The profile ships without a city: any default would be wrong for nearly everyone,
and would ask a server for something nobody wanted.

### Window motion borrows GNOME's bookkeeping

**Decision.** `nova-motion` takes a window over only after GNOME has started to
animate it, and reports back when its own motion ends.

**Why.** GNOME decides which windows are animated and keeps the list of those that
are. An extension with its own idea of both would leave windows half open when the
two disagree. Switching the extension off mid-motion finishes what's under way.

### Menus, Alt+Tab and dialogs keep GNOME's fade

**Decision.** `nova-motion` moves them, and leaves fading them to GNOME, with GNOME's timing.

**Why.** Things wait for that fade to end. A menu takes no clicks before it, a dialog doesn't
count as open, and Alt+Tab's box is thrown away after it. A slower motion that held those up
would swallow the click of anyone quick. This way the last bit of settling goes on after the
fade, and nothing waits for it. A menu grows out of the point its arrow would aim at, so from
the icon or the pointer. The notch's own menus are poured by the notch and stay out of this.

### The lock screen's curtain still comes down

**Decision.** GNOME's lock screen slides down like a curtain. It still does, but it's drawn
standing still, and as opaque as it is far down. That looks like a fade.

**Why.** Locking hangs on that slide: the screen counts as locked when it ends. A fade of our
own beside it could stop half way and leave the desktop showing on a locked screen. One that
follows the curtain can't: a curtain that's down is solid. Switched off or broken, it's
GNOME's slide again.

### Unlocking fades a picture

**Decision.** When the screen is unlocked, two pictures of the lock screen are laid over the
desktop and fade away: first the one with the clock and the password, then the bare blur.

**Why.** GNOME has no motion there. The login service says the session is open, and the lock
screen is gone at once. Keeping the real one for longer would mean staying locked for the sake
of a motion. A picture takes no clicks and knows nothing about locking. The shell is busy when
the session comes back, so a long wait between two frames counts as two frames: with GNOME's
own animations that one wait was the whole fade. The pictures are above the notch and the
dock, which hides them popping up, and showing windows directly is held off meanwhile
([why](#maximised-windows-are-never-shown-directly)).

### The notch is one piece of glass

**Decision.** The top bar's three parts, their menus and the notification card are drawn by
one shader. What it draws is the wallpaper, blurred once and kept, under a tint. There is no
shadow, and no bright edge.

**Why.** Shapes only melt into each other when one shader knows all of them. A live blur is
a rectangle: it would have to be cut to shape and repainted on every frame, and it leaves
dark boxes when only a part of the screen is redrawn (see
[whole frames](#panels-draw-whole-frames-while-theyre-open)). A kept picture has neither
problem. It shows the wallpaper even over a window, as Graphite's bar does. A first version
in solid ink with a shadow and a lit lower edge looked like a sticker on top of the screen.

The wallpaper is blurred at a quarter of its size, which takes a sixteenth of the memory
and looks the same.

### The glass lights up where a click would land

**Decision.** Under the pointer the glass itself gets lighter, from the top edge down: in the
corners over the one button the pointer is on, in the notch all of it. The light slides from one
button to the next, and its text gets brighter. GNOME's box around each button is gone.

**Why.** Small boxes inside a rounded shape never line up with it, and they made the clock
and the icons look placed on the notch instead of being part of it. At first a corner lit up as
a whole too. But it holds separate things (tray icons, the clipboard, quick settings), and with
all of them lit nothing said which one a click would open. The light ends where the clicks do,
half way between two buttons, and at the end of the glass in the corner itself.

### The outer parts belong to the corners

**Decision.** The left and the right part grow out of the corners of the screen and join its
sides as well as its top. A menu that hangs there closes its small gap to the side too. The
buttons are as tall as the glass, and a click on the glass beside them goes to the nearest one.

**Why.** A narrow gap between a shape and the side of the screen looks like a mistake. And
the edge of the screen is the easiest place to hit, because the pointer stops there. The
buttons used to be 31 pixels tall in 36 pixels of glass, so the topmost rows did nothing.

### GNOME's menus stay GNOME's

**Decision.** The notch wraps how a top-bar menu opens and closes (`BoxPointer`), and clears
its background. The menu itself, its contents and its keyboard handling are untouched.

**Why.** Quick settings and tray menus come from GNOME, Ubuntu and other extensions. A copy
would have to follow every one of them. The contents only show where there is ink behind
them, so a menu is never seen without its background.

Blur My Shell has no setting to leave out just these menus. It does blur an actor with the
class `bms-popup-blur-target` in place of the menu around it, so each menu gets one that is
never shown. It only looks for one when a menu is added or first opened. After unlocking the
screen that has long happened, so the notch announces the menu to it again.

### A notification looks the same in both places

**Decision.** The card under the notch and the calendar's list show a message the same way: the
app's icon in colour beside the text, the first button filled with slate, the others quiet, and
no box around the icon or the cross. `list.js` moves the parts of GNOME's own messages into that
layout and puts them back when the extension is switched off.

**Why.** The list had a small grey icon, square buttons and a layout of its own, so the message
you had just seen looked like a different one there. Styling alone can't move the icon out of
the message's header. Building our own list would mean following GNOME's groups, keyboard
handling and screen reader support; moving the parts keeps all of that.

Apps put the answer they expect first, so that's the filled one.

The card has no countdown. A line that shrinks drew more attention than the message, and it isn't
needed: the card waits while the pointer is on it, and every message stays in the calendar.

### The bar comes when you're close

**Decision.** Nothing of the bar is on the screen until the pointer is near. On the bare
desktop 40 pixels from the edge is near enough. With a window there the centre takes a touch
of the edge, and the sides a push against it.

**Why.** Windows use the full height, so a browser's tabs lie at the very top. A pointer
going there is nearly always meant for the tabs.

`Super+T` calls all three parts out without the pointer. They stay for four seconds: long enough
to read the clock and the battery, or to get there with the pointer, which then keeps the part
it's on. A bar that stayed until the next press would be one more thing to put away.

### Maximised windows are never shown directly

**Decision.** While the notch is on, the compositor may only put a window straight on the display
(`unredirect`) when it's really full screen.

**Why.** The bar takes no room, so a maximised window covers the whole screen. When it's solid, as
Chrome is, GNOME's compositor shows it without drawing anything above it: the notch and messages
didn't appear, and the dock flickered. In plain GNOME this can't happen, because the top bar keeps
a strip for itself, so nothing is lost compared to that. See-through windows were never affected,
which is why GNOME's own apps looked fine.

A sandbox has no display to show a window on, so it never has the bug. What it can tell is whether
the compositor would try: start the shell with `MUTTER_DEBUG=render` and look for
"unredirect inhibited".

### The bars in the notch step instead of glide

**Decision.** The music bars jump to a new height every 280 ms, without easing.

**Why.** Easing redraws the top bar at the screen's full rate for as long as music
plays. Stepping keeps the shell at about 2% CPU meanwhile.

### The tabs are a module inside the app

**Decision.** Nova's vertical tabs are a small compiled module that GTK 4 loads into each app,
found through `GTK_PATH`. Both are in `apps/vertical-tabs/`, one row under Apps → Every app. It collapses the app's tab bar and lays its own list
over the pages. The app keeps its tab bar and its tabs, and every click goes through libadwaita's
public functions.

**Why.** libadwaita places tabs side by side in code, so CSS can hide the bar but not turn it.
The other ways in were worse. Replacing libadwaita's or the app's interface files breaks with an
update, and then the app doesn't start. A shell extension can't see an app's tabs. The public
functions keep working for as long as there is a libadwaita 1. GTK reads the folder in GTK 4 apps
only, unlike `LD_PRELOAD`, which reaches every program. If anything the module needs is missing,
it leaves the app alone.

**Trade-off.** It's the one part of a profile that's compiled, so the built file is in the
repository, for x86-64 only. `dev/tabs/build.sh` makes the same bytes again from the source with
the same compiler. A mistake in it would crash the file manager, so changes are tested with real
pointer events under AddressSanitizer.

### Hidden tabs still say where you are

**Decision.** The tabs hide in the middle of the window's right edge, behind a dash per tab. They
open after the pointer has been there for a moment, never while a button is held. Switching or
opening a tab from the keyboard shows them for a second, and that glimpse takes no clicks.

**Why.** The left edge is where text starts and where Files has its sidebar. The right edge has
the scrollbar, whose handle is mostly at the top in a document and at the bottom in a terminal, so
the middle is free most often. With no tab bar at all, nothing would tell which tab `Ctrl+PageDown`
went to.

Each tab reaches to the edge of the window and to the next tab, though it's drawn smaller. The
pointer is at the very edge when the list opens, and a click there has to count.

### A tab stays in its window until it's put down

**Decision.** A tab pulled out of the list hangs from the pointer as a copy. The real one stays
where it is and moves in one step when it's let go: to its own window, or to the window below the
pointer. Any part of that window takes it, not only its list.

**Why.** GNOME's tab bar takes the tab out of its window at the start of the drag. If the end of
the drag never arrived, a running terminal would be left without a window. The public functions
only offer the one step anyway.

With hidden tabs there's no bar to aim for, so the whole window is the target. Letting go over the
tab's own page makes a new window, because a maximised window has no outside.

**Two traps.** On Wayland, letting go over another app and pressing Escape arrive as the same
cancel. Only after Escape does the key's release follow, so the module waits 220 ms for it before
it opens a window. And the app only lends the view it returns from `create-window`. Releasing it
looked fine until the window was closed: Text Editor then ran in circles and wrote gigabytes of
warnings. So test a change by closing every window at the end, too.

### Joining windows takes the desktop and the app

**Decision.** `nova-join` notices the shortcut or the dragged window, and asks the window that's
to get the tabs. The tab module in the app moves them. They talk through two actions on the app's
windows, `nova-expect` and `nova-take`, over the session bus GTK already puts them on.

**Why.** An app isn't told where its window is being dragged, or which of its windows are on this
workspace. The desktop doesn't know about tabs. A window without the actions is left alone, so
each half works, or does nothing, without the other.

A window with one tab has no list, so before this its tab could never go back. The list opens for a
window held over it with the same gap as for a tab, and the window becomes the same card.

**The right edge, after a pause.** Windows are dragged over each other all the time. The tabs live at
the right edge, and 280 ms is longer than passing by. The outermost 17 pixels of the screen stay with
Ubuntu's tiling, and so does a drag with Ctrl or Alt held.

**Three traps.** No app closes a window whose last tab has moved away, so the module does. Files
switches off the tab a window showed last when that window closes, wherever the tab is by then, and the
new window loses its Back and Search with it. So the old window is closed first and the tab selected
again, from another one. It also logs three warnings for each window joined, because it never expected
to have no tab. And Escape and letting go both end a drag the same way: with Escape, the button is
still down.

### The glass in an app cuts the page out

**Decision.** Where the tab list lies, the page itself isn't drawn, only its blurred copy.

**Why.** Graphite's Files window is see-through. Drawing the blur on top left the sharp file names
showing underneath it.

### The terminal part is one line you add

**Decision.** Nova ships `~/.config/graphite-nova/terminal.bash` and asks you to
source it. `ls` with options stays the real `ls`.

**Why.** themer doesn't edit `.bashrc`: it's yours, and a broken one locks you out of
a terminal. eza reads some options differently (`ls -ltr` is an error there), and a
habit that stops working isn't worth the icons.

---

## Not doing (yet)

| idea | why not now |
|---|---|
| Listing every installed theme in a picker | it's GNOME Tweaks' job; see [Profiles first](#profiles-first-not-a-bigger-tweaks) |
| An Appearance area | see [An area earns its place](#an-area-earns-its-place) |
| Add-on CSS snippets over the picked shell theme | St's cascade makes their result unreliable |
| Following light/dark automatically between variants | needs a profile-wide variant pick first |
| A conflict list for icons | thousands of questions; see [themer decides every icon](#themer-decides-every-icon) |
| GNOME's slideshow (`.xml`) wallpapers | they name pictures by absolute path |
| A layered dconf database (theme values as defaults instead of writes) | planned; writes with recorded originals work today |
| Root-level changes (GDM, Plymouth, patching apps under `/usr`) | out of scope for v1; later only behind an explicit opt-in |
| Installing for every user (a `.deb`, a PPA) | needs a per-user rescue copy of the engine so `remove` works after `apt remove`, and a refresh at login after `apt upgrade` |
