"""The tag synergy engine (logic.tag_synergy) on made-up decks: tags that
are built together link, tags that aren't don't, and calculate() saves
what models.tag_synergy reads — no downloads, no real tags."""

import random

import pytest

from core import paths
from logic import tag_synergy as synergy
from logic.tag_synergy import engine, sources
from models import card_tags, tag_synergy

GROUPS = {"lifegain": "L", "lifegain-payoff": "P", "removal": "R", "ramp": "M"}
PER_TAG = 15  # different cards per tag (the engine needs min_tag_cards of them)


@pytest.fixture
def made_up(tmp_path, monkeypatch):
    """Tagged cards and 120 decks: half lifegain + payoff, half removal +
    ramp, every deck with filler. Returns (oracle, precons)."""
    monkeypatch.setattr(paths, "CARD_TAGS_PATH", tmp_path / "card_tags.json")
    monkeypatch.setattr(paths, "TAG_INFO_PATH", tmp_path / "tag_info.json")
    monkeypatch.setattr(paths, "TAG_SYNERGY_PATH", tmp_path / "tag_synergy.json")
    card_tags.reload()
    tag_synergy.reload()
    oracle = {}
    for tag, letter in GROUPS.items():
        for i in range(PER_TAG):
            name = f"{letter}{i}"
            oracle[name] = {"name": name, "type_line": "Creature", "color_identity": ["W"]}
            card_tags.add(name, tag)
    for i in range(40):
        oracle[f"F{i}"] = {"name": f"F{i}", "type_line": "Instant", "color_identity": ["W"]}
    rng = random.Random(1)

    def deck(n, letters):
        cards = {f"F{i}": 1 for i in rng.sample(range(40), 20)}
        for letter in letters:
            for i in rng.sample(range(PER_TAG), rng.randint(6, 10)):
                cards[f"{letter}{i}"] = 1
        return {"name": f"Deck {n}", "type": "Commander Deck", "code": "", "date": "", "cards": cards}

    precons = [deck(n, "LP" if n % 2 else "RM") for n in range(120)]
    yield oracle, precons
    card_tags.reload()
    tag_synergy.reload()


def _strength(links, a, b):
    return max((link["strength"] for link in links if {link["a"], link["b"]} == {a, b}), default=0)


def test_tags_built_together_link(made_up):
    oracle, precons = made_up
    steps = []
    analysis = engine.analyse(oracle, precons, [], report=lambda text, done, total: steps.append((done, total)))

    links = synergy.links_data(analysis)["links"]
    # (strength is a rank among the links found, so with two links each is middling)
    assert {frozenset((link["a"], link["b"])) for link in links} == {
        frozenset(("lifegain", "lifegain-payoff")), frozenset(("removal", "ramp"))}
    assert _strength(links, "lifegain", "lifegain-payoff") > 0
    assert _strength(links, "lifegain", "removal") == 0
    assert steps[-1] == (engine.STEPS, engine.STEPS)  # progress ends at the end


def test_calculate_saves_the_links(made_up, monkeypatch, tmp_path):
    oracle, precons = made_up
    monkeypatch.setattr(sources, "load_oracle_cards", lambda *a, **k: oracle)
    monkeypatch.setattr(sources, "load_precons", lambda *a, **k: precons)
    monkeypatch.setattr(paths, "DECKS_DIR", tmp_path / "no decks")

    data = synergy.calculate()

    assert data["decks"] == 120 and data["tags"] == len(GROUPS)
    assert tag_synergy.summary()["links"] == len(data["links"])
    assert tag_synergy.strength("lifegain", "lifegain-payoff") > 0
    assert tag_synergy.strength("lifegain", "removal") == 0


def test_playable_leaves_out_what_isnt_a_deck():
    precons = [{"type": "Commander Deck"}, {"type": "Secret Lair Drop"}, {"type": "Jumpstart"}]
    assert [d["type"] for d in sources.playable(precons)] == ["Commander Deck", "Jumpstart"]
    assert [d["type"] for d in sources.playable(precons, "jumpstart")] == ["Jumpstart"]
