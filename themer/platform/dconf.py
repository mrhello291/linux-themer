"""dconf access behind a small interface, so tests can use an in-memory store.

Keys are full dconf paths: /org/gnome/desktop/interface/icon-theme.
Values are GVariant text, exactly as `dconf read` prints them. None = unset.
"""
from __future__ import annotations

from themer.core import proc


class DconfBackend:
    def read(self, key: str) -> str | None: ...
    def write(self, key: str, value: str) -> None: ...
    def reset(self, key: str) -> None: ...

    def default(self, key: str) -> str | None:
        """The schema default for an unset key, if a schema is known for it."""
        return None

    def effective(self, key: str) -> str | None:
        v = self.read(key)
        return v if v is not None else self.default(key)


def split(key: str) -> tuple[str, str]:
    path, _, name = key.rpartition("/")
    return path + "/", name


class DconfCLI(DconfBackend):
    """The real dconf (through the session bus in our environment)."""

    def __init__(self):
        self._schemas: set[str] | None = None

    def read(self, key):
        out = proc.output(["dconf", "read", key])
        return out or None

    def write(self, key, value):
        proc.run(["dconf", "write", key, value])

    def reset(self, key):
        proc.run(["dconf", "reset", key])

    def _schema_for(self, key: str) -> str | None:
        if self._schemas is None:
            res = proc.run(["gsettings", "list-schemas"], check=False)
            self._schemas = set(res.stdout.split()) if res.returncode == 0 else set()
        path, _ = split(key)
        schema = path.strip("/").replace("/", ".")
        return schema if schema in self._schemas else None

    def default(self, key):
        schema = self._schema_for(key)
        if not schema:
            return None
        _, name = split(key)
        res = proc.run(["gsettings", "get", schema, name], check=False)
        return res.stdout.strip() or None if res.returncode == 0 else None


class MemoryDconf(DconfBackend):
    """dconf in a dict, for tests. `defaults` plays the role of schemas."""

    def __init__(self, values: dict | None = None, defaults: dict | None = None):
        self.values = dict(values or {})
        self.defaults = dict(defaults or {})

    def read(self, key):
        return self.values.get(key)

    def write(self, key, value):
        self.values[key] = value

    def reset(self, key):
        self.values.pop(key, None)

    def default(self, key):
        return self.defaults.get(key)
