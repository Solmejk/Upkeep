"""scryfall.cards_collection: the heavy 75-card lookups go out at most
1 per second (Scryfall gave 60 s penalties at 2/s). No network: _send is faked."""

import time

from services import scryfall


class _Response:
    def raise_for_status(self):
        pass

    def json(self):
        return {"data": []}


def test_collection_lookups_are_a_second_apart(monkeypatch):
    sent = []
    monkeypatch.setattr(scryfall, "_send", lambda *a, **k: sent.append(time.monotonic()) or _Response())
    monkeypatch.setattr(scryfall, "_collection_limiter", scryfall.RateLimiter(interval=scryfall.COLLECTION_INTERVAL))
    scryfall.cards_collection([{"id": str(i)} for i in range(3 * scryfall.COLLECTION_BATCH)])
    assert len(sent) == 3
    gaps = [b - a for a, b in zip(sent, sent[1:])]
    assert all(gap >= scryfall.COLLECTION_INTERVAL - 0.02 for gap in gaps), gaps
