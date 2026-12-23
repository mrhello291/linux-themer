"""Where a city is, from Open-Meteo's place names (open-meteo.com, no account), the service
the weather comes from too. Only the name that was typed is sent."""
from __future__ import annotations

from urllib.parse import urlencode

from themer.sources import fetch

SERVICE = "https://geocoding-api.open-meteo.com/v1/search"


def search(name: str, count: int = 8) -> list[dict]:
    """[{"name": "Lisbon", "where": "Lisbon District, Portugal", "at": [38.73, -9.15]}], best match first.
    Two decimals are about a kilometre, which is plenty for a forecast."""
    data = fetch.get_json(f"{SERVICE}?{urlencode({'name': name, 'count': count, 'language': 'en', 'format': 'json'})}")
    out = []
    for r in data.get("results") or []:
        try:
            at = [round(float(r["latitude"]), 2), round(float(r["longitude"]), 2)]
            where = [w for w in (r.get("admin1"), r.get("country")) if w and w != r["name"]]
            row = {"name": str(r["name"]), "where": ", ".join(where), "at": at}
        except (KeyError, TypeError, ValueError):
            continue
        if row not in out:
            out.append(row)
    return out
