"""The bars along a page's edges — the same panel, padding and slots,
styled as QWidget#topBar / #bottomBar in style.qss:

    TopBar    — the bar across the top: an optional "← Back", the page's
                title, then what belongs with it (add_left) on the left; its
                controls (search, Filter / Sort, buttons, switches; add) on
                the right.
    BottomBar — the bar across the bottom: a summary of the page (e.g. a
                deck's value and card types) — add_left / add likewise.

    top = TopBar("Decks")
    top.add(search); top.add(filter_button)

    top = TopBar(on_back=go_back)       # a sub-page: title set later
    top.set_title(deck.name)

    bottom = BottomBar()
    bottom.add_left(value_label); bottom.add(count_label)
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ui.components.section_card import back_button

MARGIN_H, MARGIN_V = 40, 16  # left/right (matches the pages' content), top/bottom
SPACING = 12


class _PageBar(QWidget):
    """A bar: items on the left (add_left), a stretch, items on the right (add)."""

    def __init__(self, object_name: str, margin_v: int = MARGIN_V):
        super().__init__()
        self.setObjectName(object_name)
        self.setAttribute(Qt.WA_StyledBackground)  # a plain QWidget draws its QSS background only with this
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(MARGIN_H, margin_v, MARGIN_H, margin_v)
        self._layout.setSpacing(SPACING)
        self._layout.addStretch()
        self._stretch_index = 0  # left items go before it

    def add_left(self, widget: QWidget) -> QWidget:
        """Adds `widget` on the left (after those added there before).
        Returns it."""
        self._layout.insertWidget(self._stretch_index, widget, 0, Qt.AlignVCenter)
        self._stretch_index += 1
        return widget

    def add(self, widget: QWidget) -> QWidget:
        """Adds `widget` at the bar's right end (after those added before).
        Returns it."""
        self._layout.addWidget(widget, 0, Qt.AlignVCenter)
        return widget


class TopBar(_PageBar):
    def __init__(self, title: str = "", on_back=None):
        """title: the page's title (rich text allowed; set_title changes
        it). on_back: a "← Back" button before the title calls it (none
        if None)."""
        super().__init__("topBar")
        if on_back is not None:
            self.add_left(back_button(on_back))
        self._title = self.add_left(QLabel(title))
        self._title.setObjectName("screenTitle")

    def set_title(self, text: str):
        """Changes the title (rich text allowed, e.g. a colored Elo)."""
        self._title.setText(text)


class BottomBar(_PageBar):
    def __init__(self):
        super().__init__("bottomBar", margin_v=10)
