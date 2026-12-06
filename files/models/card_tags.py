"""Your own tags on cards ("ramp", "trade", "for the dragon deck", ...),
added in the card popout (the tag button under the flip button) and
searched with tag: (card_search).

Tags belong to the card name, so every printing, finish and language
of a card shares them, in the collection and in decks alike. Saved in
data/card_tags.json (user data, which clear_cache never touches):
    {card name: [tag, ...]}
Tags keep the case they were first written in. Matching ignores case, and
a tag already used on another card is reused as it was written there.
"""

from core import cache_io
from core import paths

_MAX_TAG_LENGTH = 40
_cache: dict | None = None  # name -> [tags], read once


def _data() -> dict:
    global _cache
    if _cache is None:
        raw = cache_io.read_json(paths.CARD_TAGS_PATH)
        _cache = {name: list(tags) for name, tags in raw.items() if tags} if isinstance(raw, dict) else {}
    return _cache


def _save():
    cache_io.write_json(paths.CARD_TAGS_PATH, _data(), indent=1)


def reload():
    """Forget what was read (tests; or the file changed on disk)."""
    global _cache
    _cache = None


def tags_for(name: str) -> list[str]:
    """The card's tags, in the order they were added."""
    return list(_data().get(name, []))


def untagged(names) -> list[str]:
    """The names (in the order given, each once) of cards with no tags —
    for Settings → Tagger."""
    data = _data()
    return [name for name in dict.fromkeys(names) if not data.get(name)]


def all_tags() -> dict[str, int]:
    """Every tag in use, and how many cards have it, most used first
    (then alphabetical)."""
    counts: dict[str, int] = {}
    spelling: dict[str, str] = {}
    for tags in _data().values():
        for tag in tags:
            key = tag.lower()
            spelling.setdefault(key, tag)
            counts[key] = counts.get(key, 0) + 1
    order = sorted(counts, key=lambda k: (-counts[k], k))
    return {spelling[k]: counts[k] for k in order}


def clean(tag: str) -> str:
    """A tag as it's stored: one line, single spaces, at most 40 characters.
    Raises ValueError if nothing is left."""
    tag = " ".join(tag.replace(",", " ").split())[:_MAX_TAG_LENGTH].strip()
    if not tag:
        raise ValueError("A tag can't be empty.")
    return tag


def add(name: str, tag: str) -> str:
    """Adds `tag` to the card `name` (nothing happens if it already has it,
    in any case). Returns the tag as stored: spelled as it already is on
    other cards, if it's in use. Raises ValueError for an empty tag."""
    tag = clean(tag)
    existing = {t.lower(): t for t in all_tags()}
    tag = existing.get(tag.lower(), tag)
    tags = _data().setdefault(name, [])
    if tag.lower() not in (t.lower() for t in tags):
        tags.append(tag)
        _save()
    return tag


def remove(name: str, tag: str):
    """Removes `tag` (any case) from the card `name`."""
    tags = _data().get(name)
    if not tags:
        return
    kept = [t for t in tags if t.lower() != tag.lower()]
    if kept:
        _data()[name] = kept
    else:
        del _data()[name]
    _save()
