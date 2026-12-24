"""GNOME Shell: version, and the extension D-Bus API of the shell in our session."""
from __future__ import annotations

import functools
import re
import time

from gi.repository import Gio, GLib

from themer.core import proc

# org.gnome.Shell.Extensions state codes
STATES = {1: "active", 2: "inactive", 3: "error", 4: "out of date", 5: "downloading",
          6: "initialized", 7: "deactivating", 8: "activating", 99: "uninstalled"}


@functools.cache
def version() -> str | None:
    """'50.1', or None if gnome-shell isn't installed."""
    if not proc.which("gnome-shell"):
        return None
    out = proc.run(["gnome-shell", "--version"], check=False).stdout
    m = re.search(r"(\d+(?:\.\w+)*)", out)
    return m.group(1) if m else None


def major() -> str | None:
    v = version()
    return v.split(".")[0] if v else None


def compatible(supported: list[str], ver: str | None = None) -> bool:
    ver = ver or major()
    return not supported or ver is None or str(ver) in [str(s) for s in supported]


def _bus():
    try:
        return Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error:
        return None


def running() -> bool:
    """Is a GNOME Shell answering on our session bus?"""
    bus = _bus()
    if not bus:
        return False
    try:
        res = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                            "NameHasOwner", GLib.Variant("(s)", ("org.gnome.Shell",)),
                            GLib.VariantType("(b)"), Gio.DBusCallFlags.NONE, 2000, None)
        return res.unpack()[0]
    except GLib.Error:
        return False


# What a call gets when it arrives just as the helper that answers it quits, which it does two
# seconds after its last caller left. The next call starts a new one.
LOST = ("org.freedesktop.DBus.Error.NoReply", "org.freedesktop.DBus.Error.UnknownMethod")


def _ext_call(method: str, args: GLib.Variant | None, reply: str | None, timeout=5000, tries=5):
    bus = _bus()
    if not bus:
        return None
    for left in reversed(range(tries)):
        try:
            res = bus.call_sync("org.gnome.Shell.Extensions", "/org/gnome/Shell/Extensions",
                                "org.gnome.Shell.Extensions", method, args,
                                GLib.VariantType(reply) if reply else None, Gio.DBusCallFlags.NONE,
                                timeout, None)
            return res.unpack() if res else None
        except GLib.Error as e:
            if not left or Gio.DBusError.get_remote_error(e) not in LOST:
                return None
            time.sleep(0.1)


def extension_info(uuid: str) -> dict | None:
    """The running shell's view of an extension: state, error, version … (None if no shell)."""
    if not running():
        return None
    res = _ext_call("GetExtensionInfo", GLib.Variant("(s)", (uuid,)), "(a{sv})")
    if res is None:
        return None
    info = dict(res[0])
    if not info:
        return {"state": "not installed"}
    state = int(info.get("state", 0))
    info["state_name"] = STATES.get(state, str(state))
    return info


def install_remote(uuid: str) -> str | None:
    """Ask the shell to install from extensions.gnome.org (shows a dialog, loads at once)."""
    res = _ext_call("InstallRemoteExtension", GLib.Variant("(s)", (uuid,)), "(s)", timeout=120000, tries=1)
    return res[0] if res else None


def list_extensions() -> dict[str, dict] | None:
    """{uuid: info} for every extension the running shell knows (None if no shell).

    The shell learns about extensions at login: one installed later isn't listed
    until the next login, which is how "starts after you log out" is told apart."""
    if not running():
        return None
    res = _ext_call("ListExtensions", None, "(a{sa{sv}})")
    if res is None:
        return None
    out = {}
    for uuid, info in res[0].items():
        info = dict(info)
        state = int(info.get("state", 0))
        info["state_name"] = STATES.get(state, str(state))
        out[uuid] = info
    return out


def extension_errors(uuid: str) -> list[str]:
    res = _ext_call("GetExtensionErrors", GLib.Variant("(s)", (uuid,)), "(as)")
    return list(res[0]) if res else []


def pid() -> int | None:
    """The running shell's process id: a different one later means the shell restarted."""
    bus = _bus()
    if not bus or not running():
        return None
    try:
        res = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                            "GetConnectionUnixProcessID", GLib.Variant("(s)", ("org.gnome.Shell",)),
                            GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 2000, None)
        return int(res.unpack()[0])
    except GLib.Error:
        return None
