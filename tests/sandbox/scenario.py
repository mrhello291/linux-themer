#!/usr/bin/env python3
"""The sandbox scenario. Runs inside tests/sandbox/run.sh's private D-Bus session
with HOME pointing into .sandbox/, so nothing here can reach the real desktop.

Phases
  A  strict cycle : install → lock → apply → re-apply → doctor → user change
                    (released, survives apply) → reclaim → remove, then dconf and
                    files must be byte-identical to before
  B  live shell   : apply, start a headless GNOME Shell (Ubuntu session mode),
                    doctor against it, self-test extension reports extension
                    states and takes screenshots, remove
  C  deleted folder: apply a copy of the profile, enable the watcher, delete the
                    copy, `themer watch run` must remove everything
  E  hand-made profile: overlay, a script, wallpaper, home/ files, dry run
  F  switches     : `themer disable` an extension, a settings file and the cursor,
                    apply, check they're undone and shown as off; then switch the
                    extension back on in the real `themer ui` (pseudo-terminal),
                    save and apply from it; enable the rest; remove → identical
  G  extensions   : on a live headless shell: every installed extension listed in
                    its group; `themer enable` adds a good one (it runs) and a
                    broken one (caught, switched back off, listed as failed);
                    one made for an old GNOME is refused; a crash note from a
                    previous shell is reported; remove puts the added one back off
  H  conflicts    : on a live headless shell (Ubuntu session mode, so Ubuntu Dock
                    runs without being listed): your own out-of-date Dash to Dock
                    and the running Ubuntu Dock are asked about before applying;
                    answers saved, changed with `themer resolve`, each way checked;
                    an extension that breaks a running one: keep the old one (-y),
                    or keep the new one (answered "2" in a pseudo-terminal), which
                    keeps the old one off; remove puts everything back
  I  many at once : live shell, answers typed into a pseudo-terminal: two decisions
                    answered against the recommendation (plus the health check's
                    question that follows); three extensions switched on at once,
                    one failing and one breaking three running ones, each answered
                    differently; "keep the old one" ends the questions; remove,
                    whose fonts stay for the running shell (hidden from new
                    programs) until the next themer command after it's gone
  J  shell themes : a theme added in the overlay (Ember) next to the profile's own,
                    and a decoy in ~/.themes that must not be listed; both linked;
                    on a live shell, `themer pick shell Ember --apply` switches the
                    loaded stylesheet with no restart; a switch made outside themer
                    shows as yours; `themer ui` picks Graphite again; remove
  L  icons        : a pack dropped into the overlay comes first; for each icon the first
                    that has it wins, the same in GTK 3 and on a live shell (St); the
                    counts and the small-bitmap note; `themer icons order / prefer / which`;
                    a variant (Light) built and picked; the pointer left as yours; the
                    ui moves a pack and finds an icon; remove → identical
  K  apps         : the Apps area: GTK 3's theme from settings.ini, Qt; single apps
                    in your overlay, installed with the system, as a Flatpak, and not
                    at all; an app's script with its check (repaired when it fails);
                    the snap check; Qt switched off and on; remove → identical
  M  fonts, launchers: each role's font in GNOME's settings, and fc-match giving the same
                    fonts for sans-serif and monospace (emoji from the fallback, text not);
                    picks for a role, the text size and window titles (in the ui); "every
                    app" switched off; launchers of your own ({profile} filled in), one that
                    starts at login, a system one hidden (GIO agrees), the dock's pinned
                    apps; remove → identical
  N  wallpaper, sounds: Graphite's wallpaper (both styles, its colour) as GNOME reads it; the
                    list GNOME Settings offers; Graphite's sounds, each event from its set;
                    a light/dark pair and a sound set added in the overlay, picked; a pick
                    made in Settings shows as yours; "yours" puts back the user's own
                    wallpaper and alert sound; remove → identical
  O  an extension renamed under a live shell: a profile update renames an extension
                    that has a stylesheet while the shell runs it; the next apply lets
                    the shell go of it first, so User Themes (started after it) keeps
                    working instead of tripping over the missing stylesheet
  P  profiles from anywhere: run from another folder, `themer apply` takes a folder of
                    profiles (used where it is), an archive (unpacked into themer's profiles,
                    still there once the download is deleted) and a git URL (`themer add`);
                    several profiles in one folder and nobody to ask is an error naming them;
                    `themer ui` shows another profile from its Profiles area and switches to
                    it in a pseudo-terminal, and adds a folder typed in; remove → identical
  D  uninstall    : self-uninstall --purge leaves no themer files behind
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

PROFILE = sys.argv[1] if len(sys.argv) > 1 else "graphite"
REPO = Path(os.environ["THEMER_REPO"])
OUT = Path(os.environ["THEMER_OUT"])
HOME = Path(os.environ["HOME"])
SELFTEST = "selftest@themer-sandbox"
FAILS: list[str] = []

# folders themer may own; compared before/after (the shell writes plenty elsewhere)
WATCHED = [".themes", ".icons", ".config/gtk-3.0", ".config/gtk-4.0", ".config/environment.d",
           ".config/fontconfig", ".config/systemd", ".local/share/icons", ".local/share/fonts",
           ".local/share/gnome-shell/extensions", ".local/share/applications", ".local/share/flatpak/overrides",
           ".local/share/themes", ".var", "fake-pc-theme", ".config/autostart",
           ".local/share/gnome-background-properties", ".local/share/sounds", ".local/share/backgrounds"]


def log(msg: str) -> None:
    print(msg, flush=True)


def check(cond: bool, what: str) -> None:
    log(("  PASS " if cond else "  FAIL ") + what)
    if not cond:
        FAILS.append(what)


def sh(cmd: list[str], check_rc: int | None = 0, env=None, quiet=False) -> subprocess.CompletedProcess:
    res = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if not quiet:
        for line in (res.stdout + res.stderr).rstrip().splitlines():
            log("    | " + line)
    if check_rc is not None and res.returncode != check_rc:
        FAILS.append(f"{' '.join(cmd)} exited {res.returncode}")
        log(f"  FAIL {' '.join(cmd)} exited {res.returncode}")
    return res


def themer(*args, rc=0, quiet=False):
    log(f"$ themer {' '.join(args)}")
    return sh(["themer", *args], check_rc=rc, quiet=quiet)


def dconf_dump() -> str:
    return subprocess.run(["dconf", "dump", "/"], capture_output=True, text=True).stdout


def tree() -> dict:
    out = {}
    for rel in WATCHED:
        base = HOME / rel
        if not os.path.lexists(base):
            continue
        for p in [base, *sorted(base.rglob("*"))] if base.is_dir() and not base.is_symlink() else [base]:
            k = str(p.relative_to(HOME))
            if p.is_symlink():
                out[k] = "-> " + os.readlink(p)
            elif p.is_file():
                out[k] = p.read_bytes()
            elif p.is_dir():
                out[k] = "dir"
    return out


def diff_tree(a: dict, b: dict) -> list[str]:
    keys = sorted(set(a) | set(b))
    return [k for k in keys if a.get(k) != b.get(k)]


def diff_dconf(a: str, b: str) -> list[str]:
    import difflib
    return [l for l in difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm="", n=0)
            if l[:1] in "+-" and not l.startswith(("+++", "---"))]


def dconf_write(key: str, value: str) -> None:
    subprocess.run(["dconf", "write", key, value], check=True)


def dconf_read(key: str) -> str:
    return subprocess.run(["dconf", "read", key], capture_output=True, text=True).stdout.strip()


# --- seed a lived-in "before" state ------------------------------------------
def seed() -> None:
    log("== seed: a user who already has things set up")
    ext = HOME / ".local/share/gnome-shell/extensions"
    ext.mkdir(parents=True)
    os.symlink(REPO / "tests/sandbox" / SELFTEST, ext / SELFTEST)
    dconf_write("/org/gnome/shell/enabled-extensions", f"['{SELFTEST}', 'mine@user']")
    dconf_write("/org/gnome/desktop/interface/clock-format", "'12h'")
    dconf_write("/org/gnome/desktop/interface/color-scheme", "'default'")
    dconf_write("/org/gnome/Ptyxis/default-profile-uuid", "'abc123'")
    dconf_write("/org/gnome/Ptyxis/profile-uuids", "['abc123']")
    # their own wallpaper, and an alert sound picked in GNOME Settings (which makes a theme of its own)
    (HOME / ".local/share/backgrounds").mkdir(parents=True)
    (HOME / ".local/share/backgrounds/mine.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    dconf_write("/org/gnome/desktop/background/picture-uri", f"'file://{HOME}/.local/share/backgrounds/mine.svg'")
    (HOME / ".local/share/sounds/__custom").mkdir(parents=True)
    (HOME / ".local/share/sounds/__custom/index.theme").write_text(
        "[Sound Theme]\nName=__custom\nInherits=Yaru\nDirectories=.\n")
    dconf_write("/org/gnome/desktop/sound/theme-name", "'__custom'")
    # an older theme repo already linked into place (like pc-theme today)
    fake = HOME / "fake-pc-theme" / "Graphite" / "gnome-shell"
    fake.mkdir(parents=True)
    (fake / "gnome-shell.css").write_text("/* the old theme */\n")
    (HOME / ".themes").mkdir()
    os.symlink(fake.parent, HOME / ".themes" / "Graphite")
    # the user's own GTK 3 CSS, which must survive
    (HOME / ".config/gtk-3.0").mkdir(parents=True)
    (HOME / ".config/gtk-3.0/gtk.css").write_text("/* my own css */\nlabel { letter-spacing: 0; }\n")
    (HOME / ".config/gtk-4.0").mkdir(parents=True)
    (HOME / ".config/gtk-4.0/settings.ini").write_text("[Settings]\ngtk-cursor-blink=false\n")
    # the user's own launcher with a fixed image: themer changes its Icon= and restores it
    (HOME / ".local/share/applications").mkdir(parents=True, exist_ok=True)
    (HOME / ".local/share/applications/mail-local.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Mail\nExec=thunderbird\nIcon=/opt/mail/mail.png\n")


# --- phases --------------------------------------------------------------------
def phase_a() -> tuple[str, dict]:
    log("\n== A: install, lock, apply, re-apply, user change, reclaim, remove")
    log("$ ./install.sh")
    sh([str(REPO / "install.sh")])
    check((HOME / ".local/bin/themer").exists(), "install.sh put themer in ~/.local/bin")
    themer("list")
    themer("lock", PROFILE)
    check((REPO / "profiles" / PROFILE / "themer.lock").exists(), "themer.lock written")
    before_dconf, before_tree = dconf_dump(), tree()

    res = themer("apply", PROFILE, "-y")
    check("failed" not in res.stdout + res.stderr, "apply had no failed steps")
    ledger = json.loads((HOME / ".local/state/themer/ledger.json").read_text())
    keys = sorted({e["spec"]["key"] for e in ledger["entries"].values() if e["kind"].startswith("dconf")})
    (OUT / "touched-keys.txt").write_text("\n".join(keys) + "\n")  # run.sh checks these in the real dconf
    check(os.readlink(HOME / ".themes/Graphite") == str(REPO / "profiles" / PROFILE / "shell" / "Graphite"),
          "~/.themes/Graphite is one link to the profile's shell/Graphite")
    g3 = (HOME / ".config/gtk-3.0/gtk.css").read_text()
    check("/* my own css */" in g3 and ">>> themer:" in g3, "user's gtk-3.0/gtk.css kept, theme block added")
    check((HOME / ".config/gtk-4.0/gtk.css").is_symlink(), "gtk-4.0/gtk.css linked")
    check("gtk-cursor-blink=false" in (HOME / ".config/gtk-4.0/settings.ini").read_text(),
          "user's own settings.ini key kept")
    check(dconf_read("/org/gnome/desktop/interface/icon-theme") == "'Graphite'", "icon-theme = Graphite")
    check(dconf_read("/org/gnome/desktop/interface/gtk-theme") == "'Yaru-sage-dark'",
          "gtk-theme = Yaru-sage-dark, from gtk-3.0/settings.ini")
    check("gtk-theme-name=Yaru-sage-dark" in (HOME / ".config/gtk-3.0/settings.ini").read_text(),
          "and the same line in ~/.config/gtk-3.0/settings.ini")
    check(os.readlink(HOME / ".config/environment.d/60-themer-qt.conf")
          == str(REPO / "profiles" / PROFILE / "qt" / "env.conf"), "Qt apps: qt/env.conf linked to environment.d")
    check("'mine@user'" in dconf_read("/org/gnome/shell/enabled-extensions"), "user's enabled extension kept")
    check("ubuntu-dock@ubuntu.com" in dconf_read("/org/gnome/shell/disabled-extensions"), "ubuntu-dock disabled")
    check(dconf_read("/org/gnome/Ptyxis/Profiles/abc123/opacity") in ("0.90", "0.90000000000000002"),
          "Ptyxis placeholder resolved to this machine's profile")
    check(dconf_read("/org/gnome/Ptyxis/Profiles/abc123/palette") == "'Atom'", "Ptyxis in Graphite's Atom palette")
    fonts = subprocess.run(["fc-list", ":family=Mona Sans", "family"], capture_output=True, text=True).stdout
    check("Mona Sans" in fonts, "Mona Sans visible to fontconfig")
    check((HOME / ".local/state/themer/uninstall.sh").exists(), "standalone uninstall.sh written")
    check((HOME / ".local/share/icons/Bibata-Modern-Ice/cursors").is_dir(), "cursor theme installed")
    launcher = HOME / ".local/share/applications/mail-local.desktop"
    check("Icon=thunderbird" in launcher.read_text(), "user's own launcher gets the theme's icon name")
    if shutil.which("flatpak"):
        shown = subprocess.run(["flatpak", "override", "--user", "--show"], capture_output=True, text=True).stdout
        check("xdg-config/gtk-4.0:ro" in shown and "Fun Projects/linux-themer/profiles" in shown,
              "flatpak reads the overrides (profile path with a space included)")

    res = themer("apply", PROFILE, "-y")
    last = res.stdout.strip().splitlines()[-1] if res.stdout.strip() else ""
    check("unchanged" in last and not any(w in last for w in ("applied", "updated", "removed")),
          f"re-apply changes nothing ({last})")
    check("Icon=thunderbird" in launcher.read_text(), "re-apply keeps the launcher's themed icon")
    themer("doctor")

    log("-- the user changes a setting the profile owns")
    dconf_write("/org/gnome/desktop/wm/preferences/button-layout", "'appmenu:close'")
    res = themer("status")
    check("released" in res.stdout, "status reports the change as released")
    themer("apply", "-y")
    check(dconf_read("/org/gnome/desktop/wm/preferences/button-layout") == "'appmenu:close'",
          "user's value survives a re-apply")
    check("depends on" not in res.stdout, "a setting the look doesn't depend on is only released")
    themer("reclaim", "-y")
    check(dconf_read("/org/gnome/desktop/wm/preferences/button-layout") == "'close,minimize,maximize:'",
          "reclaim hands it back to the profile")

    log("-- the user switches to light style, which Graphite depends on ([requires] settings)")
    dconf_write("/org/gnome/desktop/interface/color-scheme", "'prefer-light'")
    res = themer("status")
    check("you changed color-scheme, which Graphite depends on" in res.stdout + res.stderr,
          "status says what changing it breaks")
    res = themer("apply", "-y")
    check("you changed color-scheme" in res.stdout + res.stderr and "themer reclaim" in res.stdout + res.stderr,
          "apply says it too, and how to hand it back")
    check(dconf_read("/org/gnome/desktop/interface/color-scheme") == "'prefer-light'", "left as the user set it")
    res = themer("doctor")
    check("depends on" in res.stdout + res.stderr, "doctor warns about it")
    res = themer("show", "dconf")
    check("! you changed it to 'prefer-light'. color-scheme" in res.stdout, "the Settings area marks the key")
    themer("reclaim", "-y")
    check(dconf_read("/org/gnome/desktop/interface/color-scheme") == "'prefer-dark'", "reclaim puts dark back")

    themer("remove")
    d = diff_dconf(before_dconf, dconf_dump())
    check(not d, "dconf byte-identical after remove" + ("" if not d else f": {d[:6]}"))
    t = diff_tree(before_tree, tree())
    check(not t, "files identical after remove" + ("" if not t else f": {t[:6]}"))
    check(os.readlink(HOME / ".themes/Graphite") == str(HOME / "fake-pc-theme/Graphite"),
          "the old theme's link is back")
    return before_dconf, before_tree


def phase_b(before_tree: dict) -> None:
    log("\n== B: a live (headless) GNOME Shell on the applied profile")
    themer("apply", PROFILE, "-y", "--offline")
    uuids = ["user-theme@gnome-shell-extensions.gcampax.github.com", "blur-my-shell@aunetx",
             "dash-to-dock@micxgx.gmail.com", "crisp-icons@linux-themer",
             "graphite-lock-screen@linux-themer", "graphite-bms-accent@linux-themer",
             "ubuntu-dock@ubuntu.com"]
    shots = OUT / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, THEMER_SELFTEST_OUT=str(shots), THEMER_SELFTEST_WAIT="14",
               THEMER_SELFTEST_UUIDS=",".join(uuids), XDG_SESSION_TYPE="wayland",
               XDG_CURRENT_DESKTOP="ubuntu:GNOME", GNOME_SHELL_SESSION_MODE="ubuntu")
    logf = open(OUT / "gnome-shell.log", "w")
    proc = subprocess.Popen(["gnome-shell", "--headless", "--virtual-monitor", "1920x1200", "--no-x11",
                             "--mode=ubuntu", "--wayland-display=themer-sbx-0"],
                            env=env, stdout=logf, stderr=subprocess.STDOUT)
    try:
        time.sleep(9)
        log("$ themer doctor --json   (while the shell runs)")
        res = subprocess.run(["themer", "doctor", "--json"], capture_output=True, text=True)
        try:
            findings = json.loads(res.stdout)
        except ValueError:
            findings = []
            log(res.stdout + res.stderr)
        (OUT / "doctor.json").write_text(json.dumps(findings, indent=1))
        ext = {f["subject"]: f for f in findings if f["module"] == "extensions"}
        for u in uuids[:-1]:
            f = ext.get(u)
            if u.startswith("user-theme"):
                continue  # system extension: not listed by the extensions module checks
            check(bool(f) and f["status"] == "ok" and "active" in f["detail"],
                  f"doctor (via D-Bus): {u} {f['detail'] if f else 'missing'}")
        errors = [f for f in findings if f["status"] == "error"]
        check(not errors, "doctor: no errors" + ("" if not errors else f": {errors}"))
        deadline = time.time() + 90
        while not (shots / "report.json").exists() and time.time() < deadline and proc.poll() is None:
            time.sleep(1)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill()
        logf.close()
    if not (shots / "report.json").exists():
        check(False, "self-test report written (see .sandbox/out/gnome-shell.log)")
    else:
        rep = json.loads((shots / "report.json").read_text())
        (OUT / "report.json").write_text(json.dumps(rep, indent=1))
        for u in uuids[:-1]:
            e = rep["extensions"].get(u, {})
            check(e.get("state") == 1, f"shell: {u} ACTIVE (state {e.get('state')}, error {e.get('error')})")
        dock = rep["extensions"].get("ubuntu-dock@ubuntu.com", {})
        check(dock.get("state") != 1, f"shell: ubuntu-dock not active (state {dock.get('state')})")
        check(str(rep.get("stylesheet", "")).endswith(".themes/Graphite/gnome-shell/gnome-shell.css"),
              f"shell: loaded stylesheet {rep.get('stylesheet')}")
        check(rep.get("iconTheme") == "Graphite", f"shell: icon theme {rep.get('iconTheme')}")
        for name in ("desktop", "overview", "quick-settings"):
            check((shots / f"{name}.png").exists(), f"screenshot {name}.png")
    # The profile's own colour check, against the extensions this run installed.
    accent_check = REPO / "profiles" / PROFILE / "dev" / "check-accent.sh"
    if accent_check.exists():
        bms = HOME / ".local/share/gnome-shell/extensions/blur-my-shell@aunetx"
        res = subprocess.run([str(accent_check)], capture_output=True, text=True,
                             env=dict(os.environ, BMS_DIR=str(bms)))
        last = (res.stdout.strip().splitlines() or [res.stderr.strip()])[-1]
        check(res.returncode == 0, f"accent: {last}")
    themer("remove")
    t = diff_tree(before_tree, tree())
    check(not t, "files identical after remove (live-shell phase)" + ("" if not t else f": {t[:6]}"))


def phase_c(before_tree: dict, before_dconf: str) -> None:
    log("\n== C: the profile folder is deleted while applied")
    moved = HOME / "moved" / PROFILE
    shutil.copytree(REPO / "profiles" / PROFILE, moved, symlinks=True)
    themer("apply", str(moved), "-y", "--offline", quiet=True)
    themer("watch", "enable")
    check((HOME / ".config/systemd/user/themer-watch.path").exists(), "watch unit written")
    shutil.rmtree(HOME / "moved")
    themer("watch", "run")
    t = diff_tree(before_tree, tree())
    check(not t, "everything removed after the folder vanished" + ("" if not t else f": {t[:6]}"))
    # keys the headless shell wrote itself (phase B) are not themer's; compare only themer-visible ones
    d = [l for l in diff_dconf(before_dconf, dconf_dump())
         if not l[1:].startswith(("[org/gnome/shell]", "app-picker", "welcome-dialog", "[org/gnome/mutter",
                                  "[org/gnome/desktop/notifications", "[org/gnome/settings-daemon",
                                  "[org/gnome/desktop/input-sources", "mru-sources", "sources="))]
    log("    dconf lines differing from the start (written by the shell itself in phase B):")
    for l in diff_dconf(before_dconf, dconf_dump())[:12]:
        log("      " + l)


def phase_e(before_tree: dict, before_dconf: str) -> None:
    log("\n== E: a hand-made profile: new, overlay, a script, wallpaper, home/, dry-run")
    themer("new", "demo", "--in", str(HOME / "my-profiles"))
    demo = HOME / "my-profiles" / "demo"
    check((demo / "theme.toml").exists(), "themer new scaffolded a profile")
    (demo / "shell" / "Demo" / "gnome-shell").mkdir(parents=True, exist_ok=True)
    (demo / "shell" / "Demo" / "gnome-shell" / "gnome-shell.css").write_text("stage { color: red; }\n")
    (demo / "wallpapers" / "Day").mkdir(parents=True)
    (demo / "wallpapers" / "Day" / "day.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    (demo / "home" / ".config" / "demoapp").mkdir(parents=True)
    (demo / "home" / ".config" / "demoapp" / "colors.conf").write_text("accent=slate\n")
    (demo / "scripts" / "mark").mkdir(parents=True)
    (demo / "scripts" / "mark" / "apply").write_text('#!/bin/sh\necho ran > "$THEMER_HOME/hook-ran"\n')
    (demo / "scripts" / "mark" / "remove").write_text('#!/bin/sh\nrm -f "$THEMER_HOME/hook-ran"\n')
    for h in ("apply", "remove"):
        (demo / "scripts" / "mark" / h).chmod(0o755)
    # the user's own layer: replaces the shell CSS, adds a setting
    ov = HOME / ".config/themer/overlay/demo"
    (ov / "shell" / "Demo" / "gnome-shell").mkdir(parents=True)
    (ov / "shell" / "Demo" / "gnome-shell" / "gnome-shell.css").write_text("stage { color: blue; }\n")
    (ov / "overlay.toml").write_text('[settings]\n"/org/gnome/desktop/interface/clock-show-seconds" = "true"\n')

    snap = (dconf_dump(), tree())
    res = themer("apply", "demo", "--dry-run")
    check("would apply" in res.stdout and (dconf_dump(), tree()) == snap, "--dry-run changes nothing")
    themer("apply", "demo", "--allow-scripts")
    check((HOME / "hook-ran").exists(), "script ran (with --allow-scripts)")
    check((HOME / ".themes/Demo/gnome-shell/gnome-shell.css").read_text() == "stage { color: blue; }\n",
          "overlay CSS wins over the profile's")
    check(dconf_read("/org/gnome/desktop/interface/clock-show-seconds") == "true", "overlay setting applied")
    check("wallpapers/Day/day.svg" in dconf_read("/org/gnome/desktop/background/picture-uri"),
          "wallpaper set from its folder, with no [wallpaper] section")
    check((HOME / ".config/demoapp/colors.conf").is_symlink(), "home/ file linked")
    themer("doctor", "--online", rc=None)
    themer("remove")
    check(not (HOME / "hook-ran").exists(), "script's remove script ran on remove")
    check(not (HOME / ".config/demoapp").exists(), "home/ file and its new folder removed")
    t = diff_tree(before_tree, tree())
    check(not t, "files identical after removing the hand-made profile" + ("" if not t else f": {t[:6]}"))
    d = [l for l in diff_dconf(snap[0], dconf_dump())]
    check(not d, "dconf back to before the hand-made profile" + ("" if not d else f": {d[:6]}"))
    shutil.rmtree(HOME / "my-profiles")
    shutil.rmtree(HOME / ".config/themer/overlay")


def profile_wallpapers() -> list[str]:
    """The profile's own wallpapers in the order themer lists them: folders, then pictures straight
    in wallpapers/ (so the checks hold whatever is dropped into the profile)."""
    base = REPO / "profiles" / PROFILE / "wallpapers"
    pics = (".jpg", ".jpeg", ".png", ".webp", ".svg", ".jxl", ".avif", ".heic", ".tif", ".tiff")
    dirs = sorted(p.name for p in base.iterdir() if p.is_dir())
    return dirs + sorted({p.stem for p in base.iterdir()
                          if p.is_file() and p.suffix.lower() in pics and p.stem not in dirs})


def unpicked(item: dict) -> bool:
    """One of several options, not the one picked: it rightly says nothing about being applied."""
    return item.get("pick") is not None and not item.get("on")


KEPT_FONTS = HOME / ".local/share/fonts/themer-graphite"
KEPT_RULE = HOME / ".config/fontconfig/conf.d/99-themer-leaving.conf"
KEPT_LOGIN = HOME / ".config/autostart/themer-leaving-fonts.desktop"


def show_json() -> dict:
    res = subprocess.run(["themer", "show", "--json"], capture_output=True, text=True)
    try:
        cat = json.loads(res.stdout)
    except ValueError:
        log(res.stdout + res.stderr)
        return {}
    return {it["key"]: it for area in cat["areas"] for it in area["items"]}


def phase_f() -> None:
    log("\n== F: switching parts off (themer disable/enable, themer ui)")
    # a baseline of its own: phase B's live shell wrote keys of its own (app folders,
    # Blur My Shell's built-in defaults), which aren't themer's to remove
    before_dconf, before_tree = dconf_dump(), tree()

    def bms_dump() -> str:
        return subprocess.run(["dconf", "dump", "/org/gnome/shell/extensions/blur-my-shell/"],
                              capture_output=True, text=True).stdout
    bms_before = bms_dump()
    sys.path.insert(0, str(REPO / "tests" / "sandbox"))
    from terminal import Tty
    bms, bms_key = "blur-my-shell@aunetx", "extensions/blur-my-shell@aunetx"
    linked = HOME / ".local/share/gnome-shell/extensions" / bms
    overlay = HOME / ".config/themer/overlay" / PROFILE / "overlay.toml"
    themer("apply", PROFILE, "-y", "--offline", quiet=True)
    items = show_json()
    check(items.get(bms_key, {}).get("state") == "applied", f"show: {bms_key} applied")
    bad = {k: i["state"] for k, i in items.items()
           if not i.get("group") and not unpicked(i) and i["state"] not in ("applied", "nothing to do", "in use")}
    check(not bad, "show: every item applied" + (f" (not: {bad})" if bad else ""))
    bms_applied = bms_dump()

    themer("pick", "cursor", "yours")                     # the pointer: leave it as you have it
    themer("disable", bms_key, "dconf/desktop.ini", "--apply", "-y")
    check(not os.path.lexists(linked), "disable: Blur My Shell unlinked")
    check(bms not in dconf_read("/org/gnome/shell/enabled-extensions"), "disable: and no longer enabled")
    check(bms_applied != bms_before and bms_dump() == bms_before,
          "disable: its settings are back to exactly what they were before")
    check(dconf_read("/org/gnome/desktop/interface/color-scheme") == "'default'",
          "disable: dconf/desktop.ini's keys back to the user's values")
    check(dconf_read("/org/gnome/desktop/interface/cursor-theme") == "", "disable: cursor theme reset")
    check(not os.path.lexists(HOME / ".local/share/icons/Bibata-Modern-Ice"), "disable: and its files unlinked")
    check(dconf_read("/org/gnome/desktop/interface/icon-theme") == "'Graphite'", "disable: the rest stays")
    check(overlay.exists() and bms_key in overlay.read_text(), "disable: written to the overlay")
    items = show_json()
    check(all(items.get(k, {}).get("state") == "off" for k in (bms_key, "dconf/desktop.ini")),
          "show: the two items are off")
    check(items.get("icons/cursor/yours", {}).get("on") and not items.get("icons/cursor/Bibata-Modern-Ice", {}).get("on"),
          "show: the pointer is left as yours")

    log("$ themer ui   (in a 120x36 pseudo-terminal)")
    snap = subprocess.run(["themer", "ui", "--snapshot", "120x36"], capture_output=True, text=True).stdout
    (OUT / "ui-snapshot.txt").write_text(snap)
    check("Areas" in snap and "[ ] Blur" in snap, "ui --snapshot shows the switched-off extension")
    t = Tty(["themer", "ui"], 120, 36)
    try:
        check(t.wait("Areas", 90), "ui: drawn")
        t.send("lj")                                   # into the items, down to Blur My Shell
        t.send(" ")
        check(t.wait("on (unsaved)", 10), "ui: Space shows an unsaved switch")
        t.send("s")
        check(t.wait(lambda: overlay.exists() and bms_key not in overlay.read_text(), 60),
              "ui: s saved it to the overlay")
        t.send("a")
        check(t.wait("Apply these changes?", 180), "ui: a shows what will change and asks")
        t.send("y\r")
        check(t.wait("Press Enter to go back", 300), "ui: applied in the terminal")
        t.send("\r")
        check(t.wait(lambda: t.text.count("Areas") >= 2, 90), "ui: back in the full-screen view")
        t.send("q")
        rc = t.close()
        check(rc == 0, f"ui: quit cleanly (exit {rc})")
    finally:
        if not t.exited():
            t.close(1)
        (OUT / "ui-session.txt").write_text(t.text)
    check(linked.exists() and bms in dconf_read("/org/gnome/shell/enabled-extensions"),
          "ui: Blur My Shell installed and enabled again")

    themer("pick", "cursor", "Bibata-Modern-Ice")
    themer("enable", "dconf/desktop.ini", "--apply", "-y")
    import tomllib
    left = tomllib.loads(overlay.read_text())
    check("disable" not in left and "choose" not in left, "enable: the overlay's [disable] and [choose] are gone")
    check((HOME / ".local/share/icons/Bibata-Modern-Ice/cursors").is_dir(), "enable: cursor files back")
    items = show_json()
    check(all(i["state"] in ("applied", "nothing to do", "in use") for i in items.values()
              if not i.get("group") and not unpicked(i)),
          "show: all applied again")
    themer("remove")
    d = diff_dconf(before_dconf, dconf_dump())
    check(not d, "dconf byte-identical after remove (switches phase)" + ("" if not d else f": {d[:6]}"))
    t2 = diff_tree(before_tree, tree())
    check(not t2, "files identical after remove (switches phase)" + ("" if not t2 else f": {t2[:6]}"))
    shutil.rmtree(overlay.parent)


TEST_EXTENSIONS = {
    "good@themer-sandbox": ("Good Test", ["50"], "export default class { enable() {} disable() {} }\n"),
    "broken@themer-sandbox": ("Broken Test", ["50"],
                              "export default class { enable() { throw new Error('broken on purpose'); }"
                              " disable() {} }\n"),
    "old@themer-sandbox": ("Old Test", ["40"], "export default class { enable() {} disable() {} }\n"),
}


def shell_state(uuid: str) -> int | None:
    res = subprocess.run(["gdbus", "call", "--session", "-d", "org.gnome.Shell.Extensions", "-o",
                          "/org/gnome/Shell/Extensions", "-m", "org.gnome.Shell.Extensions.GetExtensionInfo", uuid],
                         capture_output=True, text=True)
    m = __import__("re").search(r"'state': <(?:double |uint32 |int32 )?([\d.]+)>", res.stdout)
    return int(float(m.group(1))) if m else None


def phase_g() -> None:
    log("\n== G: extensions you add, on a live headless shell")
    ext_dir = HOME / ".local/share/gnome-shell/extensions"
    for uuid, (name, versions, js) in TEST_EXTENSIONS.items():
        (ext_dir / uuid).mkdir(parents=True, exist_ok=True)
        (ext_dir / uuid / "metadata.json").write_text(json.dumps(
            {"uuid": uuid, "name": name, "shell-version": versions, "description": f"{name} for the sandbox."}))
        (ext_dir / uuid / "extension.js").write_text(js)
    enabled_before = dconf_read("/org/gnome/shell/enabled-extensions")
    themer("apply", PROFILE, "-y", "--offline", quiet=True)
    env = dict(os.environ, XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="ubuntu:GNOME",
               GNOME_SHELL_SESSION_MODE="ubuntu")
    logf = open(OUT / "gnome-shell-g.log", "w")
    proc = subprocess.Popen(["gnome-shell", "--headless", "--virtual-monitor", "1280x800", "--no-x11",
                             "--mode=ubuntu", "--wayland-display=themer-sbx-g"],
                            env=env, stdout=logf, stderr=subprocess.STDOUT)
    overlay_file = HOME / ".config/themer/overlay" / PROFILE / "overlay.toml"
    try:
        time.sleep(9)
        items = show_json()
        g = {k: (i["group"], i["state"]) for k, i in items.items()}
        check(g.get("extensions/good@themer-sandbox") == ("installed", "off"), f"show: good one installed, off {g.get('extensions/good@themer-sandbox')}")
        check(g.get("extensions/old@themer-sandbox") == ("incompatible", "can't run here"),
              f"show: old one under known incompatibilities {g.get('extensions/old@themer-sandbox')}")
        check(g.get("extensions/off:ubuntu-dock@ubuntu.com", ("",))[0] == "incompatible",
              "show: Ubuntu Dock under known incompatibilities")

        res = themer("enable", "extensions/good@themer-sandbox", "--apply", "-y")
        check("switched on and running: Good Test" in res.stdout, "enable: good one switched on and checked")
        check(shell_state("good@themer-sandbox") == 1, f"shell: good one ACTIVE ({shell_state('good@themer-sandbox')})")
        check("Extensions you add are other people's code" in res.stdout, "enable: disclaimer shown")

        res = themer("enable", "extensions/broken@themer-sandbox", "--apply", "-y")
        check("Broken Test didn't start" in res.stdout + res.stderr and "broken on purpose" in res.stdout + res.stderr,
              "enable: broken one caught, with its error")
        check("Broken Test switched back off" in res.stdout + res.stderr, "enable: and switched back off")
        check("broken@themer-sandbox" not in dconf_read("/org/gnome/shell/enabled-extensions"),
              "broken one no longer in enabled-extensions")
        check("broken@" not in overlay_file.read_text(), "broken one taken out of [add]")
        check("good@themer-sandbox" in overlay_file.read_text(), "good one still in [add]")
        check(shell_state("good@themer-sandbox") == 1, "good one still ACTIVE")
        b = show_json().get("extensions/broken@themer-sandbox", {})
        check(b.get("group") == "incompatible" and "broken on purpose" in b.get("description", ""),
              f"show: broken one listed as failed, with why ({b.get('group')})")

        themer("enable", "extensions/old@themer-sandbox", rc=1)

        note = HOME / ".local/state/themer/switching-on.json"
        note.write_text(json.dumps({"uuids": ["good@themer-sandbox"], "shell": 1, "when": time.time()}))
        res = themer("apply", "-y", "--offline", quiet=True)
        check("your session ended before it could check" in res.stdout + res.stderr,
              "apply: a crash note from an earlier shell is reported")
        check(not note.exists(), "and the note is gone")

        res = themer("remove")
        check("switched off already" in res.stdout, "remove: says no logout is needed for extensions")
        check(shell_state("good@themer-sandbox") != 1, "remove: the added one is off again (it was off before)")
        check(dconf_read("/org/gnome/shell/enabled-extensions") == enabled_before,
              "remove: enabled-extensions exactly as before")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill()
        logf.close()
        for uuid in TEST_EXTENSIONS:
            shutil.rmtree(ext_dir / uuid, ignore_errors=True)
        shutil.rmtree(overlay_file.parent, ignore_errors=True)
        (HOME / ".local/state/themer/extension-failures.json").unlink(missing_ok=True)


H_EXTENSIONS = {
    "victim@themer-sandbox": ("Victim Test", ["50"], "export default class { enable() {} disable() {} }\n"),
    "victim2@themer-sandbox": ("Victim Two", ["50"], "export default class { enable() {} disable() {} }\n"),
    # breaks running extensions the way GNOME reports it: they go to ERROR (and, as in
    # GNOME, one in ERROR can't be switched on again until the next login)
    "breaker@themer-sandbox": ("Breaker Test", ["50"],
        "import * as Main from 'resource:///org/gnome/shell/ui/main.js';\n"
        "export default class { enable() { for (const u of Main.extensionManager.getUuids()) "
        "if (u.startsWith('victim') && Main.extensionManager.lookup(u).state === 1) "
        "Main.extensionManager.logExtensionError(u, new Error('broken by Breaker Test')); } disable() {} }\n"),
}
DTD = "dash-to-dock@micxgx.gmail.com"
DOCK = "ubuntu-dock@ubuntu.com"


def phase_h() -> None:
    log("\n== H: conflicts with what's already here, on a live headless shell")
    sys.path.insert(0, str(REPO / "tests" / "sandbox"))
    from terminal import Tty
    ext_dir = HOME / ".local/share/gnome-shell/extensions"
    for uuid, (name, versions, js) in H_EXTENSIONS.items():
        (ext_dir / uuid).mkdir(parents=True, exist_ok=True)
        (ext_dir / uuid / "metadata.json").write_text(json.dumps(
            {"uuid": uuid, "name": name, "shell-version": versions, "description": f"{name} for the sandbox."}))
        (ext_dir / uuid / "extension.js").write_text(js)
    # your own Dash to Dock: an old one, not made for GNOME 50
    (ext_dir / DTD).mkdir(parents=True, exist_ok=True)
    (ext_dir / DTD / "metadata.json").write_text(json.dumps(
        {"uuid": DTD, "name": "Dash to Dock", "version": 1, "shell-version": ["45"]}))
    (ext_dir / DTD / "extension.js").write_text("// your old copy\n")
    mine_dtd = {p.name: p.read_text() for p in (ext_dir / DTD).iterdir()}
    enabled = dconf_read("/org/gnome/shell/enabled-extensions")
    dconf_write("/org/gnome/shell/enabled-extensions", enabled[:-1] + ", 'victim@themer-sandbox']")
    enabled_before = dconf_read("/org/gnome/shell/enabled-extensions")
    env = dict(os.environ, XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="ubuntu:GNOME",
               GNOME_SHELL_SESSION_MODE="ubuntu")
    logf = open(OUT / "gnome-shell-h.log", "w")
    proc = subprocess.Popen(["gnome-shell", "--headless", "--virtual-monitor", "1280x800", "--no-x11",
                             "--mode=ubuntu", "--wayland-display=themer-sbx-h"],
                            env=env, stdout=logf, stderr=subprocess.STDOUT)
    overlay_file = HOME / ".config/themer/overlay" / PROFILE / "overlay.toml"

    def resolve_table() -> dict:
        import tomllib
        return tomllib.loads(overlay_file.read_text()).get("resolve", {}) if overlay_file.exists() else {}

    try:
        time.sleep(9)
        check(shell_state(DOCK) == 1 and DOCK not in dconf_read("/org/gnome/shell/enabled-extensions"),
              "Ubuntu Dock runs by the session mode, without being in enabled-extensions")
        check(shell_state("victim@themer-sandbox") == 1, "your Victim Test runs")
        res = themer("resolve", "-p", PROFILE)
        check("Dash to Dock" in res.stdout and "isn't made for GNOME 50" in res.stdout,
              "resolve: your out-of-date Dash to Dock needs a choice")
        check("Ubuntu Dock is on" in res.stdout, "resolve: the running Ubuntu Dock needs a choice")
        snap = subprocess.run(["themer", "ui", PROFILE, "--snapshot", "130x40"], capture_output=True,
                              text=True).stdout
        (OUT / "ui-conflicts.txt").write_text(snap)
        check("Conflicts" in snap and " ?  Dash to Dock" in snap and " ?  Ubuntu Dock" in snap,
              "ui: both conflicts at the top")
        res = themer("apply", PROFILE, "-n", "--offline")
        check(res.stdout.count("would ask:") == 2 and not resolve_table(), "dry run: says it would ask, saves nothing")

        themer("resolve", DOCK, "keep", "-p", PROFILE)
        res = themer("apply", PROFILE, "-y", "--offline")
        check("needs a decision first" in res.stdout and "→ use Graphite's" in res.stdout,
              "apply -y: asks the one left, takes the recommendation")
        check(resolve_table() == {DOCK: "keep", DTD: "profile"}, f"both answers saved {resolve_table()}")
        check((ext_dir / DTD).is_symlink(), "Graphite's Dash to Dock in place of yours")
        check([l for l in res.stdout.splitlines() if "after you log out" in l and "Dash to Dock" in l]
              and "didn't start" not in res.stdout,
              "the shell still has your old copy loaded: not judged, it starts at the next login")
        check(shell_state(DOCK) == 1, "Ubuntu Dock kept on, as answered")
        res = themer("apply", "-y", "--offline", quiet=True)
        check("needs a decision" not in res.stdout, "apply again: nothing asked twice")

        themer("resolve", DOCK, "off", "--apply", "-y")
        check(shell_state(DOCK) != 1, "resolve off --apply: Ubuntu Dock switched off")
        res = themer("resolve", DTD, "mine", "--apply", "-y")
        check("not what themer recommends" in res.stdout + res.stderr, "resolve mine: says it's not the recommendation")
        check(not (ext_dir / DTD).is_symlink() and
              {p.name: p.read_text() for p in (ext_dir / DTD).iterdir()} == mine_dtd,
              "your Dash to Dock is back, exactly")

        res = themer("enable", "extensions/breaker@themer-sandbox", "--apply", "-y")
        out = res.stdout + res.stderr
        check("Victim Test stopped working when themer switched on Breaker Test" in out
              and "broken by Breaker Test" in out, "breakage: named, with GNOME's error")
        check("Breaker Test switched back off" in out, "-y keeps the one that was there: Breaker Test off")
        check("breaker@" not in overlay_file.read_text(), "Breaker Test taken out of [add]")

        check(shell_state("victim@themer-sandbox") == 3, "Victim Test stays in ERROR (GNOME: until the next login)")
        subprocess.run(["gnome-extensions", "enable", "victim2@themer-sandbox"], capture_output=True)
        for _ in range(20):                      # the shell starts it on its own time
            if shell_state("victim2@themer-sandbox") == 1:
                break
            time.sleep(0.5)
        check(shell_state("victim2@themer-sandbox") == 1, "your Victim Two is running")
        t = Tty(["themer", "enable", "extensions/breaker@themer-sandbox", "--apply"], 140, 40)
        try:
            check(t.wait("Which should stay?", 120), "asked which should stay")
            t.send("2\r")
            rc = t.close(120)
            check(rc == 0, f"answered 2 (exit {rc})")
        finally:
            if not t.exited():
                t.close(1)
            (OUT / "breakage-session.txt").write_text(t.text)
        check(resolve_table().get("victim2@themer-sandbox") == "off", "your Victim Two kept off: [resolve] off")
        check("victim2@" not in dconf_read("/org/gnome/shell/enabled-extensions"), "Victim Two switched off")
        check(shell_state("breaker@themer-sandbox") == 1, "Breaker Test stays on")
        row = show_json().get("extensions/off:victim2@themer-sandbox", {})
        check(row.get("group") == "incompatible" and row.get("state") == "kept off",
              f"show: Victim Two under known incompatibilities, kept off ({row.get('group')}, {row.get('state')})")

        themer("resolve", "victim2@themer-sandbox", "keep", "--apply", "-y")
        check("victim2@" in dconf_read("/org/gnome/shell/enabled-extensions"),
              "resolve keep: Victim Two left as you have it (on) again")
        check("extensions/off:victim2@themer-sandbox" not in show_json(), "and no longer kept off")
        themer("remove")
        import ast
        now = set(ast.literal_eval(dconf_read("/org/gnome/shell/enabled-extensions")))
        want = set(ast.literal_eval(enabled_before)) | {"victim2@themer-sandbox"}
        check(now == want, f"remove: enabled-extensions as before, plus Victim Two you switched on ({now ^ want})")
        check(shell_state(DOCK) == 1, "remove: Ubuntu Dock back on")
        check({p.name: p.read_text() for p in (ext_dir / DTD).iterdir()} == mine_dtd and
              not (ext_dir / DTD).is_symlink(), "remove: your Dash to Dock untouched")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill()
        logf.close()
        for uuid in [*H_EXTENSIONS, DTD]:
            shutil.rmtree(ext_dir / uuid, ignore_errors=True)
        dconf_write("/org/gnome/shell/enabled-extensions", enabled)
        shutil.rmtree(overlay_file.parent, ignore_errors=True)
        (HOME / ".local/state/themer/extension-failures.json").unlink(missing_ok=True)


def _breaker(prefix: str, name: str) -> str:
    return ("import * as Main from 'resource:///org/gnome/shell/ui/main.js';\n"
            "export default class { enable() { for (const u of Main.extensionManager.getUuids()) "
            f"if (u.startsWith('{prefix}') && Main.extensionManager.lookup(u).state === 1) "
            f"Main.extensionManager.logExtensionError(u, new Error('broken by {name}')); }} disable() {{}} }}\n")


OK_JS = "export default class { enable() {} disable() {} }\n"
I_EXTENSIONS = {
    "victim1@themer-sandbox": ("Victim One", OK_JS), "victim2@themer-sandbox": ("Victim Two", OK_JS),
    "victim3@themer-sandbox": ("Victim Three", OK_JS),
    "prey1@themer-sandbox": ("Prey One", OK_JS), "prey2@themer-sandbox": ("Prey Two", OK_JS),
    "breaker@themer-sandbox": ("Breaker Test", _breaker("victim", "Breaker Test")),
    "breaker2@themer-sandbox": ("Breaker Two", _breaker("prey", "Breaker Two")),
    "good2@themer-sandbox": ("Good Two", OK_JS),
    "broken2@themer-sandbox": ("Broken Two", "export default class { enable() { throw new Error('broken two'); } "
                                             "disable() {} }\n"),
}
RUNNING_AT_START = ["victim1", "victim2", "victim3", "prey1", "prey2"]


def answer_session(argv: list[str], answers, name: str, timeout: float = 240) -> str:
    """Run argv in a pseudo-terminal and answer each question as it comes:
    answers(question_text) -> keys to type. Returns the session's text."""
    sys.path.insert(0, str(REPO / "tests" / "sandbox"))
    from terminal import Tty
    t = Tty(argv, 150, 50)
    asked = 0
    deadline = time.time() + timeout
    try:
        while time.time() < deadline and not t.exited():
            t.read(0.3)
            prompts = [(m.start(), m.end()) for m in
                       __import__("re").finditer(r"Choose 1-\d \[Enter[^\]]*\] |\[y/N\] ", t.text)]
            if len(prompts) > asked:
                since = prompts[asked - 1][1] if asked else 0        # only what came after the last prompt
                question = t.text[since:prompts[asked][0]].rstrip().splitlines()
                keys = answers("\n".join(question[-6:]))
                t.send(keys + "\r")
                asked += 1
        t.close(30)
    finally:
        if not t.exited():
            t.close(1)
        (OUT / f"{name}.txt").write_text(t.text)
    return t.text


def phase_i() -> None:
    log("\n== I: several conflicts and extensions at once, answered by hand, on a live headless shell")
    import ast
    import re
    import tomllib
    ext_dir = HOME / ".local/share/gnome-shell/extensions"
    for uuid, (name, js) in I_EXTENSIONS.items():
        (ext_dir / uuid).mkdir(parents=True, exist_ok=True)
        (ext_dir / uuid / "metadata.json").write_text(json.dumps(
            {"uuid": uuid, "name": name, "shell-version": ["50"], "description": f"{name} for the sandbox."}))
        (ext_dir / uuid / "extension.js").write_text(js)
    (ext_dir / DTD).mkdir(parents=True, exist_ok=True)
    (ext_dir / DTD / "metadata.json").write_text(json.dumps(     # valid: GNOME lists it, as OUT OF DATE
        {"uuid": DTD, "name": "Dash to Dock", "description": "Your old one.", "version": 1, "shell-version": ["45"]}))
    (ext_dir / DTD / "extension.js").write_text("// your old copy\n")
    mine_dtd = {p.name: p.read_text() for p in (ext_dir / DTD).iterdir()}
    enabled = dconf_read("/org/gnome/shell/enabled-extensions")
    start = ast.literal_eval(enabled) + [f"{u}@themer-sandbox" for u in RUNNING_AT_START]
    dconf_write("/org/gnome/shell/enabled-extensions", str(start))
    env = dict(os.environ, XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="ubuntu:GNOME",
               GNOME_SHELL_SESSION_MODE="ubuntu")
    logf = open(OUT / "gnome-shell-i.log", "w")
    proc = subprocess.Popen(["gnome-shell", "--headless", "--virtual-monitor", "1280x800", "--no-x11",
                             "--mode=ubuntu", "--wayland-display=themer-sbx-i"],
                            env=env, stdout=logf, stderr=subprocess.STDOUT)
    overlay_file = HOME / ".config/themer/overlay" / PROFILE / "overlay.toml"

    def table(name) -> dict:
        return tomllib.loads(overlay_file.read_text()).get(name, {}) if overlay_file.exists() else {}

    def now_enabled() -> set:
        return set(ast.literal_eval(dconf_read("/org/gnome/shell/enabled-extensions")))

    try:
        time.sleep(9)
        check(all(shell_state(f"{u}@themer-sandbox") == 1 for u in RUNNING_AT_START) and shell_state(DOCK) == 1,
              "five of your extensions and Ubuntu Dock running")

        # 1. two decisions, both answered against the recommendation; then the check asks about your
        #    old Dash to Dock (it can't run on GNOME 50): keep it on
        def first(q):
            if "Dash to Dock: yours" in q:
                return "1"                       # use yours
            if "Ubuntu Dock is on" in q:
                return "2"                       # keep both docks
            if "Switch Dash to Dock back off?" in q:
                return "n"
            return ""
        text = answer_session(["themer", "apply", PROFILE, "--offline"], first, "many-decisions")
        check(table("resolve") == {DTD: "mine", DOCK: "keep"}, f"both typed answers saved {table('resolve')}")
        check("Dash to Dock didn't start: it isn't made for this GNOME version" in text
              and "Switch Dash to Dock back off?" in text,
              "then: your old Dash to Dock can't start here (GNOME says out of date), asked whether to switch it off")
        check(not [l for l in text.splitlines() if "after you log out" in l and "Dash to Dock" in l],
              "and it isn't promised to start after a logout")
        check(not (ext_dir / DTD).is_symlink() and
              {p.name: p.read_text() for p in (ext_dir / DTD).iterdir()} == mine_dtd, "your Dash to Dock kept, exactly")
        check(DTD in now_enabled() and DTD not in str(table("add")), "answered n: left on, nothing taken out")
        check(shell_state(DOCK) == 1, "Ubuntu Dock kept on")

        # 2. three switched on at once: Broken Two fails, Breaker Test breaks all three victims
        wants = {"Victim One": "2", "Victim Two": "3", "Victim Three": "2"}
        asked_about = []

        def second(q):
            if "Switch Broken Two back off?" in q:
                return "y"
            m = re.findall(r"(Victim \w+) stopped working when themer switched on ([^.]+)\.", q)
            if m:
                asked_about.append(m[-1])
                return wants[m[-1][0]]
            return ""
        text = answer_session(["themer", "enable", "extensions/breaker@themer-sandbox",
                               "extensions/good2@themer-sandbox", "extensions/broken2@themer-sandbox", "--apply"],
                              second, "many-extensions")
        check("Choose 1-3 [Enter: keep Victim One: switch Breaker Test, Good Two back off] y" not in text,
              "each question answered once")
        check(sorted(v for v, _ in asked_about) == ["Victim One", "Victim Three", "Victim Two"],
              f"asked about each broken one ({asked_about})")
        check(all(new == "Breaker Test, Good Two" for _, new in asked_about),
              "the one that failed itself isn't blamed for the others")
        res = table("resolve")
        check(res.get("victim1@themer-sandbox") == "off" and res.get("victim3@themer-sandbox") == "off"
              and "victim2@themer-sandbox" not in res, f"One and Three kept off, Two left as is ({res})")
        en = now_enabled()
        check("victim1@themer-sandbox" not in en and "victim3@themer-sandbox" not in en
              and "victim2@themer-sandbox" in en, "and so in enabled-extensions")
        check(table("add").get("extensions", []) == ["breaker@themer-sandbox", "good2@themer-sandbox"],
              f"Broken Two taken out of [add], the other two stay ({table('add')})")
        check(shell_state("breaker@themer-sandbox") == 1 and shell_state("good2@themer-sandbox") == 1,
              "Breaker Test and Good Two running")
        items = show_json()
        check(items.get("extensions/broken2@themer-sandbox", {}).get("group") == "incompatible"
              and "broken two" in items.get("extensions/broken2@themer-sandbox", {}).get("description", ""),
              "Broken Two under known incompatibilities, with its error")
        check(all(items.get(f"extensions/off:victim{n}@themer-sandbox", {}).get("state") == "kept off"
                  for n in (1, 3)), "One and Three listed as kept off")

        # 3. "keep the old one" for the first answers the rest
        text = answer_session(["themer", "enable", "extensions/breaker2@themer-sandbox", "--apply"],
                              lambda q: "1" if "stopped working" in q else "", "keep-old")
        check(text.count("Which should stay?") == 1 and "nothing more to ask" in text,
              "keeping the old one: asked once, the other answered with it")
        check("breaker2@" not in str(table("add")) and "prey1@themer-sandbox" in now_enabled()
              and "prey2@themer-sandbox" in now_enabled(), "Breaker Two back off; both Preys left as they were")

        themer("remove")
        check(now_enabled() == set(start), f"remove: enabled-extensions exactly as at the start "
                                           f"({now_enabled() ^ set(start)})")
        check(shell_state(DOCK) == 1, "remove: Ubuntu Dock on")
        check({p.name: p.read_text() for p in (ext_dir / DTD).iterdir()} == mine_dtd, "remove: your Dash to Dock intact")
        # GNOME Shell never reloads fonts: deleting them now would make it draw boxes
        check(KEPT_FONTS.is_dir() and any(KEPT_FONTS.iterdir()) and KEPT_RULE.is_file() and KEPT_LOGIN.is_file(),
              "remove: the fonts stay for the running shell, with a rule hiding them and a login entry")
        listed = subprocess.run(["fc-list"], capture_output=True, text=True).stdout
        check(str(KEPT_FONTS) not in listed and "Mona Sans" not in listed,
              "remove: programs started from now on don't get them")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill()
        logf.close()
        for uuid in [*I_EXTENSIONS, DTD]:
            shutil.rmtree(ext_dir / uuid, ignore_errors=True)
        dconf_write("/org/gnome/shell/enabled-extensions", enabled)
        shutil.rmtree(overlay_file.parent, ignore_errors=True)
        (HOME / ".local/state/themer/extension-failures.json").unlink(missing_ok=True)
    themer("status")                     # as after a login: the shell that drew with them is gone
    check(not KEPT_FONTS.exists() and not KEPT_RULE.exists() and not KEPT_LOGIN.exists(),
          "the shell gone, the next themer command deleted the kept fonts, the rule and the login entry")


EMBER_CSS = """/* Ember: Graphite's dark base with warm top-bar text. A theme added in the sandbox. */
@import url("/usr/share/gnome-shell/theme/Yaru-dark/gnome-shell.css");
#panel .panel-button { color: #fb923c; }
#panel .panel-button:hover { color: #fdba74; }
.quick-settings { background-color: rgba(124, 45, 18, 0.92); }
"""


def phase_j() -> None:
    log("\n== J: shell themes: the profile's own, one added in the overlay, one in use")
    name_key = "/org/gnome/shell/extensions/user-theme/name"
    name_before, before_tree = dconf_read(name_key), tree()
    ov = HOME / ".config/themer/overlay" / PROFILE
    ember = ov / "shell" / "Ember"
    (ember / "gnome-shell").mkdir(parents=True)
    (ember / "gnome-shell" / "gnome-shell.css").write_text(EMBER_CSS)
    decoy = HOME / ".themes" / "Orchis-Dark" / "gnome-shell"
    decoy.mkdir(parents=True)
    (decoy / "gnome-shell.css").write_text("/* not the profile's */\n")

    themer("apply", PROFILE, "-y", "--offline", quiet=True)
    res = themer("pick", "shell")
    check("(•) Graphite" in res.stdout and "( ) Ember" in res.stdout and "in your overlay" in res.stdout,
          "pick: lists Graphite (in use) and Ember (yours)")
    items = {k: i for k, i in show_json().items() if k.startswith("shell/")}
    check(set(items) == {"shell/Graphite", "shell/Ember"},
          f"show: only the profile's and the added theme, nothing from ~/.themes or the system ({sorted(items)})")
    check(items.get("shell/Ember", {}).get("group") == "added", "show: Ember is listed as added by you")
    check(os.readlink(HOME / ".themes/Graphite") == str(REPO / "profiles" / PROFILE / "shell" / "Graphite"),
          "apply: ~/.themes/Graphite → the profile's folder")
    check(os.readlink(HOME / ".themes/Ember") == str(ember), "apply: ~/.themes/Ember → your overlay's folder")
    check(dconf_read(name_key) == "'Graphite'", "apply: user-theme name = Graphite")
    check(not (HOME / ".local/share/themer/generated" / PROFILE / "themes").exists(),
          "apply: no generated theme folder (one layer each)")

    watch = OUT / "themes"
    watch.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, THEMER_SELFTEST_OUT=str(watch), THEMER_SELFTEST_WATCH="1", THEMER_SELFTEST_WAIT="6",
               XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="ubuntu:GNOME", GNOME_SHELL_SESSION_MODE="ubuntu")
    logf = open(OUT / "gnome-shell-j.log", "w")
    proc = subprocess.Popen(["gnome-shell", "--headless", "--virtual-monitor", "1280x800", "--no-x11",
                             "--mode=ubuntu", "--wayland-display=themer-sbx-j"],
                            env=env, stdout=logf, stderr=subprocess.STDOUT)

    def loaded(theme: str, timeout: float = 40) -> str:
        """Wait until the live shell has `theme`'s stylesheet loaded; returns what it has."""
        deadline, sheet = time.time() + timeout, None
        while time.time() < deadline and proc.poll() is None:
            try:
                sheet = json.loads((watch / "theme.json").read_text()).get("stylesheet")
            except (OSError, ValueError):
                sheet = None
            if str(sheet).endswith(f".themes/{theme}/gnome-shell/gnome-shell.css"):
                break
            time.sleep(0.5)
        return str(sheet)

    overlay_file = ov / "overlay.toml"
    try:
        sheet = loaded("Graphite", 60)
        check(sheet.endswith(".themes/Graphite/gnome-shell/gnome-shell.css"), f"live: Graphite loaded ({sheet})")
        res = themer("pick", "shell", "Ember", "--apply", "-y")
        check("picked Ember" in res.stdout, "pick: Ember saved in the overlay")
        check('shell = "Ember"' in overlay_file.read_text(), "pick: [choose] shell = Ember")
        check(dconf_read(name_key) == "'Ember'", "pick: user-theme name = Ember")
        sheet = loaded("Ember")
        check(sheet.endswith(".themes/Ember/gnome-shell/gnome-shell.css"),
              f"live: the shell switched to Ember without a restart ({sheet})")
        check(os.readlink(HOME / ".themes/Graphite") == str(REPO / "profiles" / PROFILE / "shell" / "Graphite"),
              "pick: Graphite stays linked, ready to switch back")
        state = {k: i["state"] for k, i in show_json().items() if k.startswith("shell/")}
        check(state == {"shell/Graphite": "ready", "shell/Ember": "in use"}, f"show: Ember in use ({state})")

        dconf_write(name_key, "'Graphite'")                   # as Tweaks would
        sheet = loaded("Graphite")
        check(sheet.endswith(".themes/Graphite/gnome-shell/gnome-shell.css"), "live: switched outside themer")
        state = {k: i["state"] for k, i in show_json().items() if k.startswith("shell/")}
        check(state == {"shell/Graphite": "in use, set outside themer", "shell/Ember": "changed by you"},
              f"show: the outside switch is yours ({state})")
        dconf_write(name_key, "'Ember'")                      # back, so the ui's pick is a real switch
        loaded("Ember")

        sys.path.insert(0, str(REPO / "tests" / "sandbox"))
        from terminal import Tty
        log("$ themer ui   (pick Graphite again, in a 120x36 pseudo-terminal)")
        t = Tty(["themer", "ui"], 120, 36)
        try:
            check(t.wait("Areas", 90), "ui: drawn")
            t.send("j")                                       # Extensions → Shell
            check(t.wait("( ) Graphite", 20), "ui: Shell shows ( ) Graphite")
            t.send("l ")                                      # into the items; Graphite is first
            check(t.wait("→ in use (unsaved)", 10), "ui: Space picks Graphite (unsaved)")
            t.send("a")
            check(t.wait("Apply these changes?", 180), "ui: a saves, shows what will change and asks")
            t.send("y\r")
            check(t.wait("Press Enter to go back", 300), "ui: applied in the terminal")
            t.send("\r")
            check(t.wait(lambda: t.text.count("Areas") >= 2, 90), "ui: back in the full-screen view")
            t.send("q")
            check(t.close() == 0, "ui: quit cleanly")
        finally:
            if not t.exited():
                t.close(1)
            (OUT / "ui-shell-session.txt").write_text(t.text)
        check("choose" not in overlay_file.read_text(), "ui: picking the default left no [choose] behind")
        check(dconf_read(name_key) == "'Graphite'", "ui: user-theme name = Graphite again")
        sheet = loaded("Graphite")
        check(sheet.endswith(".themes/Graphite/gnome-shell/gnome-shell.css"), f"live: back on Graphite ({sheet})")
        shots = sorted((p.name for p in watch.glob("theme-*.png")), key=lambda n: int(n.split("-")[1]))
        check("default" not in " ".join(shots),
              f"live: each switch went straight to the theme, no flash of GNOME's default ({', '.join(shots)})")
        check(any("Ember" in p for p in shots) and any("Graphite" in p for p in shots),
              f"screenshots of both themes ({', '.join(shots)})")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill()
        logf.close()
    themer("remove")
    check(dconf_read(name_key) == name_before, f"remove: user-theme name back to {name_before or 'unset'}")
    check(not os.path.lexists(HOME / ".themes/Ember"), "remove: the added theme's link is gone")
    shutil.rmtree(ov)
    shutil.rmtree(decoy.parent)
    t = diff_tree(before_tree, tree())
    check(not t, "files identical after remove (shell themes phase)" + ("" if not t else f": {t[:6]}"))


def phase_k() -> None:
    log("\n== K: the Apps area: every app, sandboxed apps, single apps and their scripts")
    before_dconf, before_tree = dconf_dump(), tree()
    ov = HOME / ".config/themer/overlay" / PROFILE
    apps_dir = HOME / ".local/share/applications"
    flatpaks = HOME / ".local/share/flatpak/exports/share/applications"
    # three apps of yours, added for Graphite in the overlay
    native, boxed, absent = ov / "apps" / "notes", ov / "apps" / "paint", ov / "apps" / "ghost"
    (native / "config" / "notes").mkdir(parents=True)
    (native / "app.toml").write_text('name = "Notes"\nid = "org.example.Notes"\n')
    (native / "dconf.ini").write_text("# Notes in dark mode.\n[org/example/notes]\ndark=true\n")
    (native / "config" / "notes" / "notes.conf").write_text("font=Mona Sans\n")
    (native / "apply").write_text('#!/bin/sh\necho "$THEMER_APP $THEMER_APP_COPIES" > "$THEMER_HOME/notes-ran"\n')
    (native / "remove").write_text('#!/bin/sh\nrm -f "$THEMER_HOME/notes-ran"\n')
    (native / "check").write_text('#!/bin/sh\ntest -f "$THEMER_HOME/notes-ran"\n')
    for f in ("apply", "remove", "check"):
        (native / f).chmod(0o755)
    (boxed / "config" / "paint").mkdir(parents=True)
    (boxed / "app.toml").write_text('name = "Paint"\nid = "org.example.Paint"\n')
    (boxed / "config" / "paint" / "paint.conf").write_text("theme=dark\n")
    absent.mkdir(parents=True)
    (absent / "app.toml").write_text('name = "Ghost"\nid = "org.example.Ghost"\n')
    (absent / "dconf.ini").write_text("[org/example/ghost]\nseen=true\n")
    # Notes is installed with the system (a launcher), Paint as a Flatpak; Ghost isn't installed
    apps_dir.mkdir(parents=True, exist_ok=True)
    flatpaks.mkdir(parents=True, exist_ok=True)
    for folder, did in ((apps_dir, "org.example.Notes"), (flatpaks, "org.example.Paint")):
        (folder / f"{did}.desktop").write_text(f"[Desktop Entry]\nType=Application\nName={did}\nExec=true\n")

    themer("apply", PROFILE, "-y", "--offline", "--allow-scripts", quiet=True)
    items = {k: i for k, i in show_json().items() if k.startswith("apps/")}
    keys = list(items)
    want = ["apps/gtk-3.0", "apps/gtk-4.0", "apps/qt"]
    check(keys[:3] == want, f"show: every app first: GTK 3, GTK 4, Qt ({keys[:3]})")
    check(all(items[k]["state"] == "applied" for k in want), "show: and applied")
    check("set /org/gnome/desktop/interface/gtk-theme = 'Yaru-sage-dark'"
          in [c["text"] for c in items["apps/gtk-3.0"]["changes"]],
          "show: GNOME's gtk-theme is part of GTK 3 apps, not a row of its own")
    check(items.get("apps/ptyxis", {}).get("group") == "single" and items["apps/ptyxis"]["state"] == "applied",
          "show: Ptyxis is a single app of the profile's, applied")
    check(all(items.get(f"apps/{n}", {}).get("group") == "added" for n in ("notes", "paint", "ghost")),
          "show: your three apps are listed as added by you")
    snap_launchers = Path("/var/lib/snapd/desktop/applications")
    has_snaps = snap_launchers.is_dir() and any(snap_launchers.glob("*_*.desktop"))
    snap = items.get("apps/snap")
    check(bool(snap) == has_snaps, f"show: the snap check is there exactly when snap apps are ({has_snaps})")
    if snap:
        check(snap["check"] and snap["changes"] == [] and
              snap["state"] in ("partly reaches them", "the theme reaches them"),
              f"show: the snap check changes nothing and reports ({snap['state']})")
        check(any("Icon theme Graphite: snaps can't read" in n for n in snap["notes"]),
              "show: it says Graphite's icons don't reach snaps")

    check(dconf_read("/org/example/notes/dark") == "true", "Notes: its settings applied")
    link = HOME / ".config/notes/notes.conf"
    check(link.is_symlink() and os.readlink(link) == str(native / "config/notes/notes.conf"),
          "Notes (installed with the system): its config linked into ~/.config")
    check((HOME / "notes-ran").read_text() == "Notes system:org.example.Notes\n",
          "Notes: its script ran, after its files, told how it's installed")
    copy = HOME / ".var/app/org.example.Paint/config/paint/paint.conf"
    check(copy.is_file() and not copy.is_symlink() and not (HOME / ".config/paint").exists(),
          "Paint (a Flatpak): its config copied into its sandbox's folder, not ~/.config")
    check(items["apps/paint"]["notes"] == ["Found as a Flatpak (org.example.Paint)"], "show: Paint found as a Flatpak")
    check(items["apps/ghost"]["state"] == "not installed here" and dconf_read("/org/example/ghost/seen") == "",
          "Ghost (not installed): changes nothing, shown as not installed here")

    log("-- the script's check notices its change is gone; the next apply runs it again")
    os.remove(HOME / "notes-ran")
    check(show_json().get("apps/notes", {}).get("state") == "needs repair", "show: Notes needs repair")
    themer("apply", PROFILE, "-y", "--offline", "--allow-scripts", quiet=True)
    check((HOME / "notes-ran").exists(), "apply: the script ran again")

    snap_ui = subprocess.run(["themer", "ui", "--snapshot", "120x36", "--keys", "left,down,down,right"],
                             capture_output=True, text=True).stdout
    (OUT / "ui-apps.txt").write_text(snap_ui)
    check(all(h in snap_ui for h in ("Every app", "Sandboxed apps", "Single apps", "Added by you")),
          "ui: the Apps area shows its groups")

    themer("disable", "apps/qt", "--apply", "-y")
    check(not os.path.lexists(HOME / ".config/environment.d/60-themer-qt.conf"), "disable apps/qt: env file gone")
    check(dconf_read("/org/gnome/desktop/interface/gtk-theme") == "'Yaru-sage-dark'", "disable apps/qt: GTK stays")
    themer("enable", "apps/qt", "--apply", "-y")
    check(os.path.lexists(HOME / ".config/environment.d/60-themer-qt.conf"), "enable apps/qt: back")

    themer("remove")
    check(not (HOME / "notes-ran").exists(), "remove: Notes' remove script ran")
    check(not (HOME / ".var/app/org.example.Paint").exists(), "remove: Paint's copied config and its folders gone")
    check(dconf_read("/org/example/notes/dark") == "", "remove: Notes' setting gone")
    for folder, did in ((apps_dir, "org.example.Notes"), (flatpaks, "org.example.Paint")):
        os.remove(folder / f"{did}.desktop")
    shutil.rmtree(ov)
    d = diff_dconf(before_dconf, dconf_dump())
    check(not d, "dconf byte-identical after remove (apps phase)" + ("" if not d else f": {d[:6]}"))
    t = diff_tree(before_tree, tree())
    check(not t, "files identical after remove (apps phase)" + ("" if not t else f": {t[:6]}"))


GTK_PROBE = """
import json, sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
t = Gtk.IconTheme.new()
t.set_custom_theme(sys.argv[1])
out = {}
for name in sys.argv[2:]:
    info = t.lookup_icon(name, 48, 0)
    out[name] = info.get_filename() if info else None
print(json.dumps(out))
"""


def gtk_icons(theme: str, names: list[str]) -> dict:
    """Which file GTK 3 picks for each icon name, at 48px."""
    res = subprocess.run([sys.executable, "-I", "-c", GTK_PROBE, theme, *names], capture_output=True, text=True)
    try:
        return {k: os.path.realpath(v) if v else None for k, v in json.loads(res.stdout).items()}
    except ValueError:
        log(res.stdout + res.stderr)
        return {}


def shell_icons(names: list[str], run: str) -> dict:
    """Which file a live GNOME Shell (St.IconTheme) picks for each icon name."""
    out = OUT / f"icons-{run}"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    env = dict(os.environ, THEMER_SELFTEST_OUT=str(out), THEMER_SELFTEST_WAIT="6", THEMER_SELFTEST_QUICK="1",
               THEMER_SELFTEST_ICONS=",".join(names), XDG_SESSION_TYPE="wayland",
               XDG_CURRENT_DESKTOP="ubuntu:GNOME", GNOME_SHELL_SESSION_MODE="ubuntu")
    with open(OUT / f"gnome-shell-icons-{run}.log", "w") as logf:
        proc = subprocess.Popen(["gnome-shell", "--headless", "--virtual-monitor", "1280x800", "--no-x11",
                                 "--mode=ubuntu", f"--wayland-display=themer-sbx-icons-{run}"],
                                env=env, stdout=logf, stderr=subprocess.STDOUT)
        try:
            proc.wait(120)
        except subprocess.TimeoutExpired:
            proc.kill()
    try:
        rep = json.loads((out / "report.json").read_text())
    except (OSError, ValueError):
        return {}
    if rep.get("iconsError"):
        log(f"    | St.IconTheme: {rep['iconsError']}")
    return {k: os.path.realpath(v) if v else None for k, v in rep.get("icons", {}).items()}


SANDBOX_PACK_INDEX = """[Icon Theme]
Name=Sandbox-Pack
Comment=Two icons, to see who wins
Inherits=hicolor
Directories=scalable/apps,16x16/apps

[scalable/apps]
Size=48
MinSize=8
MaxSize=512
Type=Scalable
Context=Applications

[16x16/apps]
Size=16
Type=Fixed
Context=Applications
"""


def phase_l() -> None:
    log("\n== L: icons: themer decides every icon, the same in GTK and the shell")
    # a shell's first start, and the extensions running in it, write keys of their own (app folders,
    # Blur My Shell's defaults) that aren't themer's to remove: let them, before the baseline
    themer("apply", PROFILE, "-y", "--offline", quiet=True)
    shell_icons([], "first")
    themer("remove", quiet=True)
    before_dconf, before_tree = dconf_dump(), tree()
    ov = HOME / ".config/themer/overlay" / PROFILE
    pack = ov / "icons" / "packs" / "Sandbox-Pack"       # a downloaded theme, dropped into the overlay
    (pack / "scalable/apps").mkdir(parents=True)
    (pack / "16x16/apps").mkdir(parents=True)
    (pack / "index.theme").write_text(SANDBOX_PACK_INDEX)
    (pack / "scalable/apps/firefox.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'><!-- sandbox --></svg>")
    (pack / "16x16/apps/org.gnome.Settings.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 32)
    mine = {"firefox": str(pack / "scalable/apps/firefox.svg"),
            "org.gnome.Settings": str(pack / "16x16/apps/org.gnome.Settings.png")}
    names = ["firefox", "org.gnome.Settings", "org.gnome.Nautilus", "claude-desktop"]

    themer("apply", PROFILE, "-y", "--offline", quiet=True)
    res = themer("icons", "order")
    check("1. Sandbox-Pack  (yours)" in res.stdout and "2. Graphite-Colloid" in res.stdout,
          "order: the pack you dropped in comes first")
    items = show_json()
    colloid, sbx = items.get("icons/Graphite-Colloid", {}), items.get("icons/Sandbox-Pack", {})
    check(sbx.get("summary") == "supplies 2 of 2", f"show: Sandbox-Pack supplies both its icons ({sbx.get('summary')})")
    check(any("taken by ones above it: Sandbox-Pack 2" in n for n in colloid.get("notes", [])),
          "show: Graphite-Colloid says Sandbox-Pack took 2 of its icons")
    check(any("small bitmap" in n and "org.gnome.Settings" in n for n in sbx.get("notes", [])),
          "show: the 16px-only org.gnome.Settings is reported, with the way to take Colloid's")
    res = themer("icons", "which", "firefox")
    check("✓ Sandbox-Pack" in res.stdout and "Graphite-Colloid" in res.stdout, "which: firefox comes from Sandbox-Pack")

    colloid_dir = os.path.realpath(HOME / ".local/share/icons/Graphite-Colloid")
    own = str(REPO / "profiles" / PROFILE / "icons/overrides/scalable/apps/claude-desktop.svg")
    for who, found in (("GTK 3", gtk_icons("Graphite", names)), ("the shell (St)", shell_icons(names, "1"))):
        check(found.get("firefox") == mine["firefox"], f"{who}: firefox from Sandbox-Pack ({found.get('firefox')})")
        check(found.get("org.gnome.Settings") == mine["org.gnome.Settings"],
              f"{who}: org.gnome.Settings from Sandbox-Pack, first in order ({found.get('org.gnome.Settings')})")
        check(str(found.get("org.gnome.Nautilus")).startswith(colloid_dir + "/"),
              f"{who}: org.gnome.Nautilus from Graphite-Colloid ({found.get('org.gnome.Nautilus')})")
        check(found.get("claude-desktop") == own, f"{who}: claude-desktop from the profile's own icons")

    themer("icons", "order", "Graphite-Colloid", "--apply", "-y")
    found = gtk_icons("Graphite", names)
    check(str(found.get("firefox")).startswith(colloid_dir + "/"), "order changed: firefox from Graphite-Colloid now")
    themer("icons", "prefer", "firefox", "Sandbox-Pack", "--apply", "-y")
    check('firefox = "Sandbox-Pack"' in (ov / "overlay.toml").read_text(), "prefer: saved in the overlay's [prefer]")
    for who, found in (("GTK 3", gtk_icons("Graphite", names)), ("the shell (St)", shell_icons(names, "2"))):
        check(found.get("firefox") == mine["firefox"], f"{who}: the exception takes firefox from Sandbox-Pack")
        check(str(found.get("org.gnome.Settings")).startswith(colloid_dir + "/"),
              f"{who}: org.gnome.Settings from Graphite-Colloid, first now ({found.get('org.gnome.Settings')})")

    log("-- a variant: Light, built from the same download")
    linked = HOME / ".local/share/icons/Graphite-Colloid"
    symbolic = next((f for f in sorted((linked / "actions/symbolic").glob("*.svg"))
                     if "#dedede" in f.read_text(errors="replace")), None)
    check(symbolic is not None, "Dark: light symbolic icons (#dedede)")
    rel = symbolic.relative_to(linked) if symbolic else None
    themer("pick", "icons/Graphite-Colloid", "Light", "--apply", "-y")
    check(rel is not None and "#363636" in (linked / rel).read_text(errors="replace"),
          "Light: the same icon is dark (#363636), built from the same download")
    check(show_json().get("icons/Graphite-Colloid", {}).get("title") == "Graphite-Colloid · Light",
          "show: Graphite-Colloid · Light")
    themer("pick", "icons/Graphite-Colloid", "Dark", "--apply", "-y")
    check(rel is not None and "#dedede" in (linked / rel).read_text(errors="replace"), "Dark again")

    themer("pick", "cursor", "yours", "--apply", "-y")
    check(dconf_read("/org/gnome/desktop/interface/cursor-theme") == "", "pointer: left as yours (not set)")
    check(not os.path.lexists(HOME / ".local/share/icons/Bibata-Modern-Ice"), "pointer: its files unlinked")
    themer("pick", "cursor", "Bibata-Modern-Ice", "--apply", "-y")
    check(dconf_read("/org/gnome/desktop/interface/cursor-theme") == "'Bibata-Modern-Ice'", "pointer: back")

    log("$ themer ui --snapshot   (find firefox; move a pack and save)")
    snap = subprocess.run(["themer", "ui", "--snapshot", "120x40", "--keys", "/,f,i,r,e,f,o,x,enter"],
                          capture_output=True, text=True).stdout
    (OUT / "ui-icons-find.txt").write_text(snap)
    check("firefox: the first that has it wins" in snap and "Sandbox-Pack" in snap and "your exception" in snap,
          "ui: / finds firefox, from Sandbox-Pack by your exception")
    keys = "left,down,down,down,right,down,down,down,],s"     # Icons; theme, exceptions, own, Colloid ↓
    snap = subprocess.run(["themer", "ui", "--snapshot", "120x40", "--keys", keys], capture_output=True, text=True).stdout
    (OUT / "ui-icons-move.txt").write_text(snap)
    check('icons = ["Sandbox-Pack", "Graphite-Colloid"]' in (ov / "overlay.toml").read_text(),
          "ui: ] moved Graphite-Colloid below Sandbox-Pack, s saved the order")

    themer("remove")
    shutil.rmtree(ov)
    d = diff_dconf(before_dconf, dconf_dump())
    check(not d, "dconf byte-identical after remove (icons phase)" + ("" if not d else f": {d[:6]}"))
    t = diff_tree(before_tree, tree())
    check(not t, "files identical after remove (icons phase)" + ("" if not t else f": {t[:6]}"))


def fc(pattern: str) -> str:
    return subprocess.run(["fc-match", pattern, "family"], capture_output=True, text=True).stdout.split(",")[0].strip()


def shown_in_grid(did: str) -> bool | None:
    code = ("import warnings; warnings.simplefilter('ignore'); import gi; gi.require_version('Gio', '2.0'); "
            f"from gi.repository import Gio; a = Gio.DesktopAppInfo.new({did!r}); print(a.should_show() if a else None)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip()
    return {"True": True, "False": False}.get(out)


def phase_m() -> None:
    log("\n== M: fonts (one per role, every app, fallbacks) and launchers")
    before_dconf, before_tree = dconf_dump(), tree()
    I, WM = "/org/gnome/desktop/interface/", "/org/gnome/desktop/wm/preferences/"
    ov = HOME / ".config/themer/overlay" / PROFILE
    hide = next((d for d in ("org.gnome.Logs.desktop", "org.gnome.Characters.desktop", "yelp.desktop")
                 if Path("/usr/share/applications", d).is_file()), None)
    (ov / "launchers" / "autostart").mkdir(parents=True)
    (ov / "launchers" / "notes.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Notes\nComment=Quick notes\nExec={profile}/notes.sh\n")
    (ov / "launchers" / "notes.sh").write_text("#!/bin/sh\nexit 0\n")
    (ov / "launchers" / "autostart" / "sync.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Sync\nExec=true\n")
    (ov / "overlay.toml").write_text(f'[launchers]\nhide = ["{hide}"]\ndock = ["org.gnome.Nautilus", "notes"]\n')
    emoji = "Noto Color Emoji" in subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True).stdout
    check(shown_in_grid(hide) is True, f"before: {hide} is shown in the app grid")

    themer("apply", PROFILE, "-y", "--offline", quiet=True)
    check(dconf_read(I + "font-name") == "'Mona Sans 10.5'", "interface: Mona Sans 10.5")
    check(dconf_read(I + "document-font-name") == "'Mona Sans 10.5'", "documents: the same as interface")
    check(dconf_read(I + "monospace-font-name") == "'JetBrains Mono 10.5'", "monospace: JetBrains Mono 10.5")
    check(dconf_read(WM + "titlebar-font") == "'Mona Sans Semi-Bold 10.5'"
          and dconf_read(WM + "titlebar-uses-system-font") == "false",
          "window titles: Mona Sans Semi-Bold, and GNOME told to use it")
    check(dconf_read(I + "font-rendering") == "'manual'" and dconf_read(I + "font-hinting") == "'slight'",
          "smoothing: font-rendering manual, so hinting and antialiasing count")
    check(dconf_read(I + "text-scaling-factor") == "", "text size: left as it was")
    check(fc("sans-serif") == "Mona Sans", f"every app: sans-serif is Mona Sans ({fc('sans-serif')})")
    check(fc("system-ui") == "Mona Sans", f"every app: system-ui is Mona Sans ({fc('system-ui')})")
    check(fc("monospace") == "JetBrains Mono", f"every app: monospace is JetBrains Mono ({fc('monospace')})")
    if emoji:
        check(fc("sans-serif:charset=1f600") == "Noto Color Emoji",
              f"fallback: 😀 from Noto Color Emoji ({fc('sans-serif:charset=1f600')})")
        check(fc("monospace:charset=1f600") == "Noto Color Emoji", "fallback: also after the monospace font")
        check(fc("sans-serif:charset=30") == "Mona Sans", "fallback: but digits from Mona Sans")
    res = themer("fonts", "which")
    check("!" not in res.stdout and "Monospace" in res.stdout, "fonts which: every role gets its font")
    items = show_json()
    check(items.get("fonts/every-app", {}).get("summary") == "sans-serif → Mona Sans · monospace → JetBrains Mono",
          "show: every app says what the generic names mean")
    check(items.get("fonts/Mona Sans", {}).get("summary") == "used by interface, documents, window titles",
          "show: Mona Sans says which roles use it")

    log("-- launchers")
    apps = HOME / ".local/share/applications"
    notes = apps / "notes.desktop"
    check(notes.is_file() and f"Exec={ov / 'launchers'}/notes.sh" in notes.read_text(),
          "your launcher: placed, {profile} filled in with its folder")
    check((HOME / ".config/autostart/sync.desktop").is_symlink(), "starts at login: linked into ~/.config/autostart")
    copy = apps / hide
    check(copy.is_file() and "NoDisplay=true" in copy.read_text() and "X-Themer-Shadow=true" in copy.read_text(),
          f"hidden: a marked copy of {hide} with NoDisplay=true")
    check(shown_in_grid(hide) is False, f"hidden: GIO doesn't show {hide} in the grid now")
    check(dconf_read("/org/gnome/shell/favorite-apps") == "['org.gnome.Nautilus.desktop', 'notes.desktop']",
          "dock: pinned apps in order")
    check(items.get("launchers/hidden/" + hide, {}).get("group") == "hidden", "show: the hidden one in its group")
    res = themer("apply", PROFILE, "-y", "--offline")
    last = res.stdout.strip().splitlines()[-1] if res.stdout.strip() else ""
    check("unchanged" in last and "applied" not in last, f"re-apply changes nothing ({last})")

    log("-- picks")
    themer("pick", "fonts/monospace", "yours", "--apply", "-y", quiet=True)
    check(dconf_read(I + "monospace-font-name") == "", "monospace left as yours: the setting is unset again")
    check(fc("monospace") != "JetBrains Mono", f"and monospace isn't JetBrains Mono for every app ({fc('monospace')})")
    themer("pick", "fonts/monospace", "JetBrains Mono 10.5", "--apply", "-y", quiet=True)
    themer("pick", "fonts/size", "1.25", "--apply", "-y", quiet=True)
    check(dconf_read(I + "text-scaling-factor") == "1.25", "text size 125%")
    themer("pick", "fonts/size", "yours", "--apply", "-y", quiet=True)
    check(dconf_read(I + "text-scaling-factor") == "", "text size left as yours again")
    keys = "down,down,down,down,right," + ",".join(["down"] * 7) + ",space,s"
    snap = subprocess.run(["themer", "ui", "--snapshot", "120x50", "--keys", keys], capture_output=True, text=True).stdout
    (OUT / "ui-fonts.txt").write_text(snap)
    check('"fonts/titlebar" = "interface"' in (ov / "overlay.toml").read_text(),
          "ui: window titles picked as the same as interface, saved")
    themer("apply", PROFILE, "-y", "--offline", quiet=True)
    check(dconf_read(WM + "titlebar-uses-system-font") == "true" and dconf_read(WM + "titlebar-font") == "",
          "window titles: GNOME uses the interface font for them, and the title font is unset")
    themer("disable", "fonts/every-app", "--apply", "-y", quiet=True)
    check(fc("monospace") != "JetBrains Mono" and dconf_read(I + "monospace-font-name") == "'JetBrains Mono 10.5'",
          "every app off: GNOME's monospace setting stays, fontconfig's monospace is the system's again")

    themer("remove")
    shutil.rmtree(ov)
    check(shown_in_grid(hide) is True, f"after remove: {hide} is shown again")
    d = diff_dconf(before_dconf, dconf_dump())
    check(not d, "dconf byte-identical after remove (fonts, launchers)" + ("" if not d else f": {d[:6]}"))
    t = diff_tree(before_tree, tree())
    check(not t, "files identical after remove (fonts, launchers)" + ("" if not t else f": {t[:6]}"))


def gsettings(schema: str, key: str) -> str:
    """What an app reading GNOME's settings gets (through the schema, unlike dconf read)."""
    return subprocess.run(["gsettings", "get", schema, key], capture_output=True, text=True).stdout.strip()


def phase_n() -> None:
    log("\n== N: wallpaper and sounds: the profile's, yours added, or yours left alone")
    import xml.etree.ElementTree as ET
    before_dconf, before_tree = dconf_dump(), tree()
    BG, SND = "org.gnome.desktop.background", "org.gnome.desktop.sound"
    graphite = (REPO / "profiles" / PROFILE / "wallpapers/Graphite/graphite.jpg").as_uri()
    mine = f"'file://{HOME}/.local/share/backgrounds/mine.svg'"
    themer("apply", PROFILE, "-y", "--offline", quiet=True)
    check(gsettings(BG, "picture-uri") == f"'{graphite}'" and gsettings(BG, "picture-uri-dark") == f"'{graphite}'",
          "Graphite's wallpaper for light and dark style, as GNOME reads it")
    check(gsettings(BG, "picture-options") == "'zoom'" and gsettings(BG, "primary-color") == "'#0d1015'",
          "its options and colour")
    snd = HOME / ".local/share/sounds/themer-graphite/stereo"
    check(gsettings(SND, "theme-name") == "'themer-graphite'", "Graphite's sounds are in use, as GNOME reads it")
    check(os.readlink(snd / "bell-window-system.oga").endswith("/sounds/elementary/stereo/bell.oga")
          and os.readlink(snd / "screen-capture.oga").endswith("/sounds/Deepin/stereo/screen-capture-shutter.oga")
          and os.readlink(snd / "trash-empty.oga").endswith("/sounds/Ocean/stereo/trash-empty.oga"),
          "each event from the set its default names; the rest from Ocean")
    lst = HOME / ".local/share/gnome-background-properties/themer-graphite.xml"
    names = [w.findtext("name") for w in ET.parse(lst).getroot()] if lst.is_file() else []
    check(names == profile_wallpapers() and "Graphite" in names, f"GNOME Settings is offered Graphite's wallpapers ({names})")

    log("-- yours added in the overlay")
    ov = HOME / ".config/themer/overlay" / PROFILE
    (ov / "wallpapers/Pair").mkdir(parents=True)
    for style in ("light", "dark"):
        (ov / f"wallpapers/Pair/{style}.svg").write_text(f"<svg xmlns='http://www.w3.org/2000/svg'><!-- {style} --></svg>")
    (ov / "sounds/Chime/stereo").mkdir(parents=True)
    (ov / "sounds/Chime/index.theme").write_text(
        "[Sound Theme]\nName=Chime\nComment=Glass chimes\nInherits=freedesktop\nDirectories=stereo\n\n"
        "[stereo]\nOutputProfile=stereo\n")
    (ov / "sounds/Chime/stereo/bell.oga").write_bytes(b"OggS")
    themer("pick", "wallpaper", "Pair", "--apply", "-y", quiet=True)
    check(gsettings(BG, "picture-uri").endswith("/wallpapers/Pair/light.svg'")
          and gsettings(BG, "picture-uri-dark").endswith("/wallpapers/Pair/dark.svg'"),
          "a pair: one picture for light style, one for dark")
    check(dconf_read("/org/gnome/desktop/background/primary-color") == "",
          "Pair sets no colour: the one Graphite's wallpaper set is unset again")
    names = [w.findtext("name") for w in ET.parse(lst).getroot()]
    check(names == profile_wallpapers() + ["Pair"], f"GNOME Settings is offered Graphite's and yours ({names})")
    themer("pick", "sounds/alert", "Chime", "--apply", "-y", quiet=True)
    check(os.readlink(snd / "bell.oga") == str(ov / "sounds/Chime/stereo/bell.oga")
          and os.readlink(snd / "bell-terminal.oga") == str(ov / "sounds/Chime/stereo/bell.oga"),
          "the added set's bell is the alert, under every name GNOME plays it by")
    pair = gsettings(BG, "picture-uri")
    dconf_write("/org/gnome/desktop/background/picture-uri", f"'{graphite}'")       # Settings → Appearance
    items = show_json()
    check(items.get("wallpaper/Graphite", {}).get("state") == "in use, set outside themer"
          and items.get("wallpaper/Pair", {}).get("state") == "changed by you",
          "a wallpaper picked in Settings shows as yours")
    snap = subprocess.run(["themer", "ui", "--snapshot", "120x40", "--keys", "down,down,down,down,down"],
                          capture_output=True, text=True).stdout
    (OUT / "ui-wallpaper.txt").write_text(snap)
    check("Or keep your own" in snap and "Listed in Settings" in snap, "ui: the wallpaper area's groups")
    dconf_write("/org/gnome/desktop/background/picture-uri", pair)                  # and back again

    log("-- yours left alone")
    themer("pick", "wallpaper", "yours", "--apply", "-y", quiet=True)
    themer("pick", "sounds", "yours", "--apply", "-y", quiet=True)
    check(gsettings(BG, "picture-uri") == mine, "yours: your own wallpaper is back")
    check(gsettings(SND, "theme-name") == "'__custom'", "yours: your alert sound is back")
    check(lst.is_file(), "the profile's wallpapers are still offered in Settings")
    themer("disable", "wallpaper/in-settings", "--apply", "-y", quiet=True)
    check(not lst.exists(), "and not once that's switched off")

    themer("remove")
    shutil.rmtree(ov)
    d = diff_dconf(before_dconf, dconf_dump())
    check(not d, "dconf byte-identical after remove (wallpaper, sounds)" + ("" if not d else f": {d[:6]}"))
    t = diff_tree(before_tree, tree())
    check(not t, "files identical after remove (wallpaper, sounds)" + ("" if not t else f": {t[:6]}"))


def ext_state(uuid: str) -> str:
    """The live shell's state for uuid: ACTIVE, INACTIVE, ERROR … ("" when it doesn't know it)."""
    return {1: "ACTIVE", 2: "INACTIVE", 3: "ERROR", 6: "INITIALIZED", 99: "UNINSTALLED"}.get(
        shell_state(uuid), str(shell_state(uuid) or ""))


def phase_o() -> None:
    log("\n== O: an extension renamed in the profile while the shell runs it")
    before_dconf, before_tree = dconf_dump(), tree()
    user_theme = "user-theme@gnome-shell-extensions.gcampax.github.com"
    prof = HOME / "my-profiles" / "fade"
    (prof / "shell/Fade/gnome-shell").mkdir(parents=True)
    (prof / "shell/Fade/gnome-shell/gnome-shell.css").write_text("stage { color: #ddd; }\n")
    ext = prof / "extensions" / "fading@themer-sandbox"
    ext.mkdir(parents=True)
    (ext / "metadata.json").write_text(json.dumps({"uuid": "fading@themer-sandbox", "name": "Fading",
                                                   "description": "Has a stylesheet; renamed while it runs.",
                                                   "shell-version": [os.environ.get("THEMER_SHELL_MAJOR", "50")]}))
    (ext / "extension.js").write_text("import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';\n"
                                      "export default class Fading extends Extension { enable() {} disable() {} }\n")
    (ext / "stylesheet.css").write_text(".panel-button { color: #eee; }\n")
    # listed first, so the shell starts it before User Themes: switching it off makes GNOME switch
    # User Themes off and on again, which reloads every stylesheet still loaded
    (prof / "theme.toml").write_text('[theme]\nname = "Fade"\n\n[[extension]]\nuuid = "fading@themer-sandbox"\n\n'
                                     f'[[extension]]\nuuid = "{user_theme}"\nsource = "system"\n')
    themer("path", "add", str(HOME / "my-profiles"), quiet=True)
    themer("apply", "fade", "-y", quiet=True)
    env = dict(os.environ, XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="ubuntu:GNOME",
               GNOME_SHELL_SESSION_MODE="ubuntu")
    logf = open(OUT / "gnome-shell-o.log", "w")
    proc = subprocess.Popen(["gnome-shell", "--headless", "--virtual-monitor", "1280x800", "--no-x11",
                             "--mode=ubuntu", "--wayland-display=themer-sbx-o"],
                            env=env, stdout=logf, stderr=subprocess.STDOUT)
    try:
        deadline = time.time() + 60
        while time.time() < deadline and not (ext_state(user_theme) == ext_state("fading@themer-sandbox") == "ACTIVE"):
            time.sleep(1)
        check(ext_state("fading@themer-sandbox") == "ACTIVE" and ext_state(user_theme) == "ACTIVE",
              "live: Fading and User Themes running, Fading started first")
        # a git pull renames the extension
        shutil.move(ext, prof / "extensions" / "faded@themer-sandbox")
        (prof / "theme.toml").write_text('[theme]\nname = "Fade"\n\n'
                                         f'[[extension]]\nuuid = "{user_theme}"\nsource = "system"\n')
        res = themer("apply", "fade", "-y")
        time.sleep(2)
        check(ext_state(user_theme) == "ACTIVE", f"User Themes still running ({ext_state(user_theme)})")
        check("isn't now" not in res.stdout + res.stderr, "apply reports nothing broken")
        check(ext_state("fading@themer-sandbox") in ("INACTIVE", "UNINSTALLED", ""),
              f"Fading switched off ({ext_state('fading@themer-sandbox')})")
        check(not os.path.lexists(HOME / ".local/share/gnome-shell/extensions/fading@themer-sandbox"),
              "its link removed")
        check(not (HOME / ".local/share/themer/generated/.stale-extensions").exists(), "the placeholder is gone")
        errors = [l for l in (OUT / "gnome-shell-o.log").read_text().splitlines() if "fading@themer-sandbox/" in l]
        check(not errors, "the shell logged no error about Fading's files" + (f": {errors[:2]}" if errors else ""))
        themer("remove", quiet=True)
    finally:
        proc.terminate()
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            proc.kill()
        logf.close()
    themer("path", "remove", str(HOME / "my-profiles"), quiet=True)
    shutil.rmtree(HOME / "my-profiles")
    t = diff_tree(before_tree, tree())
    check(not t, "files identical after remove (renamed extension)" + ("" if not t else f": {t[:6]}"))


def look(folder: Path, name: str, key: str) -> Path:
    """A small hand-made profile: one shell theme, one setting."""
    theme = name.replace(" ", "")
    (folder / "shell" / theme / "gnome-shell").mkdir(parents=True)
    (folder / "shell" / theme / "gnome-shell" / "gnome-shell.css").write_text(f"/* {name} */ stage {{ }}\n")
    (folder / "theme.toml").write_text(f'[theme]\nname = "{name}"\nversion = "1"\n'
                                       f'description = "{name}, for phase P"\n\n[settings]\n"{key}" = "true"\n')
    return folder


def themer_in(cwd: Path, *args, rc=0):
    log(f"$ (cd {cwd}) themer {' '.join(args)}")
    res = subprocess.run(["themer", *args], capture_output=True, text=True, cwd=cwd, stdin=subprocess.DEVNULL)
    for line in (res.stdout + res.stderr).rstrip().splitlines():
        log("    | " + line)
    if rc is not None and res.returncode != rc:
        FAILS.append(f"themer {' '.join(args)} exited {res.returncode}")
        log(f"  FAIL themer {' '.join(args)} exited {res.returncode}")
    return res


def phase_p() -> None:
    log("\n== P: profiles from anywhere: a folder, an archive, a git URL; switching in the ui")
    seconds, weekday, date = ("/org/gnome/desktop/interface/clock-show-seconds",
                              "/org/gnome/desktop/interface/clock-show-weekday",
                              "/org/gnome/desktop/calendar/show-weekdate")
    themer("status", rc=None, quiet=True)     # deletes fonts an earlier live phase kept until its shell went
    before_dconf, before_tree = dconf_dump(), tree()
    paths_before = (HOME / ".config/themer/config.toml").read_text()
    work = HOME / "phase-p"
    elsewhere = work / "elsewhere"
    look(elsewhere / "look-a", "Look A", seconds)
    look(work / "src" / "look-b", "Look B", weekday)
    downloads = work / "Downloads"
    downloads.mkdir()
    sh(["tar", "-czf", str(downloads / "look-b.tar.gz"), "-C", str(work / "src"), "look-b"])
    repo = look(work / "repos" / "look-c", "Look C", date)
    g = ["git", "-C", str(repo), "-c", "user.name=sandbox", "-c", "user.email=sandbox@invalid"]
    sh(["git", "init", "-q", str(repo)]), sh(g + ["add", "."]), sh(g + ["commit", "-qm", "Look C"])
    two = work / "two"
    look(two / "x", "X", seconds), look(two / "y", "Y", seconds)
    nowhere = Path("/")
    data = HOME / ".local/share/themer/profiles"

    res = themer_in(nowhere, "apply", str(elsewhere), "-y")
    check(os.readlink(HOME / ".themes/LookA") == str(elsewhere / "look-a" / "shell" / "LookA"),
          "folder of profiles, from /: its only profile applied where it is (linked)")
    check("used where it is" in res.stdout, "apply: says a folder outside the search path is used where it is")
    check(dconf_read(seconds) == "true", "apply: Look A's setting")
    res = themer_in(nowhere, "list")
    check(any(l.startswith("*") and "look-a" in l for l in res.stdout.splitlines()),
          "list: the applied profile is listed though it's on no search path")

    res = themer_in(nowhere, "apply", str(two), rc=1)
    check("has 2 profiles" in res.stderr and str(two / "x").replace(str(HOME), "~") in res.stderr,
          "two profiles in one folder and no terminal to ask: an error naming them")

    res = themer_in(downloads, "apply", "look-b.tar.gz", "-y")
    check("unpacked into" in res.stdout and (data / "look-b" / "theme.toml").is_file(),
          "archive, relative to the folder it's run in: unpacked into themer's profiles")
    check(os.readlink(HOME / ".themes/LookB") == str(data / "look-b" / "shell" / "LookB")
          and not os.path.lexists(HOME / ".themes/LookA"), "archive: Look B replaced Look A")
    check(dconf_read(seconds) in ("", "false") and dconf_read(weekday) == "true",
          "archive: Look A's setting undone, Look B's set")
    (downloads / "look-b.tar.gz").unlink()
    res = themer_in(nowhere, "apply", "look-b", "-y")
    check("unchanged" in res.stdout and "applied" not in res.stdout.split("look-b:")[-1],
          "the download deleted: look-b still applies by its id, nothing to change")

    res = themer_in(nowhere, "add", f"git+file://{repo}")
    check((data / "look-c" / "theme.toml").is_file() and not (data / "look-c" / ".git").exists(),
          "add git+file://…: cloned into themer's profiles, no .git kept")
    check(dconf_read(date) in ("", "false"), "add: nothing applied")
    res = themer_in(nowhere, "add", f"git+file://{repo}")
    check("already this commit" in res.stdout, "add again: the same commit, left as it is")

    sys.path.insert(0, str(REPO / "tests" / "sandbox"))
    from terminal import Tty
    log("$ themer ui   (Profiles: show Look C, switch to it, in a 120x36 pseudo-terminal)")
    t = Tty(["themer", "ui"], 120, 36)
    try:
        check(t.wait("Areas", 90), "ui: drawn")
        t.send("k")                                         # up to Profiles
        check(t.wait("(•) Look B", 20), "ui: Profiles lists Look B as applied")
        check(t.wait("( ) Look C", 5) and "Add a folder, archive or URL" in t.text, "ui: Look C, and Add")
        t.send("l")
        t.send("G")                                         # to the Add row …
        t.send("k")                                         # … and up one: Look C (sorted after Look B)
        t.send(" ")
        check(t.wait("Showing Look C", 30), "ui: Space shows Look C in the other areas")
        check(t.wait("not applied · look-b is", 5), "ui: the title says Look C isn't applied, Look B is")
        t.send("a")
        check(t.wait("replacing look-b", 120) and t.wait("Apply these changes?", 60),
              "ui: a shows the switch (replacing look-b) and asks")
        t.send("y\r")
        check(t.wait("Press Enter to go back", 300), "ui: applied in the terminal")
        t.send("\r")
        check(t.wait(lambda: t.text.count("Areas") >= 2, 90), "ui: back in the full-screen view")
        t.send("q")
        check(t.close() == 0, "ui: quit cleanly")
    finally:
        if not t.exited():
            t.close(1)
        (OUT / "ui-profiles-session.txt").write_text(t.text)
    check(dconf_read(date) == "true" and dconf_read(weekday) in ("", "false"),
          "ui: switched to Look C (its setting set, Look B's undone)")
    check(os.readlink(HOME / ".themes/LookC") == str(data / "look-c" / "shell" / "LookC")
          and not os.path.lexists(HOME / ".themes/LookB"), "ui: ~/.themes/LookC linked, LookB gone")

    keys = ",".join(["up", "right", "end", "enter", *("space" if c == " " else c for c in str(elsewhere / "look-a")),
                     "enter"])
    snap = subprocess.run(["themer", "ui", "--snapshot", "120x36", "--keys", keys], capture_output=True,
                          text=True, cwd=nowhere).stdout
    (OUT / "ui-profiles-add.txt").write_text(snap)
    check("showing look-a" in snap and "( ) Look A" in snap and "Look A (look-a) · not applied" in snap,
          "ui: a folder typed into Add is listed and shown")

    themer("remove")
    check(dconf_read(date) in ("", "false"), "remove: Look C's setting undone")
    snap = subprocess.run(["themer", "ui", "--snapshot", "120x36"], capture_output=True, text=True).stdout
    check("┌─ Profiles · the looks themer can find" in snap and "( ) Look C" in snap,
          "ui with nothing applied and nothing named: starts on Profiles")
    shutil.rmtree(work)
    for pid in ("look-b", "look-c"):
        shutil.rmtree(data / pid)
    (HOME / ".local/state/themer/imported.json").unlink()
    check((HOME / ".config/themer/config.toml").read_text() == paths_before,
          "the search path is as it was (nothing here added a folder to it)")
    t = diff_tree(before_tree, tree())
    check(not t, "files identical after remove (profiles phase)" + ("" if not t else f": {t[:6]}"))
    d = diff_dconf(before_dconf, dconf_dump())
    check(not d, "dconf byte-identical after remove (profiles phase)" + ("" if not d else f": {d[:6]}"))


def phase_d() -> None:
    log("\n== D: self-uninstall")
    themer("self-uninstall", "--yes", "--purge")
    left = [p for p in (HOME / ".local/bin/themer", HOME / ".local/share/themer", HOME / ".local/state/themer",
                        HOME / ".config/themer") if os.path.lexists(p)]
    check(not left, "no themer files left" + ("" if not left else f": {left}"))


def main() -> int:
    if os.environ.get("THEMER_SANDBOX") != "1" or not str(HOME).endswith("/.sandbox/home"):
        print("refusing to run outside tests/sandbox/run.sh", file=sys.stderr)
        return 2
    seed()
    before_dconf, before_tree = phase_a()
    only = next((a.split("=", 1)[1].upper() for a in sys.argv if a.startswith("--only=")), "")
    if only:                    # e.g. --only=F,J: A first (it installs themer), then those, then D
        phases = {"B": lambda: phase_b(before_tree), "C": lambda: phase_c(before_tree, before_dconf),
                  "E": lambda: phase_e(before_tree, before_dconf), "F": phase_f, "G": phase_g,
                  "H": phase_h, "I": phase_i, "J": phase_j, "K": phase_k, "L": phase_l, "M": phase_m,
                  "N": phase_n, "O": phase_o, "P": phase_p}
        for p in only.split(","):
            phases[p]()
    elif "--quick" not in sys.argv:
        phase_b(before_tree)
    if not only:
        phase_c(before_tree, before_dconf)
        phase_e(before_tree, before_dconf)
        phase_f()
        phase_k()
        phase_l()
        phase_m()
        phase_n()
        phase_p()
        if "--quick" not in sys.argv:
            phase_g()
            phase_h()
            phase_i()
            phase_j()
            phase_o()
    phase_d()
    log(f"\n{'ALL PASSED' if not FAILS else str(len(FAILS)) + ' FAILED:'}")
    for f in FAILS:
        log(f"  - {f}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
