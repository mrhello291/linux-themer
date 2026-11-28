"""Exceptions with messages meant for the person running themer."""


class ThemerError(Exception):
    """Base class: printed without a traceback by the CLI."""


class ManifestError(ThemerError):
    """A theme.toml or profile folder is invalid."""


class OpError(ThemerError):
    """An operation could not be applied or undone."""


class SourceError(ThemerError):
    """A download, archive or extension source failed."""


class LockedError(ThemerError):
    """Another themer process holds the state lock."""
