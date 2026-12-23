"""The Fonts area: one font per role as picks, text size, smoothing, "every app", fallbacks in
order, the font files (and who uses them), the profile's own rules, and the old names.

Whether a font is installed is asked of fontconfig; tests that depend on it say so with
mocks, and one runs the generated rules through the real fc-match in a temporary home."""
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from themer.core.errors import ManifestError
from themer.engine.executor import Executor
from themer.inspect import view
from themer.manifest import overlay
from themer.modules import BY_NAME, fonts
from themer.state.journal import Journal
from themer.ui import render
from themer.ui.state import ITEMS, State
from tests.unit.test_engine import write
from tests.unit.test_inspect import Base

AREA = BY_NAME["fonts"]
I = "/org/gnome/desktop/interface/"
WM = "/org/gnome/desktop/wm/preferences/"
FONTS = """
[fonts]
interface = "Mona Sans 10.5"
document = "interface"
monospace = ["JetBrains Mono 10.5", "Fira Code 10"]
titlebar = "Mona Sans Semi-Bold 10.5"
smoothing = "grayscale"
fallbacks = ["Noto Color Emoji", "Symbols Nerd Font"]
"""


class FontsBase(Base):
    def setUp(self):
        super().setUp()
        self.alpha = self.profiles / "alpha"
        installed = mock.patch.object(fonts, "has_font", lambda fam: True)
        installed.start()
        self.addCleanup(installed.stop)
        self.conf = self.paths.config_home / "fontconfig" / "conf.d"

    def profile(self, body: str = FONTS):
        toml = self.alpha / "theme.toml"
        toml.write_text(toml.read_text() + body)

    def choose(self, **picks):
        self.overlay_file.parent.mkdir(parents=True, exist_ok=True)
        overlay.update(self.overlay_file, chosen={f"fonts/{k}": v for k, v in picks.items()})

    def remove(self):
        Executor(self.app.ctx(), self.ledger, Journal(self.paths.journal)).remove_all()

    def items(self):
        return {i.key: i for i in view.build(self.app, self.full()).area("fonts").items}


class RolesTest(FontsBase):
    def test_each_role_is_a_pick_with_the_profiles_fonts(self):
        self.profile()
        p = self.full()
        self.assertEqual(fonts.options(p, "monospace"), ["JetBrains Mono 10.5", "Fira Code 10", "yours"])
        self.assertEqual(fonts.options(p, "document"), ["interface", "yours"])
        self.assertEqual(fonts.options(p, "titlebar"), ["Mona Sans Semi-Bold 10.5", "interface", "yours"])
        self.apply()
        self.assertEqual(self.dconf.read(I + "font-name"), "'Mona Sans 10.5'")
        self.assertEqual(self.dconf.read(I + "document-font-name"), "'Mona Sans 10.5'")
        self.assertEqual(self.dconf.read(I + "monospace-font-name"), "'JetBrains Mono 10.5'")
        self.assertEqual(self.dconf.read(WM + "titlebar-font"), "'Mona Sans Semi-Bold 10.5'")
        self.assertEqual(self.dconf.read(WM + "titlebar-uses-system-font"), "false")
        items = self.items()
        self.assertEqual(items["fonts/monospace/JetBrains Mono 10.5"].state, "in use")
        self.assertEqual(items["fonts/document/interface"].summary, "Mona Sans 10.5")
        self.assertEqual(items["fonts/monospace/Fira Code 10"].state, "")

    def test_picks_change_one_role_each(self):
        self.profile()
        self.dconf.write(I + "font-name", "'Mine 11'")
        self.choose(monospace="Fira Code 10", interface="yours", titlebar="interface")
        self.apply()
        self.assertEqual(self.dconf.read(I + "monospace-font-name"), "'Fira Code 10'")
        self.assertEqual(self.dconf.read(I + "font-name"), "'Mine 11'")       # left as it was
        self.assertIsNone(self.dconf.read(I + "document-font-name"))           # follows an interface left alone
        self.assertEqual(self.dconf.read(WM + "titlebar-uses-system-font"), "true")
        self.assertIsNone(self.dconf.read(WM + "titlebar-font"))
        self.remove()
        self.assertIsNone(self.dconf.read(WM + "titlebar-uses-system-font"))

    def test_the_old_pick_is_in_use_until_the_next_apply(self):
        self.profile()
        self.apply()
        self.choose(titlebar="interface")
        items = self.items()
        self.assertEqual(items["fonts/titlebar/Mona Sans Semi-Bold 10.5"].state, "in use until the next apply")
        self.assertEqual(items["fonts/titlebar/interface"].state, "out of date")

    def test_a_font_offered_for_a_role_comes_at_the_roles_size(self):
        self.profile('[fonts]\nmonospace = "JetBrains Mono 10.5"\n[[font]]\nfamily = "Iosevka"\n'
                     'source = "local:fonts/iosevka"\nroles = ["monospace"]\n')
        self.assertEqual(fonts.options(self.full(), "monospace"), ["JetBrains Mono 10.5", "Iosevka 10.5", "yours"])

    def test_family_of_a_description(self):
        self.assertEqual(fonts.family_of("Mona Sans Semi-Bold Italic 10.5"), "Mona Sans")
        self.assertEqual(fonts.family_of("JetBrains Mono 10.5"), "JetBrains Mono")
        self.assertEqual(fonts.family_of("Black"), "Black")


class SizeAndSmoothingTest(FontsBase):
    def test_size_is_left_alone_unless_the_profile_or_you_say(self):
        self.profile()
        self.apply()
        self.assertIsNone(self.dconf.read(I + "text-scaling-factor"))
        self.choose(size="1.25")
        self.apply()
        self.assertEqual(self.dconf.read(I + "text-scaling-factor"), "1.25")

    def test_smoothing_sets_font_rendering_manual(self):
        self.profile()
        self.apply()
        self.assertEqual(self.dconf.read(I + "font-rendering"), "'manual'")
        self.assertEqual(self.dconf.read(I + "font-antialiasing"), "'grayscale'")
        self.assertEqual(self.dconf.read(I + "font-hinting"), "'slight'")
        self.choose(smoothing="automatic")
        self.apply()
        self.assertEqual(self.dconf.read(I + "font-rendering"), "'automatic'")
        self.assertIsNone(self.dconf.read(I + "font-hinting"))

    def test_the_older_keys_are_read_as_the_matching_choice(self):
        self.profile('[fonts]\ninterface = "A 10"\nhinting = "slight"\nantialiasing = "rgba"\n')
        self.assertEqual(fonts.smoothing_pick(self.full()), "subpixel")
        self.alpha.joinpath("theme.toml").write_text(
            self.alpha.joinpath("theme.toml").read_text().replace('"slight"', '"full"'))
        p = self.full()
        self.assertEqual(fonts.smoothing_pick(p), "profile")
        self.assertEqual(fonts.smoothing_keys(p.section("fonts"), "profile"),
                         {"font-rendering": "manual", "font-antialiasing": "rgba", "font-hinting": "full"})

    def test_an_unknown_smoothing(self):
        self.profile('[fonts]\nsmoothing = "crisp"\n')
        with self.assertRaisesRegex(ManifestError, "one of grayscale, subpixel, automatic"):
            AREA.items(self.full(), self.paths)


class EveryAppAndFallbacksTest(FontsBase):
    def test_the_rules(self):
        self.profile()
        self.apply()
        every = (self.conf / "61-themer-fonts.conf").read_text()
        self.assertIn("<family>sans-serif</family>\n    <prefer><family>Mona Sans</family></prefer>", every)
        self.assertIn("<family>system-ui</family>", every)
        self.assertIn("<family>monospace</family>\n    <prefer><family>JetBrains Mono</family></prefer>", every)
        first = self.conf / "62-themer-fallback-01-NotoColorEmoji.conf"
        second = self.conf / "62-themer-fallback-02-SymbolsNerdFont.conf"
        text = first.read_text()
        self.assertIn("<family>monospace</family>\n    <prefer><family>Noto Color Emoji</family></prefer>", text)
        self.assertIn("<family>serif</family>\n    <default><family>Noto Color Emoji</family></default>", text)
        self.assertTrue(second.exists())
        self.assertEqual(self.items()["fonts/every-app"].summary, "sans-serif → Mona Sans · monospace → JetBrains Mono")
        # your order, and one switched off
        overlay.update(self.overlay_file, order={"fonts": ["Symbols Nerd Font"]})
        self.apply()
        self.assertTrue((self.conf / "62-themer-fallback-01-SymbolsNerdFont.conf").exists())
        self.assertFalse(second.exists())
        self.disable("fonts/every-app", "fonts/fallback/Noto Color Emoji")
        self.apply()
        self.assertFalse((self.conf / "61-themer-fonts.conf").exists())
        self.assertEqual(sorted(p.name for p in self.conf.glob("62-*")), ["62-themer-fallback-01-SymbolsNerdFont.conf"])
        self.remove()
        # the folders the first rule file made go with the last one out
        self.assertFalse((self.paths.config_home / "fontconfig").exists())

    def test_a_missing_font_is_said(self):
        self.profile()
        with mock.patch.object(fonts, "has_font", lambda fam: fam != "Fira Code"), \
                mock.patch.object(fonts, "matched", lambda fam: "DejaVu Sans Mono"):
            self.choose(monospace="Fira Code 10")
            notes = self.items()["fonts/monospace/Fira Code 10"].notes
        self.assertEqual(notes, ["! Fira Code isn't installed: fontconfig gives DejaVu Sans Mono instead"])

    @unittest.skipUnless(shutil.which("fc-match"), "needs fontconfig")
    def test_real_fontconfig_follows_the_rules(self):
        def fc(*args):
            env = {**os.environ, "HOME": str(self.home), "XDG_CONFIG_HOME": str(self.paths.config_home),
                   "XDG_CACHE_HOME": str(self.home / ".cache")}
            return subprocess.run(["fc-match", *args, "family"], capture_output=True, text=True,
                                  env=env).stdout.split(",")[0].strip()

        have = {f.split(",")[0] for f in subprocess.run(["fc-list", ":", "family"], capture_output=True,
                                                         text=True).stdout.splitlines()}
        serif = next((f for f in ("DejaVu Serif", "Noto Serif", "Liberation Serif") if f in have), None)
        if not serif:
            self.skipTest("no serif font to stand in")
        self.profile(f'[fonts]\ninterface = "{serif} 10"\nmonospace = "{serif} 10"\n')
        self.assertNotEqual(fc("monospace"), serif)
        self.apply()
        self.assertEqual(fc("monospace"), serif)
        if "Noto Color Emoji" in have:
            # right after the profile's font: before the system's fonts that draw emoji too
            self.profile('fallbacks = ["Noto Color Emoji"]\n')
            self.apply()
            # (DejaVu Sans draws 😀 in black and white, and won while the fallback came last)
            self.assertEqual(fc("sans-serif:charset=1f600"), "Noto Color Emoji")
            self.assertEqual(fc("sans-serif"), serif)             # and not for the text


class FilesAndRulesTest(FontsBase):
    def font_links(self) -> dict[str, int]:
        """{link: its inode}: a link made again has another one."""
        return {str(p.relative_to(self.paths.fonts)): p.lstat().st_ino
                for p in self.paths.fonts.rglob("*") if p.is_symlink()}

    def two_profiles(self, first: str, second: str) -> None:
        """alpha and beta, each with Mona Sans from a download of its own choosing."""
        for name, release in (("alpha", first), ("beta", second)):
            toml = self.profiles / name / "theme.toml"
            toml.write_text(toml.read_text() + '\n[[font]]\nfamily = "Mona Sans"\n'
                            f'source = "https://example.org/{release}.zip"\n')
        real = fonts.resolve.unpack

        def unpack(store, kind, name, source, **kw):
            if not source.startswith("https://example.org/"):
                return real(store, kind, name, source, **kw)
            raw = self.profiles.parent / source.rsplit("/", 1)[-1]
            write(raw / "MonaSans.ttf", source)
            return raw, source
        patch = mock.patch.object(fonts.resolve, "unpack", unpack)
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_same_font_in_two_profiles_stays_where_it_is(self):
        """Any change in the fonts folder makes open apps reload their fonts; a terminal can crash on it."""
        self.two_profiles("Mona-1", "Mona-1")
        self.apply("alpha")
        links, folder = self.font_links(), self.paths.fonts.stat().st_mtime_ns
        self.assertEqual(len(links), 1)
        self.assertNotIn("alpha", next(iter(links)), "named after the font, not the profile")
        self.apply("beta")
        self.assertEqual(self.font_links(), links, "not even made again")
        self.assertEqual(self.paths.fonts.stat().st_mtime_ns, folder)

    def test_a_link_from_before_keeps_its_place(self):
        """themer used to put fonts in themer-<profile>/: moving them would be a change for nothing."""
        self.two_profiles("Mona-1", "Mona-1")
        self.apply("alpha")
        [entry] = [e for e in self.ledger.ordered() if e.get("module") == "fonts" and e["kind"] == "link"
                   and str(self.paths.fonts) in e["spec"]["dest"]]
        old = self.paths.fonts / "themer-alpha" / "MonaSans"
        old.parent.mkdir(parents=True)
        Path(entry["spec"]["dest"]).rename(old)
        self.ledger.drop(entry["id"])
        entry["spec"]["dest"], entry["id"] = str(old), f"link:{old}"
        self.ledger.put(entry)
        links = self.font_links()
        self.apply("beta")
        self.assertEqual(self.font_links(), links)

    def test_another_version_gets_a_link_of_its_own(self):
        """The running shell still draws with the old file: its name can't lead to the new one."""
        self.two_profiles("Mona-1", "Mona-2")
        self.apply("alpha")
        [old] = self.font_links()
        self.apply("beta")
        [new] = self.font_links()
        self.assertNotEqual(old, new)

    def test_font_files_say_who_uses_them(self):
        self.profile(FONTS + '[[font]]\nfamily = "Mona Sans"\nsource = "local:f"\n'
                             '[[font]]\nfamily = "Unused"\nsource = "local:g"\n')
        with mock.patch.object(fonts.Fonts, "_files", lambda self, pc: []):
            items = self.items()
        self.assertEqual(items["fonts/Mona Sans"].summary, "used by interface, documents, window titles")
        self.assertEqual(items["fonts/Unused"].summary, "used by nothing")
        self.assertEqual(items["fonts/Mona Sans"].group, "files")

    def test_rules_keep_their_place_and_old_names(self):
        self.apply()
        self.assertTrue((self.conf / "60-themer-emoji.conf").is_symlink())
        self.assertEqual(self.items()["fonts/rules/emoji.conf"].state, "applied")
        self.disable("fontconfig/emoji.conf")
        self.assertEqual(self.full().disabled, ("fonts/rules/emoji.conf",))
        self.disable("fontconfig")
        self.assertEqual(self.full().disabled, ("fonts/rules",))
        self.assertEqual(self.items()["fonts/rules/emoji.conf"].state, "off, still applied")
        self.apply()
        self.assertFalse((self.conf / "60-themer-emoji.conf").exists())

    def test_old_font_choices_off_means_leave_mine(self):
        self.profile()
        self.disable("fonts/choices")
        p = self.full()
        self.assertEqual(p.disabled, ())
        self.assertEqual({r: fonts.picked(p, r) for r in fonts.roles(p)},
                         {r: "yours" for r in ("interface", "document", "monospace", "titlebar")})
        self.assertEqual((fonts.size_pick(p), fonts.smoothing_pick(p)), ("yours", "yours"))

    def test_modules_fontconfig_is_refused_with_the_way_out(self):
        toml = self.alpha / "theme.toml"
        toml.write_text(toml.read_text() + "[modules]\nfontconfig = false\n")
        with self.assertRaisesRegex(ManifestError, "part of Fonts now"):
            self.full()


class UiTest(FontsBase):
    def test_fallbacks_move_and_save_by_name(self):
        self.profile()
        st = State.new(view.build(self.app, self.full()))
        st.area_index = next(n for n, a in enumerate(st.areas) if a.name == "fonts")
        st.focus = ITEMS
        st.item_index = [i.key for i in st.items].index("fonts/fallback/Symbols Nerd Font")
        st.key("[")
        self.assertEqual(st.wanted_order, {"fonts": ["Symbols Nerd Font", "Noto Color Emoji"]})
        self.assertEqual([i.key for i in st.items if i.group == "fallbacks"],
                         ["fonts/fallback/Symbols Nerd Font", "fonts/fallback/Noto Color Emoji"])

    def test_a_role_counts_once_in_the_sidebar(self):
        self.profile()
        area = view.build(self.app, self.full()).area("fonts")
        # 4 roles, size, smoothing, every app, 2 fallbacks, 1 rule
        self.assertEqual(render.area_tag(State.new(view.build(self.app, self.full())), area), "10")
