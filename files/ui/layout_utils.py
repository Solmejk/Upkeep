"""Small generic helpers for working with Qt layouts, shared by every
screen that rebuilds part of itself from scratch on a refresh."""

from PySide6.QtWidgets import QLayout


def clear_layout(layout: QLayout):
    """Empties `layout`: every widget in it is scheduled for deletion, and
    nested layouts are emptied the same way. Used before rebuilding part
    of a screen, so old widgets don't pile up underneath the new ones."""
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())
