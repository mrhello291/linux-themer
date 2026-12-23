# Changing the whole look at login: the first try

> **Status: a smaller form is built.** Fonts, extensions and the shell theme
> [wait for the login](design-decisions.md#fonts-and-extensions-wait-for-the-login);
> everything else still changes at once. This page is about the bigger version, where the
> *whole* look waited. It was tried on 2026-12-23 and taken back, because it brought too
> many complications for what it solves.

## The idea

`themer apply` changed everything under the running desktop. Instead, a whole
new look would wait: themer gets it ready, you log out when it suits you, and it goes
in place at the next login, before GNOME Shell starts.

## What it would solve

| on a running desktop, then | at login |
|---|---|
| new font files make every open app reload its fonts, and Ptyxis can crash on that ([why](design-decisions.md#a-font-stays-put-when-the-profile-changes)) | no app is open yet |
| many settings at once can, rarely, freeze GNOME Shell | the shell isn't running yet |
| some extensions and all environment variables need a logout anyway | the shell starts with all of it |
| deleted fonts have to be kept until you log out ([why](design-decisions.md#fonts-and-extensions-wait-for-the-login)) | they can go at once |

## What would happen when

| change | when |
|---|---|
| a first profile, switching to another one, removing it | at the next login |
| the same, with `--now` | right away, except font files |
| a wallpaper, icons, colours or shortcuts within the applied profile | right away |
| font files and font rules | always at the next login |
| no desktop running (a console, SSH) | right away |

`themer cancel` would drop whatever is waiting.

## How it would work

1. **When you run the command.** themer plans the change, downloads and checks
   everything, and asks for consent to scripts. It changes nothing on the desktop. It
   writes down what waits (`staged.json`) and adds a systemd user unit.
2. **At the next login.** The unit makes the swap: one normal apply or remove, offline,
   with a time limit.
3. **After the login.** A second unit checks that the shell and its extensions came up,
   sends a notification if something went wrong, and deletes both units.

The first unit is a `oneshot` with `Before=graphical-session-pre.target`, and that
target *wants* it. GNOME's own session starts after that target, so the shell waits for
the swap. Wanting is weaker than requiring: if the unit fails, the login goes on.
Ubuntu's `user-session-migration.service` uses the same place.

**If the swap fails** or takes longer than 40 seconds, themer goes back to the old look
and tells you after the login. If it was killed halfway, the next login goes back,
using a note of the old look saved before the swap started.

## What the trial showed

It ran GNOME's real session units and a headless GNOME Shell under a private systemd
user manager. Graphite was the first look, and a small demo profile the second.

| question | result |
|---|---|
| is the swap done before the shell starts? | yes, every time it could be measured |
| how long does it take? | about 3 seconds for a whole look, under 1 second for fonts only |
| does anything change before the login? | no: no setting, no font file |
| do the extensions run after one login? | yes |
| does a failing, hanging or killed swap block the login? | no, the desktop started each time |
| does a failed or hanging swap bring the old look back? | yes, apart from a few settings that Ubuntu's shell writes by itself |
| does a swap killed halfway bring the old look back at the next login? | **not proven**: the test's own time limit cut off the going back too |
| does uninstalling themer at login work? | **not proven**: the test needs fixing first |
| a real login through GDM | **not tried** |

## What made it complicated

- **Two states to keep apart.** What's applied and what waits can differ. `status`,
  `list`, `show`, `doctor`, `themer ui`, `apply`, `remove` and `self-uninstall` all have
  to know about both.
- **Combinations.** Another apply while one waits, a removal while one waits, a change to
  the current look while another waits: each needs a rule and a test.
- **Fonts are a special case inside the special case.** With `--now` the files wait but
  the rest doesn't. So the font's name has to wait too, or apps get a font that isn't
  there yet.
- **Environment variables.** systemd reads `environment.d` before the swap changes it.
  The new values have to be handed to the running manager. A variable that's gone can
  only be emptied there, not unset, until the login after.
- **Going back needs its own care.** It has to keep the settings you changed yourself,
  and work when the new profile's folder is broken or missing.
- **Everything at login is riskier.** A mistake there greets you before you have a
  terminal. It needs time limits, a way back and a message, and tests of all three.
- **Testing needs a whole login.** The current sandbox starts only a shell. This needs a
  systemd manager and GNOME's session targets as well.

In all it touched 20 files and added 6, about 2,500 lines of patch, and its docs,
unit tests and sandbox phases weren't written yet.

## What the smaller form does differently

| the first try | what's built |
|---|---|
| the whole look waits, stored in `staged.json` | only the risky changes wait; the ledger lists them, nothing else is stored |
| `--now`, `themer cancel` | neither: applying the old profile again leaves nothing waiting |
| goes back to the old look when the swap fails | doesn't go back; `themer status` says what's missing |
| a second unit checks the desktop after the login | `themer status` and `themer ui` show an extension that failed |
| hands environment variables to the running manager | their files are written at once, so a login reads them as before |
