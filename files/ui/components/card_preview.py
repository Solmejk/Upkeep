"""CardPreview: a panel showing one card's image large — e.g. on a deck
page, the card the mouse is over (connect ImageTile.hovered, or
build_card_section's on_hover, to show_card). Styled as QWidget#cardPreview
in style.qss.

    preview = CardPreview()
    preview.show_card(deck.commanders[0])          # what it starts on
    rebuild_card_sections(..., on_hover=preview.show_card)
    preview.add_below(stats)                       # e.g. the deck's charts, under the card

The card stays put; what's under it scrolls when the window is too short
to show it all (instead of forcing the window taller).
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget

from models.card import as_copies
from ui.components.image_tile import make_placeholder
from ui.image_loader import ImageLoader

IMAGE_W, IMAGE_H = 336, 470  # the card (5:7)
RADIUS = 16
PADDING = 20
BELOW_SPACING = 24  # between the card and what's under it (add_below)


class CardPreview(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("cardPreview")
        self.setAttribute(Qt.WA_StyledBackground)  # paint its QSS background
        self.setFixedWidth(IMAGE_W + 2 * PADDING)
        self._shown = None  # (image url, cache name) on screen / loading
        self._request = 0  # the latest load's number — older results are dropped

        layout = QVBoxLayout(self)
        layout.setContentsMargins(PADDING, PADDING, 0, 0)  # (the scrolling part's bar uses the right padding)
        layout.setSpacing(0)
        self._image = QLabel()
        self._image.setFixedSize(IMAGE_W, IMAGE_H)
        self._image.setAlignment(Qt.AlignCenter)
        self._image.setPixmap(make_placeholder(IMAGE_W, IMAGE_H, RADIUS))
        layout.addWidget(self._image)

        below = QWidget()
        below.setObjectName("popoutBlock")  # transparent
        self._below = QVBoxLayout(below)
        self._below.setContentsMargins(0, BELOW_SPACING, 0, PADDING)
        self._below.setSpacing(BELOW_SPACING)
        self._below.addStretch()
        scroll = QScrollArea()
        scroll.setObjectName("decksScroll")  # transparent
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(below)
        layout.addWidget(scroll, 1)

    def add_below(self, widget: QWidget) -> QWidget:
        """Adds `widget` under the card (after those added before). Returns it."""
        self._below.insertWidget(self._below.count() - 1, widget)  # before the stretch
        return widget

    def show_card(self, card):
        """Shows `card` (Copies, or a card dict Copies can read). The
        image loads in the background; the last card asked for wins."""
        printing = as_copies(card).printing
        source = (printing.image_url, printing.image_cache_name)
        if source == self._shown or not source[0]:
            return
        self._shown = source
        self._request += 1
        ImageLoader.instance().submit(
            token=self._request, url=source[0], cache_name=source[1],
            width=IMAGE_W, height=IMAGE_H, radius=RADIUS,
            on_ready=self._on_ready)

    def _on_ready(self, token, image: QImage):
        if token == self._request:  # not a card the mouse has since left
            self._image.setPixmap(QPixmap.fromImage(image))
