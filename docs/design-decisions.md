# Design decisions

Why themer works the way it does. Each entry gives the decision, the reason,
what it costs, and where it lives in the code. Many of them came from something
that broke on a real desktop or in the sandbox; those say what broke.

New decisions go here when they're made. A profile's own are in its repository
([Nova's](https://github.com/mrhello291/nova/blob/main/docs/design-decisions.md)). [roadmap.md](roadmap.md) tracks what's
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
| | [A copy is moved in whole](#a-copy-is-moved-in-whole) | a full disk never leaves half a file |
| | [Only the line that changes is written](#only-the-line-that-changes-is-written) | `a = b` doesn't come back as `a=b` |
| | [A damaged record stops everything](#a-damaged-record-stops-everything) | without it, nothing can be undone |
| | [A file themer can't read stops only itself](#a-file-themer-cant-read-stops-only-itself) | one typo in one file isn't the end of `apply` |
| | [Uninstalling keeps what couldn't go back](#uninstalling-keeps-what-couldnt-go-back) | your older file may be the only copy |
| | [Your comments stay in overlay.toml](#your-comments-stay-in-overlaytoml) | only the lines of what changed are written |
| | [The engine lives outside the clone](#the-engine-lives-outside-the-clone) | uninstall works after `rm -rf` |
| | [Effects stay in our session](#effects-stay-in-our-session) | a test can't touch your real desktop |
| | [Screenshots come from a sandbox](#screenshots-come-from-a-sandbox) | a real desktop leaks its owner into every shot |
| | [No side files nobody recorded](#no-side-files-nobody-recorded) | removal really is complete |
| | [Code runs only with consent](#code-runs-only-with-consent) | scripts, git extensions |
| | [Downloads are pinned; install scripts never run](#downloads-are-pinned-install-scripts-never-run) | build steps instead |
| | [Typos are errors](#typos-are-errors) | unknown keys in `theme.toml` fail loudly |
| | [A view never guesses](#a-view-never-guesses) | unknown is shown as unknown, not as a removal |
| **Where profiles come from** | [Every profile is its own repository](#every-profile-is-its-own-repository) | Graphite comes along as the example |
| | [Folders are used where they are; downloads are copied in](#folders-are-used-where-they-are-downloads-are-copied-in) | live edits vs. tidy Downloads |
| | [One resolver for every command](#one-resolver-for-every-command) | every command takes a folder, archive or URL |
| | [Profiles belong to the ui, not to a profile](#profiles-belong-to-the-ui-not-to-a-profile) | why `themer show` doesn't list them |
| **Working with GNOME** | [themer decides every icon](#themer-decides-every-icon) | GTK's own lookup breaks "first wins" |
| | [GTK CSS is inlined, not imported](#gtk-css-is-inlined-not-imported) | snaps can't follow the import |
| | [A GTK 3 theme can ride in a shell theme folder](#a-gtk-3-theme-can-ride-in-a-shell-theme-folder) | a GNOME theme folder holds both |
| | [Fonts and extensions wait for the login](#fonts-and-extensions-wait-for-the-login) | changing them under a running desktop can crash or freeze it |
| | [A font stays put when the profile changes](#a-font-stays-put-when-the-profile-changes) | a font reload can crash a terminal |
| | [An apply outlives its terminal](#an-apply-outlives-its-terminal) | half a look is worse than either whole one |
| | [An extension whose files vanished is let go of first](#an-extension-whose-files-vanished-is-let-go-of-first) | or User Themes breaks until login |
| | [Conflicts are asked once, before anything changes](#conflicts-are-asked-once-before-anything-changes) | with a recommendation and why |
| | [Schema defaults, not `gsettings get`](#schema-defaults-not-gsettings-get) | emptied lists were left behind |
| | [Font settings that GNOME ignores on their own](#font-settings-that-gnome-ignores-on-their-own) | `font-rendering`, `titlebar-uses-system-font` |
| | ["Every app" and where fallbacks go](#every-app-and-where-fallbacks-go) | browsers and terminals ask fontconfig |
| | [Sounds are built into one theme](#sounds-are-built-into-one-theme) | one pick per event |
| | [There's no lock-screen wallpaper](#theres-no-lock-screen-wallpaper) | GNOME 50 doesn't read one |
| | [Settings a look depends on warn; they don't enforce](#settings-a-look-depends-on-warn-they-dont-enforce) | you still win |
| | [Snap apps are a check, not a setting](#snap-apps-are-a-check-not-a-setting) | nothing reaches inside a snap |
| | [A question to GNOME can get lost](#a-question-to-gnome-can-get-lost) | its helper quits when idle, so ask again |
| | [Extension stylesheets outrank the theme](#extension-stylesheets-outrank-the-theme) | so a profile fixes them with another extension |
| **The docs** | [Diagrams show the idea, text has the details](#diagrams-show-the-idea-text-has-the-details) | a picture you have to study explains nothing |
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
[engine.md](engine.md#operations).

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

**Settling is tried once.** If it fails (a profile's remove script returns an error, a
file can't be read), themer says so, clears the journal and goes on. The change stays
in the ledger, so `remove` tries it again. Before, the journal was kept, and every
command after it stopped at the same error, `remove` included.

**Where.** `themer/state/journal.py`, `Executor.recover`; tested in `test_recovery.py`.

### A copy is moved in whole

**Decision.** `copy` and `generated` make the new file or folder right next to its
place, under a hidden name, and then rename it in. Just before that, its hash goes into
the journal.

**Why.** Writing straight to the place leaves half a file when the disk fills up. themer
then can't recognise it as its own, takes it for your edit, and leaves it behind on
`remove`. With the hash in the journal, a run that died can tell whose file is there:
the finished copy, or what was there before. It never has to guess, so it never deletes
a file it doesn't know.

**Cost.** Room for both copies for a moment. A folder needs two renames, the old one out
and the new one in. A crash between the two is settled by the next run.

**Where.** `themer/ops/inplace.py`; tested in `test_recovery.py` by killing a process at
each step.

### Only the line that changes is written

**Decision.** In INI files (GTK's `settings.ini`, Flatpak's overrides, launchers) themer
changes the one line itself and records how it was. GLib, which the apps read these files
with, only says what's in them.

**Why.** GLib can write them too, but it writes the whole file anew: `a = b` becomes
`a=b`, and empty groups and trailing blank lines go. After a removal every value was
right, yet the file wasn't yours to the letter.

The same goes for files themer adds a block to, like your own `gtk.css`: the block takes
the file's line ends (Windows ones too), and the rest isn't touched.

**Cost.** A small editor of its own, checked against GLib on random files. GLib also reads
the result before it's saved, so a mistake can't leave a file its apps can't read.

**Detail.** Several entries can share a file. If the one that added a group, or the file,
is undone first, that's handed to one that stays, so the last one out takes it away.
Entries recorded by an earlier themer have the value only, and get that back.

**Where.** `themer/ops/initext.py`, `themer/ops/keyfile.py`, `themer/ops/block.py`; tested in `test_ops.py`, with
the changes taken out in every order.

### A damaged record stops everything

**Decision.** If the ledger can't be read, or a newer themer wrote it, every command stops
and says so in plain words. themer never starts a new one by itself.

**Why.** The ledger is the only record of what was there before. Starting afresh would
look fine and quietly take themer's own changes for yours, for good. So it's your call: put
a copy back, or move the file away and accept that.

**Where.** `Ledger.load`; tested in `test_state.py`.

### A file themer can't read stops only itself

**Decision.** When a file themer set a key in can't be read or parsed any more, that
entry's status is `unreadable`. It's kept in the ledger, neither changed nor released,
and everything else goes on. `apply`, `status` and `doctor` name the file.

**Why.** Before, one typo in one `settings.ini` stopped all of `status` and `apply`.
Releasing the entry would be wrong too: a file that can't be read says nothing about
whether you changed that key.

**Where.** `check` in `themer/ops/base.py`; tested in `test_recovery.py`.

### Uninstalling keeps what couldn't go back

**Decision.** `self-uninstall` deletes themer's state but keeps the backups folder if
something is still in it, with `--purge` too, and prints where each file is.

**Why.** themer moves your file aside, and puts it back on removal unless you've put
something newer in its place. Then the older one stays among the backups, perhaps as
the only copy. It's yours, not part of themer, so uninstalling themer isn't a reason
to delete it.

**Detail.** It looks at the backups folder, not the ledger: an entry released by an
earlier `status` or `apply` is no longer in the ledger, but its backup is still there.

**Where.** `Backups.kept`, `themer/commands/system.py`; tested in `test_uninstall.py`.

### Your comments stay in overlay.toml

**Decision.** Saving writes only the lines of what changed. A comment on an entry's own
line belongs to that entry and goes with it. Every other comment stays, even when the
table around it is emptied.

**Why.** The file is yours to edit, and the docs say your comments are kept. Before, the
whole table was written anew, and the comments inside it were lost. Python's standard
library reads TOML but can't write it, and themer has no other dependencies to do it with.

**Cost.** A small editor of its own. Its result is parsed again before it's saved.

**Where.** `themer/manifest/tables.py`; tested in `test_inspect.py`.

### The engine lives outside the clone

**Decision.** `install.sh` copies the engine to `~/.local/share/themer/engine`
(`--dev` links it instead, for working on themer).

**Why.** If `themer` ran from the clone, deleting the clone would delete the only
thing that can remove the theme.

**Detail.** The launcher runs `python3 -P`. Without it, Python looks in the current folder
first, so typing `themer` inside the clone ran the clone's code on the real desktop.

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
again when a profile's look changes. A profile with parts of its own keeps the scenes for them
in its own folder (`dev/showcase/scenes.sh`), so they change together with the parts.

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

### Every profile is its own repository

**Decision.** This repository holds themer. Each profile has a repository of its own, and git
ignores everything in `profiles/` but Graphite, the example. Graphite is a git submodule: its own
repository too, with this one noting which commit of it goes along. That commit stays as it is:
work on Graphite happens in its own repository, and isn't brought in here each time.

**Why.** Everybody has their own profile, and none of them is a part of the program. In one
repository, a history about glass and wallpapers ran through the one about the engine, everyone who
wanted themer downloaded every look, and checking out another branch swapped the files a live desktop
links into. Now work on a look stays in its folder, and work on themer stays here.

An example has to come along, though: the quick start needs something to apply, and the sandbox needs
a real profile to test with. A submodule is the only way for it to be both here and a repository of
its own. The copy here is for trying themer and for seeing how a profile is made, and it does both
without Graphite's latest changes.

**Trade-off.** A plain `git clone` leaves a submodule's folder empty, so `install.sh` fetches it. The
Graphite that comes with themer gets older than the one in
[its own repository](https://github.com/mrhello291/graphite). `ignore = all` in `.gitmodules` keeps
`git status` quiet about that, but `git add -A` and `git commit -a` still take a newer Graphite
along. Once staged it shows, and `git restore --staged profiles/graphite` leaves it out. To move it
on purpose, push Graphite first, then `git add profiles/graphite` here. A profile that extends
another can't bring it along, so themer says which one is missing.

**Where.** `.gitmodules`, `.gitignore`, `install.sh`, `loader._base()`.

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

**Why.** Ubuntu packages few GTK 3 themes. This came up with a recoloured adw-gtk3,
which isn't one of them. Asking people to install a theme by hand breaks
"one folder". A GNOME theme folder already holds both parts (`Yaru-dark`,
downloaded themes), the shell module already links the whole folder to
`~/.themes/<Name>`, and that's where GTK 3 looks. So it needed no code, and a
downloaded theme folder still drops in as it is
([one folder pattern](#one-folder-pattern-for-everything)).

**Trade-off.** Switching that shell theme off in `themer ui` takes the GTK 3
theme with it: GTK 3 apps fall back to Adwaita until it's back on. The profile's
`[descriptions]` and README say so.

### Fonts and extensions wait for the login

**Decision.** While GNOME Shell runs, themer leaves these for the next login:

- font files and fontconfig rules, and the name of a font that isn't installed yet
- extensions: which ones are on, their files, and all their settings. The dock, a
  profile's shortcuts and its desktop widgets are extension settings too
- the shell theme in use

It's the same for every command and for `themer ui`. Everything else changes at once.

**Why.** All three can break a running desktop:

- **Fonts.** GNOME's portal watches the font folders. On a change it tells every open app
  to reload its fonts, and Ptyxis can crash on that, with every tab. The shell itself
  never reloads fonts, so deleting one made it draw boxes.
- **Extensions.** Switching profiles live froze GNOME Shell for good in 4 of about 23
  switches in the sandbox. GNOME also loads an extension's code once per login, so one
  switched off and on again often failed.

**How.** There's no second, stored look. The executor skips a risky change and lists it in
the ledger under `waiting`. A one-time systemd unit then runs the same plan at the next
login, before GNOME Shell starts, for the listed changes only. So a script you said no
to can't run there, and an edit you haven't applied doesn't slip in. Applying the old
profile again leaves nothing waiting, so there's no `cancel`.

**Trade-off.**

- Until you log in again you see a mix: the new wallpaper and icons, the old top bar and fonts.
- An extension that fails is only known after the login. `themer status` and `themer ui`
  name it with GNOME's error. themer no longer asks right after switching one on, and
  no longer switches it back off by itself.
- If the step fails or takes over 30 seconds, the desktop starts without the rest.
  `themer status` says so, and `themer apply` tries again. Nothing goes back by itself.
- `self-uninstall` can't wait, because themer is gone by then. It says to save your work first.

**Where.** `themer/engine/waiting.py` (what waits), `themer/commands/login.py` (the unit
and the step). `tests/sandbox/login.sh` logs in for real. A [bigger version](changes-at-login.md)
was tried first and taken back.

### A font stays put when the profile changes

**Decision.** A font's link is named after the font and its version
(`fonts/themer/MonaSans-e34907d4`), not after the profile. One that's already
linked is left exactly where it is, even under a name an older themer gave it.

**Why.** GNOME's desktop portal watches the font folders and fontconfig's rules.
When anything in them changes, it tells every open GTK app to reload its fonts.
Ptyxis can crash on that: it draws once more with a font the reload has already
thrown away, and every tab goes with it. themer kept fonts in `themer-<profile>/`,
so switching between two profiles with the same fonts moved them for nothing.
In a sandbox with two busy Ptyxis windows, the old way crashed both within two
switches. The new way made nine switches without a single reload.

**Since then** font files only change at a login
([why](#fonts-and-extensions-wait-for-the-login)). This still saves work there, and two
profiles with the same fonts have nothing to wait for.

**Where.** `Fonts._files` in `themer/modules/fonts.py`.

### An apply outlives its terminal

**Decision.** While themer changes the desktop, a closing terminal (`SIGHUP`)
waits until the changes are done. Output nobody can read any more is dropped.

**Why.** `themer apply` usually runs in the very terminal a font change can crash.
Stopping there would leave half of one look and half of another. The next
themer command could settle that, but only once you knew to run it.

**Where.** `_hangup_waits` in `themer/state/lock.py`; `Console._out`.

### An extension whose files vanished is let go of first

**Decision.** `self-uninstall` is the one command that takes extensions out under a
running shell. Before it undoes anything, an extension whose files are gone has its
link pointed at a placeholder with empty stylesheets. It's switched off, and themer
waits for the shell to let go of it before the link goes. Everything else
[waits for the login](#fonts-and-extensions-wait-for-the-login).

**Why.** Splitting `graphite-overrides` into two extensions renamed its folder
while the shell ran it. Switching it off made GNOME switch off and back on every
extension started after it. User Themes reloaded the theme each time, re-read
every loaded stylesheet, and failed on the missing one. GNOME then marks User
Themes failed until the next login. Any `git pull` that renames an extension
would do the same.

**The same, by themer's own hand.** Switching profiles (or removing one) while
the shell runs the old profile's extensions removed their links a moment before
the shell got round to switching them off: going from Graphite to another profile
after a login left User Themes failed until the next one. So extensions the run is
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

**Where.** `themer/engine/stale.py` (`find`, `leaving`).

### A pinned extension stays the pinned release

**Decision.** The folders of releases from extensions.gnome.org are read-only in
themer's store. If one holds a different release than the profile pins, themer
leaves that folder alone and builds the pinned release beside it (`v78-…-2`).

**Why.** GNOME checks for extension updates by itself and installs them at the
next login, by emptying the extension's folder and moving the new files in. It
follows themer's link into the store while doing it. Blur My Shell 80 went over the
pinned 78 that way, in a folder still called `v78-…`: it changed the popup style
Graphite's slate rules looked for, and quick settings turned sage green. Dash to Dock
had been replaced the same way without anyone noticing. Graphite has since moved to 80,
once its rules matched it: that's the order this keeps.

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

### A question to GNOME can get lost

**Decision.** themer asks GNOME Shell about extensions up to five times when the answer is
that nobody was there to give one.

**Why.** A small helper of GNOME's answers these questions, and it quits two seconds after
its last caller left. A themer command that starts at that very moment asks a helper that's
closing. themer used to take the missing answer for "no shell is running":
`self-uninstall` then left out its warning, and deleted extensions' files without waiting
for GNOME to stop them. The next question starts a new helper, so asking again is enough.
Any other error is an answer, and isn't asked again.

**Where.** `_ext_call` in `themer/platform/shell.py`; tested in `test_shell_calls.py`.

### Extension stylesheets outrank the theme

**Decision.** When an extension's stylesheet paints over the shell theme, the fix
is another extension stylesheet, not more `!important` in the theme.

**Why.** In St, extension stylesheets outrank the shell theme whatever the
specificity, even its `!important` rules. Blur My Shell painted Graphite's toggles
with the system accent, which on Ubuntu is a Yaru colour that no setting can make
Graphite's slate. Graphite ships `graphite-bms-accent` for that, tested by
resolving the widgets under several accents (no reference colours needed). See
[Graphite's README](https://github.com/mrhello291/graphite#accent-over-blur-my-shell).

---

## The docs

### Diagrams show the idea, text has the details

**Decision.** A diagram shows one idea in a few boxes, in plain words. File paths, function names and special
cases go in a list or a table right below it. The README covers everything in short, and each part has a page of its
own in `docs/`.

**Why.** The first diagrams showed how the code works: every branch, with the names of files and functions. You had to
know the code to read them, so they didn't help the people they were for. A picture is good at the shape of
a thing, and a table is better at its cases.

**Cost.** A detail can't be looked up in the picture. Some things are said twice: in short in the README, and in full on
their own page.

**Where.** `docs/README.md` has the colours. The profiles' own docs follow the same rule. Two things in the diagrams'
source are for GitHub: `wrappingWidth` stops it from breaking lines early, and an invisible `pad` box at the end keeps
its zoom buttons off the last real one.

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
