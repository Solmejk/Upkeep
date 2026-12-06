"""Which language of copy each Moxfield deck card uses. Moxfield decks
don't record language (their cards count as English), but the collection
does — so when a deck card's exact printing + finish is owned in another
language, or in several, the user confirms which copies the deck uses
(DeckDetailScreen's warning → LanguageCheckDialog).

Answers are stored per deck in paths.DECK_LANGUAGES_PATH (user data, not
cache): {deck_id: {"set|cn|finish": {language: copies}}}.
"""

from core import cache_io
from core import paths
from core.languages import DEFAULT_LANGUAGE
from models.card import Copies, as_copies, copies_of
from models.deck import SOURCE_MOXFIELD


def _load() -> dict:
    return cache_io.read_json(paths.DECK_LANGUAGES_PATH) or {}


def _printing_id(card) -> str:
    """"set|cn|finish" of a deck card / collection entry — its printing key
    without language."""
    return "|".join(as_copies(card).printing_key[:3])


def language_split(deck, card: Copies) -> dict:
    """{language: copies} for a deck card: the user's confirmed answer for
    a Moxfield deck if there is a valid one, else all copies in the card's
    recorded language or English (Moxfield)."""
    if deck.source == SOURCE_MOXFIELD:
        answer = _load().get(deck.deck_id, {}).get(_printing_id(card))
        if answer and sum(answer.values()) == card.quantity:
            return dict(answer)
    return {card.language: card.quantity}


def cards_by_language(deck) -> list[Copies]:
    """The deck's cards as shown (tiles, card popup, search), each with the
    language of the copies it uses (language_split): a card using copies
    in one language gets that "language"; one using several gets the
    per-language counts instead (Copies.languages — the popup shows the
    breakdown). New dictionaries: the deck's cards aren't changed."""
    cards = []
    for card in deck.cards:
        split = language_split(deck, card)
        if len(split) == 1:
            cards.append({**card.raw, "language": next(iter(split))})
        else:
            cards.append({**card.raw, "languages": split})
    return copies_of(cards)


def conflicts(deck, collection_entries: list) -> list[dict]:
    """The deck's cards whose exact printing + finish the collection owns
    in a language other than English, or in several languages — only for
    Moxfield decks, which don't record language. Each: {"card", "owned":
    {language: copies}, "answer": {language: copies} or None (unconfirmed
    or no longer valid)}."""
    if deck.source != SOURCE_MOXFIELD:
        return []
    owned_by_printing = {}
    for c in copies_of(collection_entries):
        owned = owned_by_printing.setdefault(_printing_id(c), {})
        owned[c.language] = owned.get(c.language, 0) + c.quantity

    answers = _load().get(deck.deck_id, {})
    result = []
    for card in deck.cards:
        printing = _printing_id(card)
        owned = owned_by_printing.get(printing)
        if not owned or set(owned) == {DEFAULT_LANGUAGE}:
            continue
        answer = answers.get(printing)
        valid = (answer and sum(answer.values()) == card.quantity
                 and all(language in owned for language in answer))
        result.append({"card": card, "owned": owned, "answer": answer if valid else None})
    return result


def save_answers(deck_id: str, answers: list[tuple[dict, dict]]):
    """Stores confirmed languages for a deck. answers: (deck card,
    {language: copies}) pairs; other cards' stored answers are kept."""
    data = _load()
    deck_answers = data.setdefault(deck_id, {})
    for card, split in answers:
        deck_answers[_printing_id(card)] = {lang: n for lang, n in split.items() if n > 0}
    cache_io.write_json(paths.DECK_LANGUAGES_PATH, data, indent=2)
