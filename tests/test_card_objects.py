"""models/card.py: Printing and Copies over the app's card dictionaries."""

from conftest import make_entry
from models.card import ETCHED, FOIL, NONFOIL, Copies, Printing, copies_of


def deck_card(**overrides) -> dict:
    """A saved deck's card (models.deck._trim_raw_deck's shape)."""
    card = {
        "name": "Sol Ring", "set": "cmm", "cn": "410", "quantity": 1, "price": 1.5,
        "image_url": "", "type_line": "Artifact", "isFoil": False, "finish": "nonFoil",
        "card": {"name": "Sol Ring", "set": "cmm", "cn": "410", "type_line": "Artifact",
                 "scryfall_id": "abc", "prices": {"eur": 2.0, "eur_foil": 9.0}},
    }
    card.update(overrides)
    return card


MDFC = [
    {"name": "Valakut Awakening", "type_line": "Instant", "mana_cost": "{2}{R}",
     "oracle_text": "Put any number of cards…", "colors": ["R"]},
    {"name": "Valakut Stoneforge", "type_line": "Land", "mana_cost": "",
     "oracle_text": "{T}: Add {R}.", "colors": []},
]


# ------------------------------------------------------------------ Printing

def test_printing_basics():
    p = Copies(make_entry("Llanowar Elves", set_code="DOM", cn="168", mana_cost="{G}")).printing
    assert isinstance(p, Printing)
    assert (p.name, p.set_code, p.cn) == ("Llanowar Elves", "DOM", "168")
    assert p.key == "DOM_168"
    assert p.image_cache_name == "card_DOM_168"
    assert p.mana_symbols == ["G"]
    assert p.colors == {"G"} and p.color_identity == {"G"}
    assert not p.is_land and not p.is_legendary_creature


def test_double_faced_card_reads_its_faces():
    p = Printing(make_entry("Valakut Awakening // Valakut Stoneforge", type_line="Instant // Land",
                            mana_cost="", colors=(), card_faces=MDFC)["card"])
    assert p.names == ["Valakut Awakening // Valakut Stoneforge", "Valakut Awakening", "Valakut Stoneforge"]
    assert p.front_type == "Instant "
    assert not p.is_land  # an MDFC spell // land is a spell
    assert p.mana_cost == "{2}{R}" and p.mana_symbols == ["2", "R"]
    assert p.colors == {"R"}
    assert p.oracle_text == "Put any number of cards…\n{T}: Add {R}."


def test_legendary_creature():
    p = Printing(make_entry("Vivi", type_line="Legendary Creature — Wizard")["card"])
    assert p.is_legendary_creature


def test_printing_price_falls_back_from_foil():
    p = Printing({"prices": {"eur": 1.0, "eur_foil": None, "usd": 2.0, "usd_foil": 3.0}})
    assert p.price() == 1.0
    assert p.price(foil=True) == 1.0
    assert p.price("usd", foil=True) == 3.0
    assert Printing({}).price() is None


# -------------------------------------------------------------------- Copies

def test_collection_entry():
    c = Copies(make_entry("Sol Ring", quantity=3, eur=2.0, eur_foil=9.0, language="ja"))
    assert (c.name, c.quantity, c.finish, c.is_foil) == ("Sol Ring", 3, NONFOIL, False)
    assert c.language == "ja" and c.languages == {"ja": 3} and c.language_names == ["Japanese"]
    assert c.price() == 2.0 and c.value == 6.0


def test_foil_and_etched_are_priced_as_foil():
    foil = Copies(make_entry("Sol Ring", foil=True, eur=2.0, eur_foil=9.0))
    assert foil.finish == FOIL and foil.price() == 9.0
    etched = make_entry("Sol Ring", eur=2.0, eur_foil=9.0)
    etched["finish"] = "etched"
    assert Copies(etched).finish == ETCHED and Copies(etched).price() == 9.0


def test_prices_and_printing_keys():
    foil = Copies(make_entry("A", set_code="C21", cn="263", eur=1.0, eur_foil=4.0, foil=True))
    assert foil.price() == 4.0 and foil.printing_key == ("c21", "263", FOIL, "en")
    unpriced = Copies(make_entry("B", eur=None, language="DE"))
    assert unpriced.price() is None and unpriced.value == 0 and unpriced.printing_key[3] == "de"
    no_foil_price = Copies(make_entry("C", eur=3.0, eur_foil=None, foil=True))
    assert no_foil_price.price() == 3.0  # falls back to the regular price
    # a deck card's own set / cn win over its (possibly incomplete) printing
    assert Copies(deck_card(card={"name": "Old"})).printing_key == ("cmm", "410", NONFOIL, "en")
    assert Copies(deck_card(isFoil=True, finish="foil")).printing_key == ("cmm", "410", FOIL, "en")


def test_finish_from_moxfield_s_fields():
    assert Copies({"isFoil": False, "finish": "nonFoil"}).finish == NONFOIL
    assert Copies({"isFoil": True, "finish": ""}).finish == FOIL  # older data: only the flag
    assert Copies({"isFoil": False, "finish": "Etched"}).finish == ETCHED
    assert Copies({"finish": "foil"}).finish == FOIL  # a showcase ref


def test_deck_card_language_defaults_to_the_printing():
    assert Copies(deck_card()).language == "en"
    raw = deck_card()
    raw["card"]["lang"] = "ja"
    assert Copies(raw).language == "ja"


def test_deck_card_uses_its_own_price_when_the_printing_has_none():
    assert Copies(deck_card()).price() == 2.0
    old = deck_card(card={"name": "Sol Ring"})  # cached before prices were kept
    assert Copies(old).price() == 1.5
    assert Copies(old).price("usd") is None


def test_flat_card_is_its_own_printing():
    token = {"name": "Treasure", "set": "tcmm", "cn": "5", "quantity": 2, "type_line": "Token Artifact"}
    c = Copies(token)
    assert c.printing.raw is token
    assert (c.name, c.quantity, c.printing.key) == ("Treasure", 2, "tcmm_5")


def test_collection_tile_language_breakdown():
    tile = make_entry("Sol Ring", quantity=3)
    tile["languages"] = {"en": 2, "ja": 1}
    assert Copies(tile).languages == {"en": 2, "ja": 1}


# ---------------------------------------------- wraps, doesn't copy

def test_wraps_the_dictionary_itself():
    raw = make_entry("Sol Ring", quantity=1)
    c = Copies(raw)
    assert c.raw is raw and c.printing.raw is raw["card"]
    raw["quantity"] = 4  # e.g. a refresh updating the data
    assert c.quantity == 4
    assert c == Copies(raw) and c != Copies(dict(raw))  # equal: the same dictionary
    assert c.with_quantity(2).quantity == 2 and c.quantity == 4


def test_update_prices():
    c = Copies(make_entry("Sol Ring", eur=1.0))
    c.printing.update_prices({"eur": 2.5, "lastUpdatedAtUtc": "2026-12-06T00:00:00Z"})
    assert c.price() == 2.5 and c.printing.prices_updated.startswith("2026-12-06")


def test_unknown_color_identity_is_not_colorless():
    assert Printing({"color_identity": []}).color_identity == set()
    assert Printing({}).color_identity is None


def test_copies_of():
    entries = [make_entry("A"), make_entry("B")]
    assert [c.name for c in copies_of(entries)] == ["A", "B"]
    assert all(c.raw is e for c, e in zip(copies_of(entries), entries))


# ------------------------------------------------- tiles and deck languages

def test_merge_languages_combines_a_printing_s_languages():
    from models.card import merge_languages
    en = make_entry("Surveyor's Scope", quantity=1, language="en")
    fr = make_entry("Surveyor's Scope", quantity=2, language="fr")
    foil = make_entry("Surveyor's Scope", quantity=1, foil=True)
    tiles = merge_languages([en, fr, foil])
    assert [(t.quantity, t.finish, t.languages) for t in tiles] == [
        (3, NONFOIL, {"en": 1, "fr": 2}), (1, FOIL, {"en": 1})]
    assert all(isinstance(t, Copies) for t in tiles)
    assert en["quantity"] == 1 and "languages" not in en  # the entries given aren't changed


def test_deck_cards_by_language(monkeypatch):
    from models import deck_languages
    from models.deck import Deck
    deck = Deck("d1", "Test")
    deck._cards = copies_of([deck_card(quantity=2), deck_card(name="Island", set="dmu", cn="262")])
    answers = {"cmm|410|nonfoil": {"en": 1, "ja": 1}}
    monkeypatch.setattr(deck_languages, "_load", lambda: {"d1": answers})
    shown = deck_languages.cards_by_language(deck)
    assert all(isinstance(c, Copies) for c in shown)
    assert shown[0].languages == {"en": 1, "ja": 1}
    assert shown[1].language == "en" and shown[1].languages == {"en": 1}
    assert "languages" not in deck.cards[0].raw  # the deck's own cards aren't changed
