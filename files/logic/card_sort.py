"""Sorting collection entries (Collection screen's Sort menu) with a fixed
tie-break order, so different versions of a card always line up the same
way: name, then release date (oldest printing first), then collector
number, then nonfoil → foil → etched.
"""

import re
import unicodedata

from models.card import ETCHED, FOIL, NONFOIL, Copies, copies_of

SORT_NAME = "name"
SORT_PRICE_DESC = "price_desc"
SORT_PRICE_ASC = "price_asc"
SORT_COLOR = "color"
SORT_LABELS = {  # mode -> Sort menu label, in menu order
    SORT_NAME: "Name",
    SORT_PRICE_DESC: "Price high-low",
    SORT_PRICE_ASC: "Price low-high",
    SORT_COLOR: "Color",
}

COLOR_ORDER = "WUBRG"
FINISH_ORDER = {NONFOIL: 0, FOIL: 1, ETCHED: 2}


def name_key(name: str) -> str:
    """Case- and accent-insensitive sort key ("Éomer" sorts with E)."""
    decomposed = unicodedata.normalize("NFKD", name)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def sort_entries(entries: list, mode: str) -> list[Copies]:
    """Collection entries (Copies) sorted per a SORT_LABELS mode (new list)."""
    by_version = sorted(copies_of(entries), key=_version_key)  # the tie-break order
    if mode == SORT_NAME:
        return by_version
    if mode == SORT_COLOR:
        return sorted(by_version, key=_color_group)  # stable: ties keep version order
    # price: an unknown price counts as 0 — it's shown as €0.00, so it
    # sorts with the cheapest cards (first low-high, last high-low)
    return sorted(by_version, key=lambda c: c.price() or 0, reverse=mode == SORT_PRICE_DESC)


def _version_key(copies: Copies) -> tuple:
    card = copies.printing
    digits = re.match(r"\d+", card.cn)
    return (
        name_key(card.name),
        card.released_at,
        int(digits.group()) if digits else 0,
        card.cn,
        FINISH_ORDER[copies.finish],
    )


def _color_group(copies: Copies) -> int:
    """W, U, B, R, G (0-4), multicolored (5), colorless (6), lands (7).
    Double-faced cards: colors from both faces, land by the front face."""
    card = copies.printing
    if card.is_land:
        return 7
    colors = set(card.colors)
    if len(colors) > 1:
        return 5
    if len(colors) == 1:
        return COLOR_ORDER.index(colors.pop())
    return 6
