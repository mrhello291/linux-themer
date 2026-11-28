"""Modules that place plain files: fontconfig snippets, environment.d, and home/.

    fontconfig/*.conf   → ~/.config/fontconfig/conf.d/60-themer-<name>.conf
    env/*.conf          → ~/.config/environment.d/60-themer-<name>.conf
    [env] KEY = "value" → a managed block in ~/.config/environment.d/60-themer-<profile>.conf
    home/**             → the same path under $HOME (the route for any app's config)
"""
from __future__ import annotations

from themer.core.errors import ManifestError
from themer.modules.base import Module
from themer.ops.block import BlockOp
from themer.ops.link import LinkOp


class Fontconfig(Module):
    name = "fontconfig"
    triggers = ("fontconfig",)

    def plan(self, pc):
        d = pc.paths.config_home / "fontconfig" / "conf.d"
        return [LinkOp(src, d / f"60-themer-{rel.replace('/', '-')}", effects=("fonts",))
                for rel, src in pc.profile.files("fontconfig", "*.conf").items()]


class Env(Module):
    name = "env"
    triggers = ("env",)

    def plan(self, pc):
        d = pc.paths.config_home / "environment.d"
        ops = [LinkOp(src, d / f"60-themer-{rel.replace('/', '-')}", effects=("env",))
               for rel, src in pc.profile.files("env", "*.conf").items()]
        inline = pc.profile.section("env")
        if inline:
            for k in inline:
                if not k.replace("_", "").isalnum():
                    raise ManifestError(f"[env] {k!r} isn't a valid variable name")
            body = "".join(f"{k}={v}\n" for k, v in inline.items())
            ops.append(BlockOp(d / f"60-themer-{pc.profile.id}.conf", pc.profile.id, body, effects=("env",)))
        return ops


class Home(Module):
    name = "home"
    triggers = ("home",)

    def plan(self, pc):
        return [LinkOp(src, pc.paths.home / rel) for rel, src in pc.profile.files("home").items()]
