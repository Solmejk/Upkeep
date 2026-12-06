"""card_sort (the Sort menus) and printing keys (matching exact owned
copies — Copies.printing_key)."""

from logic import card_sort
from conftest import make_entry
from models.card import Copies


def test_sort_by_name_ignores_case_and_accents():
    entries = [make_entry("Zombify"), make_entry("éomer"), make_entry("Aang")]
    assert [e.name for e in card_sort.sort_entries(entries, card_sort.SORT_NAME)] == ["Aang", "éomer", "Zombify"]


def test_price_sort_uses_the_foil_price_for_foils():
    cheap = make_entry("Cheap", eur=0.10)
    foil = make_entry("Foil", eur=0.50, eur_foil=5.00, foil=True)  # 5.00 for this copy
    middle = make_entry("Middle", eur=1.00)
    order = card_sort.sort_entries([cheap, foil, middle], card_sort.SORT_PRICE_DESC)
    assert [e.name for e in order] == ["Foil", "Middle", "Cheap"]


def test_unknown_price_counts_as_zero():
    unpriced = make_entry("Unpriced", eur=None)
    cheap = make_entry("Cheap", eur=0.10)
    assert card_sort.sort_entries([cheap, unpriced], card_sort.SORT_PRICE_ASC)[0].name == "Unpriced"
    assert card_sort.sort_entries([unpriced, cheap], card_sort.SORT_PRICE_DESC)[-1].name == "Unpriced"


def test_color_sort_groups():
    land = make_entry("Forest", type_line="Basic Land — Forest", colors=())
    gold = make_entry("Gold", colors=("W", "U"))
    blue = make_entry("Blue", colors=("U",))
    colorless = make_entry("Rock", colors=())
    order = card_sort.sort_entries([land, colorless, gold, blue], card_sort.SORT_COLOR)
    assert [e.name for e in order] == ["Blue", "Gold", "Rock", "Forest"]


def test_printing_key_normalises_finish_and_case():
    assert Copies({"set": "C21", "cn": "263", "isFoil": False, "finish": "nonFoil"}).printing_key ==         ("c21", "263", "nonfoil", "en")
    assert Copies({"set": "c21", "cn": "263", "isFoil": True, "finish": ""}).printing_key ==         ("c21", "263", "foil", "en")
    assert Copies({"set": "c21", "cn": "263", "finish": "Etched", "language": "JA"}).printing_key ==         ("c21", "263", "etched", "ja")


def test_entry_and_deck_card_keys_match_for_the_same_copy():
    entry = make_entry("Sol Ring", set_code="c21", cn="263", foil=True)
    deck_card = {"name": "Sol Ring", "set": "c21", "cn": "263", "isFoil": True, "finish": "foil", "language": "en"}
    assert Copies(entry).printing_key == Copies(deck_card).printing_key
