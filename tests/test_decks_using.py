"""availability.decks_using: the card popup's "Used in" — by name, with
these exact copies counted apart from other versions."""

from types import SimpleNamespace

from logic import availability
from conftest import make_entry
from models import deck_languages
from models.card import Copies, copies_of


def deck(name, cards, active=True, deck_id=None):
    return SimpleNamespace(name=name, deck_id=deck_id or name, active=active, source="moxfield",
                           cards=copies_of(cards))


def deck_card(name="Sol Ring", set_code="cmm", cn="410", quantity=1, foil=False):
    return {"name": name, "set": set_code, "cn": cn, "quantity": quantity, "isFoil": foil,
            "finish": "foil" if foil else "nonFoil",
            "card": {"name": name, "set": set_code, "cn": cn}}


def test_this_version_and_other_versions(monkeypatch):
    monkeypatch.setattr(deck_languages, "_load", lambda: {"ja-deck": {"cmm|410|nonfoil": {"ja": 1}}})
    mine = Copies(make_entry("Sol Ring", set_code="cmm", cn="410", language="ja"))
    mine.raw["languages"] = {"en": 1, "ja": 1}  # a collection tile: one English, one Japanese
    decks = [
        deck("Same", [deck_card()]),                                       # this version, English
        deck("Japanese", [deck_card()], deck_id="ja-deck"),               # this version, confirmed Japanese
        deck("Other printing", [deck_card(set_code="c21", cn="263", quantity=2)]),
        deck("Foil", [deck_card(foil=True)]),                              # same printing, other finish
        deck("Both", [deck_card(), deck_card(set_code="c21", cn="263")]),
        deck("Archived", [deck_card()], active=False),
        deck("Unrelated", [deck_card(name="Arcane Signet")]),
    ]
    used = {u["deck_name"]: (u["this"], u["other"]) for u in availability.decks_using(decks, mine)}
    assert used == {
        "Same": ({"en": 1}, 0),
        "Japanese": ({"ja": 1}, 0),
        "Other printing": ({}, 2),
        "Foil": ({}, 1),
        "Both": ({"en": 1}, 1),
    }


def test_a_language_the_copies_are_not_in_is_another_version():
    mine = Copies(make_entry("Sol Ring", set_code="cmm", cn="410", language="de"))
    used = availability.decks_using([deck("Deck", [deck_card()])], mine)
    assert used == [{"deck_name": "Deck", "this": {}, "other": 1}]
