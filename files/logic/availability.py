"""Cross-references a decklist against the user's collection and existing
active decks: how many of each card are owned, how many are already tied
up elsewhere, and how many are actually free to use."""

from services import scryfall
from models import deck_languages
from models.card import Copies, as_copies, copies_of
from models.deck import Deck

FREE = "free"
USED = "used"
UNOWNED = "unowned"

# Basics are always trivially available and cheap — not worth pricing.
# (Also sidesteps a real issue: batched Scryfall lookups sort by price
# across the whole query, and a basic's 800+ printings would flood page 1
# and crowd out other cards' cheapest entries if batched together.)
BASIC_LAND_NAMES = {"plains", "island", "swamp", "mountain", "forest", "wastes"}


class CheckedCard(Copies):
    """A checked deck's card (Copies: its printing, quantity, finish, …)
    and how it stands against your collection — see check_availability."""

    def __init__(self, card: Copies, owned: int, used: int, status: str, missing_cost: float,
                 cheapest_set: str):
        super().__init__(card.raw)
        self.owned = owned  # copies of the card you own (by name, every printing)
        self.used = used  # of those, how many your other active decks use
        self.status = status  # FREE / USED / UNOWNED
        self.missing_cost = missing_cost  # buying the missing copies, at the cheapest printing
        self.cheapest_set = cheapest_set  # …which is from this set (or the deck's own printing's)

    @property
    def available(self) -> int:
        """Copies owned and not used by another deck."""
        return max(0, self.owned - self.used)

    @property
    def missing(self) -> int:
        """Copies the deck needs beyond the available ones."""
        return max(0, self.quantity - self.available)


def count_in_collection(collection, card_name: str) -> int:
    """Total copies of `card_name` owned, summed across every printing in
    `collection` (a models.collection.Collection)."""
    target = card_name.lower()
    return sum(c.quantity for c in collection.cards if c.name.lower() == target)


def count_in_other_decks(decks, card_name: str) -> int:
    """Total copies of `card_name` tied up across every active deck in
    `decks` (a list of models.deck.Deck) — archived decks don't count."""
    target = card_name.lower()
    total = 0
    for deck in decks:
        if not deck.active:  # archived decks don't tie up cards
            continue
        total += sum(c.quantity for c in deck.cards if c.name.lower() == target)
    return total


def search_context(app, with_used: bool = False) -> dict:
    """card_search context for searches over the collection or a deck:
    is:unique — the collection holds exactly one copy of the card (see
    unique_check). with_used adds is:used, for collection tiles (one
    printing + finish, all languages): every copy of it is in an active
    deck (confirmed card languages and all, see models.deck_languages)."""
    checks = {"unique": unique_check(app.collection.cards)}
    if with_used:
        used = {}  # (set, cn, finish) -> copies in active decks
        for deck in app.decks:
            if deck.active:
                for card in deck.cards:
                    key = card.printing_key[:3]
                    used[key] = used.get(key, 0) + card.quantity
        checks["used"] = lambda tile: used.get(tile.printing_key[:3], 0) >= tile.quantity
    return {"is": checks}


def unique_check(collection_entries: list):
    """For is:unique: entry -> True if the collection holds exactly one
    copy of that card in total (all printings, finishes and languages —
    one copy in each of two printings isn't unique). Works for collection
    entries and deck cards alike."""
    owned = {}
    for c in copies_of(collection_entries):
        owned[c.name] = owned.get(c.name, 0) + c.quantity
    return lambda entry: owned.get(as_copies(entry).name, 0) == 1


def owned_printings(collection, card_name: str) -> list[dict]:
    """Which specific printings are owned, and how many of each (one per
    collection entry: printing, finish and language)."""
    target = card_name.lower()
    return [
        {"set": c.set_code, "cn": c.cn, "finish": c.finish, "quantity": c.quantity, "language": c.language}
        for c in collection.cards if c.name.lower() == target
    ]


def decks_using(decks, copies) -> list[dict]:
    """Which active decks use the card `copies` are copies of (by name —
    any printing), and how many of those are these very copies: the same
    printing + finish, in one of their languages (confirmed deck
    languages, see models.deck_languages). For the card popup's "Used in".
    Each: {"deck_name", "this": {language: copies}, "other": copies of
    other versions}."""
    copies = as_copies(copies)
    name, version, languages = copies.name.lower(), copies.printing_key[:3], copies.languages
    used = []
    for deck in decks:
        if not deck.active:
            continue
        this, other = {}, 0
        for card in deck.cards:
            if card.name.lower() != name:
                continue
            if card.printing_key[:3] != version:
                other += card.quantity
                continue
            for language, n in deck_languages.language_split(deck, card).items():
                if language in languages:
                    this[language] = this.get(language, 0) + n
                else:
                    other += n
        if this or other:
            used.append({"deck_name": deck.name, "this": this, "other": other})
    return used


def check_availability(app, checked_cards: list) -> list[CheckedCard]:
    """checked_cards: a deck's cards (Deck.cards). Returns each as a
    CheckedCard: owned / used / available / missing / status /
    missing_cost / cheapest_set, where status is FREE (enough free copies), USED (owned but not enough free copies —
    some/all tied up in other active decks), or UNOWNED. missing_cost is
    the cheapest-printing price (via Scryfall) of buying the missing
    copies, and cheapest_set is which set that printing is from — the
    checked decklist's own printing may not be the cheapest one available.
    (Which printings you own and which decks use the card: the card popup
    shows those — owned_printings, decks_using.)"""
    checked = []
    for card in copies_of(checked_cards):
        owned = count_in_collection(app.collection, card.name)
        used = count_in_other_decks(app.decks, card.name)
        c = CheckedCard(card, owned, used, UNOWNED, 0, card.set_code)
        if owned:
            c.status = FREE if c.available >= card.quantity else USED
        checked.append(c)

    # Batched into a handful of Scryfall requests (many names per query)
    # rather than one request per card — a deck with 70+ missing cards
    # firing 70+ individual requests tripped Scryfall's rate limit.
    to_buy = [c for c in checked if c.missing > 0 and c.name.lower() not in BASIC_LAND_NAMES]
    price_info = scryfall.cheapest_prices_eur([c.name for c in to_buy]) if to_buy else {}
    for c in to_buy:
        info = price_info.get(c.name)
        if info is not None:
            c.missing_cost, c.cheapest_set = c.missing * info["price"], info["set"]
        else:  # lookup failed — the decklist's own printing and price
            c.missing_cost = c.missing * (c.price() or 0)
    return checked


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


def summarize(results: list[CheckedCard]) -> dict:
    """A check's results rolled up: how many cards are FREE / USED /
    UNOWNED, and what the missing copies cost ("missing_cost")."""
    return {
        "free": sum(1 for r in results if r.status == FREE),
        "used": sum(1 for r in results if r.status == USED),
        "unowned": sum(1 for r in results if r.status == UNOWNED),
        "missing_cost": sum(r.missing_cost for r in results),
    }
