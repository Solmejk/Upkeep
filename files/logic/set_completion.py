"""Set completion: how many of each set's cards you own.

A set's size comes from Scryfall's set list (services.scryfall.all_sets),
its main-set size from MTGJSON (services.mtgjson), both cached in
paths.SETS_PATH and fetched again once a week — or sooner when the
collection has a set the cached list doesn't know yet.

Two counts per set:
- main set: the numbered cards 1 … the base set size, so showcase /
  borderless variants and promos numbered after them don't count. Sets
  without a known base size use their full card count.
- with variants: every card in the set (Scryfall's card_count).

A card counts as owned when you have any copy of that set + collector
number — any finish, any language. Proxies don't count.
"""

import re
import time
import traceback
from dataclasses import dataclass

from core import cache_io, paths
from services import mtgjson, scryfall

MAX_AGE = 7 * 24 * 3600  # fetch the set list again after a week
MISSING_RETRY = 24 * 3600  # an unknown set refetches the list, at most once a day


@dataclass
class SetProgress:
    code: str
    name: str
    set_type: str  # Scryfall's: expansion, core, commander, masters, …
    released: str  # "YYYY-MM-DD" ("" when unknown)
    owned: int  # different cards owned (any number)
    total: int  # with variants (0 = size unknown)
    main_owned: int
    main_total: int
    icon_url: str = ""  # the set symbol (SVG, black on transparent); "" when unknown

    @property
    def main_share(self) -> float:
        return self.main_owned / self.main_total if self.main_total else 0.0

    @property
    def share(self) -> float:
        return self.owned / self.total if self.total else 0.0


def _compact(s: dict) -> dict:
    return {"code": s.get("code", ""), "name": s.get("name", ""), "type": s.get("set_type", ""),
            "released": s.get("released_at", ""), "count": s.get("card_count", 0),
            "printed": s.get("printed_size") or 0, "digital": s.get("digital", False),
            # without Scryfall's "?<timestamp>" cache buster: the URL is a cache file name
            "icon": (s.get("icon_svg_uri") or "").split("?")[0]}


def icon_cache_name(code: str) -> str:
    """The set symbol's file name in the image cache (see core.image_cache)."""
    return f"set_icon_{code.lower()}"


def cached_sets() -> tuple[dict, float]:
    """The cached set list ({code: compact set}) and when it was fetched
    (0 = never; a list fetched without MTGJSON's base sizes counts as a
    day old at most, so they're tried again the next day)."""
    data = cache_io.read_json(paths.SETS_PATH) or {}
    fetched = data.get("fetched", 0)
    if not data.get("with_base_sizes", True):
        fetched = min(fetched, time.time() - MAX_AGE + MISSING_RETRY)
    return {s["code"]: s for s in data.get("sets", [])}, fetched


def fetch_sets() -> dict:
    """Fetches the set list from Scryfall (one request) plus the main-set
    sizes from MTGJSON (one download; Scryfall only knows them for a few
    sets), and caches them. Runs on a worker thread. Raises if Scryfall
    fails; without MTGJSON the main-set sizes fall back to Scryfall's."""
    sets = [_compact(s) for s in scryfall.all_sets()]
    try:
        base = mtgjson.base_set_sizes()
    except Exception:
        traceback.print_exc()  # (in the session log)
        base = {}
    for s in sets:
        s["printed"] = base.get(s["code"]) or s["printed"]
    cache_io.write_json(paths.SETS_PATH, {"fetched": time.time(), "sets": sets, "with_base_sizes": bool(base)})
    return {s["code"]: s for s in sets}


def needs_fetch(sets: dict, fetched: float, cards) -> bool:
    """Whether the set list should be fetched again: never fetched, a week
    old, cached without set symbols, or (at most daily) a set in the
    collection it doesn't know."""
    age = time.time() - fetched
    if not sets or age > MAX_AGE:
        return True
    if any("icon" not in s for s in sets.values()):
        return True  # cached before set symbols were kept
    return age > MISSING_RETRY and any(c.set_code.lower() not in sets for c in cards)


def _in_main_set(cn: str, printed: int) -> bool:
    return cn.isdigit() and 1 <= int(cn) <= printed


def progress(cards, sets: dict) -> list[SetProgress]:
    """One SetProgress per set: every set you own a card from, plus every
    other paper set in `sets` (owned 0). cards: Copies (the collection)."""
    owned: dict[str, set[str]] = {}
    names: dict[str, str] = {}
    for c in cards:
        if c.is_proxy:
            continue
        code = c.set_code.lower()
        owned.setdefault(code, set()).add(c.cn)
        names.setdefault(code, c.printing.raw.get("set_name", "") or code.upper())
    result = []
    for code in set(owned) | {code for code, s in sets.items() if not s.get("digital") and s.get("count")}:
        s = sets.get(code)
        numbers = owned.get(code, set())
        total = s["count"] if s else 0
        printed = s["printed"] if s else 0
        if printed:
            main_owned = sum(_in_main_set(cn, printed) for cn in numbers)
            main_total = printed
        else:
            main_owned, main_total = len(numbers), total
        result.append(SetProgress(
            code=code, name=s["name"] if s else names.get(code, code.upper()),
            set_type=s["type"] if s else "", released=s["released"] if s else "",
            owned=len(numbers), total=total, main_owned=main_owned, main_total=main_total,
            icon_url=s.get("icon", "") if s else ""))
    return result


# ------------------------------------------------------------ one set's cards
# Every card in a set (for showing what you're missing): one Scryfall
# search per set (175 cards per page, so a 600-card set is 4 requests),
# cached in paths.SET_CARDS_DIR and fetched again after a week.

def _cards_path(code: str):
    return paths.SET_CARDS_DIR / f"{code.lower()}.json"


def cached_set_cards(code: str) -> tuple[list[dict] | None, float]:
    """The cached cards of a set (collection-card dicts, see
    scryfall.as_collection_card) and when they were fetched — (None, 0)
    when not cached."""
    data = cache_io.read_json(_cards_path(code)) or {}
    return data.get("cards"), data.get("fetched", 0)


def fetch_set_cards(code: str) -> list[dict]:
    """Fetches every card in a set from Scryfall — variations (showcase,
    borderless, …) included — and caches them. Worker thread. Raises on
    errors."""
    found = scryfall.search(f"e:{code} include:variations", unique="prints", include_extras=True,
                            order="set", direction="asc")
    cards = [scryfall.as_collection_card(sc) for sc in found if not sc.get("digital")]
    cache_io.write_json(_cards_path(code), {"fetched": time.time(), "cards": cards})
    return cards


def number_key(cn: str) -> tuple:
    """Collector-number order: 9 before 10, 12 before 12a, ★ ones after."""
    lead = re.match(r"\d+", cn)
    return (int(lead.group()) if lead else 10 ** 9, cn)


def missing_entries(owned_numbers: set[str], set_cards: list[dict]) -> list[dict]:
    """The set's cards you don't own (by collector number), as quantity-0
    collection entries the card grid can show."""
    return [{"quantity": 0, "isFoil": False, "finish": "nonFoil", "card": card, "missing": True}
            for card in set_cards if card.get("cn") not in owned_numbers]


def in_main_set(cn: str, main_total: int) -> bool:
    """Whether a collector number is in the set's main numbered run."""
    return _in_main_set(cn, main_total)
