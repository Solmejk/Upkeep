"""TokenPrintingDialog: "Set default printing" for a token — every paper
printing of it from Scryfall in a card grid; clicking one saves it as the
token's default (models.token_printings), shown for that token in every
deck. The deck's own printing is marked "(deck)". Opened from the card
popup of a deck's token.

one_time=True (the Token Printer): the same grid, but the clicked
printing is only handed back (chosen_printing) — nothing is saved, so the
token's default printing is back the next time. The default is marked
"(default)" and the printing in use "(current)".
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton

from core.text_format import plural
from models import token_printings
from ui.background import run_in_background
from ui.components.card_grid_view import CardGridView
from models.deck import DeckToken


class TokenPrintingDialog(QDialog):
    def __init__(self, parent, token: DeckToken, one_time: bool = False):
        """token: a deck token (models.deck.Deck.tokens), as shown — its
        "uid" keys the saved choice, its scryfall_id finds the printings.
        one_time: pick a printing for one use only (see the module doc)."""
        super().__init__(parent)
        self._one_time = one_time
        self.chosen_printing = None  # one_time: the clicked Scryfall card object
        self._current_scryfall_id = token.printing.scryfall_id  # the printing shown now
        self._token = token_printings.deck_printing(token)
        self._deck_scryfall_id = self._token.printing.scryfall_id  # the deck's own printing
        self._default_scryfall_id = token_printings.apply(self._token).printing.scryfall_id
        self._bg_tasks = []  # keeps the background task alive — see ui/background.py
        title = "Printing for this sheet" if one_time else "Default printing"
        self.setWindowTitle(f"{title} — {self._token.name}")
        self.resize(1000, 720)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        self._status = QLabel("Loading printings from Scryfall…")
        self._status.setObjectName("settingsDescription")
        layout.addWidget(self._status)

        self._grid = CardGridView(cell_width=160, fill_width=True)  # rows fill the dialog's width
        self._grid.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)  # steady width: no re-fit when it appears
        self._grid.card_clicked.connect(self._on_picked)
        layout.addWidget(self._grid, 1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("backButton")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)
        layout.addLayout(buttons)

        run_in_background(
            lambda: token_printings.all_printings(token),
            self._bg_tasks, on_finished=self._on_loaded, on_failed=self._on_failed,
        )

    def _on_loaded(self, printings: list):
        """Fills the grid — captioned by set and number, since every tile
        has the same name; the deck's own printing is marked "(deck)"."""
        entries = []
        for p in printings:
            caption = f"{p['set'].upper()} #{p['collector_number']}"
            if p["id"] == self._deck_scryfall_id:
                caption += " (deck)"
            if self._one_time and p["id"] == self._default_scryfall_id != self._deck_scryfall_id:
                caption += " (default)"
            if self._one_time and p["id"] == self._current_scryfall_id != self._default_scryfall_id:
                caption += " (current)"
            entries.append({
                "quantity": 1,
                "printing": p,
                "card": {
                    "name": caption,
                    "set": p["set"],
                    "cn": p["collector_number"],
                    "scryfall_id": p["id"],
                },
            })
        self._grid.setCardData(entries)
        use = ("for this sheet only — your default printing stays as it is" if self._one_time
               else "for this token in every deck")
        self._status.setText(
            f"{plural(len(printings), 'printing')} of {self._token.name} — click one to use it {use}."
            if printings else "Scryfall has no paper printings of this token.")

    def _on_failed(self, message: str):
        self._status.setText(f"Couldn't load printings from Scryfall: {message}")

    def _on_picked(self, entry: dict):
        """Saves the clicked printing — or, for the deck's own printing,
        removes the default (so each deck shows what it lists again).
        one_time: only keeps it in chosen_printing."""
        printing = entry["printing"]
        if self._one_time:
            self.chosen_printing = printing
            self.accept()
            return
        is_deck_printing = printing["id"] == self._deck_scryfall_id
        token_printings.set_default(self._token.token_id, None if is_deck_printing else printing)
        self.accept()
