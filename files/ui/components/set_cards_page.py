"""SetCardsPage: one set's cards (Collection → Set completion → a set):
the ones you own as usual, the ones you're missing greyed out, in
collector-number order.

The set's full card list comes from Scryfall the first time a set is
opened (one search, 175 cards per page) and is cached for a week — see
logic.set_completion.fetch_set_cards. Shows: all / missing / owned, and
"Main set only" leaves out the variants numbered after the main set.
Clicking a card opens the card popup (card_clicked), missing ones too.
"""

import time

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from logic import set_completion
from logic.set_completion import SetProgress
from models.card import as_copies, merge_languages
from ui.background import run_in_background
from ui.components.card_grid_view import CardGridView
from ui.components.section_card import add_page_header

SHOW_ALL, SHOW_MISSING, SHOW_OWNED = "All cards", "Missing", "Owned"


def _is_missing(entry) -> bool:
    return isinstance(entry, dict) and entry.get("missing", False)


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

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 30, 40, 40)
        layout.setSpacing(12)
        title_row = add_page_header(layout, f"{row.name} ({code.upper()})", self.back_requested.emit)
        self._status = QLabel()
        self._status.setObjectName("settingsDescription")
        title_row.addWidget(self._status)

        self._summary = QLabel()
        self._summary.setObjectName("collectionStats")
        layout.addWidget(self._summary)

        controls = QHBoxLayout()
        self._show = QComboBox()
        self._show.addItems([SHOW_ALL, SHOW_MISSING, SHOW_OWNED])
        self._show.currentIndexChanged.connect(self._refill)
        controls.addWidget(self._show)
        self._main_only = QCheckBox("Main set only")
        self._main_only.setToolTip(f"Only cards 1–{row.main_total}: leaves out the showcase, borderless and "
                                   "other variants numbered after the main set")
        self._main_only.setChecked(bool(row.main_total) and row.main_total < row.total)
        self._main_only.setVisible(bool(row.main_total) and row.main_total < row.total)
        self._main_only.toggled.connect(self._refill)
        controls.addWidget(self._main_only)
        controls.addStretch()
        self._count = QLabel()
        self._count.setObjectName("settingsDescription")
        controls.addWidget(self._count)
        layout.addLayout(controls)

        self._grid = CardGridView(dim_fn=_is_missing)
        self._grid.card_clicked.connect(lambda entry: self.card_clicked.emit(as_copies(entry)))
        layout.addWidget(self._grid, 1)

        self._summary.setText(
            f"Main set: <b>{row.main_owned}</b> / {row.main_total or '?'} · "
            f"with variants: <b>{row.owned}</b> / {row.total or '?'}")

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

    def _refill(self):
        """Rebuilds the grid from the owned tiles + missing cards, filtered
        by the Show menu and Main set only."""
        show = self._show.currentText()
        main = self._row.main_total if self._main_only.isChecked() else 0
        entries = []
        if show != SHOW_MISSING:
            entries += self._owned_tiles
        if show != SHOW_OWNED and self._set_cards is not None:
            entries += set_completion.missing_entries(self._owned_numbers, self._set_cards)
        if main:
            entries = [e for e in entries if set_completion.in_main_set(as_copies(e).cn, main)]
        entries.sort(key=lambda e: set_completion.number_key(as_copies(e).cn))
        self._grid.setCardData(entries)
        missing = sum(1 for e in entries if _is_missing(e))
        owned = len({as_copies(e).cn for e in entries if not _is_missing(e)})  # (foil + non-foil = one)
        waiting = " (loading the rest…)" if self._set_cards is None and show != SHOW_OWNED else ""
        self._count.setText(f"{owned} owned · {missing} missing{waiting}")
