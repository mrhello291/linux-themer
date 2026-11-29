"""Modules, in the order they plan. Order matters where one builds on another:
extensions before dconf (settings need the extension's schema installed),
icons before desktop entries (which need to know the icon names), and scripts
last (they may use anything the others set up).

AREAS is the order `themer show` and `themer ui` list them in."""
from themer.modules.apps import Apps
from themer.modules.desktop import Desktop
from themer.modules.dconf import Dconf
from themer.modules.extensions import Extensions
from themer.modules.extras import Wallpaper
from themer.modules.files import Env, Fontconfig, Home
from themer.modules.fonts import Fonts
from themer.modules.icons import Icons
from themer.modules.requires import Requires
from themer.modules.scripts import Scripts
from themer.modules.shell import Shell

MODULES = [Extensions(), Shell(), Icons(), Fonts(), Fontconfig(), Dconf(), Env(), Home(),
           Desktop(), Wallpaper(), Apps(), Scripts(), Requires()]
BY_NAME = {m.name: m for m in MODULES}
AREAS = [BY_NAME[n] for n in ("extensions", "shell", "apps", "icons", "fonts", "fontconfig", "dconf", "env",
                              "home", "desktop", "wallpaper", "scripts", "requires")]
