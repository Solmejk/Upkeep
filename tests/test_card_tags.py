"""models/card_tags.py and the tag: search."""

import pytest

from logic import card_search
from core import paths
from conftest import make_entry
from models import card_tags


@pytest.fixture(autouse=True)
def tag_file(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "CARD_TAGS_PATH", tmp_path / "card_tags.json")
    monkeypatch.setattr(paths, "TAG_INFO_PATH", tmp_path / "tag_info.json")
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
    assert _names("tag:ramp", entries) == ["Sol Ring"]  # the whole tag, not "ramp artifact"
    assert _names("tag:RAMP", entries) == ["Sol Ring"]
    assert _names("tag=ramp", entries) == ["Sol Ring"]
    assert _names('tag:"TO TRADE"', entries) == ["Sol Ring"]
    assert _names("tag:trade", entries) == []
    assert _names("tag:/ramp/", entries) == ["Sol Ring", "Arcane Signet"]  # regex: part of a tag
    assert _names("tag:/ramp/ -tag:/trade/", entries) == ["Arcane Signet"]
    assert _names("is:tagged", entries) == ["Sol Ring", "Arcane Signet"]
    assert _names("-is:tagged", entries) == ["Llanowar Elves"]


def test_tag_search_sees_tags_added_later():
    entries = [make_entry("Sol Ring")]
    match = card_search.compile_query("tag:ramp")
    assert not match(entries[0])
    card_tags.add("Sol Ring", "ramp")
    assert match(entries[0])


def test_parents_and_descriptions_are_saved():
    card_tags.add("Sol Ring", "ramp")
    card_tags.add("Tymna the Weaver", "Saboteur")
    card_tags.set_parent("saboteur", "Card advantage")  # a new tag, only a heading
    card_tags.set_parent("Card ADVANTAGE", "Value")
    card_tags.set_description("SABOTEUR", "  Draws   when it\n hits a player ")
    card_tags.reload()  # read back from disk
    assert card_tags.parents_of("Saboteur") == ["Card advantage"]
    assert card_tags.description_of("saboteur") == "Draws when it hits a player"
    assert card_tags.paths_to("saboteur") == [["Value", "Card advantage", "Saboteur"]]
    assert card_tags.known_tags() == {"ramp": 1, "Saboteur": 1, "Card advantage": 0, "Value": 0}
    assert card_tags.children_of("") == ["ramp", "Value"]
    assert card_tags.descendants("value") == ["Card advantage", "Saboteur"]
    assert card_tags.parents() == ["Card advantage", "Value"]
    # a heading tag is reused as written when it's put on a card
    assert card_tags.add("Sol Ring", "card advantage") == "Card advantage"
    card_tags.set_parent("Saboteur", "")
    assert card_tags.parents_of("Saboteur") == []


def test_parent_loops_are_refused():
    card_tags.set_parent("Saboteur", "Card advantage")
    with pytest.raises(ValueError):
        card_tags.set_parent("Card advantage", "saboteur")
    with pytest.raises(ValueError):
        card_tags.set_parent("Saboteur", "SABOTEUR")
    assert card_tags.parents_of("Card advantage") == []


def test_create_heading_tag():
    assert card_tags.create("  Removal ") == "Removal"
    assert card_tags.known_tags() == {"Removal": 0}
    assert card_tags.all_tags() == {}


def test_rename_everywhere():
    card_tags.add("Tymna the Weaver", "Saboteur")
    card_tags.add("Sol Ring", "saboteur")
    card_tags.add("Sol Ring", "ramp")
    card_tags.set_parent("Saboteur", "Card advantage")
    card_tags.set_parent("Card advantage", "Value")
    card_tags.set_description("Card advantage", "More cards")
    assert card_tags.rename("card advantage", "  Card  draw ") == "Card draw"
    assert card_tags.rename("SABOTEUR", "Saboteurs") == "Saboteurs"
    card_tags.reload()  # read back from disk
    assert card_tags.tags_for("Sol Ring") == ["Saboteurs", "ramp"]
    assert card_tags.paths_to("saboteurs") == [["Value", "Card draw", "Saboteurs"]]
    assert card_tags.description_of("card draw") == "More cards"
    assert "Card advantage" not in card_tags.known_tags()
    assert card_tags.rename("ramp", "RAMP") == "RAMP"  # only the case
    assert card_tags.tags_for("Sol Ring") == ["Saboteurs", "RAMP"]
    with pytest.raises(ValueError):
        card_tags.rename("RAMP", "value")  # taken
    with pytest.raises(ValueError):
        card_tags.rename("RAMP", "  ")


def test_tag_search_finds_children():
    entries = [make_entry("Tymna the Weaver"), make_entry("Sol Ring"), make_entry("Rhystic Study")]
    card_tags.add("Tymna the Weaver", "Saboteur")
    card_tags.add("Sol Ring", "ramp")
    card_tags.add("Rhystic Study", "Card advantage")
    card_tags.set_parent("Saboteur", "Card advantage")
    assert _names('tag="card advantage"', entries) == ["Tymna the Weaver", "Rhystic Study"]
    assert _names("tag:/advantage/", entries) == ["Tymna the Weaver", "Rhystic Study"]
    assert _names("tag=saboteur", entries) == ["Tymna the Weaver"]  # not upwards
    assert _names('-tag:"card advantage"', entries) == ["Sol Ring"]
    card_tags.set_parent("Saboteur", "")  # seen right away
    assert _names('tag:"card advantage"', entries) == ["Rhystic Study"]


def test_delete_tag():
    card_tags.add("Sol Ring", "ramp")
    card_tags.add("Arcane Signet", "Ramp")
    card_tags.add("Arcane Signet", "rock")
    card_tags.set_parent("rock", "ramp")
    card_tags.set_parent("ramp", "Mana")
    assert card_tags.delete("RAMP") == 2
    card_tags.reload()
    assert card_tags.tags_for("Sol Ring") == []
    assert card_tags.tags_for("Arcane Signet") == ["rock"]
    assert card_tags.parents_of("rock") == ["Mana"]  # moved up
    assert "ramp" not in {t.lower() for t in card_tags.known_tags()}


def test_rule_tags_and_untags():
    card_tags.add("Sol Ring", "Magecraft")  # by hand: never taken off by the rule
    card_tags.set_rule("Magecraft", "o:instant")
    checked = {"Sol Ring", "Archmage Emeritus", "Witherbloom Apprentice", "Llanowar Elves"}
    assert card_tags.apply_rule("magecraft", {"Archmage Emeritus", "Witherbloom Apprentice"}, checked) == (2, 0)
    assert card_tags.tags_for("Archmage Emeritus") == ["Magecraft"]
    # taken off by hand: the rule leaves it alone
    card_tags.remove("Witherbloom Apprentice", "magecraft")
    assert card_tags.apply_rule("Magecraft", {"Archmage Emeritus", "Witherbloom Apprentice"}, checked) == (0, 0)
    assert card_tags.tags_for("Witherbloom Apprentice") == []
    # no longer matching: the rule's own tag goes, the hand-made one stays
    assert card_tags.apply_rule("Magecraft", set(), checked) == (0, 1)
    assert card_tags.tags_for("Archmage Emeritus") == []
    assert card_tags.tags_for("Sol Ring") == ["Magecraft"]
    # a card not checked (e.g. sold) keeps it
    card_tags.apply_rule("Magecraft", {"Archmage Emeritus"}, checked)
    card_tags.apply_rule("Magecraft", set(), {"Sol Ring"})
    assert card_tags.tags_for("Archmage Emeritus") == ["Magecraft"]
    card_tags.reload()
    assert card_tags.rule_of("magecraft") == "o:instant"
    # removing the rule takes back what it tagged
    card_tags.set_rule("Magecraft", "")
    assert card_tags.tags_for("Archmage Emeritus") == []
    assert card_tags.tags_for("Sol Ring") == ["Magecraft"]
    assert card_tags.tags_with_rules() == {}


def test_several_parents():
    card_tags.add("Tymna the Weaver", "Saboteur")
    card_tags.add("Rhystic Study", "Card advantage")
    card_tags.add("Lightning Bolt", "Combat")
    card_tags.set_parent("Saboteur", "Card advantage")
    card_tags.add_parent("saboteur", "COMBAT")
    card_tags.add_parent("Saboteur", "combat")  # already there
    card_tags.set_parent("Card advantage", "Value")
    card_tags.reload()  # read back from disk
    assert card_tags.parents_of("Saboteur") == ["Card advantage", "Combat"]
    assert card_tags.children_of("combat") == ["Saboteur"]
    assert card_tags.children_of("card advantage") == ["Saboteur"]
    assert card_tags.children_of("") == ["Combat", "Value"]
    assert card_tags.paths_to("Saboteur") == [["Value", "Card advantage", "Saboteur"], ["Combat", "Saboteur"]]
    assert card_tags.with_parents("Saboteur") == ["Saboteur", "Card advantage", "Combat", "Value"]
    assert card_tags.parents() == ["Card advantage", "Combat", "Value"]
    # search finds it under either parent
    entries = [make_entry("Tymna the Weaver"), make_entry("Rhystic Study"), make_entry("Lightning Bolt")]
    assert _names("tag:combat", entries) == ["Tymna the Weaver", "Lightning Bolt"]
    assert _names("tag:value", entries) == ["Tymna the Weaver", "Rhystic Study"]
    # loops are refused through any parent
    with pytest.raises(ValueError):
        card_tags.add_parent("Value", "Saboteur")
    # dragging out of one parent into another keeps the third
    card_tags.move_parent("Saboteur", "Combat", "Value")
    assert card_tags.parents_of("Saboteur") == ["Card advantage", "Value"]
    card_tags.move_parent("Saboteur", "Value", "")  # dropped on the empty space
    assert card_tags.parents_of("Saboteur") == ["Card advantage"]
    with pytest.raises(ValueError):
        card_tags.move_parent("Value", "", "saboteur")
    assert card_tags.parents_of("Value") == []
    card_tags.remove_parent("Saboteur", "card advantage")
    assert card_tags.parents_of("Saboteur") == []
    # deleting a tag moves its children up to all its parents
    card_tags.add_parent("Saboteur", "Card advantage")
    card_tags.add_parent("Card advantage", "Combat")
    card_tags.delete("Card advantage")
    assert card_tags.parents_of("Saboteur") == ["Value", "Combat"]
    # renaming a parent renames it in every child's list
    card_tags.rename("combat", "Fighting")
    assert card_tags.parents_of("Saboteur") == ["Value", "Fighting"]


def test_old_single_parent_files_still_load(tag_file):
    import json
    from core import paths as p
    p.TAG_INFO_PATH.write_text(json.dumps({"Saboteur": {"parent": "Card advantage", "description": "x"}}),
                               encoding="utf-8")
    card_tags.reload()
    assert card_tags.parents_of("Saboteur") == ["Card advantage"]
    assert card_tags.description_of("Saboteur") == "x"


def test_tagged_card_count():
    card_tags.add("Sol Ring", "ramp")
    card_tags.add("Sol Ring", "rock")
    card_tags.add("Arcane Signet", "ramp")
    card_tags.create("Heading")
    assert card_tags.tagged_card_count() == 2
    assert card_tags.tagged_names() == {"Sol Ring", "Arcane Signet"}
