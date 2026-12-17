"""CollectionScreen: a top bar (title, Set completion, Refresh), the
stats row (biggest movers, value over time, colors, and the search), a
searchable, virtualized grid of every card in the collection — a card's
versions stacked (see ui.components.card_grid_view) — and a bottom bar
with the value, card counts and rarities.
"""

from PySide6.QtCore import Qt, Signal, QPoint
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QPushButton, QStackedWidget,
)

from ui.components.page_bar import BottomBar, TopBar
from ui.components.titled import titled
from ui.components.search_box import SearchBox
from ui.components.set_cards_page import SetCardsPage
from ui.components.set_completion_panel import SetCompletionPanel

from logic import availability
from logic import card_sort
from core.text_format import euro, number
from ui.components.dropdown_button import build_sort_button
from models.card import merge_languages
from app import MTGApp
from models import value_history
from ui.components.card_grid_view import CardGridView
from ui.components.color_pie import ColorPie, ColorLegend
from ui.components.line_chart import LineChart
from ui.components.movers_panel import MoversPanel
from ui.components.sticky_page import StickyHeaderPage

PIE_SIZE = 160
LEGEND_WIDTH = 120
MOVERS_SIDE_BY_SIDE_FROM = 1500  # screen width (px) from which the movers' two groups sit side by side
                                 # (below it they stack, so the value chart keeps ~430 px)
SEARCH_IN_CHARTS_FROM = 2160  # screen width (px) from which the search, with a message at its widest, fits top right of the charts row
                              # (below it, in a row of its own under the charts, so they keep their room)

class CollectionScreen(QWidget):
    """Collection stats + virtualized searchable card grid."""

    card_clicked = Signal(object)  # a tile was clicked: its Copies (for the card popup)
    refresh_requested = Signal() # emitted when "Refresh collection" is clicked
    entry_menu_requested = Signal(object, QPoint)  # right-click on a tile (merged entry, position)

    def __init__(self, app: MTGApp, cards: list | None = None, title: str = "Collection",
                 refreshable: bool = True, extra_stats: str = "", on_back=None):
        """Builds and populates the screen from `app.collection` — rebuilt
        from scratch (not updated in place) whenever the underlying data
        changes, see MainWindow._rebuild_data_screens.

        Also shows other card lists in collection-entry shape (an imported
        purchase — see ui.screens.purchases): cards replaces the
        collection, title the top bar's title, refreshable=False hides the
        Moxfield refresh button, extra_stats (HTML) is shown above the
        charts, on_back puts a "← Back" before the title (calling it)."""
        super().__init__()
        self.app = app
        self._cards = app.collection.cards if cards is None else cards
        self._extra_stats = extra_stats
        self._movers = None  # the biggest movers panel (collection only)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Top bar: (← Back,) the title | Set completion, Refresh collection.
        # Embedders add their own buttons to it (see PurchasesScreen).
        self.top_bar = TopBar(title, on_back=on_back)
        # Set completion (the real collection only): its own page, built on first open
        self._sets_page = None
        self._set_cards_page = None  # the set opened from it
        if cards is None:
            sets_btn = self.top_bar.add(QPushButton("Set completion"))
            sets_btn.setObjectName("backButton")  # the outlined (secondary) look
            sets_btn.clicked.connect(self._open_sets)
        self._refresh_btn = self.top_bar.add(QPushButton("Refresh collection"))
        self._refresh_btn.setEnabled(app.is_logged_in)
        self._refresh_btn.clicked.connect(self.refresh_requested.emit)
        self._refresh_btn.setVisible(refreshable)
        outer.addWidget(self.top_bar)

        # everything between the bar and the grid: stays put in a big
        # window, scrolls away otherwise (StickyHeaderPage, added at the end)
        top = QWidget()
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(0)

        stats_column = QWidget()
        stats_layout = QVBoxLayout(stats_column)
        stats_layout.setContentsMargins(40, 20, 40, 16)
        stats_layout.setSpacing(16)

        # extra lines from an embedder (a purchase's paid / seller / ...) —
        # too long for the bottom bar
        self._extra_label = QLabel()
        self._extra_label.setObjectName("collectionStats")
        self._extra_label.setWordWrap(True)
        stats_layout.addWidget(self._extra_label)

        # the charts side by side, each titled
        chart_block = QWidget()
        chart_layout = QHBoxLayout(chart_block)
        chart_layout.setContentsMargins(0, 0, 0, 0)
        chart_layout.setSpacing(12)

        # Pie + legend, the legend centered on the pie's middle
        pie_row = QWidget()
        pie_layout = QHBoxLayout(pie_row)
        pie_layout.setContentsMargins(0, 0, 0, 0)
        pie_layout.setSpacing(12)
        self._color_pie = ColorPie()
        self._color_pie.setFixedSize(PIE_SIZE, PIE_SIZE)
        pie_layout.addWidget(self._color_pie)
        self._color_legend = ColorLegend()
        self._color_legend.setFixedSize(LEGEND_WIDTH, 6 * 20)  # all six colors (20px per line)
        pie_layout.addWidget(self._color_legend, 0, Qt.AlignVCenter)
        pie_block, _ = titled("Colors", pie_row)

        # Biggest movers, value over time, colors — the first two only for
        # the real collection (a purchase has no price history)
        if cards is None and app.is_logged_in:
            # Biggest riser / faller since the previous price day
            movers = MoversPanel(merge_languages(self._cards))
            movers.tile_clicked.connect(self.card_clicked.emit)
            chart_layout.addWidget(movers, 0, Qt.AlignTop)
            self._movers = movers  # stacked in narrow windows — see resizeEvent

            # one point per price update, see models.value_history
            chart_layout.addSpacing(16)
            self._value_chart = LineChart(value_history.load(app.username), empty_text="No value history yet — refresh the collection to add the first point.")
            self._value_chart.setFixedHeight(180)
            self._value_chart.setMaximumWidth(640)
            value_block, _ = titled("Collection value", self._value_chart)
            value_block.setMaximumWidth(640)
            chart_layout.addWidget(value_block, 1, Qt.AlignTop)
            chart_layout.addSpacing(16)
        chart_layout.addWidget(pie_block, 0, Qt.AlignTop)
        # leftover width goes between the charts and the search, not into gaps between the charts
        chart_layout.addStretch()

        # Search (Scryfall syntax, see card_search) — top right of the section
        self._search = SearchBox("Search… e.g. t:creature c:g mv<=3", context_fn=self._search_context)
        self._search.search_changed.connect(self._on_search_changed)
        self._chart_layout = chart_layout
        self._search_in_charts = None  # set by _place_search (resizeEvent)

        # Sort — same button as the Availability screen, left of the field
        self._sort_mode = card_sort.SORT_NAME
        self._sort_btn = self._search.add_before_field(
            build_sort_button(card_sort.SORT_LABELS, self._sort_mode, self._on_sort_changed))

        stats_layout.addWidget(chart_block)
        # the search's place in narrow windows: its own row, right-aligned
        self._search_row = QHBoxLayout()
        self._search_row.addStretch()
        stats_layout.addLayout(self._search_row)
        top_layout.addWidget(stats_column)
        self._place_search(in_charts=True)

        # Card grid (virtualized)
        self._grid = CardGridView(stacked=True)  # a card's versions as one stack
        self._grid.setContentsMargins(40, 0, 40, 40)
        self._merged_cards = merge_languages(self._cards)  # one tile per printing + finish
        self._search_predicate = None
        self._grid.setCardData(card_sort.sort_entries(self._merged_cards, self._sort_mode))
        self._grid.card_clicked.connect(self.card_clicked.emit)
        self._grid.entry_menu_requested.connect(self.entry_menu_requested.emit)
        self._page = StickyHeaderPage(top, self._grid)
        self._pages = QStackedWidget()  # the cards, and Set completion
        self._pages.addWidget(self._page)
        outer.addWidget(self._pages, 1)

        # Bottom bar: the value | card counts, rarities
        bottom = BottomBar()
        self._value_label = bottom.add_left(QLabel())
        self._value_label.setObjectName("deckDetailValue")
        self._counts_label = bottom.add(QLabel())
        self._counts_label.setObjectName("settingsLabel")
        divider = bottom.add(QFrame())
        divider.setObjectName("barDivider")
        divider.setFixedSize(1, 16)
        self._rarity_label = bottom.add(QLabel())
        self._rarity_label.setObjectName("settingsLabel")
        outer.addWidget(bottom)
        self._bottom_bar = bottom

        # Set completion and a set's cards have bars of their own: the
        # collection's show only with the collection
        self._pages.currentChanged.connect(self._on_page_changed)

        self._render_stats()

    def _on_page_changed(self):
        on_collection = self._pages.currentWidget() is self._page
        self.top_bar.setVisible(on_collection)
        self._bottom_bar.setVisible(on_collection)

    def _open_sets(self):
        """Shows the Set completion page (building it the first time)."""
        if self._sets_page is None:
            panel = SetCompletionPanel(self._cards, on_back=lambda: self._pages.setCurrentWidget(self._page))
            panel.set_opened.connect(self._show_set)
            self._sets_page = panel
            self._pages.addWidget(panel)
        self._pages.setCurrentWidget(self._sets_page)

    def _show_set(self, row):
        """A set double-clicked on Set completion: its own page — every card
        in it, the ones you're missing greyed out (SetCardsPage)."""
        if self._set_cards_page is not None:
            self._pages.removeWidget(self._set_cards_page)
            self._set_cards_page.deleteLater()
        page = SetCardsPage(row, self._cards)
        page.back_requested.connect(lambda: self._pages.setCurrentWidget(self._sets_page))
        page.card_clicked.connect(self.card_clicked.emit)
        self._set_cards_page = page
        self._pages.addWidget(page)
        self._pages.setCurrentWidget(page)

    def set_cards(self, cards: list, extra_stats: str | None = None):
        """Replaces the shown cards in place (e.g. a card removed from a
        purchase), keeping the search, sort and scroll position."""
        self._cards = cards
        if extra_stats is not None:
            self._extra_stats = extra_stats
        scroll = self._grid.verticalScrollBar().value()
        self._merged_cards = merge_languages(cards)
        self._grid.setCardData(card_sort.sort_entries(self._merged_cards, self._sort_mode))
        self._grid.setFilter(self._search_predicate)
        self._render_stats()
        self._grid.verticalScrollBar().setValue(scroll)

    def set_refresh_enabled(self, enabled: bool):
        """Toggles the refresh button between its normal and
        "Refreshing…" (disabled) states — called by MainWindow around
        the background Moxfield fetch."""
        self._refresh_btn.setEnabled(enabled)
        self._refresh_btn.setText("Refresh collection" if enabled else "Refreshing…")

    def resizeEvent(self, event):
        """Narrow windows: the biggest movers' two groups stack, and the
        search moves under the charts, so the charts row still fits."""
        super().resizeEvent(event)
        width = event.size().width()
        if self._movers is not None:
            self._movers.set_stacked(width < MOVERS_SIDE_BY_SIDE_FROM)
        self._place_search(in_charts=width >= SEARCH_IN_CHARTS_FROM)

    def _place_search(self, in_charts: bool):
        """Puts the search top right of the charts row, or in its own row
        under it (adding a widget to a layout moves it out of its old one)."""
        if in_charts == self._search_in_charts:
            return
        self._search_in_charts = in_charts
        if in_charts:
            self._chart_layout.addWidget(self._search, 0, Qt.AlignTop)
        else:
            self._search_row.addWidget(self._search)

    def _search_context(self) -> dict:
        """card_search context: is:used and is:unique (see availability.search_context)."""
        return availability.search_context(self.app, with_used=True)

    def _on_sort_changed(self, mode: str):
        """Sort menu pick: re-sorts the grid (keeping the current search)."""
        self._sort_mode = mode
        self._grid.setCardData(card_sort.sort_entries(self._merged_cards, mode))
        self._grid.setFilter(self._search_predicate)

    def refilter(self):
        """Applies the current search again — e.g. after a card's tags
        changed, so a tag: search shows / drops it."""
        if self._search_predicate is not None:
            scroll = self._grid.verticalScrollBar().value()
            self._on_search_changed(self._search_predicate)  # also updates the result count
            self._grid.verticalScrollBar().setValue(scroll)

    def _on_search_changed(self, predicate):
        """Slot for SearchBox.search_changed: filters the grid (None =
        show everything) and shows the result count. SearchBox only
        emits once typing pauses, so a fast typist doesn't queue image
        fetches for intermediate results."""
        self._search_predicate = predicate
        self._grid.setFilter(predicate)
        if predicate is None:
            return
        self._search.set_result_text(self._grid.result_text())

    def _render_stats(self):
        """Computes and displays the stats header (total/unique cards,
        total value, rarity breakdown) and feeds the color-pie/legend
        from the full (unfiltered) collection."""
        cards = self._cards
        total_cards = sum(c.quantity for c in cards)
        different_cards = len({c.name for c in cards})  # by name
        versions = len(self._merged_cards)  # printing + finish = tiles in the grid

        total_value = value_history.collection_value(cards)  # foil price for foils

        rarity_counts = {"common": 0, "uncommon": 0, "rare": 0, "mythic": 0}
        for entry in cards:
            if entry.printing.rarity in rarity_counts:
                rarity_counts[entry.printing.rarity] += entry.quantity

        color_counts = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}
        for entry in cards:
            colors = entry.printing.colors  # a double-faced card's from all its faces
            qty = entry.quantity
            if not colors:
                color_counts["C"] += qty
            else:
                for c in colors:
                    if c in color_counts:
                        color_counts[c] += qty

        self._value_label.setText(euro(total_value))
        self._counts_label.setText(f"{number(total_cards)} cards  ·  {number(different_cards)} different  ·  "
                                   f"{number(versions)} versions")
        self._rarity_label.setText("  ·  ".join(f"{name.capitalize()} {number(n)}"
                                                for name, n in rarity_counts.items()))
        self._extra_label.setText(self._extra_stats)
        self._extra_label.setVisible(bool(self._extra_stats))

        self._color_pie.setCounts(color_counts)
        self._color_legend.setCounts(color_counts)
