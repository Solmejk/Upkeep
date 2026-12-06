"""models/card_tags.py and the tag: search."""

import pytest

from logic import card_search
from core import paths
from conftest import make_entry
from models import card_tags


@pytest.fixture(autouse=True)
def tag_file(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "CARD_TAGS_PATH", tmp_path / "card_tags.json")
    card_tags.reload()
    yield tmp_path / "card_tags.json"
    card_tags.reload()


def test_add_remove_and_saved(tag_file):
    card_tags.add("Sol Ring", "ramp")
    card_tags.add("Sol Ring", "  Cheap   artifact ")
    card_tags.add("Sol Ring", "RAMP")  # already there, any case
    assert card_tags.tags_for("Sol Ring") == ["ramp", "Cheap artifact"]
    card_tags.reload()  # read back from disk
    assert card_tags.tags_for("Sol Ring") == ["ramp", "Cheap artifact"]
    card_tags.remove("Sol Ring", "cheap ARTIFACT")
    assert card_tags.tags_for("Sol Ring") == ["ramp"]
    card_tags.remove("Sol Ring", "ramp")
    assert card_tags.tags_for("Sol Ring") == []
    assert card_tags.all_tags() == {}


def test_existing_spelling_is_reused_and_counted():
    card_tags.add("Sol Ring", "Ramp")
    assert card_tags.add("Arcane Signet", "ramp") == "Ramp"
    card_tags.add("Arcane Signet", "trade")
    assert card_tags.all_tags() == {"Ramp": 2, "trade": 1}


def test_empty_tag_is_refused():
    with pytest.raises(ValueError):
        card_tags.add("Sol Ring", " , ")


def _names(query, entries):
    match = card_search.compile_query(query)
    return [e["card"]["name"] for e in entries if match(e)]


def test_tag_search():
    entries = [make_entry("Sol Ring"), make_entry("Arcane Signet"), make_entry("Llanowar Elves")]
    card_tags.add("Sol Ring", "ramp")
    card_tags.add("Sol Ring", "to trade")
    card_tags.add("Arcane Signet", "ramp artifact")
    assert _names("tag:ramp", entries) == ["Sol Ring", "Arcane Signet"]
    assert _names("tag=ramp", entries) == ["Sol Ring"]
    assert _names('tag="TO TRADE"', entries) == ["Sol Ring"]
    assert _names("tag:ramp -tag:trade", entries) == ["Arcane Signet"]
    assert _names("tag:/^ramp$/", entries) == ["Sol Ring"]
    assert _names("is:tagged", entries) == ["Sol Ring", "Arcane Signet"]
    assert _names("-is:tagged", entries) == ["Llanowar Elves"]


def test_tag_search_sees_tags_added_later():
    entries = [make_entry("Sol Ring")]
    match = card_search.compile_query("tag:ramp")
    assert not match(entries[0])
    card_tags.add("Sol Ring", "ramp")
    assert match(entries[0])
