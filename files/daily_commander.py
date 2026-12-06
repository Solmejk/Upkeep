"""Commander of the day: one legendary creature from your collection,
picked anew each day (the same one all day, also after a restart)."""

import datetime
import random

from models.card import Copies, copies_of


def pick(entries: list, day: datetime.date | None = None) -> Copies | None:
    """The collection entry to show on `day` (today by default), or None
    if you own no legendary creature. Every card name has the same chance,
    however many printings you own; of that card, the printing you have
    the most copies of is shown."""
    by_name: dict[str, Copies] = {}
    for copies in copies_of(entries):
        if not copies.printing.is_legendary_creature:
            continue
        best = by_name.get(copies.name)
        if best is None or copies.quantity > best.quantity:
            by_name[copies.name] = copies
    if not by_name:
        return None
    day = day or datetime.date.today()
    name = random.Random(day.isoformat()).choice(sorted(by_name))  # seeded: stable all day
    return by_name[name]


def copies_owned(entries: list, name: str) -> int:
    """Copies of the card `name` in the collection, all printings."""
    return sum(c.quantity for c in copies_of(entries) if c.name == name)
