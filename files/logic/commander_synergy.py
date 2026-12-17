"""The cards in your collection that go best with a commander, by tag
synergy: how strongly each card's tags are linked to the commander's
tags in real decks (models.tag_synergy, calculated in Settings → Cards →
Tag synergy).

Each of the commander's own tags is a theme (the tag with its parent
tags). A card covers a theme when one of its tags (or their parents) is
linked to the theme — read from the commander's side, "a deck built
around this theme wants that tag" — or is the theme's tag itself
(SHARED_TAG). Per theme only the card's best link counts, so a card
with many tags for one theme isn't counted twice; the themes covered
are added up and the sum grows by BREADTH_BONUS for every theme beyond
the first — a card that fits more of the commander scores higher than
one that fits a single theme slightly better.

Only cards that fit the commander's colour identity count; lands and the
commander itself don't. Cards with the same score are put in an order
of their own for each commander (seeded by its name), so a tie doesn't
always go to the start of the alphabet.
"""

import random
from dataclasses import dataclass, field

from models import card_tags, tag_synergy
from models.card import Copies, copies_of

SHARED_TAG = 50.0     # a card with the theme's own tag covers it this strongly (links go up to 100)
BREADTH_BONUS = 0.25  # the summed score grows by this much per covered theme beyond the first


@dataclass
class Partner:
    copies: Copies   # the printing you have the most copies of
    score: float     # the combined score (see the module docstring)
    links: list[tuple[str, str]] = field(default_factory=list)
    # each covered theme's best link, strongest first: (commander's tag, this card's tag)

    @property
    def reason(self) -> tuple[str, str]:
        """The strongest link."""
        return self.links[0]


def _tags(name: str) -> set[str]:
    """The card's tags with all their parents."""
    return {t for tag in card_tags.tags_for(name) for t in card_tags.with_parents(tag)}


def _themes(name: str) -> list[tuple[str, set[str]]]:
    """The commander's themes: (its tag, that tag with its parents). A tag
    that's a parent of another of its tags isn't a theme of its own
    (Mill beside Self-Mill would count the same cards twice)."""
    families = {tag: set(card_tags.with_parents(tag)) for tag in card_tags.tags_for(name)}
    parents = {parent.lower() for tag, family in families.items() for parent in family if parent != tag}
    return [(tag, family) for tag, family in families.items() if tag.lower() not in parents]


def _best_link(theme: tuple[str, set[str]], tags: set[str]) -> tuple[float, str, str] | None:
    """The card's strongest link to one theme: (strength, theme tag, card
    tag), or None when it doesn't cover the theme. The theme's own tag on
    the card counts SHARED_TAG (a shared parent doesn't: those are broad,
    like Payoff)."""
    own, family = theme
    lowered = {t.lower(): t for t in tags}
    best = (SHARED_TAG, own, own) if own.lower() in lowered else None
    for mine in family:
        for theirs in tags:
            strength = tag_synergy.strength(mine, theirs)
            if strength > 0 and (best is None or strength > best[0]):
                best = (strength, mine, theirs)
    return best


def score(themes: list[tuple[str, set[str]]], tags: set[str]) -> tuple[float, list[tuple[str, str]]]:
    """A card's combined score against the commander's themes, and its best
    link for each theme it covers (strongest first)."""
    covered = sorted((link for link in (_best_link(theme, tags) for theme in themes) if link),
                     key=lambda link: -link[0])
    if not covered:
        return 0.0, []
    total = sum(strength for strength, _, _ in covered) * (1 + BREADTH_BONUS * (len(covered) - 1))
    return total, [(mine, theirs) for _, mine, theirs in covered]


def best_partners(commander: Copies, entries: list, count: int = 3) -> list[Partner]:
    """The `count` collection cards with the most tag synergy with
    `commander`, best first (fewer when fewer cards link at all; none
    without tag links or when the commander has no tags)."""
    themes = _themes(commander.name)
    identity = commander.printing.color_identity
    if not themes or not tag_synergy.available():
        return []

    best: dict[str, Partner] = {}
    for copies in copies_of(entries):
        card = copies.printing
        if copies.name == commander.name or card.is_land:
            continue
        if identity is not None and not (card.color_identity or set()) <= identity:
            continue
        known = best.get(copies.name)
        if known is not None:  # scored already: keep the printing you own most of
            if copies.quantity > known.copies.quantity:
                known.copies = copies
            continue
        total, links = score(themes, _tags(copies.name))
        if links:
            best[copies.name] = Partner(copies, total, links)
    shuffled = sorted(best.values(), key=lambda p: p.copies.name)
    random.Random(commander.name).shuffle(shuffled)  # the tie order: stable for this commander
    return sorted(shuffled, key=lambda p: -p.score)[:count]  # (sorted keeps that order for ties)
