"""extensions.gnome.org: find the release of an extension for this GNOME version."""
from __future__ import annotations

import urllib.parse

from themer.core.errors import SourceError
from themer.sources.fetch import get_json

BASE = "https://extensions.gnome.org"


def release(uuid: str, shell_major: str) -> dict:
    """{'version': 78, 'version_tag': 78246, 'url': …} for the newest release supporting shell_major."""
    q = urllib.parse.urlencode({"uuid": uuid, "shell_version": shell_major})
    info = get_json(f"{BASE}/extension-info/?{q}")
    if not info or "version_tag" not in info:
        raise SourceError(f"{uuid} has no release for GNOME Shell {shell_major} on extensions.gnome.org")
    return {"version": info.get("version"), "version_tag": info["version_tag"],
            "url": download_url(uuid, info["version_tag"]), "name": info.get("name")}


def download_url(uuid: str, version_tag: int) -> str:
    return f"{BASE}/download-extension/{urllib.parse.quote(uuid)}.shell-extension.zip?version_tag={version_tag}"


def newest(uuid: str, shell_major: str) -> int | None:
    try:
        return release(uuid, shell_major)["version"]
    except SourceError:
        return None
