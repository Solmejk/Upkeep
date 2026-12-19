"""ColorSwatches: pick one of the phone's life box colours (theme.SEAT_COLORS)
or none — a row of round swatches after a "None" button."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from ui import theme

SWATCH = 28  # px across


class ColorSwatches(QWidget):
    def __init__(self, current: str, on_pick, parent=None):
        """current: the chosen colour's name, "" for none. on_pick(name):
        a colour was clicked ("" for None) — not the one already chosen."""
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for name, color in [("", None), *theme.SEAT_COLORS.items()]:
            button = QPushButton("None" if color is None else "")
            button.setCheckable(True)
            button.setChecked(name == current)
            button.setCursor(Qt.PointingHandCursor)
            button.setToolTip("No colour of your own" if color is None else name.capitalize())
            if color is None:
                button.setObjectName("backButton")
            else:
                button.setObjectName("colorSwatch")
                button.setFixedSize(SWATCH, SWATCH)
                # its own colour, also under the mouse and pressed (style.qss: the outline)
                button.setStyleSheet(f"QPushButton, QPushButton:hover, QPushButton:pressed {{ background: {color}; }}")
            button.clicked.connect(lambda _=False, n=name: n != current and on_pick(n))
            row.addWidget(button)
        row.addStretch()
