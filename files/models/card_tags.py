"""Your own tags on cards ("ramp", "trade", "for the dragon deck", ...),
added in the card popout (the tag button under the flip button) and
searched with tag: (card_search).

Tags belong to the card name, so every printing, finish and language
of a card shares them, in the collection and in decks alike. Saved in
data/card_tags.json (user data, which clear_cache never touches):
    {card name: [tag, ...]}
Tags keep the case they were first written in. Matching ignores case, and
a tag already used on another card is reused as it was written there.

Each tag can also have a parent tag ("Saboteur" under "Card advantage")
and a short description, set in Settings → Tagger → All tags. Saved in
data/tag_info.json:
    {tag: {"parent": tag, "description": text}}
A tag listed there exists even when no card has it (e.g. a parent that's
only a heading).
"""

from core import cache_io
from core import paths

_MAX_TAG_LENGTH = 40
MAX_DESCRIPTION_LENGTH = 200
_cache: dict | None = None  # name -> [tags], read once
_info_cache: dict | None = None  # tag -> {"parent", "description"}, read once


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
    global _cache, _info_cache
    _cache = None
    _info_cache = None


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
    tag = _spelled(clean(tag))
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


# ------------------------------------------------------------ tag info
def _info() -> dict:
    global _info_cache
    if _info_cache is None:
        raw = cache_io.read_json(paths.TAG_INFO_PATH)
        _info_cache = {}
        if isinstance(raw, dict):
            for tag, entry in raw.items():
                if isinstance(entry, dict):
                    _info_cache[tag] = {"parent": str(entry.get("parent") or ""),
                                        "description": str(entry.get("description") or "")}
    return _info_cache


def _save_info():
    cache_io.write_json(paths.TAG_INFO_PATH, _info(), indent=1)


def _spelled(tag: str) -> str:
    """`tag` as it's already written (on a card or in the tag info), if it
    exists in any case; else as given."""
    for known in known_tags():
        if known.lower() == tag.lower():
            return known
    return tag


def _entry(tag: str) -> dict | None:
    for key, entry in _info().items():
        if key.lower() == tag.lower():
            return entry
    return None


def _entry_for_edit(tag: str) -> dict:
    entry = _entry(tag)
    if entry is None:
        entry = _info()[_spelled(clean(tag))] = {"parent": "", "description": ""}
    return entry


def known_tags() -> dict[str, int]:
    """Every tag: the ones on cards (as all_tags) plus the ones that only
    exist in the tag info (count 0), most used first, then alphabetical."""
    counts = all_tags()
    seen = {t.lower() for t in counts}
    for tag, entry in _info().items():
        for name in (tag, entry["parent"]):
            if name and name.lower() not in seen:
                seen.add(name.lower())
                counts[name] = 0
    order = sorted(counts, key=lambda t: (-counts[t], t.lower()))
    return {t: counts[t] for t in order}


def create(tag: str) -> str:
    """Makes a tag that isn't on any card yet (e.g. a parent heading).
    Returns it as stored. Raises ValueError for an empty tag."""
    tag = _spelled(clean(tag))
    if _entry(tag) is None:
        _info()[tag] = {"parent": "", "description": ""}
        _save_info()
    return tag


def _parent_map() -> dict[str, str]:
    """{tag lowercased: its parent as spelled} for every tag with a parent."""
    spelling = {t.lower(): t for t in known_tags()}
    return {tag.lower(): spelling.get(entry["parent"].lower(), entry["parent"])
            for tag, entry in _info().items() if entry["parent"]}


def parent_of(tag: str) -> str:
    """The tag's parent tag, or ""."""
    return _parent_map().get(tag.lower(), "")


def description_of(tag: str) -> str:
    entry = _entry(tag)
    return entry["description"] if entry else ""


def lineage(tag: str) -> list[str]:
    """The tag and its parents, top-most first: ["Card advantage", "Saboteur"]."""
    up = _parent_map()
    chain, seen = [_spelled(tag)], {tag.lower()}
    while (tag := up.get(tag.lower(), "")) and tag.lower() not in seen:
        seen.add(tag.lower())
        chain.append(tag)
    return chain[::-1]


def children_of(tag: str) -> list[str]:
    """The tags directly under `tag` ("" = the top-level ones), alphabetical."""
    up = _parent_map()
    return sorted((t for t in known_tags() if up.get(t.lower(), "").lower() == tag.lower()), key=str.lower)


def descendants(tag: str) -> list[str]:
    """Every tag under `tag`, at any depth (parents before their children)."""
    up = _parent_map()
    under: dict[str, list[str]] = {}
    for t in sorted(known_tags(), key=str.lower):
        under.setdefault(up.get(t.lower(), "").lower(), []).append(t)
    found, todo, seen = [], list(under.get(tag.lower(), [])), {tag.lower()}
    while todo:
        t = todo.pop(0)
        if t.lower() not in seen:
            seen.add(t.lower())
            found.append(t)
            todo.extend(under.get(t.lower(), []))
    return found


def parents() -> list[str]:
    """The tags that have children, alphabetical."""
    return sorted(set(_parent_map().values()), key=str.lower)


def set_parent(tag: str, parent: str):
    """Puts `tag` under `parent` ("" = no parent). Raises ValueError if
    `parent` is the tag itself or one of its children (a loop)."""
    parent = _spelled(clean(parent)) if parent.strip() else ""
    if parent:
        if parent.lower() == tag.lower() or parent.lower() in {d.lower() for d in descendants(tag)}:
            raise ValueError(f"“{parent}” is under “{tag}”, so it can't be its parent.")
        if _entry(parent) is None:
            _info()[parent] = {"parent": "", "description": ""}  # a new tag, only a heading so far
    _entry_for_edit(tag)["parent"] = parent
    _save_info()


def set_description(tag: str, text: str):
    """The tag's short description (one line, at most 200 characters)."""
    _entry_for_edit(tag)["description"] = " ".join(text.split())[:MAX_DESCRIPTION_LENGTH]
    _save_info()
