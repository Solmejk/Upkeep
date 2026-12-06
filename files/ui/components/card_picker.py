"""CardPickerDialog: pick cards from the collection — the collection grid
(one tile per printing + finish) with the usual search box.

    One card     picker = CardPickerDialog(parent, app, title, hint)
                 if picker.exec() == CardPickerDialog.Accepted: picker.picked
                 Clicking a card picks it and closes (Cancel to back out).
                 Used to choose which printing gets custom images.

    Many cards   CardPickerDialog(parent, app, title, hint, on_pick=add).exec()
                 Each click calls add(entry) and the picker stays open
                 until Done; add can answer with set_feedback(). Used to
                 add cards to a showcase.
"""

from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton

from logic import availability
from logic import card_sort
from models.card import merge_languages
from ui.components.card_grid_view import CardGridView
from ui.components.search_box import ERROR_COLOR, SearchBox


class CardPickerDialog(QDialog):
    def __init__(self, parent, app, title: str, hint: str = "Click a card to pick it.", on_pick=None):
        """on_pick(entry): called for every clicked card, keeping the
        picker open; without it, the first click picks and closes."""
        super().__init__(parent)
        self.app = app
        self.picked = None  # one-card picker: the clicked collection entry
        self._on_pick = on_pick
        self.setWindowTitle(title)
        self.resize(1180, 780)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        top = QHBoxLayout()
        heading = QLabel(title)
        heading.setObjectName("settingsSectionTitle")
        top.addWidget(heading)
        top.addSpacing(16)
        self._feedback = QLabel(hint)
        self._feedback.setObjectName("resultCount")
        top.addWidget(self._feedback, 1)
        self._search = SearchBox("Search your collection… e.g. r:mythic",
                                 context_fn=lambda: availability.search_context(app))
        self._search.search_changed.connect(self._on_search)
        top.addWidget(self._search)
        layout.addLayout(top)

        self._grid = CardGridView()
        self._grid.setCardData(card_sort.sort_entries(merge_languages(app.collection.cards), card_sort.SORT_NAME))
        self._grid.card_clicked.connect(self._on_clicked)
        layout.addWidget(self._grid, 1)

        bottom = QHBoxLayout()
        bottom.addStretch()
        if on_pick is None:
            close = QPushButton("Cancel")
            close.setObjectName("backButton")
            close.clicked.connect(self.reject)
        else:
            close = QPushButton("Done")
            close.clicked.connect(self.accept)
        bottom.addWidget(close)
        layout.addLayout(bottom)

    def set_feedback(self, text: str, error: bool = False):
        """Replaces the hint next to the title (e.g. "Added Sol Ring")."""
        self._feedback.setStyleSheet(f"color: {ERROR_COLOR};" if error else "")
        self._feedback.setText(text)

    def _on_search(self, predicate):
        self._grid.setFilter(predicate)
        if predicate is not None:
            self._search.set_result_text(self._grid.result_text())

    def _on_clicked(self, entry):
        if self._on_pick is not None:
            self._on_pick(entry)
            return
        self.picked = entry
        self.accept()
