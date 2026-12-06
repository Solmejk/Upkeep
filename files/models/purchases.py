"""Imported purchases (Cardmarket orders — see cardmarket.py), one JSON
file each under data/purchases/. User data, not cache: clear_cache never
touches it.

A purchase is a dict: "id", "name", "seller", "date", "total", ... plus
"entries" — card entries in the same shape as Moxfield collection
entries, so the Collection screen can show a purchase as-is.
"""

from core import cache_io
from core import paths
from models.card import Copies


class PurchaseLine(Copies):
    """One line of a purchase: copies of a printing, plus what the order
    says about them. Wraps the stored entry — setting `removed` changes
    the purchase (save() writes it)."""

    @property
    def purchase_price(self) -> float:
        """What one copy cost (EUR)."""
        return float(self.raw.get("purchasePrice") or 0)

    @property
    def cardmarket_line(self) -> dict:
        """The order's own line for these copies (cardmarket.parse_purchase)
        — Cardmarket's set code, number, condition and language."""
        return self.raw.get("cardmarket") or {}

    @property
    def unresolved(self) -> bool:
        """Scryfall couldn't match the line: no image or price."""
        return bool(self.raw.get("unresolved"))

    @property
    def removed(self) -> int:
        """Copies taken off as not received."""
        return int(self.raw.get("removed", 0))

    @removed.setter
    def removed(self, copies: int):
        if copies:
            self.raw["removed"] = copies
        else:
            self.raw.pop("removed", None)


def list_all() -> list:
    """Every saved purchase, newest first (by order date, then import time)."""
    purchases = []
    if paths.PURCHASES_DIR.exists():
        for path in paths.PURCHASES_DIR.glob("*.json"):
            data = cache_io.read_json(path)
            if data:
                purchases.append(data)
    purchases.sort(key=lambda p: (p.get("date") or "", p.get("imported_at") or ""), reverse=True)
    return purchases


def exists(purchase_id: str) -> bool:
    return paths.purchase_path(purchase_id).exists()


def save(purchase: dict):
    """Writes (or overwrites) a purchase under its "id"."""
    cache_io.write_json(paths.purchase_path(purchase["id"]), purchase, indent=1)


def delete(purchase_id: str):
    path = paths.purchase_path(purchase_id)
    if path.exists():
        path.unlink()


def load(purchase_id: str):
    """One purchase, or None if it doesn't exist."""
    return cache_io.read_json(paths.purchase_path(purchase_id))


def lines(purchase: dict) -> list[PurchaseLine]:
    """Every line of the purchase as ordered (removed copies included)."""
    return [PurchaseLine(e) for e in purchase["entries"]]


def received_entries(purchase: dict) -> list[PurchaseLine]:
    """The purchase's entries minus cards removed as not received (an
    entry's "removed": copies taken off — see PurchasesScreen). Entries
    with nothing left are dropped; the rest are copies with the reduced
    quantity, so the stored entries keep their original count."""
    received = []
    for line in lines(purchase):
        left = line.quantity - line.removed
        if left > 0:
            received.append(line if left == line.quantity else line.with_quantity(left))
    return received
