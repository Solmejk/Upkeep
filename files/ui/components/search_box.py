"""SearchBox: the Scryfall-syntax search field used by the Collection
and DeckDetail screens — a line edit with a clear (×) button after it,
plus a status label (result count, or the parse error when the query is
invalid). Compiles the
query (card_search.compile_query) once typing pauses and emits the
resulting predicate; the screen decides what to filter with it.
"""

from PySide6.QtCore import Qt, QSize, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QLineEdit, QSizePolicy, QToolButton,
)

from logic import card_search
from ui import theme
from ui.icon_utils import cross_icon

ERROR_COLOR = theme.ERROR
CLEAR_ICON_SIZE = 14  # the × (as the sort / filter buttons' icons)
FIELD_SPACING = 8  # between the field, the clear button and add_before_field widgets


class SearchBox(QWidget):
    # predicate (entry dict -> bool), or None when the box is empty.
    # Not emitted for invalid queries — the error shows in the label and
    # the screen keeps its current results.
    search_changed = Signal(object)

    def __init__(self, placeholder: str, width: int = 340, delay_ms: int = 250,
                 status_above: bool = False, context_fn=None):
        """placeholder: hint text in the empty box. width: the line
        edit's fixed width. delay_ms: pause after the last keystroke
        before the query is compiled and applied. status_above: put the
        status label (result count / error) above the field, right-
        aligned, instead of to its left. context_fn: optional callable
        returning the card_search context (e.g. {"is_used": ...}), called
        on every search so it reflects the current decks."""
        super().__init__()
        self._context_fn = context_fn
        # never wider than its contents — a parent layout handing it spare
        # room would push the status text away from the field
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        layout = QVBoxLayout(self) if status_above else QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4 if status_above else 0)

        self._status = QLabel()
        self._status.setObjectName("resultCount")
        if status_above:
            # same width as the field, so the right-aligned text ends where
            # the field does; long error messages wrap instead of widening it
            self._status.setObjectName("resultCountAbove")  # no right padding
            self._status.setAlignment(Qt.AlignRight)
            self._status.setFixedWidth(width)
            self._status.setWordWrap(True)
        layout.addWidget(self._status)

        # [add_before_field widgets] field [×]
        field_row = QHBoxLayout()
        field_row.setContentsMargins(0, 0, 0, 0)
        field_row.setSpacing(FIELD_SPACING)
        self._field_row = field_row
        layout.addLayout(field_row)

        self._input = QLineEdit()
        self._input.setObjectName("searchInput")
        self._input.setPlaceholderText(placeholder)
        self._input.setToolTip(
            "Scryfall-style search, e.g.  t:creature c:g mv<=3\n"
            "Full guide: Settings → Search syntax"
        )
        self._input.setFixedWidth(width)
        self._input.textChanged.connect(self._on_text_changed)
        field_row.addWidget(self._input)

        self._clear_btn = QToolButton()
        self._clear_btn.setToolTip("Clear search")
        icon = cross_icon(theme.TEXT, CLEAR_ICON_SIZE)
        icon.addPixmap(cross_icon(theme.FAINT, CLEAR_ICON_SIZE).pixmap(CLEAR_ICON_SIZE), QIcon.Disabled)
        self._clear_btn.setIcon(icon)
        self._clear_btn.setIconSize(QSize(CLEAR_ICON_SIZE, CLEAR_ICON_SIZE))
        self._clear_btn.setEnabled(False)  # (nothing to clear yet)
        self._clear_btn.clicked.connect(self._clear_now)
        field_row.addWidget(self._clear_btn)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(delay_ms)
        self._timer.timeout.connect(self._apply)

    def add_before_field(self, widget: QWidget) -> QWidget:
        """Puts `widget` (e.g. a Sort button) right before the field — after
        the result count, so the count stays next to the sort and search."""
        self._field_row.insertWidget(self._field_row.count() - 2, widget)
        return widget

    def _on_text_changed(self, text: str):
        self._clear_btn.setEnabled(bool(text))
        self._timer.start()

    def _clear_now(self):
        """The × button: empties the box and shows everything right away
        (no typing pause to wait for)."""
        self._input.clear()
        self._timer.stop()
        self._apply()
        self._input.setFocus()

    def text(self) -> str:
        return self._input.text()

    def set_result_text(self, text: str):
        """Shows `text` (e.g. "12 results") in the status label."""
        self._status.setStyleSheet("")
        self._status.setText(text)

    def clear(self):
        """Empties the box without emitting search_changed (for screens
        that reset their own content anyway, e.g. opening another deck)."""
        self._input.blockSignals(True)
        self._input.clear()
        self._input.blockSignals(False)
        self._clear_btn.setEnabled(False)
        self._timer.stop()
        self.set_result_text("")

    def _apply(self):
        """Timer slot: compiles the current text and emits the predicate,
        or shows the parse error."""
        query = self._input.text().strip()
        if not query:
            self.set_result_text("")
            self.search_changed.emit(None)
            return
        try:
            context = self._context_fn() if self._context_fn else None
            predicate = card_search.compile_query(query, context)
        except card_search.SearchError as e:
            self._status.setStyleSheet(f"color: {ERROR_COLOR};")
            self._status.setText(str(e))
            return
        self.search_changed.emit(predicate)
