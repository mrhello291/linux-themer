"""Modules that place plain files: fontconfig snippets, environment.d, and home/.

    fontconfig/*.conf   → ~/.config/fontconfig/conf.d/60-themer-<name>.conf
    env/*.conf          → ~/.config/environment.d/60-themer-<name>.conf
    [env] KEY = "value" → a managed block in ~/.config/environment.d/60-themer-<profile>.conf
    home/**             → the same path under $HOME (an app's config is better in apps/<name>/config/)
"""
from __future__ import annotations

from themer.core.errors import ManifestError
from themer.manifest.toggles import Switch
from themer.modules.base import Item, Module
from themer.modules.common import file_summary, tag
from themer.ops.block import BlockOp
from themer.ops.link import LinkOp


def file_items(profile, module: str, subdir: str, pattern: str, fallback: str, title=None) -> list[Item]:
    """One item per file under subdir: "<module>/<relative path>", described by its top comment."""
    return [Item(f"{module}/{rel}", title(rel) if title else rel, file_summary(src) or fallback,
                 f"{subdir}/{rel}", (Switch("file", f"{subdir}/{rel}"),))
            for rel, src in profile.files(subdir, pattern).items()]


class Fontconfig(Module):
    name = "fontconfig"
    title = "Font rendering"
    summary = "Fontconfig rules: fallbacks, hinting, substitutions"
    triggers = ("fontconfig",)

    def items(self, profile, paths):
        return file_items(profile, self.name, "fontconfig", "*.conf", "Fontconfig rules")

    def plan(self, pc):
        d = pc.paths.config_home / "fontconfig" / "conf.d"
        return [tag([LinkOp(src, d / f"60-themer-{rel.replace('/', '-')}", effects=("fonts",))],
                    f"fontconfig/{rel}")[0]
                for rel, src in pc.profile.files("fontconfig", "*.conf").items()]


class Env(Module):
    name = "env"
    title = "Environment"
    summary = "Environment variables for your session (take effect at the next login)"
    triggers = ("env",)

    def items(self, profile, paths):
        out = file_items(profile, self.name, "env", "*.conf", "Session environment variables")
        inline = profile.section("env")
        if inline:
            out.append(Item("env/variables", "Variables in theme.toml",
                            ", ".join(f"{k}={v}" for k, v in inline.items()), "[env] in theme.toml",
                            (Switch("key", "env"),)))
        return out

    def plan(self, pc):
        d = pc.paths.config_home / "environment.d"
        ops = [tag([LinkOp(src, d / f"60-themer-{rel.replace('/', '-')}", effects=("env",))], f"env/{rel}")[0]
               for rel, src in pc.profile.files("env", "*.conf").items()]
        inline = pc.profile.section("env")
        if inline:
            for k in inline:
                if not k.replace("_", "").isalnum():
                    raise ManifestError(f"[env] {k!r} isn't a valid variable name")
            body = "".join(f"{k}={v}\n" for k, v in inline.items())
            ops += tag([BlockOp(d / f"60-themer-{pc.profile.id}.conf", pc.profile.id, body, effects=("env",))],
                       "env/variables")
        return ops


class Home(Module):
    name = "home"
    title = "Home files"
    summary = "Files linked to the same place in your home folder (an app's own go in apps/<name>/)"
    triggers = ("home",)

    def items(self, profile, paths):
        return file_items(profile, self.name, "home", "*", "Linked into your home folder",
                          title=lambda rel: "~/" + rel)

    def plan(self, pc):
        return [tag([LinkOp(src, pc.paths.home / rel)], f"home/{rel}")[0]
                for rel, src in pc.profile.files("home").items()]
