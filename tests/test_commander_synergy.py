"""The commander of the day's partners: collection cards ranked by how
strongly their tags link to the commander's (models.tag_synergy links,
logic.commander_synergy)."""

import json

import pytest
from conftest import make_entry

from core import paths
from logic import commander_synergy
from models import card_tags, tag_synergy
from models.card import as_copies


@pytest.fixture
def tagged(tmp_path, monkeypatch):
    """Tags and links in a temporary data folder. Returns tag(name, *tags)."""
    monkeypatch.setattr(paths, "CARD_TAGS_PATH", tmp_path / "card_tags.json")
    monkeypatch.setattr(paths, "TAG_INFO_PATH", tmp_path / "tag_info.json")
    monkeypatch.setattr(paths, "TAG_SYNERGY_PATH", tmp_path / "tag_synergy.json")
    (tmp_path / "tag_synergy.json").write_text(json.dumps({"links": [
        {"a": "lifegain-payoff", "b": "lifegain", "strength": 90, "type": "mutual, A leans on B"},
        {"a": "blink", "b": "etb", "strength": 40, "type": "A needs B"},
    ]}))
    card_tags.reload()
    tag_synergy.reload()
    yield lambda name, *tags: [card_tags.add(name, t) for t in tags]
    card_tags.reload()
    tag_synergy.reload()


def test_partners_rank_by_linked_tags(tagged):
    tagged("Commander", "Lifegain", "ETB")
    tagged("Payoff", "Lifegain-Payoff")   # mutual link: full strength from the lifegain side
    tagged("Blinker", "Blink")            # one-way blink → etb: half, read from the etb side
    tagged("Unlinked", "Removal")
    tagged("Off colour", "Lifegain-Payoff")
    commander = as_copies(make_entry("Commander", type_line="Legendary Creature — Elf", colors=("W",)))
    entries = [make_entry("Payoff", colors=("W",)), make_entry("Blinker", colors=("W",)),
               make_entry("Unlinked", colors=("W",)), make_entry("Off colour", colors=("B",)),
               make_entry("Commander", colors=("W",))]

    partners = commander_synergy.best_partners(commander, entries)

    assert [(p.copies.name, p.score) for p in partners] == [("Payoff", 90.0), ("Blinker", 20.0)]
    assert partners[0].reason == ("Lifegain", "Lifegain-Payoff")


def test_covering_more_themes_scores_higher(tagged):
    tagged("Commander", "Lifegain", "ETB")
    tagged("Payoff", "Lifegain-Payoff")             # one theme: 90
    tagged("Both", "Lifegain-Payoff", "Blink")      # two themes: (90 + 20) * 1.25
    tagged("Same tag", "Lifegain")                  # the theme's own tag: SHARED_TAG
    tagged("Two for one", "Lifegain-Payoff", "Lifegain")  # one theme twice: only its best link
    commander = as_copies(make_entry("Commander", colors=("W",)))
    entries = [make_entry(n, colors=("W",)) for n in ("Payoff", "Both", "Same tag", "Two for one")]

    partners = commander_synergy.best_partners(commander, entries, count=4)

    scores = {p.copies.name: p.score for p in partners}
    assert scores == {"Both": 137.5, "Payoff": 90.0, "Two for one": 90.0,
                      "Same tag": commander_synergy.SHARED_TAG}
    assert partners[0].copies.name == "Both"
    assert partners[0].links == [("Lifegain", "Lifegain-Payoff"), ("ETB", "Blink")]


def test_no_links_file_means_no_partners(tagged, tmp_path):
    (tmp_path / "tag_synergy.json").unlink()
    tag_synergy.reload()
    tagged("Commander", "Lifegain")
    tagged("Payoff", "Lifegain-Payoff")
    commander = as_copies(make_entry("Commander", colors=("W",)))
    assert commander_synergy.best_partners(commander, [make_entry("Payoff", colors=("W",))]) == []
