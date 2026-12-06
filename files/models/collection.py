"""Collection: one Moxfield collection's card list. Loaded from cache or
fetched fresh — see load() for the two modes.
"""

from core import cache_io
from services import moxfield
from core import paths
from core import progress
from services import scryfall_prices
from models.card import Copies, copies_of


class Collection:
    def __init__(self, collection_id):
        """collection_id: the Moxfield public ID of this collection, or
        "-1" for "no collection" (e.g. a logged-out placeholder — see
        MTGApp.collection). Starts empty — call load() to populate."""
        self._collection_id = collection_id
        self._cards = []
        self._total_cards = 0

    @property
    def cards(self) -> list[Copies]:
        """Every collection entry, as Copies: one printing in one finish
        and one language, with how many you own (Moxfield's entries,
        wrapped — see models.card)."""
        return self._cards

    @property
    def total_cards(self):
        return self._total_cards

    def load(self, force=False):
        """Populates cards/total_cards. force: False reads the cached
        collection_<id>.json if present (leaves the collection empty if
        not cached yet); True fetches the full collection from Moxfield's
        search API and overwrites the cache. A collection_id of "-1" (no
        real collection) makes the force branch a no-op."""
        path = paths.collection_cache_path(self._collection_id)

        if not force:
            data = cache_io.read_json(path)
            if data is None:
                return
        else:
            if self._collection_id == "-1":
                return
            data = self._fetch_all_pages()
            if data is None:
                return
            cache_io.write_json(path, data)

        self._total_cards = data["totalOverall"]
        scryfall_prices.apply(data["data"])
        self._cards = copies_of(data["data"])  # Scryfall's (fresher) prices over Moxfield's

    def _fetch_all_pages(self):
        """Fetches every page of the collection from Moxfield's search API
        and returns the first page's response with "data" replaced by all
        pages' entries combined, or None if the collection is empty.
        Moxfield rejects pageSize 0 and caps pages at 100 entries, so the
        full collection takes one request per page — one after another,
        at Moxfield's 1 request per second (see moxfield.py)."""
        with progress.stage("Collection pages", total=1, step_seconds=moxfield.REQUEST_INTERVAL) as step:
            data = moxfield.fetch_collection_page(self._collection_id, 1)
            if data == {}:
                return None
            pages = data.get("totalPages", 1)
            step.update(1, total=pages)

            for page in range(2, pages + 1):
                data["data"].extend(moxfield.fetch_collection_page(self._collection_id, page)["data"])
                step.update(page)

        return data
