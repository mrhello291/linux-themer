"""Modules, in the order they plan. Order matters where one builds on another:
extensions before dconf (settings need the extension's schema installed),
shortcuts and widgets before dconf too (a key you chose there isn't set twice),
icons before launchers (which need to know the icon names), and scripts
last (they may use anything the others set up).

AREAS is the order `themer show` and `themer ui` list them in."""
from themer.modules.apps import Apps
from themer.modules.launchers import Launchers
from themer.modules.dconf import Dconf
from themer.modules.extensions import Extensions
from themer.modules.files import Env, Home
from themer.modules.fonts import Fonts
from themer.modules.icons import Icons
from themer.modules.requires import Requires
from themer.modules.scripts import Scripts
from themer.modules.shell import Shell
from themer.modules.shortcuts import Shortcuts
from themer.modules.sounds import Sounds
from themer.modules.wallpaper import Wallpapers
from themer.modules.widgets import Widgets

MODULES = [Extensions(), Shortcuts(), Widgets(), Shell(), Icons(), Fonts(), Dconf(), Env(), Home(),
           Launchers(), Wallpapers(), Sounds(), Apps(), Scripts(), Requires()]
BY_NAME = {m.name: m for m in MODULES}
AREAS = [BY_NAME[n] for n in ("extensions", "shortcuts", "widgets", "shell", "apps", "icons", "fonts",
                              "wallpaper", "sounds", "dconf", "env", "home", "launchers", "scripts",
                              "requires")]
