#!/usr/bin/env python3
"""The parts of tests/sandbox/login.sh. Each logs in and out for real: a systemd user manager of
its own starts GNOME's session targets, which start GNOME Shell (headless).

  switch     a first profile, another one with other fonts and a variable, one there and back,
             and removing it, all on a running desktop: fonts and extensions stay until the
             login, and then they're in place before the shell starts
  breaks     a profile that breaks after it was applied: the desktop starts, and you're told
  hangs      a login step that never ends: stopped after its time limit, the desktop starts
  uninstall  self-uninstall --purge on a running desktop: all of it is gone at once
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

PARTS = ("switch", "breaks", "hangs", "uninstall")
if sys.argv[1:] == ["--list"]:
    print("\n".join(PARTS))
    raise SystemExit

PART = sys.argv[1]
sys.argv = [sys.argv[0], "graphite"]
sys.path.insert(0, str(Path(__file__).parent))
import scenario as S  # noqa: E402
from scenario import check, dconf_dump, dconf_read, diff_dconf, diff_tree, log, themer, tree  # noqa: E402

HOME, OUT, REPO = S.HOME, S.OUT, S.REPO
RUN = Path(os.environ["XDG_RUNTIME_DIR"])
UNITS = RUN / "units"
SYSTEM = Path("/usr/lib/systemd/user")
SHELL, LOGIN = "org.gnome.Shell@ubuntu.service", "themer-login.service"
UNIT = HOME / ".config/systemd/user" / LOGIN
NAME_KEY = "/org/gnome/desktop/interface/font-name"
# what a login uploads to the manager (gnome-session does this, from the display manager's environment)
SESSION = {"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "ubuntu:GNOME",
           "GNOME_SHELL_SESSION_MODE": "ubuntu"}
ALLOWED = """basic.target default.target sockets.target timers.target paths.target shutdown.target exit.target
systemd-exit.service dbus.socket dbus-broker.service dconf.service session.slice app.slice background.slice
graphical-session-pre.target graphical-session.target user-session-migration.service gnome-session-pre.target
gnome-session.target gnome-session@.target gnome-session-initialized.target gnome-session-manager.target
gnome-session-manager@.service gnome-session-monitor.service gnome-session-signal-init.service
gnome-session-shutdown.target gnome-session-restart-dbus.service gnome-session-basic-services.target
gnome-session-services.target org.gnome.Shell@.service org.gnome.Shell-disable-extensions.service""".split()


# --- a login of our own ---------------------------------------------------------------------------
def units() -> None:
    """GNOME's units as they are, except for three that need a display manager or a screen."""
    for name in ALLOWED:
        if (SYSTEM / name).exists():
            (UNITS / name).parent.mkdir(parents=True, exist_ok=True)
            (UNITS / name).symlink_to((SYSTEM / name).resolve())
    (UNITS / "dbus.service").symlink_to("dbus-broker.service")
    for target, unit in (("graphical-session-pre.target", "user-session-migration.service"),
                         ("sockets.target", "dbus.socket")):
        (UNITS / f"{target}.wants").mkdir()
        (UNITS / f"{target}.wants" / unit).symlink_to(f"../{unit}")

    def drop(unit: str, text: str) -> None:
        (UNITS / f"{unit}.d").mkdir()
        (UNITS / f"{unit}.d" / "sandbox.conf").write_text(text)
    drop("gnome-session@ubuntu.target", f"[Unit]\nRequires={SHELL}\n")
    drop("gnome-session-monitor.service", "[Service]\nType=exec\nExecStart=\nExecStart=/bin/sleep infinity\n")
    drop("gnome-session-manager@.service",
         "[Service]\nType=exec\nExecStart=\nExecStart=/bin/sleep infinity\nExecStopPost=\n")
    drop("gnome-session-signal-init.service", "[Service]\nExecStart=\nExecStart=/bin/true\n")
    drop("org.gnome.Shell@.service", "[Service]\nExecStart=\nExecStart=/usr/bin/gnome-shell --headless "
         "--virtual-monitor 1280x800 --no-x11 --mode=ubuntu --wayland-display=themer-login-0\n"
         f"StandardOutput=append:{OUT}/gnome-shell.log\nStandardError=inherit\n")


def ctl(*args, rc: int | None = None) -> str:
    res = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=120)
    if rc is not None and res.returncode != rc:
        log(f"    systemctl {' '.join(args)}: {res.stderr.strip()}")
    return res.stdout.strip()


def shown(unit: str, prop: str) -> str:
    return ctl("show", unit, "-p", prop, "--value")


def until(what, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if what():
            return True
        time.sleep(0.1)
    return False


class Manager:
    def __init__(self):
        self.proc = None

    def start(self) -> None:
        env = {**os.environ, "SYSTEMD_LOG_TARGET": "journal",
               "SYSTEMD_UNIT_PATH": f"{HOME}/.config/systemd/user:{UNITS}"}
        self.proc = subprocess.Popen(["/usr/lib/systemd/systemd", "--user", "--unit=default.target"], env=env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert until(lambda: ctl("is-system-running") in ("running", "degraded"), 15), "the manager didn't start"
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={RUN}/bus"

    def stop(self) -> None:
        ctl("exit")
        self.proc.wait(30)


M = Manager()


def login() -> float:
    """Log in; returns how long the desktop waited for themer (0 when it had nothing to do)."""
    os.environ.update(SESSION)
    ctl("import-environment", *SESSION)
    due = UNIT.exists()
    start = time.monotonic()
    ctl("start", "gnome-session@ubuntu.target", rc=0)
    check(until(shell_up, 60), f"the desktop is up ({time.monotonic() - start:.1f}s after logging in)")
    time.sleep(3)                       # the extensions
    if not due:
        return 0.0
    # from the manager's own journal: the unit's file is gone by now, and its times with it
    a, b, s = (logged(start, *w) for w in (("Starting", LOGIN), ("Finished", LOGIN, "Failed"), ("Starting", SHELL)))
    check(bool(a and b and s) and a < b < s,
          f"themer's step ended {((s or 0) - (b or 0)) * 1000:.0f} ms before GNOME Shell started")
    log(f"  time the step took {(b or 0) - (a or 0):.2f}s")
    check(not os.path.lexists(UNIT.parent / "graphical-session-pre.target.wants" / LOGIN), "one try: it's unhooked")
    return (b or 0) - (a or 0)


def logged(since: float, word: str, unit: str, other: str = "") -> float | None:
    """When the manager first said word (or other) about unit, on time.monotonic()'s clock."""
    out = subprocess.run(["journalctl", "--no-pager", "-o", "json", f"_PID={M.proc.pid}"],
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        e = json.loads(line)
        at = int(e.get("_SOURCE_MONOTONIC_TIMESTAMP") or e["__MONOTONIC_TIMESTAMP"]) / 1e6
        msg = str(e.get("MESSAGE", ""))
        if at > since and unit in msg and (msg.startswith(word) or other and msg.startswith(other)):
            return at
    return None


def shell_up() -> bool:
    return shown(SHELL, "ActiveState") == "active" and subprocess.run(
        ["gdbus", "call", "--session", "--dest", "org.gnome.Shell.Extensions", "--object-path",
         "/org/gnome/Shell/Extensions", "--method", "org.gnome.Shell.Extensions.ListExtensions"],
        capture_output=True).returncode == 0


def logout(fresh: bool = False) -> None:
    """fresh: the user manager ends too, as it does ten seconds after a real logout."""
    log("-- log out" + (", long enough for systemd to end" if fresh else ""))
    ctl("start", "gnome-session-shutdown.target")
    assert until(lambda: shown(SHELL, "ActiveState") in ("inactive", "failed")
                 and shown("graphical-session-pre.target", "ActiveState") == "inactive", 30), "the session didn't end"
    if fresh:
        M.stop()
        M.start()


def states() -> dict[str, str]:
    code = ("import json; from themer.platform import shell; "
            "print(json.dumps({u: i['state_name'] for u, i in (shell.list_extensions() or {}).items()}))")
    return json.loads(subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                                     env={**os.environ, "PYTHONPATH": str(REPO)}).stdout or "{}")


def shell_env(name: str) -> str | None:
    raw = Path(f"/proc/{shown(SHELL, 'MainPID')}/environ").read_bytes().split(b"\0")
    return next((v.split(b"=", 1)[1].decode() for v in raw if v.startswith(name.encode() + b"=")), None)


# --- what's compared --------------------------------------------------------------------------------
SHELLS_OWN = ("application-id", "settings-version", "screenshot-corner-radius", "[org/gnome/shell/extensions/blur-my-shell",
              "welcome-dialog", "app-picker", "command-history", "last-selected", "mru-sources", "sources=",
              "[org/gnome/desktop/notifications", "[org/gnome/settings-daemon", "[org/gnome/desktop/input-sources",
              "[org/gnome/desktop/a11y", "application-children")


def look() -> tuple[str, dict]:
    """Once the extensions have written what they write when they start (Ubuntu's tiling does)."""
    seen = [""]
    until(lambda: (seen.append(dconf_dump()) or time.sleep(1.2) or seen[-1] == dconf_dump()), 15)
    return dconf_dump(), {k: v for k, v in tree().items() if "systemd" not in k}


def same(a, b, what: str) -> None:
    d = [l for l in diff_dconf(a[0], b[0]) if not l[1:].startswith(SHELLS_OWN) and l[1:].strip()]
    t = diff_tree(a[1], b[1])
    check(not d and not t, what + ("" if not d and not t else f": {d[:6]} {t[:6]}"))


def risky() -> tuple:
    """What a running shell, and every open app, reacts to. A change in the font folders makes
    GNOME's portal tell every app to reload its fonts."""
    fonts = subprocess.run("cd ~ && find -L .local/share/fonts .config/fontconfig -printf '%p %T@ %i\\n' 2>/dev/null | sort",
                           shell=True, capture_output=True, text=True).stdout
    ext = HOME / ".local/share/gnome-shell/extensions"
    return (fonts, dconf_read("/org/gnome/shell/enabled-extensions"), dconf_read(SHELL_THEME), dconf_read(NAME_KEY),
            sorted((p.name, os.path.realpath(p)) for p in ext.iterdir()) if ext.exists() else [])


SHELL_THEME = "/org/gnome/shell/extensions/user-theme/name"
SCHEME = "/org/gnome/desktop/interface/color-scheme"


def demo(name: str) -> Path:
    """A small profile with a font and a shell theme of its own."""
    from fontTools.ttLib import TTFont
    d = HOME / "looks" / name
    (d / "fonts").mkdir(parents=True)
    f = TTFont(next(p for p in sorted(Path("/usr/share/fonts").rglob("*.ttf")) if "Mono" not in p.name))
    for r in f["name"].names:       # a family of its own, so it's really not installed before
        if r.nameID in (1, 4, 16):
            r.string = "Themer Demo"
    f.save(d / "fonts" / "demo.ttf")
    (d / "shell" / "Demo" / "gnome-shell").mkdir(parents=True)
    (d / "shell" / "Demo" / "gnome-shell" / "gnome-shell.css").write_text("stage { color: red; }\n")
    (d / "theme.toml").write_text(f'[theme]\nname = "Demo {name}"\nversion = "1"\n[fonts]\n'
                                  f'interface = "Themer Demo 12"\n[env]\nDEMO_LOOK = "{name} look"\n'
                                  f'[settings]\n"{SCHEME}" = "\'prefer-light\'"\n')
    return d


# --- the parts ----------------------------------------------------------------------------------------
def held(before: tuple, *args) -> None:
    """Run themer on the live desktop: everything but the risky part changes."""
    res = themer(*args)
    check(risky() == before, "no font file, extension or shell theme touched under the running desktop")
    check("when you log in next" in res.stdout and UNIT.exists(), "it says what comes at the login, and the login knows")


def part_switch() -> None:
    login()
    start = look()
    held(risky(), "apply", "graphite", "-y")
    check(dconf_read(SCHEME) == "'prefer-dark'", "the rest changed at once")
    logout(fresh=True)
    login()
    ext = states()
    ours = [u for u in ext if u.endswith("@linux-themer")] + ["blur-my-shell@aunetx", "dash-to-dock@micxgx.gmail.com"]
    check(len(ours) > 3 and all(ext.get(u) == "active" for u in ours),
          f"Graphite's {len(ours)} extensions run at once, no second login")
    check(dconf_read(SHELL_THEME) == "'Graphite'" and "Mona Sans" in dconf_read(NAME_KEY), "its shell theme and font are on")
    qt = (REPO / "profiles/graphite/qt/env.conf").read_text().split("QT_QPA_PLATFORM=", 1)[1].splitlines()[0]
    check(shell_env("QT_QPA_PLATFORM") == qt.strip('"'), "its environment variables reached the shell in the same login")
    check(not (HOME / ".config/systemd").exists(), "the systemd folder is as it was")
    check("log in next" not in themer("status").stdout, "status has nothing more to say about logins")

    log("\n-- one there and back: nothing left to do")
    graphite, d = risky(), demo("one")
    held(graphite, "apply", str(d), "-y")
    res = themer("apply", "graphite", "-y")
    check(risky() == graphite and not UNIT.exists() and "log in next" not in res.stdout, "back on Graphite, nothing waits")

    log("\n-- another look, with other fonts and a variable of its own; a quick login")
    held(graphite, "apply", str(d), "-y")
    logout()
    login()
    files = [p.name for p in (HOME / ".local/share/fonts/themer").iterdir()]
    check(dconf_read(NAME_KEY) == "'Themer Demo 12'" and not any("MonaSans" in f for f in files),
          f"its font is in use, Graphite's files are gone ({files})")
    check(shell_env("DEMO_LOOK") == "one look" and not shell_env("QT_QPA_PLATFORM"),
          f"the shell has its variable, and Graphite's no longer ({shell_env('QT_QPA_PLATFORM')})")

    log("\n-- removing it")
    there = risky()
    themer("remove")
    now = risky()
    check([a == b for a, b in zip(there, now)] == [True, True, True, False, True],
          "your own font is asked for again at once; no font file, extension or shell theme touched")
    logout()
    login()
    same(start, look(), "after the login everything is as it was before the first profile")
    check(not shell_env("DEMO_LOOK"), "and its variable is gone from the shell")


def retry(d: Path, good: str) -> None:
    """After a step that didn't make it: you're told, and applying again gets it there."""
    res = themer("status")
    check("couldn't put everything in place" in res.stdout + res.stderr, "status says so")
    login_again = lambda: (logout(), login())
    login_again()
    check(shell_up(), "the login after that is an ordinary one")
    (d / "theme.toml").unlink()
    (d / "theme.toml").write_text(good)
    themer("apply", "-y")
    login_again()
    check(dconf_read(NAME_KEY) == "'Themer Demo 12'" and "couldn't" not in themer("status").stdout,
          "applied again, it's all there after the login")


def graphite_then_demo() -> tuple[Path, str]:
    themer("apply", "graphite", "-y", quiet=True)      # no desktop running: at once
    login()
    d = demo("one")
    held(risky(), "apply", str(d), "-y")
    return d, (d / "theme.toml").read_text()


def part_breaks() -> None:
    d, good = graphite_then_demo()
    (d / "theme.toml").write_text("this is [not toml")
    logout()
    login()
    retry(d, good)


def part_hangs() -> None:
    d, good = graphite_then_demo()
    command = HOME / ".local/bin/themer"
    works = command.read_text()
    command.write_text("#!/bin/sh\nsleep 600\n")      # it never even gets to themer
    logout()
    took = login()
    check(28 < took < 40, f"stopped by its time limit ({took:.0f}s)")
    command.write_text(works)
    retry(d, good)


def part_uninstall() -> None:
    login()
    start = look()
    themer("apply", "graphite", "-y", quiet=True)
    logout()
    login()
    res = themer("self-uninstall", "--purge", "-y")
    check("Save your work first" in res.stdout + res.stderr, "it warns that this one doesn't wait")
    left = [p for p in (".local/bin/themer", ".local/share/themer", ".local/state/themer", ".config/themer",
                        ".config/systemd") if (HOME / p).exists()]
    check(not left, f"themer is gone {left or ''}")
    check(shell_up(), "the shell still answers")
    logout()
    login()
    same(start, look(), "after a login everything is as it was")


def main() -> int:
    if os.environ.get("THEMER_SANDBOX") != "1" or ".sandbox/login/" not in str(HOME):
        print("refusing: this only runs from tests/sandbox/login.sh")
        return 2
    units()
    M.start()
    try:
        S.sh([str(REPO / "install.sh")], quiet=True)
        S.seed()
        globals()[f"part_{PART}"]()
    finally:
        logout() if shown(SHELL, "ActiveState") == "active" else None
        M.stop()
        if S.FAILS:
            subprocess.run("journalctl --no-pager -o cat --since '-4min' -t themer 2>/dev/null | tail -80", shell=True)
    log(f"\n{'all passed' if not S.FAILS else str(len(S.FAILS)) + ' FAILED'}")
    return 1 if S.FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
