"""TEMPORARY: the shared launcher for the ui_preview/ screens — opens one
screen next to the real sidebar, with your real (cached) data, the app's
stylesheet (plus the preview's own PREVIEW_QSS) and the real card popup.
F5 restarts the preview, picking up edits.

Importing this puts files/ on the import path, so a preview imports it
first:   import _launcher   (then the app's own modules)
"""

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # files/

from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QWidget

from app import MTGApp
from core import paths, session
from ui import theme

# the sidebar's pages, in the app's order (main_window.py)
PAGES = ("Home", "Decks", "Collection", "Game Tracker", "Availability", "Other Apps", "Settings")


def run(page: str, make_screen, preview_qss: str = ""):
    """Opens the preview window, maximized, and runs until it's closed.
    page: the sidebar entry to show selected. make_screen(app, show_card):
    builds the screen and wires its signals; show_card(copies) opens the
    real card popup. preview_qss: QSS appended after style.qss (@NAME
    colors allowed)."""
    app = MTGApp(session.get_saved_username())

    qt_app = QApplication(sys.argv)
    qt_app.setWindowIcon(QIcon(str(paths.APP_ICON_PATH)))
    qt_app.setStyleSheet(theme.stylesheet(preview_qss))

    window = QMainWindow()
    window.setWindowTitle(f"Upkeep — {page} preview (F5: restart)")
    root = QWidget()
    row = QHBoxLayout(root)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)

    from ui.sidebar import Sidebar
    sidebar = Sidebar(app)  # for context only: nav does nothing here
    for name in PAGES:
        sidebar.add_item(name)
    sidebar.set_current(PAGES.index(page))
    row.addWidget(sidebar)

    from ui.components.card_modal import CardModal
    card_modal = CardModal(app, window)
    row.addWidget(make_screen(app, card_modal.show_card), 1)
    window.setCentralWidget(root)
    card_modal.raise_()  # above the screen, which was added after it

    def restart():
        subprocess.Popen([sys.executable, *sys.argv])
        qt_app.quit()
    QShortcut(QKeySequence("F5"), window, activated=restart)

    window.showMaximized()
    sys.exit(qt_app.exec())
