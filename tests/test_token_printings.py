"""Token printings: the saved default printing (apply) and a one-time
printing (with_printing) that leaves the default alone."""

from core import paths
from models import token_printings
from models.deck import DeckToken


def _token():
    return DeckToken({"uid": "tok1", "name": "Treasure", "set": "deck", "cn": "1", "scryfall_id": "deck-id"})


def _printing(scryfall_id, set_code, cn):
    return {"id": scryfall_id, "set": set_code, "collector_number": cn, "set_name": set_code.upper()}


def test_one_time_printing_leaves_the_default(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "TOKEN_PRINTINGS_PATH", tmp_path / "token_printings.json")
    token_printings.set_default("tok1", _printing("default-id", "def", "7"))

    shown = token_printings.apply(_token())
    once = token_printings.with_printing(shown, _printing("once-id", "one", "3"))
    assert (once.printing.scryfall_id, once.printing.set_code, once.printing.cn) == ("once-id", "one", "3")

    # the deck's own printing is kept underneath, and the default is untouched
    assert token_printings.deck_printing(once).printing.scryfall_id == "deck-id"
    assert token_printings.apply(once).printing.scryfall_id == "default-id"
