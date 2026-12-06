"""Collection prices from Scryfall (scryfall_prices.py): the daily full
fetch, and "only new printings" after a collection refresh / import.
Scryfall is replaced by a fake that records what it was asked for."""

from datetime import date

import pytest

from core import paths
from services import scryfall_prices

TODAY = date.today().isoformat()


@pytest.fixture
def prices_file(monkeypatch, tmp_path):
    path = tmp_path / "collection_prices.json"
    monkeypatch.setattr(paths, "COLLECTION_PRICES_PATH", path)
    return path


@pytest.fixture
def asked(monkeypatch):
    """Every id Scryfall was asked for; each card costs 1.00 EUR."""
    ids = []

    def fake(identifiers, on_batch=None):
        ids.extend(i["id"] for i in identifiers)
        cards = [{"id": i["id"], "prices": {"eur": "1.00"}} for i in identifiers]
        if on_batch:
            on_batch(cards)
        return cards
    monkeypatch.setattr(scryfall_prices.scryfall, "cards_collection", fake)
    return ids


def entries(*ids):
    return [{"card": {"scryfall_id": i}} for i in ids]


def save(fetched, ids):
    from core import cache_io
    cache_io.write_json(paths.COLLECTION_PRICES_PATH,
                        {"fetched": fetched, "prices": {i: {"eur": 0.5} for i in ids}})


def test_due_when_never_fetched_or_fetched_on_an_earlier_day(prices_file):
    assert scryfall_prices.needs_daily_refresh()
    save("2000-01-01", ["a"])
    assert scryfall_prices.needs_daily_refresh()
    save(TODAY, ["a"])
    assert not scryfall_prices.needs_daily_refresh()


def test_daily_fetch_asks_for_everything_once_a_day(prices_file, asked):
    save("2000-01-01", ["a", "b"])
    scryfall_prices.refresh(entries("a", "b", "c"))
    assert sorted(asked) == ["a", "b", "c"]
    assert not scryfall_prices.needs_daily_refresh()
    asked.clear()
    assert scryfall_prices.refresh(entries("a", "b", "c")) == "already fetched today"
    assert asked == []


def test_a_daily_fetch_cut_short_keeps_its_batches_and_resumes(prices_file, monkeypatch):
    save("2000-01-01", ["a", "b", "c"])
    asked = []

    def first_batch_then_429(identifiers, on_batch=None):
        asked.append([i["id"] for i in identifiers])
        on_batch([{"id": "a", "prices": {"eur": "2.00"}}])  # one batch arrives...
        raise RuntimeError("429 Too Many Requests")          # ...then Scryfall refuses
    monkeypatch.setattr(scryfall_prices.scryfall, "cards_collection", first_batch_then_429)
    with pytest.raises(RuntimeError):
        scryfall_prices.refresh(entries("a", "b", "c"))
    kept = scryfall_prices.saved()
    assert kept["prices"]["a"]["eur"] == 2.0      # today's price kept
    assert kept["prices"]["b"] == {"eur": 0.5}    # yesterday's still there meanwhile
    assert scryfall_prices.needs_daily_refresh()  # still due

    def rest(identifiers, on_batch=None):
        asked.append([i["id"] for i in identifiers])
        on_batch([{"id": i["id"], "prices": {"eur": "3.00"}} for i in identifiers])
    monkeypatch.setattr(scryfall_prices.scryfall, "cards_collection", rest)
    scryfall_prices.refresh(entries("a", "b", "c"))
    assert asked[-1] == ["b", "c"]                # resumed: "a" isn't asked again
    assert not scryfall_prices.needs_daily_refresh()


def test_new_cards_only_fetch_just_those_and_keep_the_daily_fetch_due(prices_file, asked):
    save("2000-01-01", ["a", "b"])
    scryfall_prices.refresh(entries("a", "b", "new"), only_new=True)
    assert asked == ["new"]
    assert scryfall_prices.needs_daily_refresh()  # the full fetch still runs today
    asked.clear()
    assert scryfall_prices.refresh(entries("a", "b", "new"), only_new=True) == "no new printings"
    assert asked == []


# --- fetching when Scryfall has new prices (scryfall.prices_updated_at)
MON = "2026-12-01T10:06:31.469+00:00"
TUE = "2026-12-02T10:05:02.112+00:00"


def test_a_new_scryfall_update_is_fetched_even_the_same_day(prices_file, asked):
    save("2000-01-01", ["a"])
    assert scryfall_prices.needs_daily_refresh(MON)
    scryfall_prices.refresh(entries("a"), scryfall_updated=MON)
    assert asked == ["a"]
    assert not scryfall_prices.needs_daily_refresh(MON)  # nothing new since
    asked.clear()
    assert scryfall_prices.refresh(entries("a"), scryfall_updated=MON).startswith("no new prices")
    assert asked == []
    # Scryfall publishes later the same day: fetched again, though it's still today
    assert scryfall_prices.needs_daily_refresh(TUE)
    summary = scryfall_prices.refresh(entries("a"), scryfall_updated=TUE)
    assert asked == ["a"] and "Scryfall's prices of 2026-12-02 10:05 UTC" in summary
    assert scryfall_prices.saved()["scryfall_updated"] == TUE


def test_a_stalled_scryfall_is_not_fetched_again_on_a_new_day(prices_file, asked):
    from core import cache_io
    cache_io.write_json(paths.COLLECTION_PRICES_PATH,
                        {"fetched": "2000-01-01", "scryfall_updated": MON, "prices": {"a": {"eur": 0.5}}})
    assert not scryfall_prices.needs_daily_refresh(MON)  # an earlier day, but the same prices
    assert scryfall_prices.needs_daily_refresh()         # unknown (check failed): by the calendar


def test_new_cards_keep_the_scryfall_marker(prices_file, asked):
    scryfall_prices.refresh(entries("a"), scryfall_updated=MON)
    scryfall_prices.refresh(entries("a", "new"), only_new=True)
    assert asked == ["a", "new"]
    assert scryfall_prices.saved()["scryfall_updated"] == MON


def test_a_cut_short_fetch_resumes_only_for_the_same_scryfall_prices(prices_file, monkeypatch):
    save("2000-01-01", ["a", "b"])
    asked = []

    def first_batch_then_fail(identifiers, on_batch=None):
        asked.append([i["id"] for i in identifiers])
        on_batch([{"id": "a", "prices": {"eur": "2.00"}}])
        raise RuntimeError("network down")
    monkeypatch.setattr(scryfall_prices.scryfall, "cards_collection", first_batch_then_fail)
    with pytest.raises(RuntimeError):
        scryfall_prices.refresh(entries("a", "b"), scryfall_updated=MON)

    def everything(identifiers, on_batch=None):
        asked.append([i["id"] for i in identifiers])
        on_batch([{"id": i["id"], "prices": {"eur": "3.00"}} for i in identifiers])
    monkeypatch.setattr(scryfall_prices.scryfall, "cards_collection", everything)
    scryfall_prices.refresh(entries("a", "b"), scryfall_updated=TUE)  # newer prices meanwhile
    assert asked[-1] == ["a", "b"]  # "a" from the older prices is fetched again


def test_daily_prices_only_logs_and_fetches_when_scryfall_has_new_prices(prices_file, asked, monkeypatch):
    from services import sync

    class FakeUser:
        username = "tester"
        collection = type("C", (), {"cards": entries("a")})()
    logged = []
    monkeypatch.setattr(sync.sync_log, "logged", lambda kind, source, user, job: logged.append(source) or job())
    monkeypatch.setattr(sync, "_record_prices", lambda user: None)
    monkeypatch.setattr(sync.scryfall, "prices_updated_at", lambda: MON)
    assert sync.daily_prices(FakeUser()) is not None
    assert logged == ["Daily prices"] and asked == ["a"]
    assert sync.daily_prices(FakeUser()) is None  # nothing new: no log line, no fetch
    assert logged == ["Daily prices"] and asked == ["a"]
