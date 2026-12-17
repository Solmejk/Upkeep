"""SetCardsPage: one set's cards (Collection → Set completion → a set):
the ones you own as usual, the ones you're missing greyed out, in
collector-number order.

The set's full card list comes from Scryfall the first time a set is
opened (one search, 175 cards per page) and is cached for a week — see
logic.set_completion.fetch_set_cards. The top bar has a search (Scryfall
syntax, as on Collection), Show (all / missing / owned) and Filter (basic
lands are left out unless "Show basic lands" is on; "Main set only" leaves
out the variants numbered after the main set); the bottom
bar has the set's counts. Clicking a card opens the card popup
(card_clicked), missing ones too.
"""

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QFrame, QLabel, QVBoxLayout, QWidget

from core.text_format import number
from logic import set_completion
from logic.set_completion import SetProgress
from models.card import as_copies, merge_languages
from ui.background import run_in_background
from ui.components.card_grid_view import CardGridView
from ui.components.dropdown_button import build_filter_button
from ui.components.page_bar import BottomBar, TopBar
from ui.components.search_box import SearchBox
from ui.components.set_completion_panel import GRID_MARGIN

SHOW_ALL, SHOW_MISSING, SHOW_OWNED = "All cards", "Missing", "Owned"
MAIN_ONLY = "main_only"
SHOW_BASICS = "show_basics"


def _is_missing(entry) -> bool:
    return isinstance(entry, dict) and entry.get("missing", False)


def _is_basic_land(entry) -> bool:
    return as_copies(entry).printing.type_line.startswith("Basic")  # "Basic Land — Forest", "Basic Snow Land — …"


class SetCardsPage(QWidget):
    back_requested = Signal()
    card_clicked = Signal(object)  # a tile's Copies (a missing card: quantity 0)

    def __init__(self, row: SetProgress, collection_cards: list):
        super().__init__()
        self._row = row
        self._tasks = []
        code = row.code
        mine = [c for c in collection_cards if c.set_code.lower() == code]
        self._owned_tiles = merge_languages(mine)  # one tile per printing + finish, as in the grid
        self._owned_numbers = {c.cn for c in mine if not c.is_proxy}
        self._set_cards: list[dict] | None = None
        self._main_only = False  # every card by default, as Set completion counts them
        self._show_basics = False  # basic lands left out by default
        self._search_predicate = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Top bar: ← Back, the set | search, Show, Filter
        top = TopBar(f"{row.name} ({code.upper()})", on_back=self.back_requested.emit)
        self._search = top.add(SearchBox("Search this set… e.g. t:creature r:rare"))
        self._search.search_changed.connect(self._on_search_changed)
        self._show = top.add(QComboBox())
        self._show.addItems([SHOW_ALL, SHOW_MISSING, SHOW_OWNED])
        self._show.currentIndexChanged.connect(self._refill)
        filters = {SHOW_BASICS: ("Show basic lands", False)}
        if bool(row.main_total) and row.main_total < row.total:  # (a set with variants)
            filters[MAIN_ONLY] = (f"Main set only (cards 1–{row.main_total}, no variants)", False)
        top.add(build_filter_button(filters, self._on_filter_changed))
        layout.addWidget(top)

        grid_box = QWidget()
        grid_layout = QVBoxLayout(grid_box)
        grid_layout.setContentsMargins(GRID_MARGIN, GRID_MARGIN, GRID_MARGIN, 0)
        self._grid = CardGridView(dim_fn=_is_missing)
        self._grid.card_clicked.connect(lambda entry: self.card_clicked.emit(as_copies(entry)))
        grid_layout.addWidget(self._grid)
        layout.addWidget(grid_box, 1)

        # Bottom bar: fetch status | shown counts, the set's totals
        bottom = BottomBar()
        self._status = bottom.add_left(QLabel())
        self._status.setObjectName("settingsDescription")
        self._count = bottom.add(QLabel())
        self._count.setObjectName("settingsLabel")
        divider = bottom.add(QFrame())
        divider.setObjectName("barDivider")
        divider.setFixedSize(1, 16)
        totals = bottom.add(QLabel(
            f"With variants {number(row.owned)} / {number(row.total) if row.total else '?'}  ·  "
            f"Main set {number(row.main_owned)} / {number(row.main_total) if row.main_total else '?'}"))
        totals.setObjectName("settingsLabel")
        layout.addWidget(bottom)

        cards, fetched = set_completion.cached_set_cards(code)
        if cards is not None:
            self._set_cards = cards
        self._refill()
        if cards is None or time.time() - fetched > set_completion.MAX_AGE:
            self._status.setText("Getting the set's cards from Scryfall…")
            run_in_background(lambda: set_completion.fetch_set_cards(code), self._tasks,
                              on_finished=self._on_fetched, on_failed=self._on_failed, quick=True)

    def _on_fetched(self, cards: list):
        self._status.setText("")
        self._set_cards = cards
        self._refill()

    def _on_failed(self, error: str):
        self._status.setText("Couldn't get the set's cards from Scryfall"
                             + (" — showing the saved list" if self._set_cards else " — showing only yours"))
        self._status.setToolTip(error)

    def _on_filter_changed(self, key: str, on: bool):
        if key == MAIN_ONLY:
            self._main_only = on
        elif key == SHOW_BASICS:
            self._show_basics = on
        self._refill()

    def _on_search_changed(self, predicate):
        """SearchBox: narrows the grid (None = everything), counts updated."""
        self._search_predicate = predicate
        self._grid.setFilter(predicate)
        self._update_count()

    def _refill(self):
        """Rebuilds the grid from the owned tiles + missing cards, filtered
        by Show, Main set only, Show basic lands and the search."""
        show = self._show.currentText()
        main = self._row.main_total if self._main_only else 0
        entries = []
        if show != SHOW_MISSING:
            entries += self._owned_tiles
        if show != SHOW_OWNED and self._set_cards is not None:
            entries += set_completion.missing_entries(self._owned_numbers, self._set_cards)
        if main:
            entries = [e for e in entries if set_completion.in_main_set(as_copies(e).cn, main)]
        if not self._show_basics:
            entries = [e for e in entries if not _is_basic_land(e)]
        entries.sort(key=lambda e: set_completion.number_key(as_copies(e).cn))
        self._grid.setCardData(entries)
        self._grid.setFilter(self._search_predicate)
        self._update_count()

    def _update_count(self):
        """The bottom bar's "12 owned · 30 missing" — of the cards shown."""
        model = self._grid.model()
        entries = [model.index(i, 0).data(Qt.UserRole) for i in range(model.rowCount())]
        missing = sum(1 for e in entries if _is_missing(e))
        owned = len({as_copies(e).cn for e in entries if not _is_missing(e)})  # (foil + non-foil = one)
        waiting = " (loading the rest…)" if self._set_cards is None and self._show.currentText() != SHOW_OWNED else ""
        self._count.setText(f"{number(owned)} owned  ·  {number(missing)} missing{waiting}")
        if self._search_predicate is not None:
            self._search.set_result_text(self._grid.result_text())
