"""Modules, in the order they plan. Order matters where one builds on another:
extensions before dconf (settings need the extension's schema installed),
icons before desktop entries (which need to know the icon names)."""
from themer.modules.desktop import Desktop
from themer.modules.dconf import Dconf
from themer.modules.extensions import Extensions
from themer.modules.extras import Hooks, Wallpaper
from themer.modules.files import Env, Fontconfig, Home
from themer.modules.flatpak import Flatpak
from themer.modules.fonts import Fonts
from themer.modules.gtk import Gtk
from themer.modules.icons import Icons
from themer.modules.requires import Requires
from themer.modules.shell import Shell

MODULES = [Extensions(), Shell(), Gtk(), Icons(), Fonts(), Fontconfig(), Dconf(), Env(), Home(),
           Desktop(), Flatpak(), Wallpaper(), Hooks(), Requires()]
BY_NAME = {m.name: m for m in MODULES}
