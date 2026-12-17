"""Which of your tags go together in real decks — the links the tag
synergy calculation measured (logic.tag_synergy, Settings → Cards → Tag
synergy). Saved in data/tag_synergy.json:
    {"made": "2026-12-17", "decks": 1752, "tags": 91,
     "links": [{"a": tag, "b": tag, "strength": 0–100, "type": kind}, ...]}
type: "mutual" (both ways), "A needs B" (decks built around A want B,
not the other way round) or "mutual, A leans on B".

Without the file there are simply no links.
"""

from core import cache_io
from core import paths

ONE_WAY = "A needs B"  # the only kind that isn't (also) a real two-way link
ONE_WAY_BACK = 0.5  # a one-way link counts this much the other way round (B's deck wanting A)

_links_cache = None  # {(tag a, tag b) lowercased: strength from a's side}


def _links() -> dict[tuple[str, str], float]:
    """Each link from both sides: (a, b) at its full strength, (b, a) the
    same — but ONE_WAY_BACK of it for a one-way link ("A needs B")."""
    global _links_cache
    if _links_cache is None:
        data = cache_io.read_json(paths.TAG_SYNERGY_PATH) or {}
        _links_cache = {}
        for link in data.get("links", []):
            a, b, strength = link["a"].lower(), link["b"].lower(), float(link["strength"])
            back = strength * ONE_WAY_BACK if link.get("type") == ONE_WAY else strength
            _links_cache[(a, b)] = max(_links_cache.get((a, b), 0.0), strength)
            _links_cache[(b, a)] = max(_links_cache.get((b, a), 0.0), back)
    return _links_cache


def reload():
    """Forget the loaded links (the file was replaced)."""
    global _links_cache
    _links_cache = None


def save(data: dict):
    """Saves freshly calculated links (logic.tag_synergy.links_data)."""
    cache_io.write_json(paths.TAG_SYNERGY_PATH, data, indent=1)
    reload()


def summary() -> dict | None:
    """{"made", "decks", "tags", "links": count} of the saved links, or None."""
    data = cache_io.read_json(paths.TAG_SYNERGY_PATH)
    if not data:
        return None
    return {"made": data.get("made", ""), "decks": data.get("decks", 0), "tags": data.get("tags", 0),
            "links": len(data.get("links", []))}


def available() -> bool:
    """Whether there are any links to use."""
    return bool(_links())


def strength(built_around: str, other: str) -> float:
    """How much a deck built around the tag `built_around` wants cards
    with the tag `other` (0–100; 0 when they aren't linked)."""
    return _links().get((built_around.lower(), other.lower()), 0.0)
