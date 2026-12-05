"""Commander of the day: one legendary creature from your collection,
picked anew each day (the same one all day, also after a restart)."""

import datetime
import random

from card_fields import front_type


def is_commander(card: dict) -> bool:
    """A legendary creature (by its front face)."""
    front = front_type(card)
    return "Legendary" in front and "Creature" in front


def pick(entries: list[dict], day: datetime.date | None = None) -> dict | None:
    """The collection entry ({"card": ..., "quantity": ...}) to show on
    `day` (today by default), or None if you own no legendary creature.
    Every card name has the same chance, however many printings you own;
    of that card, the printing you have the most copies of is shown."""
    by_name: dict[str, dict] = {}
    for entry in entries:
        card = entry.get("card") or {}
        if not is_commander(card):
            continue
        best = by_name.get(card["name"])
        if best is None or entry.get("quantity", 0) > best.get("quantity", 0):
            by_name[card["name"]] = entry
    if not by_name:
        return None
    day = day or datetime.date.today()
    name = random.Random(day.isoformat()).choice(sorted(by_name))  # seeded: stable all day
    return by_name[name]


def copies_owned(entries: list[dict], name: str) -> int:
    """Copies of the card `name` in the collection, all printings."""
    return sum(e.get("quantity", 0) for e in entries if (e.get("card") or {}).get("name") == name)
