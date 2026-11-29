"""End-to-end through planner + executor with a fake HOME and in-memory dconf."""
import io
import json
import os
import tempfile
import textwrap
import unittest
from pathlib import Path

from themer.core.console import Console
from themer.core.paths import Paths
from themer.engine import planner
from themer.engine.executor import Executor
from themer.manifest import loader
from themer.modules.base import PlanContext
from themer.ops.base import Context
from themer.platform.dconf import MemoryDconf
from themer.platform.placeholders import Resolver
from themer.sources.resolve import Pins
from themer.sources.store import Store
from themer.state.backups import Backups
from themer.state.journal import Journal
from themer.state.ledger import Ledger
from tests.unit.helpers import snapshot

ENABLED = "/org/gnome/shell/enabled-extensions"
DISABLED = "/org/gnome/shell/disabled-extensions"


def write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text))


def make_profiles(root: Path):
    a = root / "alpha"
    write(a / "theme.toml", """
        [theme]
        name = "Alpha"
        [icons]
        theme = "Alpha-Icons"
        [[icons.pack]]
        name = "Alpha-Pack"
        source = "local:packs/alpha-pack"
        steps = [ { copy = ".", to = "." },
                  { replace = ["#ff0000", "#00ff00"], in = "scalable/apps/*.svg" },
                  { index = { Name = "Alpha-Pack" } } ]
        [[extension]]
        uuid = "hello@alpha"
        [conflicts]
        disable-extensions = ["ubuntu-dock@ubuntu.com"]
        [settings]
        "/org/gnome/desktop/interface/color-scheme" = "'prefer-dark'"
        [dconf.dict."/org/gnome/shell/extensions/blur-my-shell/pipelines"]
        pipeline_alpha = "{'name': <'Alpha'>, 'effects': <@av []>}"
        [env]
        QT_QPA_PLATFORM = "xcb;wayland"
        [desktop-entries]
        fix-icons = false
        [flatpak]
        enable = true
    """)
    write(a / "shell" / "Alpha" / "gnome-shell" / "gnome-shell.css", "stage { color: red; }\n")
    write(a / "gtk-4.0" / "gtk.css", "window { color: red; }\n")
    write(a / "gtk-4.0" / "settings.ini", "[Settings]\ngtk-hint-font-metrics=1\n")
    write(a / "gtk-3.0" / "gtk.css", "button { color: red; }\n")
    write(a / "gtk-3.0" / "settings.ini", "[Settings]\ngtk-theme-name=Adwaita-dark\n")
    write(a / "extensions" / "hello@alpha" / "metadata.json",
          json.dumps({"uuid": "hello@alpha", "name": "Hello", "shell-version": ["50"]}))
    write(a / "extensions" / "hello@alpha" / "extension.js", "export default class {}\n")
    write(a / "extensions.d" / "hello.ini", "[org/gnome/shell/extensions/hello]\ngreeting='hi'\n")
    write(a / "dconf" / "main.ini", "[org/gnome/desktop/wm/preferences]\nbutton-layout='close:'\n")
    write(a / "icons" / "overrides" / "scalable" / "apps" / "myapp.svg", "<svg/>")
    write(a / "icons" / "aliases.txt", "otherapp  red\n")
    write(a / "packs" / "alpha-pack" / "index.theme",
          "[Icon Theme]\nName=x\nDirectories=scalable/apps\n\n[scalable/apps]\nSize=48\nType=Scalable\nContext=Applications\n")
    write(a / "packs" / "alpha-pack" / "scalable" / "apps" / "red.svg", "<svg fill='#ff0000'/>")
    write(a / "fontconfig" / "emoji.conf", "<fontconfig/>\n")
    write(a / "home" / ".config" / "someapp" / "theme.conf", "dark=1\n")

    b = root / "beta"
    write(b / "theme.toml", """
        [theme]
        name = "Beta"
        [settings]
        "/org/gnome/desktop/interface/color-scheme" = "'prefer-light'"
    """)
    write(b / "shell" / "Beta" / "gnome-shell" / "gnome-shell.css", "stage { color: blue; }\n")


class EngineTest(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp(prefix="themer-e2e-"))
        self.home = tmp / "home"
        self.home.mkdir()
        os.environ["THEMER_SANDBOX"] = "1"
        self.paths = Paths.from_env({"HOME": str(self.home)})
        self.profiles = tmp / "profiles"
        make_profiles(self.profiles)
        # the user's own things that must survive
        write(self.home / ".config" / "gtk-3.0" / "gtk.css", "/* mine */\nlabel {}\n")
        self.dconf = MemoryDconf(
            values={ENABLED: "['mine@user']",
                    "/org/gnome/desktop/interface/color-scheme": "'default'"},
            defaults={DISABLED: "@as []"})
        self.config = {"profile_paths": [str(self.profiles)], "modules": {}}
        self.ledger = Ledger(self.paths.ledger)

    def run_apply(self, ref):
        profile = loader.load(ref, self.paths, self.config)
        pc = PlanContext(profile=profile, paths=self.paths, dconf=self.dconf,
                         console=Console(stream=io.StringIO()), config=self.config, ledger=self.ledger,
                         store=Store(self.paths), resolver=Resolver(self.dconf), shell_major="50",
                         facts={"pins": Pins({})})
        ops = planner.plan(pc)
        return self.executor().apply(ops, profile.info()), ops

    def executor(self):
        ctx = Context(paths=self.paths, dconf=self.dconf, console=Console(stream=io.StringIO()),
                      backups=Backups(self.paths.backups), assume_yes=True, effects=False)
        return Executor(ctx, self.ledger, Journal(self.paths.journal))

    def test_full_cycle(self):
        before_files = snapshot(self.home)
        before_dconf = dict(self.dconf.values)

        res, ops = self.run_apply("alpha")
        self.assertTrue(res.ok, res.failed)
        h = self.home
        # shell theme: ~/.themes/Alpha/gnome-shell/gnome-shell.css resolves into the profile
        self.assertEqual((h / ".themes/Alpha/gnome-shell/gnome-shell.css").read_text(), "stage { color: red; }\n")
        # gtk4 linked (no user file), gtk3 inlined into the user's own file
        self.assertTrue((h / ".config/gtk-4.0/gtk.css").is_symlink())
        g3 = (h / ".config/gtk-3.0/gtk.css").read_text()
        self.assertIn("button { color: red; }", g3)
        self.assertIn("/* mine */", g3)
        self.assertIn("gtk-hint-font-metrics=1", (h / ".config/gtk-4.0/settings.ini").read_text())
        # extension linked and enabled; user's own extension kept; conflict disabled
        self.assertTrue((self.paths.extensions / "hello@alpha" / "metadata.json").exists())
        self.assertIn("'mine@user'", self.dconf.read(ENABLED))
        self.assertIn("'hello@alpha'", self.dconf.read(ENABLED))
        self.assertIn("ubuntu-dock@ubuntu.com", self.dconf.read(DISABLED))
        self.assertEqual(self.dconf.read("/org/gnome/shell/extensions/hello/greeting"), "'hi'")
        self.assertIn("pipeline_alpha", self.dconf.read("/org/gnome/shell/extensions/blur-my-shell/pipelines"))
        # icons: pack built with steps, its icons linked into the combined theme, aliases resolved
        pack = h / ".local/share/icons/Alpha-Pack"
        self.assertIn("#00ff00", (pack / "scalable/apps/red.svg").read_text())
        combined = h / ".local/share/icons/Alpha-Icons"
        idx = (combined / "index.theme").read_text()
        self.assertIn("Inherits=Adwaita,hicolor", idx)
        self.assertIn("[Alpha-Pack/scalable/apps]", idx)
        self.assertTrue((combined / "Alpha-Pack/scalable/apps/red.svg").is_symlink())
        self.assertTrue((combined / "scalable/apps/myapp.svg").exists())
        self.assertTrue((combined / "scalable/apps/otherapp.svg").exists())
        self.assertEqual(self.dconf.read("/org/gnome/desktop/interface/icon-theme"), "'Alpha-Icons'")
        # files
        self.assertIn("QT_QPA_PLATFORM=xcb;wayland", (h / ".config/environment.d/60-themer-alpha.conf").read_text())
        self.assertTrue((h / ".config/fontconfig/conf.d/60-themer-emoji.conf").is_symlink())
        self.assertEqual((h / ".config/someapp/theme.conf").read_text(), "dark=1\n")
        self.assertIn("xdg-config/gtk-4.0:ro", (h / ".local/share/flatpak/overrides/global").read_text())

        # re-apply: nothing changes
        res2, _ = self.run_apply("alpha")
        self.assertEqual((res2.applied, res2.updated, res2.undone), (0, 0, 0))
        self.assertEqual(res2.kept, len(ops))

        # the user changes a value: it's released and survives the next apply
        self.dconf.write("/org/gnome/desktop/wm/preferences/button-layout", "'appmenu:close'")
        res3, _ = self.run_apply("alpha")
        self.assertEqual(len(res3.released), 1)
        self.assertEqual(len(res3.skipped), 1)
        self.assertEqual(self.dconf.read("/org/gnome/desktop/wm/preferences/button-layout"), "'appmenu:close'")

        # switch to beta: alpha's things go, beta's arrive, originals are still the baseline
        res4, _ = self.run_apply("beta")
        self.assertTrue(res4.ok, res4.failed)
        self.assertFalse((h / ".themes/Alpha").exists())
        self.assertEqual((h / ".themes/Beta/gnome-shell/gnome-shell.css").read_text(), "stage { color: blue; }\n")
        self.assertEqual(self.dconf.read("/org/gnome/desktop/interface/color-scheme"), "'prefer-light'")
        self.assertEqual((h / ".config/gtk-3.0/gtk.css").read_text(), "/* mine */\nlabel {}\n")

        # remove: everything back as it was (the user's own change stays theirs)
        res5 = self.executor().remove_all()
        self.assertTrue(res5.ok, res5.failed)
        after = dict(self.dconf.values)
        self.assertEqual(after.pop("/org/gnome/desktop/wm/preferences/button-layout"), "'appmenu:close'")
        self.assertEqual(after, before_dconf)
        self.assertEqual(snapshot(self.home), {**before_files, **{
            k: v for k, v in snapshot(self.home).items() if k.startswith(".local/share/themer/store")
            or k.startswith(".local/state") or k == ".local/share/themer" or k == ".local/share"
            or k == ".local" or k.startswith(".cache")}})

    def test_remove_works_after_profile_folder_is_deleted(self):
        before = snapshot(self.home)
        res, _ = self.run_apply("beta")
        self.assertTrue(res.ok)
        import shutil
        shutil.rmtree(self.profiles / "beta")
        self.assertTrue(self.executor().remove_all().ok)
        self.assertFalse((self.home / ".themes").exists())
        self.assertEqual({k: v for k, v in snapshot(self.home).items() if not k.startswith(".local")},
                         {k: v for k, v in before.items() if not k.startswith(".local")})


    def test_launcher_icons_and_cursor_pack_stay_put_on_reapply(self):
        g = self.profiles / "gamma"
        write(g / "theme.toml", """
            [theme]
            name = "Gamma"
            [icons]
            theme = "Gamma-Icons"
            cursor = "Cursy"
            [[icons.pack]]
            name = "Gamma-Pack"
            source = "local:packs/gamma"
            [[icons.pack]]
            name = "Cursy"
            source = "local:packs/cursy"
            [desktop-entries]
            fix-icons = true
        """)
        write(g / "packs" / "gamma" / "index.theme", "[Icon Theme]\nName=x\nDirectories=scalable/apps\n\n[scalable/apps]\nSize=48\nType=Scalable\nContext=Applications\n")
        write(g / "packs" / "gamma" / "scalable" / "apps" / "redapp.svg", "<svg/>")
        write(g / "packs" / "cursy" / "index.theme", "[Icon Theme]\nName=Cursy\n")
        write(g / "packs" / "cursy" / "cursors" / "left_ptr", "x")
        own = self.paths.applications / "redapp.desktop"
        write(own, "[Desktop Entry]\nName=Red\nExec=redapp\nIcon=/opt/red/red.png\nType=Application\n")

        res, ops = self.run_apply("gamma")
        self.assertTrue(res.ok, res.failed)
        self.assertIn("Icon=redapp", own.read_text())
        # the cursor's files go with the cursor, and the icon theme doesn't inherit a cursor theme
        tags = {op.id: op.item_key for op in ops}
        self.assertEqual(tags[f"link:{self.paths.icons / 'Cursy'}"], "icons/cursor/Cursy")
        idx = (self.home / ".local/share/icons/Gamma-Icons/index.theme").read_text()
        self.assertIn("Inherits=Adwaita,hicolor", idx)
        self.assertNotIn("Cursy", idx)

        # applying again must neither undo the launcher change nor redo it
        res, ops = self.run_apply("gamma")
        self.assertTrue(res.ok, res.failed)
        self.assertEqual((res.applied, res.undone), (0, 0))
        self.assertIn("Icon=redapp", own.read_text())

        self.executor().remove_all()
        self.assertIn("Icon=/opt/red/red.png", own.read_text())


if __name__ == "__main__":
    unittest.main()
