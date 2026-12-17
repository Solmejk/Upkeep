"""logic/set_completion.py: how much of each set you own."""

import time

from conftest import make_entry
from core import paths
from logic import set_completion
from models.card import copies_of

SETS = {
    "fin": {"code": "fin", "name": "Final Fantasy", "type": "expansion", "released": "2025-06-13",
            "count": 598, "printed": 309, "digital": False, "icon": "https://svgs.scryfall.io/sets/fin.svg"},
    "cmd": {"code": "cmd", "name": "Commander", "type": "commander", "released": "2011-06-17",
            "count": 318, "printed": 0, "digital": False, "icon": ""},
    "mtga": {"code": "mtga", "name": "Arena", "type": "alchemy", "released": "2020-01-01",
             "count": 50, "printed": 0, "digital": True, "icon": ""},
}


def _by_code(rows):
    return {r.code: r for r in rows}


def test_counts_different_numbers_main_set_and_variants():
    cards = copies_of([
        make_entry("A", set_code="FIN", cn="1"),
        make_entry("A", set_code="fin", cn="1", foil=True, language="ja"),  # same card: counts once
        make_entry("B", set_code="fin", cn="309"),
        make_entry("C", set_code="fin", cn="400"),  # a variant, after the main set
        make_entry("D", set_code="fin", cn="12a"),  # not a plain number: variant
    ])
    fin = _by_code(set_completion.progress(cards, SETS))["fin"]
    assert (fin.owned, fin.total) == (4, 598)
    assert (fin.main_owned, fin.main_total) == (2, 309)
    assert fin.name == "Final Fantasy" and fin.set_type == "expansion"


def test_no_base_size_uses_card_count():
    cards = copies_of([make_entry("A", set_code="cmd", cn="5")])
    cmd = _by_code(set_completion.progress(cards, SETS))["cmd"]
    assert (cmd.main_owned, cmd.main_total) == (1, 318)


def test_unowned_paper_sets_listed_digital_left_out():
    rows = _by_code(set_completion.progress([], SETS))
    assert rows["fin"].owned == 0 and "cmd" in rows and "mtga" not in rows


def test_set_unknown_to_the_list_still_shows():
    entry = make_entry("A", set_code="zzz", cn="1")
    entry["card"]["set_name"] = "Brand New Set"
    row = _by_code(set_completion.progress(copies_of([entry]), SETS))["zzz"]
    assert (row.name, row.owned, row.total, row.main_total) == ("Brand New Set", 1, 0, 0)


def test_needs_fetch(monkeypatch):
    cards = copies_of([make_entry("A", set_code="fin")])
    now = time.time()
    assert set_completion.needs_fetch({}, 0, cards)
    assert not set_completion.needs_fetch(SETS, now - 3600, cards)
    assert set_completion.needs_fetch(SETS, now - set_completion.MAX_AGE - 1, cards)
    new = copies_of([make_entry("A", set_code="zzz")])
    assert not set_completion.needs_fetch(SETS, now - 3600, new)  # fetched today: wait
    assert set_completion.needs_fetch(SETS, now - set_completion.MISSING_RETRY - 1, new)
    # a list cached before set symbols were kept: fetched again once
    old = {code: {k: v for k, v in s.items() if k != "icon"} for code, s in SETS.items()}
    assert set_completion.needs_fetch(old, now - 3600, cards)


def test_icon_url_without_cache_buster():
    compact = set_completion._compact({"code": "fin", "icon_svg_uri": "https://svgs.scryfall.io/sets/fin.svg?1749441600"})
    assert compact["icon"] == "https://svgs.scryfall.io/sets/fin.svg"
    rows = _by_code(set_completion.progress([], SETS))
    assert rows["fin"].icon_url == "https://svgs.scryfall.io/sets/fin.svg"


def test_fetch_merges_mtgjson_base_sizes(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "SETS_PATH", tmp_path / "sets.json")
    monkeypatch.setattr(set_completion.scryfall, "all_sets", lambda: [
        {"code": "fin", "name": "Final Fantasy", "set_type": "expansion", "card_count": 598},
        {"code": "neo", "name": "Kamigawa", "set_type": "expansion", "card_count": 512, "printed_size": 302}])
    monkeypatch.setattr(set_completion.mtgjson, "base_set_sizes", lambda: {"fin": 309})
    sets = set_completion.fetch_sets()
    assert sets["fin"]["printed"] == 309 and sets["neo"]["printed"] == 302
    cached, fetched = set_completion.cached_sets()
    assert cached == sets and fetched > time.time() - 60


def test_fetch_without_mtgjson_retries_next_day(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "SETS_PATH", tmp_path / "sets.json")
    monkeypatch.setattr(set_completion.scryfall, "all_sets",
                        lambda: [{"code": "fin", "name": "Final Fantasy", "card_count": 598}])

    def down():
        raise OSError("offline")
    monkeypatch.setattr(set_completion.mtgjson, "base_set_sizes", down)
    sets = set_completion.fetch_sets()
    assert sets["fin"]["printed"] == 0
    cached, fetched = set_completion.cached_sets()
    age = time.time() - fetched
    assert age >= set_completion.MAX_AGE - set_completion.MISSING_RETRY - 5
    assert not set_completion.needs_fetch(cached, fetched, [])  # not right away …
    assert set_completion.needs_fetch(cached, fetched - set_completion.MISSING_RETRY - 1, [])  # … but a day later


# ------------------------------------------------------------ one set's cards

def test_number_order():
    numbers = ["10", "2", "12a", "12", "★1", "1"]
    assert sorted(numbers, key=set_completion.number_key) == ["1", "2", "10", "12", "12a", "★1"]


def test_missing_entries_by_number():
    cards = [{"name": "A", "cn": "1"}, {"name": "B", "cn": "2"}, {"name": "A", "cn": "300"}]
    missing = set_completion.missing_entries({"1"}, cards)
    assert [e["card"]["cn"] for e in missing] == ["2", "300"]
    assert all(e["quantity"] == 0 and e["missing"] for e in missing)
    assert set_completion.in_main_set("2", 299) and not set_completion.in_main_set("300", 299)


def test_fetch_set_cards_caches_and_skips_digital(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "SET_CARDS_DIR", tmp_path / "set_cards")
    asked = []

    def search(query, **kwargs):
        asked.append(query)
        return [{"id": "x1", "name": "A", "set": "fin", "collector_number": "1"},
                {"id": "x2", "name": "B", "set": "fin", "collector_number": "2", "digital": True}]
    monkeypatch.setattr(set_completion.scryfall, "search", search)
    assert set_completion.cached_set_cards("FIN") == (None, 0)
    cards = set_completion.fetch_set_cards("fin")
    assert asked == ["e:fin include:variations"]
    assert [(c["name"], c["cn"], c["scryfall_id"]) for c in cards] == [("A", "1", "x1")]
    cached, fetched = set_completion.cached_set_cards("FIN")
    assert cached == cards and fetched > time.time() - 60
