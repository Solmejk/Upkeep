"""Default printings for tokens: which printing (art) to show for a token
wherever a deck makes it, chosen in the token's popup (Set default
printing...). Saved in data/token_printings.json (user data — clear_cache
never touches it), keyed by Moxfield's id for the token itself
("uid" on a deck token — the same for every printing of it):
    {uid: {"scryfall_id", "set", "cn", "set_name"}}
"""

from core import cache_io
from core import paths
from services import scryfall
from models.deck import DeckToken


def _load() -> dict:
    return cache_io.read_json(paths.TOKEN_PRINTINGS_PATH) or {}


def set_default(uid: str, printing: dict | None):
    """Saves a Scryfall card object as the token's default printing, or
    removes the default (back to each deck's own printing) with None."""
    data = _load()
    if printing is None:
        data.pop(uid, None)
    else:
        data[uid] = {
            "scryfall_id": printing["id"],
            "set": printing["set"],
            "cn": printing["collector_number"],
            "set_name": printing.get("set_name", ""),
        }
    cache_io.write_json(paths.TOKEN_PRINTINGS_PATH, data, indent=1)


def deck_printing(token: DeckToken) -> DeckToken:
    """The token as the deck lists it (undoes apply())."""
    deck_token = token.raw.get("_deck_token")
    return DeckToken(deck_token) if deck_token else token


def apply(token: DeckToken) -> DeckToken:
    """The token with its default printing, if one is set: a copy with
    set / cn / scryfall_id / image_url replaced (the deck's version kept
    under "_deck_token"), else the token unchanged."""
    token = deck_printing(token)
    chosen = _load().get(token.token_id)
    if not chosen:
        return token
    return DeckToken({
        **token.raw,
        "set": chosen["set"],
        "cn": chosen["cn"],
        "scryfall_id": chosen["scryfall_id"],
        "image_url": scryfall.image_url(chosen["scryfall_id"]),
        "_deck_token": token.raw,
    })
