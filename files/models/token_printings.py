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


def all_printings(token: DeckToken) -> list:
    """Every paper printing of the token on Scryfall (Scryfall card
    objects), found from the printing it's shown with, else the deck's own.
    Network call: run it in the background."""
    scryfall_id = token.printing.scryfall_id or deck_printing(token).printing.scryfall_id
    return scryfall.all_paper_printings(scryfall_id)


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
    return _with(token, chosen["set"], chosen["cn"], chosen["scryfall_id"])


def with_printing(token: DeckToken, printing: dict) -> DeckToken:
    """The token shown with `printing` (a Scryfall card object) — for one
    use only: nothing is saved, so apply() still gives the default."""
    return _with(deck_printing(token), printing["set"], printing["collector_number"], printing["id"])


def _with(token: DeckToken, set_code: str, cn: str, scryfall_id: str) -> DeckToken:
    """A copy of the deck's token with another printing's set / cn /
    scryfall_id / image_url (the deck's version kept under "_deck_token")."""
    return DeckToken({
        **token.raw,
        "set": set_code,
        "cn": cn,
        "scryfall_id": scryfall_id,
        "image_url": scryfall.image_url(scryfall_id),
        "_deck_token": token.raw,
    })
