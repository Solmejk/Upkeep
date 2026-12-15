"""Your own tags on cards ("ramp", "trade", "for the dragon deck", ...),
added in the card popout (the tag button under the flip button) and
searched with tag: (card_search).

Tags belong to the card name, so every printing, finish and language
of a card shares them, in the collection and in decks alike. Saved in
data/card_tags.json (user data, which clear_cache never touches):
    {card name: [tag, ...]}
Tags keep the case they were first written in. Matching ignores case, and
a tag already used on another card is reused as it was written there.

Each tag can also have parent tags ("Saboteur" under "Card advantage" —
a tag can have several) and a short description, set in Settings → Tagger → All tags. Saved in
data/tag_info.json:
    {tag: {"parents": [tag, ...], "description": text,
           "rule": search query, "auto": [card name, ...], "skip": [card name, ...]}}
A tag listed there exists even when no card has it (e.g. a parent that's
only a heading).

A tag's rule is a search (card_search syntax, e.g. o:"instant or sorcery
spell"): every card it finds gets the tag automatically (logic.tag_rules
applies it). "auto" are the cards the rule tagged, so they lose the tag
again when they stop matching or the rule is removed; "skip" are the
cards you took the tag off by hand, which the rule leaves alone.
"""

from core import cache_io
from core import paths

_MAX_TAG_LENGTH = 40
MAX_DESCRIPTION_LENGTH = 200
_cache: dict | None = None  # name -> [tags], read once
_info_cache: dict | None = None  # tag -> {"parents", "description", ...}, read once
_parents_cache: dict | None = None  # see _parent_map; forgotten on every change


def _data() -> dict:
    global _cache
    if _cache is None:
        raw = cache_io.read_json(paths.CARD_TAGS_PATH)
        _cache = {name: list(tags) for name, tags in raw.items() if tags} if isinstance(raw, dict) else {}
    return _cache


def _save():
    global _parents_cache
    _parents_cache = None
    cache_io.write_json(paths.CARD_TAGS_PATH, _data(), indent=1)


def reload():
    """Forget what was read (tests; or the file changed on disk)."""
    global _cache, _info_cache, _parents_cache
    _cache = None
    _info_cache = None
    _parents_cache = None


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
    if _put(name, tag):
        _save()
    entry = _entry(tag)
    if entry and name in entry["skip"]:  # added by hand again: the rule may keep it
        entry["skip"].remove(name)
        _save_info()
    return tag


def remove(name: str, tag: str):
    """Removes `tag` (any case) from the card `name`. If the tag has a
    rule, the rule won't put it back on this card."""
    if _take(name, tag):
        _save()
    entry = _entry(tag)
    if entry and entry["rule"]:
        if name in entry["auto"]:
            entry["auto"].remove(name)
        if name not in entry["skip"]:
            entry["skip"].append(name)
        _save_info()


def _put(name: str, tag: str) -> bool:
    """Adds the tag to the card in memory; True if it wasn't there."""
    tags = _data().setdefault(name, [])
    if tag.lower() in (t.lower() for t in tags):
        return False
    tags.append(tag)
    return True


def _take(name: str, tag: str) -> bool:
    """Takes the tag off the card in memory; True if it was there."""
    tags = _data().get(name)
    if not tags:
        return False
    kept = [t for t in tags if t.lower() != tag.lower()]
    if len(kept) == len(tags):
        return False
    if kept:
        _data()[name] = kept
    else:
        del _data()[name]
    return True


# ------------------------------------------------------------ tag info
def _info() -> dict:
    global _info_cache
    if _info_cache is None:
        raw = cache_io.read_json(paths.TAG_INFO_PATH)
        _info_cache = {}
        if isinstance(raw, dict):
            for tag, entry in raw.items():
                if isinstance(entry, dict):
                    parents = entry.get("parents")
                    if not isinstance(parents, list):  # older files: one "parent"
                        parents = [entry["parent"]] if entry.get("parent") else []
                    _info_cache[tag] = _new_entry(
                        parents=[str(x) for x in parents if x],
                        description=str(entry.get("description") or ""),
                        rule=str(entry.get("rule") or ""),
                        auto=[str(n) for n in entry.get("auto") or []],
                        skip=[str(n) for n in entry.get("skip") or []])
    return _info_cache


def _new_entry(**fields) -> dict:
    return {"parents": [], "description": "", "rule": "", "auto": [], "skip": [], **fields}


def _save_info():
    global _parents_cache
    _parents_cache = None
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
        entry = _info()[_spelled(clean(tag))] = _new_entry()
    return entry


def known_tags() -> dict[str, int]:
    """Every tag: the ones on cards (as all_tags) plus the ones that only
    exist in the tag info (count 0), most used first, then alphabetical."""
    counts = all_tags()
    seen = {t.lower() for t in counts}
    for tag, entry in _info().items():
        for name in (tag, *entry["parents"]):
            if name and name.lower() not in seen:
                seen.add(name.lower())
                counts[name] = 0
    order = sorted(counts, key=lambda t: (-counts[t], t.lower()))
    return {t: counts[t] for t in order}


def tagged_card_count() -> int:
    """How many cards (names) have at least one tag."""
    return sum(1 for tags in _data().values() if tags)


def tagged_names() -> set[str]:
    """The card names that have at least one tag."""
    return {name for name, tags in _data().items() if tags}


def create(tag: str) -> str:
    """Makes a tag that isn't on any card yet (e.g. a parent heading).
    Returns it as stored. Raises ValueError for an empty tag."""
    tag = _spelled(clean(tag))
    if _entry(tag) is None:
        _info()[tag] = _new_entry()
        _save_info()
    return tag


def _parent_map() -> dict[str, list[str]]:
    """{tag lowercased: its parents as spelled} for every tag with parents.
    Kept until something changes (search asks for it per card)."""
    global _parents_cache
    if _parents_cache is None:
        spelling = {t.lower(): t for t in known_tags()}
        _parents_cache = {tag.lower(): [spelling.get(x.lower(), x) for x in entry["parents"]]
                          for tag, entry in _info().items() if entry["parents"]}
    return _parents_cache


def parents_of(tag: str) -> list[str]:
    """The tag's parent tags (a tag can have several), in the order added."""
    return list(_parent_map().get(tag.lower(), []))


def with_parents(tag: str) -> list[str]:
    """The tag, then all its parents, grandparents, ... — for search:
    tag:"Card advantage" also finds cards tagged with a tag under it."""
    up = _parent_map()
    found, todo, seen = [tag], [tag], {tag.lower()}
    while todo:
        for parent in up.get(todo.pop(0).lower(), []):
            if parent.lower() not in seen:
                seen.add(parent.lower())
                found.append(parent)
                todo.append(parent)
    return found


def description_of(tag: str) -> str:
    entry = _entry(tag)
    return entry["description"] if entry else ""


def paths_to(tag: str, limit: int = 12) -> list[list[str]]:
    """Every chain from a top-level tag down to this one, top-most first:
    [["Value", "Card advantage", "Saboteur"], ["Combat", "Saboteur"]]. A tag
    with no parents gives [[tag]]. At most `limit` chains."""
    up = _parent_map()
    found = []

    def walk(chain):
        if len(found) >= limit:
            return
        parents = [x for x in up.get(chain[0].lower(), []) if x.lower() not in {c.lower() for c in chain}]
        if not parents:
            found.append(chain)
        for parent in parents:
            walk([parent, *chain])

    walk([_spelled(tag)])
    return found


def children_of(tag: str) -> list[str]:
    """The tags directly under `tag` ("" = the top-level ones, which have
    no parents), alphabetical."""
    up = _parent_map()
    if not tag:
        return sorted((t for t in known_tags() if not up.get(t.lower())), key=str.lower)
    return sorted((t for t in known_tags() if tag.lower() in {x.lower() for x in up.get(t.lower(), [])}),
                  key=str.lower)


def descendants(tag: str) -> list[str]:
    """Every tag under `tag`, at any depth (each once, nearest first)."""
    up = _parent_map()
    under: dict[str, list[str]] = {}
    for t in sorted(known_tags(), key=str.lower):
        for parent in up.get(t.lower(), []):
            under.setdefault(parent.lower(), []).append(t)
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
    return sorted({x for ps in _parent_map().values() for x in ps}, key=str.lower)


def _check_parent(tag: str, parent: str) -> str:
    """`parent` cleaned and spelled as stored. Raises ValueError if it's
    the tag itself or one of the tags under it (that would be a loop)."""
    parent = _spelled(clean(parent))
    if parent.lower() == tag.lower() or parent.lower() in {d.lower() for d in descendants(tag)}:
        raise ValueError(f"“{parent}” is under “{_spelled(tag)}”, so it can't be its parent.")
    if _entry(parent) is None:
        _info()[parent] = _new_entry()  # a new tag, only a heading so far
    return parent


def add_parent(tag: str, parent: str):
    """Puts `tag` under `parent` too (it keeps its other parents). Raises
    ValueError for a loop (see _check_parent)."""
    parent = _check_parent(tag, parent)
    entry = _entry_for_edit(tag)
    if parent.lower() not in {x.lower() for x in entry["parents"]}:
        entry["parents"].append(parent)
    _save_info()


def remove_parent(tag: str, parent: str):
    """Takes `tag` out from under `parent` (its other parents stay)."""
    entry = _entry(tag)
    if entry:
        entry["parents"] = [x for x in entry["parents"] if x.lower() != parent.lower()]
        _save_info()


def move_parent(tag: str, old: str, new: str):
    """Moves `tag` from under `old` to under `new` ("" for either = the
    top level): what dragging it in All tags does. Raises ValueError for a
    loop, changing nothing."""
    if new:
        new = _check_parent(tag, new)
    entry = _entry_for_edit(tag)
    kept = [x for x in entry["parents"] if x.lower() != (old or "").lower()]
    if new and new.lower() not in {x.lower() for x in kept}:
        kept.append(new)
    entry["parents"] = kept
    _save_info()


def set_parent(tag: str, parent: str):
    """Makes `parent` the tag's only parent ("" = no parents). Raises
    ValueError for a loop."""
    parent = _check_parent(tag, parent) if parent.strip() else ""
    _entry_for_edit(tag)["parents"] = [parent] if parent else []
    _save_info()


def rename(tag: str, new: str) -> str:
    """Renames `tag` everywhere: on every card that has it, in the tag
    info, and as a parent of the tags under it. Returns the new name as
    stored. Raises ValueError for an empty name or one another tag
    already has (changing only upper / lower case is fine)."""
    new = clean(new)
    if new.lower() != tag.lower() and new.lower() in {t.lower() for t in known_tags()}:
        raise ValueError(f"There's already a tag called “{_spelled(new)}”.")
    if new == tag:
        return new
    changed_cards = False
    for name, tags in _data().items():
        renamed = [new if t.lower() == tag.lower() else t for t in tags]
        if renamed != tags:
            _data()[name] = renamed
            changed_cards = True
    info = _info()
    for key in [k for k in info if k.lower() == tag.lower()]:
        info[new] = info.pop(key)
    for entry in info.values():
        entry["parents"] = [new if x.lower() == tag.lower() else x for x in entry["parents"]]
    if changed_cards:
        _save()
    _save_info()
    return new


def delete(tag: str) -> int:
    """Deletes the tag: every card loses it, and the tags under it move up
    to its parents. Returns how many cards had it."""
    count = sum(1 for name in list(_data()) if _take(name, tag))
    info = _info()
    up = parents_of(tag)
    for key in [k for k in info if k.lower() == tag.lower()]:
        del info[key]
    for entry in info.values():
        if any(x.lower() == tag.lower() for x in entry["parents"]):
            merged = []
            for x in [*entry["parents"], *up]:
                if x.lower() != tag.lower() and x.lower() not in {m.lower() for m in merged}:
                    merged.append(x)
            entry["parents"] = merged
    if count:
        _save()
    _save_info()
    return count


def rule_of(tag: str) -> str:
    """The tag's rule (a search query), or ""."""
    entry = _entry(tag)
    return entry["rule"] if entry else ""


def tags_with_rules() -> dict[str, str]:
    """{tag: rule} for every tag that has one."""
    return {tag: entry["rule"] for tag, entry in _info().items() if entry["rule"]}


def set_rule(tag: str, rule: str):
    """Sets the tag's rule ("" = none). Removing it takes the tag back off
    the cards the rule put it on (logic.tag_rules applies a new one)."""
    entry = _entry_for_edit(tag)
    entry["rule"] = " ".join(rule.split())
    if not entry["rule"]:
        if any([_take(name, tag) for name in entry["auto"]]):
            _save()
        entry["auto"], entry["skip"] = [], []
    _save_info()


def apply_rule(tag: str, matching: set[str], checked: set[str]) -> tuple[int, int]:
    """The rule's result: `matching` are the card names it found among the
    `checked` ones (the collection and decks). Matching cards get the tag
    (unless you took it off by hand); cards the rule tagged that were
    checked and no longer match lose it. Returns (added, removed)."""
    entry = _entry_for_edit(tag)
    tag = _spelled(tag)
    auto, skip = set(entry["auto"]), set(entry["skip"])
    added = removed = 0
    for name in sorted(matching - skip):
        if _put(name, tag):
            auto.add(name)
            added += 1
    for name in sorted((auto & checked) - matching):
        auto.discard(name)
        removed += _take(name, tag)
    if added or removed:
        _save()
    if sorted(auto) != entry["auto"]:
        entry["auto"] = sorted(auto)
        _save_info()
    return added, removed


def set_description(tag: str, text: str):
    """The tag's short description (one line, at most 200 characters)."""
    _entry_for_edit(tag)["description"] = " ".join(text.split())[:MAX_DESCRIPTION_LENGTH]
    _save_info()
