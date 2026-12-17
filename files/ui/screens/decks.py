"""DecksScreen: a wrapping grid of deck tiles (commander art + name)
under a top bar (TopBar): the title, a search by deck name, the Filter
menu (active only / commander only) and Refresh decks. Clicking a tile
opens DeckDetailScreen (wired up in MainWindow).
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QScrollArea, QPushButton, QLineEdit,
)

from app import MTGApp
from ui.flow_layout import FlowLayout
from ui.layout_utils import clear_layout
from ui.components.image_tile import ImageTile
from logic.card_sort import name_key
from models.deck import SOURCE_MOXFIELD
from core.text_format import plural
from ui.components.dropdown_button import build_filter_button
from ui.components.page_bar import TopBar
from ui import theme

# Caption badge per deck source: (letter, color) shown before the deck
# name. A new import site gets its own entry here.
SOURCE_BADGES = {
    SOURCE_MOXFIELD: ("M", theme.MOXFIELD_BADGE),  # purple, like the foil tint
}

TILE_WIDTH = 220
TILE_HEIGHT = 310
SEARCH_WIDTH = 280


class DecksScreen(QWidget):
    """Grid of clickable deck tiles, with active/format filters."""

    deck_selected = Signal(object)  # emitted with a models.deck.Deck on click
    refresh_requested = Signal()    # emitted when "Refresh decks" is clicked

    def __init__(self, app: MTGApp):
        """Builds the screen and its (initially both-on) filters, then
        does the first grid build from `app.decks`."""
        super().__init__()
        self.app = app
        self._active_only = True
        self._commander_only = True
        self._name_filter = ""  # deck name search (name_key form), "" = all

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Top bar: title | deck count, search, Filter, Refresh. Always on
        # screen, above the scrolling grid
        top = TopBar("Decks")
        self._result_count = top.add(QLabel())
        self._result_count.setObjectName("resultCount")
        # plain text, not the card search syntax
        self._search = top.add(QLineEdit())
        self._search.setObjectName("searchInput")
        self._search.setPlaceholderText("Search decks by name…")
        self._search.setFixedWidth(SEARCH_WIDTH)
        self._search.textChanged.connect(self._on_search_changed)
        top.add(build_filter_button({
            "active": ("Active only", self._active_only),
            "commander": ("Commander only", self._commander_only),
        }, self._on_filter_changed))
        self._refresh_btn = top.add(QPushButton("Refresh decks"))
        self._refresh_btn.setEnabled(app.is_logged_in)
        self._refresh_btn.clicked.connect(self.refresh_requested.emit)

        # Scrollable grid
        scroll = QScrollArea()
        scroll.setObjectName("decksScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self._grid_container = QWidget()
        self._flow = FlowLayout(self._grid_container, margin=0, spacing=20)
        self._grid_container.setContentsMargins(40, 24, 40, 40)

        scroll.setWidget(self._grid_container)
        outer.addWidget(top)
        outer.addWidget(scroll, 1)

        self.rebuild_grid()

    def set_refresh_enabled(self, enabled: bool):
        """Toggles the refresh button between its normal and
        "Refreshing…" (disabled) states — called by MainWindow around
        the background Moxfield fetch."""
        self._refresh_btn.setEnabled(enabled)
        self._refresh_btn.setText("Refresh decks" if enabled else "Refreshing…")

    def _on_search_changed(self, text: str):
        """Slot for the name search box: re-filters the grid to decks whose
        name contains `text` (case- and accent-insensitive)."""
        self._name_filter = name_key(text.strip())
        self.rebuild_grid()

    def _on_filter_changed(self, key: str, on: bool):
        """The Filter menu: "active" / "commander" only was switched."""
        if key == "active":
            self._active_only = on
        else:
            self._commander_only = on
        self.rebuild_grid()

    def _filtered_decks(self):
        """Yields decks from self.app.decks matching the current name
        search and active/commander-only filters."""
        for deck in self.app.decks:
            if self._name_filter and self._name_filter not in name_key(deck.name):
                continue
            if self._active_only and not deck.active:
                continue
            if self._commander_only and deck.format != "commander":
                continue
            yield deck

    def rebuild_grid(self):
        """Clears and rebuilds the tile grid from _filtered_decks(). Note
        that a deck's `format` is only known once its contents have
        loaded — MainWindow's background deck-content load calls this
        again once that data is available, which is why decks can appear
        to "pop in" shortly after the app starts."""
        clear_layout(self._flow)

        # Add tiles for filtered decks
        shown = 0
        for deck in self._filtered_decks():
            shown += 1
            # the commander card's own image (and cache name — shared with the
            # card's other images, so artist proofs apply); none until loaded
            image_url, cache_name = deck.commander_art() or ("", f"commander_{deck.deck_id}")
            tile = ImageTile(
                image_url=image_url,
                cache_name=cache_name,
                caption=deck.name,
                caption_badge=SOURCE_BADGES.get(deck.source),
                payload=deck,
                width=TILE_WIDTH,
                height=TILE_HEIGHT,
                radius=12,
            )
            tile.clicked.connect(self.deck_selected.emit)
            tile.load_image()
            self._flow.addWidget(tile)

        self._result_count.setText(plural(shown, "deck") if self._name_filter else "")
