"""Shared "grouped card grid" builder used by DeckDetailScreen and
AvailabilityScreen: both group a list of cards by type (group_cards)
and lay each group out as a header + a
FlowLayout of ImageTiles. This module owns that common structure; the two
screens only supply what differs between them (caption text, optional
per-card tint color).
"""

from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel

from ui.flow_layout import FlowLayout
from ui.components.image_tile import ImageTile
from ui.layout_utils import clear_layout
from logic.deck_stats import is_ramp
from models import card_tags
from models.card import as_copies


TILE_WIDTH = 140
TILE_HEIGHT = 196

# The sections, in this order (empty ones are left out). A card goes in
# the first of GROUP_BY_TYPE its type line names ("Legendary Enchantment
# Creature" is a Creature); commanders get their own section first.
TYPE_ORDER = ["Commander", "Creature", "Planeswalker", "Battle", "Instant", "Sorcery",
              "Enchantment", "Artifact", "Land", "Other"]
GROUP_BY_TYPE = ["Creature", "Planeswalker", "Battle", "Instant", "Sorcery",
                 "Enchantment", "Artifact", "Land"]


# The ways a card list can be split into sections: key -> menu label (a
# deck page's Sort menu). Every way puts the commanders first, in their own
# section.
GROUPINGS = {
    "type": "Type",
    "mana_value": "Mana value",
    "color": "Color",
    "tag": "Tag",
    "mana_sources": "Mana sources",
}
COLOR_SECTIONS = {"W": "White", "U": "Blue", "B": "Black", "R": "Red", "G": "Green"}


def _type_sections(printing) -> list[str]:
    """The first of GROUP_BY_TYPE its type line names ("Legendary
    Enchantment Creature" is a Creature), else Other."""
    type_line = printing.type_line.lower()
    return [next((t for t in GROUP_BY_TYPE if t.lower() in type_line), "Other")]


def _mana_value_sections(printing) -> list[str]:
    """"Mana value 3"; lands in Land; Other when the card data doesn't say."""
    if printing.is_land:
        return ["Land"]
    if printing.mana_value is None:
        return ["Other"]
    return [f"Mana value {printing.mana_value:g}"]


def _color_sections(printing) -> list[str]:
    """White / Blue / ... for one color, Multicolor, Colorless; lands in Land."""
    if printing.is_land:
        return ["Land"]
    colors = printing.colors
    if len(colors) > 1:
        return ["Multicolor"]
    return [COLOR_SECTIONS[next(iter(colors))]] if colors else ["Colorless"]


def _tag_sections(printing) -> list[str]:
    """Each of the card's tags (so a card can be in several), else Untagged."""
    return card_tags.tags_for(printing.name) or ["Untagged"]


def _mana_source_sections(printing) -> list[str]:
    """Ramp (tagged Ramp — logic.deck_stats.is_ramp) and Land, the rest by type."""
    if printing.is_land:
        return ["Land"]
    return ["Ramp"] if is_ramp(printing.name) else _type_sections(printing)


def _section_order(by: str, names) -> list[str]:
    """The sections' order for a grouping (`names`: the ones in use)."""
    if by == "type":
        return [n for n in TYPE_ORDER if n in names]
    if by == "mana_value":
        values = sorted(float(n.split()[-1]) for n in names if n.startswith("Mana value "))
        return [f"Mana value {v:g}" for v in values] + [n for n in ("Land", "Other") if n in names]
    if by == "mana_sources":  # the mana sources first
        return [n for n in ("Ramp", "Land") if n in names] +             [n for n in TYPE_ORDER if n in names and n != "Land"]
    if by == "color":
        order = [*COLOR_SECTIONS.values(), "Multicolor", "Colorless", "Land"]
        return [n for n in order if n in names]
    return sorted((n for n in names if n != "Untagged"), key=str.lower) +         (["Untagged"] if "Untagged" in names else [])  # tag: A–Z, then the untagged


_SECTIONS_OF = {"type": _type_sections, "mana_value": _mana_value_sections,
                "color": _color_sections, "tag": _tag_sections,
                "mana_sources": _mana_source_sections}


def group_cards(cards: list, commander_names: set[str], by: str = "type") -> dict[str, list]:
    """{section name: [cards]}, without empty sections: the commanders
    first, then the rest split `by` one of GROUPINGS, in that grouping's
    order (cards keep their order within a section)."""
    commanders, groups = [], {}
    sections_of = _SECTIONS_OF[by]
    for card in cards:
        copies = as_copies(card)
        if copies.name in commander_names:
            commanders.append(card)
            continue
        for name in sections_of(copies.printing):
            groups.setdefault(name, []).append(card)
    ordered = {"Commander": commanders} if commanders else {}
    ordered.update((name, groups[name]) for name in _section_order(by, groups))
    return ordered


def copy_count(cards: list) -> int:
    """How many copies `cards` stand for (a card can be "3x")."""
    return sum(as_copies(c).quantity for c in cards)


def type_counts(cards: list, commander_names: set[str]) -> dict[str, int]:
    """{section name: copies} in TYPE_ORDER, without empty sections — the
    counts the section headers show (e.g. a deck page's summary)."""
    return {name: copy_count(group) for name, group in group_cards(cards, commander_names).items()}


def quantity_caption(card: dict) -> str:
    """Formats a tile caption as "<name>", or "<qty>x <name>" when more
    than one copy — the base caption both DeckDetailScreen and
    AvailabilityScreen use (the latter appends a price suffix on top)."""
    copies = as_copies(card)
    return f"{copies.quantity}x {copies.name}" if copies.quantity > 1 else copies.name


def build_card_section(name: str, count: int, cards: list[dict], caption_fn, on_click, color_fn=None,
                       on_hover=None) -> QWidget:
    """Builds one section: a "<name> (<count>)" header above a wrapping
    grid of card tiles.

    name: bucket label (e.g. "Creature", "Commander").
    count: total copies in this bucket, shown in the header.
    cards: card dicts belonging to this bucket.
    caption_fn(card) -> str: text shown under each tile.
    on_click: slot connected to each tile's clicked signal (receives the
    card dict as payload).
    color_fn(card) -> QColor | None: optional per-card tint overlay (the
    availability screen's status color); omit for a plain grid.
    on_hover: optional slot connected to each tile's hovered signal (the
    card dict) — e.g. CardPreview.show_card.

    Returns the assembled section widget, not yet attached to a layout.
    """
    section = QWidget()
    layout = QVBoxLayout(section)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)

    header_label = QLabel(f"{name} ({count})")
    header_label.setObjectName("deckSectionHeader")
    layout.addWidget(header_label)

    grid_container = QWidget()
    flow = FlowLayout(grid_container, margin=0, spacing=16)

    for card in cards:
        printing = as_copies(card).printing
        tile = ImageTile(
            image_url=printing.image_url,
            cache_name=printing.image_cache_name,
            caption=caption_fn(card),
            payload=card,
            width=TILE_WIDTH,
            height=TILE_HEIGHT,
            radius=14,
            status_color=color_fn(card) if color_fn else None,
        )
        tile.clicked.connect(on_click)
        if on_hover is not None:
            tile.hovered.connect(on_hover)
        flow.addWidget(tile)
        tile.request_image_load()

    layout.addWidget(grid_container)
    return section


def build_card_grid_section(name: str, count: int, cards: list, on_click, on_hover=None) -> QWidget:
    """Like build_card_section, but the cards as in the collection: several
    copies of a card drawn as a stack with their count, a card's versions
    (printings / finishes) gathered into one stack that opens to show
    them, and foils with their shimmer and "F" (a CardGridView, as tall as
    its cards). on_click / on_hover get the card's Copies."""
    from ui.components.card_grid_view import CardGridView  # (it imports from this package)
    section = QWidget()
    layout = QVBoxLayout(section)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)

    header_label = QLabel(f"{name} ({count})")
    header_label.setObjectName("deckSectionHeader")
    layout.addWidget(header_label)

    grid = CardGridView(cell_width=TILE_WIDTH, stacked=True, grow=True)
    grid.setObjectName("deckSectionGrid")
    grid.setCardData(cards)
    grid.card_clicked.connect(on_click)
    if on_hover is not None:
        grid.card_hovered.connect(on_hover)
    layout.addWidget(grid)
    return section


def rebuild_card_sections(
    sections_layout, cards: list[dict], commander_names: set,
    caption_fn, on_click, color_fn=None, sort_fn=None, on_hover=None, group_by: str = "type",
    stacked: bool = False,
) -> dict[str, QWidget]:
    """Clears `sections_layout` and rebuilds it: groups `cards` by
    `group_by` (one of GROUPINGS; commanders pulled out first via
    `commander_names`), then adds one build_card_section() per non-empty
    bucket, in that grouping's order.

    sort_fn(cards) -> cards: optional per-bucket sort (e.g. by price)
    applied before building each section; omit to keep the deck's
    original order. stacked: the sections as build_card_grid_section
    (stacks, foils; caption_fn and color_fn aren't used). See
    build_card_section() for the other parameters.
    Returns {section name: its widget} — e.g. to scroll to one.
    """
    clear_layout(sections_layout)

    sections = {}
    groups = group_cards(cards, commander_names, group_by)
    for bucket_name, bucket_cards in groups.items():
        if sort_fn:
            bucket_cards = sort_fn(bucket_cards)
        if stacked:
            section = build_card_grid_section(bucket_name, copy_count(bucket_cards), bucket_cards, on_click, on_hover)
        else:
            section = build_card_section(bucket_name, copy_count(bucket_cards), bucket_cards,
                                         caption_fn, on_click, color_fn, on_hover)
        sections_layout.addWidget(section)
        sections[bucket_name] = section
    return sections
