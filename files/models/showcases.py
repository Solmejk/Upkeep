"""Showcases: named, ordered selections of collection cards shown on the
Home screen. Stored in paths.SHOWCASES_PATH (user data, not cache):

    [{"id": "...", "name": "Favourites", "cards": [card ref, ...],
      "gapless": false, "per_row": 0, "flippable": false, "default": false}, ...]

gapless: cards edge to edge (panoramas); per_row: fixed cards per row
(0 = fill the width); flippable: has a Flip button (showcases saved before
this setting existed count as flippable); default: shown at launch (at
most one).

A card ref identifies one owned version — printing + finish (+ the
copy's language) — and keeps the name and Scryfall ID so the card still
shows if that copy later leaves the collection.

KEPT FOR LATER, NOT IN USE: see ui/components/showcase_panel.py — don't
delete it as unused code.
"""

import uuid

from core import cache_io
from core import paths
from models.card import Copies, as_copies, copies_of


def load() -> list[dict]:
    return cache_io.read_json(paths.SHOWCASES_PATH) or []


def save(showcases: list[dict]):
    cache_io.write_json(paths.SHOWCASES_PATH, showcases, indent=2)


def new_showcase(name: str) -> dict:
    return {"id": uuid.uuid4().hex[:12], "name": name, "cards": [], "gapless": False, "per_row": 0,
            "flippable": False, "default": False}


def card_ref(entry) -> dict:
    """A collection entry (Copies) -> the ref stored in a showcase."""
    c = as_copies(entry)
    return {
        "name": c.name,
        "set": c.set_code,
        "cn": c.cn,
        "finish": c.finish,
        "language": c.language,
        "scryfall_id": c.printing.scryfall_id,
    }


def ref_key(ref: dict) -> tuple:
    """(set, cn, finish) — one showcase holds each version once. (A ref
    is flat set/cn/finish/language, which Copies reads as it is.)"""
    return Copies(ref).printing_key[:3]


def entry_for_ref(ref: dict, collection_entries: list) -> Copies | None:
    """The collection entry for a ref's version (any language), or None
    if it's no longer in the collection."""
    key = ref_key(ref)
    return next((c for c in copies_of(collection_entries) if c.printing_key[:3] == key), None)
