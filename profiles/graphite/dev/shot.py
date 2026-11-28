#!/usr/bin/env python3
"""Take a full-screen screenshot through xdg-desktop-portal.

Usage: dev/shot.py OUT.png [delay_seconds]

The first time, GNOME asks whether to allow screenshots from the terminal.
Allow it once and later calls are silent.
"""
import shutil
import sys
import time
from urllib.parse import unquote, urlparse

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

out = sys.argv[1]
delay = float(sys.argv[2]) if len(sys.argv) > 2 else 0
time.sleep(delay)

bus = Gio.bus_get_sync(Gio.BusType.SESSION)
token = "pcshot%d" % int(time.time() * 1000)
sender = bus.get_unique_name()[1:].replace(".", "_")
handle = "/org/freedesktop/portal/desktop/request/%s/%s" % (sender, token)
loop = GLib.MainLoop()
result = {}


def on_response(conn, sender_name, path, iface, signal, params):
    code, res = params.unpack()
    result["code"] = code
    result["uri"] = res.get("uri")
    loop.quit()


bus.signal_subscribe(
    "org.freedesktop.portal.Desktop", "org.freedesktop.portal.Request", "Response",
    handle, None, Gio.DBusSignalFlags.NO_MATCH_RULE, on_response)
bus.call_sync(
    "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
    "org.freedesktop.portal.Screenshot", "Screenshot",
    GLib.Variant("(sa{sv})", ("", {"handle_token": GLib.Variant("s", token),
                                   "interactive": GLib.Variant("b", False)})),
    None, Gio.DBusCallFlags.NONE, -1, None)
GLib.timeout_add_seconds(60, loop.quit)
loop.run()

if result.get("code") != 0 or not result.get("uri"):
    sys.exit("screenshot failed: %r" % result)
src = unquote(urlparse(result["uri"]).path)
shutil.move(src, out)
print(out)
