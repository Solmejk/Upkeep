"""Clearing the cache by category, all of it, and the full reset — on a
made-up cache / data folder in a temporary directory."""

import pytest

from core import clear_cache, paths


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """A cache and data folder with one of every kind of file Upkeep keeps."""
    cache, data = tmp_path / "cache", tmp_path / "data"
    names = {
        "CACHE_DIR": cache, "IMAGES_DIR": cache / "images", "DECKS_DIR": cache / "decks",
        "DATA_DIR": data,
        "COLLECTION_PRICES_PATH": cache / "collection_prices.json",
        "SETS_PATH": cache / "scryfall_sets.json", "SET_CARDS_DIR": cache / "set_cards",
        "SAVED_AVAILABILITY_DECKS_PATH": cache / "saved_availability_decks.json",
        "DECK_STATES_PATH": cache / "deck_states.json", "SYNC_LOG_PATH": cache / "sync_log.txt",
    }
    for name, value in names.items():
        monkeypatch.setattr(paths, name, value)
        if hasattr(clear_cache, name):  # imported by name there
            monkeypatch.setattr(clear_cache, name, value)
    for folder in ("images", "decks", "set_cards", "updates", "tag_synergy"):
        (cache / folder).mkdir(parents=True)
        (cache / folder / "x.json").write_text("{}")
    for file in ("collection_abc.json", "collection_prices.json", "decks_me.json", "user_me.json",
                 "scryfall_sets.json", "saved_availability_decks.json", "deck_states.json",
                 "sync_log.txt", "session.json"):
        (cache / file).write_text("{}")
    (data / "purchases").mkdir(parents=True)
    (data / "card_tags.json").write_text("{}")
    return cache, data


def test_the_categories_clear_every_cache_file_but_the_login(folders):
    cache, _ = folders
    for name in clear_cache.CATEGORIES:
        clear_cache.clear(name)
    assert sorted(p.name for p in cache.iterdir()) == ["session.json"]


def test_one_category_leaves_the_rest(folders):
    cache, _ = folders
    clear_cache.clear("saved")
    assert not (cache / "saved_availability_decks.json").exists()
    assert not (cache / "deck_states.json").exists()
    assert (cache / "collection_abc.json").exists()


def test_reset_deletes_the_cache_and_your_data(folders, monkeypatch):
    cache, data = folders
    from services import moxfield
    forgot = []
    monkeypatch.setattr(moxfield, "clear_user_agent", lambda: forgot.append(True))
    clear_cache.reset_app()
    assert not cache.exists() and not data.exists()
    assert forgot  # the Moxfield access too (it may live in the system keychain)
