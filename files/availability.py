"""Cross-references a decklist against the user's collection and existing
active decks: how many of each card are owned, how many are already tied
up elsewhere, and how many are actually free to use."""

import scryfall
from languages import entry_language
from models import deck_languages
from models.deck import Deck
from printing import deck_card_printing_key, printing_key

FREE = "free"
USED = "used"
UNOWNED = "unowned"

# Basics are always trivially available and cheap — not worth pricing.
# (Also sidesteps a real issue: batched Scryfall lookups sort by price
# across the whole query, and a basic's 800+ printings would flood page 1
# and crowd out other cards' cheapest entries if batched together.)
BASIC_LAND_NAMES = {"plains", "island", "swamp", "mountain", "forest", "wastes"}


def count_in_collection(collection, card_name: str) -> int:
    """Total copies of `card_name` owned, summed across every printing in
    `collection` (a models.collection.Collection)."""
    target = card_name.lower()
    return sum(
        entry["quantity"] for entry in collection.cards
        if entry["card"]["name"].lower() == target
    )


def count_in_other_decks(decks, card_name: str) -> int:
    """Total copies of `card_name` tied up across every active deck in
    `decks` (a list of models.deck.Deck) — archived decks don't count."""
    target = card_name.lower()
    total = 0
    for deck in decks:
        if not deck.active:  # archived decks don't tie up cards
            continue
        for card in deck.cards:
            if card["name"].lower() == target:
                total += card["quantity"]
    return total


def unique_check(collection_entries: list):
    """For is:unique: entry -> True if the collection holds exactly one
    copy of that card in total (all printings, finishes and languages —
    one copy in each of two printings isn't unique). Works for collection
    entries and deck cards alike."""
    owned = {}
    for entry in collection_entries:
        name = entry["card"]["name"]
        owned[name] = owned.get(name, 0) + entry["quantity"]
    return lambda entry: owned.get((entry.get("card") or entry)["name"], 0) == 1


def owned_printings(collection, card_name: str) -> list[dict]:
    """Which specific printings are owned, and how many of each."""
    target = card_name.lower()
    return [
        {
            "set": entry["card"].get("set", ""),
            "cn": entry["card"].get("cn", ""),
            "quantity": entry["quantity"],
            "language": entry_language(entry),
        }
        for entry in collection.cards
        if entry["card"]["name"].lower() == target
    ]


def used_in_decks(decks, card_name: str) -> list[dict]:
    """Which active decks use this card, and how many copies each."""
    target = card_name.lower()
    used = []
    for deck in decks:
        if not deck.active:
            continue
        quantity = sum(c["quantity"] for c in deck.cards if c["name"].lower() == target)
        if quantity > 0:
            used.append({"deck_name": deck.name, "quantity": quantity})
    return used


def used_in_decks_by_printing(decks, card: dict) -> list[dict]:
    """Like used_in_decks, but only counting decks that use this exact
    printing + finish + language (set, collector number, foil/etched,
    language) — for a specific owned copy, e.g. a card clicked in the
    collection. card: a flat dict with set/cn/isFoil/finish/language."""
    key = printing_key(card.get("set", ""), card.get("cn", ""), card.get("isFoil"), card.get("finish"),
                       card.get("language"))
    used = []
    for deck in decks:
        if not deck.active:
            continue
        quantity = sum(
            deck_languages.language_split(deck, c).get(key[3], 0)
            for c in deck.cards if deck_card_printing_key(c)[:3] == key[:3]
        )
        if quantity > 0:
            used.append({"deck_name": deck.name, "quantity": quantity})
    return used


def check_availability(app, checked_cards: list[dict]) -> list[dict]:
    """checked_cards: card dicts as produced by Deck (name/quantity/...).
    Returns each card augmented with owned/used/available/missing/status/
    missing_cost/cheapest_set/owned_printings/used_in_decks, where status
    is FREE (enough free copies), USED (owned but not enough free copies —
    some/all tied up in other active decks), or UNOWNED. missing_cost is
    the cheapest-printing price (via Scryfall) of buying the missing
    copies, and cheapest_set is which set that printing is from — the
    checked decklist's own printing may not be the cheapest one available.
    owned_printings/used_in_decks are the per-printing/per-deck breakdowns
    behind the owned/used totals, for display purposes."""
    computed = []
    for card in checked_cards:
        name = card["name"]
        needed = card.get("quantity", 1)
        owned = count_in_collection(app.collection, name)
        used = count_in_other_decks(app.decks, name)
        available = max(0, owned - used)
        missing = max(0, needed - available)

        if owned == 0:
            status = UNOWNED
        elif available >= needed:
            status = FREE
        else:
            status = USED

        computed.append((card, owned, used, available, missing, status))

    # Batched into a handful of Scryfall requests (many names per query)
    # rather than one request per card — a deck with 70+ missing cards
    # firing 70+ individual requests tripped Scryfall's rate limit.
    names_needing_price = [
        c[0]["name"] for c in computed
        if c[4] > 0 and c[0]["name"].lower() not in BASIC_LAND_NAMES
    ]
    price_info = scryfall.cheapest_prices_eur(names_needing_price) if names_needing_price else {}

    results = []
    for card, owned, used, available, missing, status in computed:
        cheapest_set = card.get("set", "")  # fall back to the decklist's own printing
        if missing > 0 and card["name"].lower() not in BASIC_LAND_NAMES:
            info = price_info.get(card["name"])
            if info is not None:
                price = info["price"]
                cheapest_set = info["set"]
            else:  # lookup failed — fall back to the decklist's own price
                price = card.get("price") or 0
        else:
            price = 0

        results.append({
            **card,
            "owned": owned,
            "used": used,
            "available": available,
            "missing": missing,
            "missing_cost": missing * price,
            "status": status,
            "owned_printings": owned_printings(app.collection, card["name"]),
            "used_in_decks": used_in_decks(app.decks, card["name"]),
            "cheapest_set": cheapest_set,
        })
    return results


def check_deck(app, deck_id: str, refetch: bool = True):
    """Loads the Moxfield deck `deck_id` and checks it (check_availability).
    refetch: always fetch it fresh from Moxfield (a deck just pasted in);
    False uses the cached copy when there is one (re-checking a saved deck).
    Returns the Deck and its results. Raises if the fetch fails."""
    deck = Deck(deck_id, "")
    if refetch:
        deck.load(force=True)
    else:
        deck.ensure_loaded()
    return deck, check_availability(app, deck.cards)


def summarize(results: list[dict]) -> dict:
    """A check's results rolled up: how many cards are FREE / USED /
    UNOWNED, and what the missing copies cost ("missing_cost")."""
    return {
        "free": sum(1 for r in results if r["status"] == FREE),
        "used": sum(1 for r in results if r["status"] == USED),
        "unowned": sum(1 for r in results if r["status"] == UNOWNED),
        "missing_cost": sum(r["missing_cost"] for r in results),
    }
