"""titled(): a widget with a chart-style title above it, left-aligned —
the one look for every chart/stat title in the app (QLabel#chartTitle in
style.qss)."""

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

TITLE_SPACING = 8  # between the title and its widget


def titled(title: str, widget: QWidget) -> tuple[QWidget, QLabel]:
    """`widget` with `title` above it. Returns (block, title_label) — keep
    the label to change the title later."""
    block = QWidget()
    layout = QVBoxLayout(block)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(TITLE_SPACING)
    title_label = QLabel(title)
    title_label.setObjectName("chartTitle")
    layout.addWidget(title_label)
    layout.addWidget(widget)
    return block, title_label
