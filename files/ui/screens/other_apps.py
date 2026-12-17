"""OtherAppsScreen: a hub of smaller tools that don't belong on the main
screens — one card per app (a letter badge, what it does and a live
summary line), filling left to right; clicking a card opens the app's
sub-page, whose Back button returns to the hub.

Apps:
  Purchases     — imported Cardmarket purchases (ui.screens.purchases)
  Token Printer — print sheets of a deck's tokens (ui.screens.token_printer)
(The Availability Checker has its own sidebar tab.)

To add an app: build its widget (give it a back_requested signal that
returns here), then call self._add_app(...) in __init__ (with a summary function for
its card, if it has something to show).
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)

from core.text_format import day, plural
from models import purchases as purchase_store
from ui.components.page_bar import TopBar
from ui.flow_layout import FlowLayout
from ui.screens.purchases import PurchasesScreen
from ui.screens.token_printer import TokenPrinterScreen

APP_CARD_W = 440
APP_CARD_SPACING = 14
BADGE_SIZE = 56


class _AppCard(QFrame):
    """One app on the hub: a letter badge, the app's name, what it does
    and a live summary line (summary_fn). Clicking anywhere opens it."""

    clicked = Signal()

    def __init__(self, name: str, description: str, summary_fn=None):
        super().__init__()
        self.setObjectName("appCard")
        self.setFixedWidth(APP_CARD_W)
        self.setCursor(Qt.PointingHandCursor)
        self._summary_fn = summary_fn

        row = QHBoxLayout(self)
        row.setContentsMargins(18, 16, 18, 16)
        row.setSpacing(16)

        badge = QLabel(name[:1])
        badge.setObjectName("appCardBadge")
        badge.setFixedSize(BADGE_SIZE, BADGE_SIZE)
        badge.setAlignment(Qt.AlignCenter)
        row.addWidget(badge, 0, Qt.AlignTop)

        info = QVBoxLayout()
        info.setSpacing(6)
        title = QLabel(name)
        title.setObjectName("appCardName")
        info.addWidget(title)
        text = QLabel(description)
        text.setObjectName("settingsDescription")
        text.setWordWrap(True)
        info.addWidget(text)
        self._summary = QLabel()
        self._summary.setObjectName("settingsLabel")
        info.addWidget(self._summary)
        info.addStretch()
        row.addLayout(info, 1)

        arrow = QLabel("→")
        arrow.setObjectName("appCardArrow")
        row.addWidget(arrow, 0, Qt.AlignVCenter)
        self.refresh()

    def refresh(self):
        """Re-reads the summary line (hidden when there's none)."""
        text = self._summary_fn() if self._summary_fn else ""
        self._summary.setText(text)
        self._summary.setVisible(bool(text))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


def _purchases_summary() -> str:
    """'2 purchases · latest 17-11-2026', or '' when there are none."""
    saved = purchase_store.list_all()
    if not saved:
        return ""
    text = plural(len(saved), "purchase")
    latest = saved[0].get("date")
    return f"{text} · latest {day(latest)}" if latest else text


class OtherAppsScreen(QWidget):
    card_clicked = Signal(object)  # forwarded from apps that show clickable cards

    def __init__(self, app):
        super().__init__()
        self.app = app
        self._cards = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._pages = QStackedWidget()
        layout.addWidget(self._pages)

        self._hub, self._flow = self._build_hub()
        self._pages.addWidget(self._hub)

        self.purchases = PurchasesScreen(app)
        self.purchases.card_clicked.connect(self.card_clicked.emit)
        self._add_app(
            "Purchases",
            "Import Cardmarket purchase PDFs, browse them like your collection, mark them "
            "received, and export them for Moxfield.",
            self.purchases,
            _purchases_summary,
        )

        self.token_printer = TokenPrinterScreen(app)
        self._add_app(
            "Token Printer",
            "Pick a deck and get a Word document with its tokens at real card size, ready to "
            "print and cut — choose how many of each.",
            self.token_printer,
            lambda: f"{plural(len(app.decks), 'deck')} to print from" if app.decks else "",
        )

    def _build_hub(self):
        """The hub page: a top bar, then the app cards, filling left to
        right before wrapping. Scrollable, for when there are many apps."""
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(TopBar("Other Apps"))

        cards = QWidget()
        cards.setObjectName("popoutBlock")  # transparent
        flow = FlowLayout(cards, margin=0, spacing=APP_CARD_SPACING)
        flow.setContentsMargins(40, 24, 40, 24)

        scroll = QScrollArea()
        scroll.setObjectName("decksScroll")  # transparent, borderless
        scroll.setWidgetResizable(True)
        scroll.setWidget(cards)
        outer.addWidget(scroll, 1)
        return page, flow

    def _add_app(self, name: str, description: str, widget: QWidget, summary_fn=None):
        """Adds an app: a card on the hub that opens `widget` (a sub-page;
        its back_requested signal returns to the hub). summary_fn() gives
        the card's live summary line ('' for none)."""
        self._pages.addWidget(widget)
        widget.back_requested.connect(self.show_hub)

        card = _AppCard(name, description, summary_fn)
        card.clicked.connect(lambda: self._pages.setCurrentWidget(widget))
        self._flow.addWidget(card)
        self._cards.append(card)

    def show_hub(self):
        for card in self._cards:
            card.refresh()
        self._pages.setCurrentWidget(self._hub)

    def showEvent(self, event):
        super().showEvent(event)
        for card in self._cards:
            card.refresh()

