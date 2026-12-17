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
    QWidget, QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QToolButton,
)

from logic import card_search
from ui import theme
from ui.icon_utils import cross_icon

ERROR_COLOR = theme.ERROR
CLEAR_ICON_SIZE = 14  # the × (as the sort / filter buttons' icons)
FIELD_SPACING = 8  # between the field, the clear button and add_before_field widgets
STATUS_MAX_W = 300  # the status text's widest; longer ones take a second line, then "…"
STATUS_GAP = 12  # between it and the field (QLabel#resultCount's padding-right)


class _StatusLabel(QLabel):
    """The text next to the field: on one line up to STATUS_MAX_W, else on
    two, cut off with "…" (the whole text is then its tooltip). It shrinks
    when there's no room, so a message never makes the screen — and with it
    the window — wider: one error lists every is: filter there is."""

    def __init__(self):
        super().__init__()
        self.setObjectName("resultCount")
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        self._full = ""

    def set_message(self, text: str):
        self._full = text
        self._fit()
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        self.ensurePolished()  # (the font size comes from style.qss)
        text_w = self.fontMetrics().horizontalAdvance(self._full) + 1
        return QSize(min(text_w, STATUS_MAX_W) + STATUS_GAP, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        """Shows what fits the label's width of the text."""
        metrics, width = self.fontMetrics(), max(0, self.width() - STATUS_GAP)
        first, rest = self._full, ""
        while " " in first and metrics.horizontalAdvance(first) > width:
            first, _, word = first.rpartition(" ")
            rest = f"{word} {rest}".rstrip()
        lines = [metrics.elidedText(line, Qt.ElideRight, width) for line in (first, rest) if line]
        self.setText("\n".join(lines))
        self.setToolTip(self._full if lines != [line for line in (first, rest) if line] else "")


class SearchBox(QWidget):
    # predicate (entry dict -> bool), or None when the box is empty.
    # Not emitted for invalid queries — the error shows in the label and
    # the screen keeps its current results.
    search_changed = Signal(object)

    def __init__(self, placeholder: str, width: int = 340, delay_ms: int = 250,
                 context_fn=None):
        """placeholder: hint text in the empty box. width: the line
        edit's fixed width. delay_ms: pause after the last keystroke
        before the query is compiled and applied. context_fn: optional callable
        returning the card_search context (e.g. {"is_used": ...}), called
        on every search so it reflects the current decks."""
        super().__init__()
        self._context_fn = context_fn
        # never wider than its contents — a parent layout handing it spare
        # room would push the status text away from the field
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._status = _StatusLabel()  # the result count / error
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
        self._status.set_message(text)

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
            self._status.set_message(str(e))
            return
        self.search_changed.emit(predicate)
