"""daily_commander.py: Home's commander of the day."""

import datetime

import daily_commander


def _entry(name, type_line, quantity=1, set_code="abc"):
    return {"quantity": quantity, "card": {"name": name, "type_line": type_line, "set": set_code}}


ENTRIES = [
    _entry("Atraxa, Praetors' Voice", "Legendary Creature — Phyrexian Angel Horror"),
    _entry("Atraxa, Praetors' Voice", "Legendary Creature — Phyrexian Angel Horror", 3, "xyz"),
    _entry("Sol Ring", "Artifact"),
    _entry("Jace, the Mind Sculptor", "Legendary Planeswalker — Jace"),
    _entry("Delver of Secrets", "Creature — Human Wizard // Creature — Human Insect"),
    _entry("Brisela, Voice of Nightmares", "Legendary Creature — Eldrazi Angel"),
    _entry("Westvale Abbey", "Land // Legendary Creature — Eldrazi Horror"),  # back face only
    _entry("Edgar Markov", "Legendary Creature — Human Knight"),
]


def test_only_legendary_creatures_by_front_face():
    days = [datetime.date(2026, 1, 1) + datetime.timedelta(n) for n in range(60)]
    picked = {daily_commander.pick(ENTRIES, d)["card"]["name"] for d in days}
    assert picked == {"Atraxa, Praetors' Voice", "Brisela, Voice of Nightmares", "Edgar Markov"}


def test_same_pick_all_day_and_order_does_not_matter():
    day = datetime.date(2026, 12, 3)
    first = daily_commander.pick(ENTRIES, day)
    assert daily_commander.pick(list(reversed(ENTRIES)), day)["card"]["name"] == first["card"]["name"]


def test_printing_with_most_copies_is_shown():
    only_atraxa = ENTRIES[:2]
    assert daily_commander.pick(only_atraxa, datetime.date(2026, 5, 5))["card"]["set"] == "xyz"
    assert daily_commander.copies_owned(ENTRIES, "Atraxa, Praetors' Voice") == 4


def test_no_legendary_creatures():
    assert daily_commander.pick([_entry("Sol Ring", "Artifact")]) is None
    assert daily_commander.pick([]) is None
