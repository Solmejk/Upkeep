"""CardStackPopup: a stacked CardGridView's stack, opened — every version
(printing / finish) of the card in a small grid of its own, in a popup
over the stack. Clicking a version emits card_clicked (and closes it);
clicking outside or Esc closes it."""

import math

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout

from core.text_format import euro, plural
from ui.components.card_grid_view import GRID_SPACING, CardGridView, CardStack

MAX_COLUMNS = 6
MAX_ROWS = 2  # more versions than fit: the grid scrolls
PADDING = 16
SCREEN_MARGIN = 12  # kept free between the popup and the screen edge


def version_caption(copies) -> str:
    """A version's caption in the popup: its set and collector number."""
    return f"{copies.set_code.upper()} #{copies.cn}"


class CardStackPopup(QFrame):
    card_clicked = Signal(object)  # a version: its Copies

    def __init__(self, stack: CardStack, cell_width: int, tint_fn=None, dim_fn=None, parent=None):
        super().__init__(parent, Qt.Popup)
        self.setObjectName("stackPopup")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_StyledBackground)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(PADDING, PADDING - 4, PADDING, PADDING - 4)
        layout.setSpacing(2)

        title = QLabel(stack.name)
        title.setObjectName("chartTitle")
        layout.addWidget(title)
        value = sum(v.value for v in stack.versions)
        details = f"{plural(len(stack.versions), 'version')}  ·  {plural(stack.quantity, 'copy', 'copies')}"
        if value:
            details += f"  ·  {euro(value)}"
        info = QLabel(details)
        info.setObjectName("settingsLabel")
        layout.addWidget(info)

        grid = CardGridView(cell_width=cell_width, tint_fn=tint_fn, dim_fn=dim_fn,
                            stacked=True, group_versions=False, caption_fn=version_caption)
        grid.setCardData(stack.versions)
        grid.card_clicked.connect(self._picked)
        layout.addWidget(grid)

        # sized to show the versions: up to MAX_COLUMNS x MAX_ROWS of them
        count = len(stack.versions)
        columns = min(count, MAX_COLUMNS)
        rows = math.ceil(count / columns)
        grid.ensurePolished()  # (the popup's QSS can change the frame)
        cell = grid.sizeHintForIndex(grid.model().index(0, 0))
        frame = 2 * grid.frameWidth()
        width = columns * cell.width() + (columns + 1) * GRID_SPACING + frame + 1  # (Qt wraps an exact fit)
        grid.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        if rows > MAX_ROWS:
            width += grid.verticalScrollBar().sizeHint().width()
        else:  # all shown: no scrollbar to take room from the last column
            grid.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        shown_rows = min(rows, MAX_ROWS)
        height = shown_rows * cell.height() + (shown_rows + 1) * GRID_SPACING + frame
        grid.setFixedSize(width, height)

    def show_over(self, center: QPoint):
        """Shows the popup centered on `center` (global), kept on screen."""
        self.adjustSize()
        screen = (QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()).availableGeometry()
        x = center.x() - self.width() // 2
        y = center.y() - self.height() // 2
        x = max(screen.left() + SCREEN_MARGIN, min(x, screen.right() - SCREEN_MARGIN - self.width()))
        y = max(screen.top() + SCREEN_MARGIN, min(y, screen.bottom() - SCREEN_MARGIN - self.height()))
        self.move(x, y)
        self.show()

    def _picked(self, copies):
        self.close()
        self.card_clicked.emit(copies)
