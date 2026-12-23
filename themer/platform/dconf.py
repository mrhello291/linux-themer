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

    def summary(self, key: str) -> str | None:
        """The schema's one-line summary of a key ("Color scheme"), if a schema is known for it."""
        return None

    def bindings(self, extensions: dict) -> list:
        """The keyboard shortcuts in use (platform/keybindings.py Binding): GNOME's, your own, and
        those of extensions, {uuid: (name, folder)}."""
        return []


def split(key: str) -> tuple[str, str]:
    path, _, name = key.rpartition("/")
    return path + "/", name


def extension_schema_dirs() -> list[str]:
    """schemas/ folders of installed shell extensions (theirs aren't in the global schema dir)."""
    import glob
    import os
    data = os.environ.get("XDG_DATA_HOME") or os.path.join(os.environ.get("HOME", ""), ".local/share")
    dirs = glob.glob(os.path.join(data, "gnome-shell/extensions/*/schemas"))
    dirs += glob.glob("/usr/share/gnome-shell/extensions/*/schemas")
    return [d for d in dirs if os.path.exists(os.path.join(d, "gschemas.compiled"))]


class DconfCLI(DconfBackend):
    """The real dconf (through the session bus in our environment)."""

    def read(self, key):
        out = proc.output(["dconf", "read", key])
        return out or None

    def write(self, key, value):
        proc.run(["dconf", "write", key, value])

    def reset(self, key):
        proc.run(["dconf", "reset", key])

    def default(self, key):
        """The schema's default (vendor overrides included), read from the schema itself.
        Not `gsettings get`: that returns the current value once the key is set."""
        schema_key = self._schema_key(key)
        return schema_key.get_default_value().print_(True) if schema_key else None

    def summary(self, key):
        schema_key = self._schema_key(key)
        return (schema_key.get_summary() or None) if schema_key else None

    def bindings(self, extensions):
        from themer.platform import keybindings
        return keybindings.used(extensions)

    def _schema_key(self, key):
        """The schema key for a dconf path (Gio.SettingsSchemaKey), or None. The schema
        id is guessed from the path, which is how non-relocatable schemas
        (org.gnome.shell, extension schemas …) are laid out."""
        from gi.repository import Gio
        path, name = split(key)
        schema_id = path.strip("/").replace("/", ".")
        sources = [Gio.SettingsSchemaSource.get_default()]
        for d in extension_schema_dirs():
            try:
                sources.append(Gio.SettingsSchemaSource.new_from_directory(d, None, False))
            except Exception:
                continue
        for src in sources:
            schema = src.lookup(schema_id, True) if src else None
            if schema and schema.get_path() == path and schema.has_key(name):
                return schema.get_key(name)
        return None


class MemoryDconf(DconfBackend):
    """dconf in a dict, for tests. `defaults` plays the role of schemas."""

    def __init__(self, values: dict | None = None, defaults: dict | None = None,
                 summaries: dict | None = None, bound: list | None = None):
        self.bound = list(bound or [])
        self.values = dict(values or {})
        self.defaults = dict(defaults or {})
        self.summaries = dict(summaries or {})

    def read(self, key):
        return self.values.get(key)

    def write(self, key, value):
        self.values[key] = value

    def reset(self, key):
        self.values.pop(key, None)

    def default(self, key):
        return self.defaults.get(key)

    def summary(self, key):
        return self.summaries.get(key)

    def bindings(self, extensions):
        return list(self.bound)


class Buffered(DconfBackend):
    """Holds writes to some keys until flush(), so several changes reach dconf as one write.

    GNOME Shell handles each change to enabled-extensions as one batch, switching off what
    left in reverse order. Several quick writes start several overlapping batches, which
    switch extensions off twice or restart them halfway (engine/stale.py)."""

    def __init__(self, inner: DconfBackend, keys):
        self.inner, self.keys, self.pending = inner, list(keys), {}

    def read(self, key):
        return self.pending[key] if key in self.pending else self.inner.read(key)

    def write(self, key, value):
        if key in self.keys:
            self.pending[key] = value
        else:
            self.inner.write(key, value)

    def reset(self, key):
        if key in self.keys:
            self.pending[key] = None
        else:
            self.inner.reset(key)

    def default(self, key):
        return self.inner.default(key)

    def summary(self, key):
        return self.inner.summary(key)

    def bindings(self, extensions):
        return self.inner.bindings(extensions)

    def flush(self, key: str) -> None:
        """One write (or reset) of key, if anything changed it."""
        if key not in self.pending:
            return
        value = self.pending.pop(key)
        if value is None:
            self.inner.reset(key)
        else:
            self.inner.write(key, value)
