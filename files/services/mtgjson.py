"""MTGJSON (mtgjson.com) — used for what Scryfall doesn't say: how many
cards make up a set's main numbered run (baseSetSize), for set completion,
and every official preconstructed deck (ALL_DECKS_URL), for tag synergy.
"""

import requests

SET_LIST_URL = "https://mtgjson.com/api/v5/SetList.json"  # ~2.5 MB gzipped (requests sends Accept-Encoding)
ALL_DECKS_URL = "https://mtgjson.com/api/v5/AllDeckFiles.zip"  # every precon, one JSON each (~270 MB)
HEADERS = {"User-Agent": "Upkeep/1.0", "Accept": "application/json"}


def base_set_sizes(timeout: int = 60) -> dict[str, int]:
    """{set code (lower case): its base set size} for every set MTGJSON
    knows that has one. One request. Raises on errors."""
    response = requests.get(SET_LIST_URL, headers=HEADERS, timeout=timeout)
    response.raise_for_status()
    return {s["code"].lower(): s["baseSetSize"]
            for s in response.json().get("data", []) if s.get("code") and s.get("baseSetSize")}
