"""HomeScreen: the app's landing page — a welcome message, the
collection's value over time (a line chart) and the commander of the day:
a legendary creature you own, new each day, beside the cards you own that
go best with it by tag synergy (logic.commander_synergy; the links come
from Settings → Cards → Tag synergy). The showcases are kept for later
but not shown (see the note in HomeScreen.__init__). Collection numbers
live on the Collection screen; the full Moxfield refresh on Settings.
"""

import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app import MTGApp
from core.text_format import euro, plural
from logic import commander_synergy, daily_commander
from models import card_tags, tag_synergy, value_history
from ui.components.clickable_label import ClickableLabel
from ui.components.image_tile import picture_tile
from ui.components.line_chart import LineChart
from ui.components.rules_text import RulesText
from ui.components.section_card import SectionCard
from ui.layout_utils import clear_layout

ART_W, ART_H = 180, 252  # the commander of the day's image
TEXT_MAX_W = 300  # the commander's text column (rules text wraps here)
PARTNERS = 3  # cards shown beside the commander of the day
PARTNER_W, PARTNER_H = 150, 210  # their images
VALUE_CHART_H = 320  # the collection value chart (full width)


class _CommanderOfTheDay(SectionCard):
    """A legendary creature from your collection, a new one each day
    (daily_commander.pick): its art, name, type line, rules text and copies
    owned — and beside it the PARTNERS cards you own that go best with it
    by tag synergy (logic.commander_synergy), each with the tag link that
    picked it. Hidden when you own no legendary creature. refresh()
    rebuilds it when the day changes."""

    def __init__(self, home):
        super().__init__("Commander of the day", width=None)
        self._home = home
        self._shown = None  # (day, card name) on screen — rebuilt only when it changes
        self._row = QHBoxLayout()
        self._row.setSpacing(24)
        self.body.addLayout(self._row)

    def refresh(self):
        entries = self._home.app.collection.cards
        day = datetime.date.today()
        entry = daily_commander.pick(entries, day)
        key = (day, entry.name if entry else None)
        if key == self._shown:
            return
        self._shown = key
        clear_layout(self._row)
        self.setVisible(entry is not None)
        if entry is None:
            return

        card = entry.printing
        art = picture_tile(card.image_url, card.image_cache_name, entry, width=ART_W, height=ART_H)
        art.setToolTip("Click for the card")
        art.clicked.connect(self._home.card_clicked.emit)
        # the commander and its text centred beside the (taller) partners
        self._row.addWidget(art, 0, Qt.AlignVCenter)
        self._row.addWidget(self._text_column(entry, entries), 0, Qt.AlignVCenter)
        partners = self._partners_column(entry, entries)
        if partners is not None:
            self._row.addSpacing(16)
            self._row.addWidget(partners, 0, Qt.AlignTop)

    def _text_column(self, entry, entries) -> QWidget:
        """Name, type line, rules text and copies owned."""
        column = QWidget()
        column.setObjectName("popoutBlock")  # transparent
        column.setFixedWidth(TEXT_MAX_W)
        text = QVBoxLayout(column)
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(4)
        name = ClickableLabel(entry.name)
        name.setObjectName("headline")
        name.setWordWrap(True)
        name.setToolTip("Click for the card")
        name.clicked.connect(lambda: self._home.card_clicked.emit(entry))
        text.addWidget(name)

        card = entry.printing
        copies = daily_commander.copies_owned(entries, entry.name)
        rules = card.face_field("oracle_text")  # the front face's
        rows = (
            (QLabel(card.front_type.strip()), "settingsDescription"),
            (RulesText(rules) if rules else None, "bodyText"),
            (QLabel(f"{plural(copies, 'copy', 'copies')} owned"), "settingsDescription"),
        )
        for label, style in rows:
            if label is not None:
                label.setObjectName(style)
                label.setWordWrap(True)
                text.addWidget(label)
        return column

    def _partners_column(self, entry, entries) -> QWidget | None:
        """The best tag-synergy partners, each image with
        its name and the link that picked it. A hint instead when the
        commander has no tags; None without synergy data or partners."""
        if not tag_synergy.available():
            return None
        column = QWidget()
        column.setObjectName("popoutBlock")  # transparent
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        if not card_tags.tags_for(entry.name):
            hint = QLabel("Tag this commander to see the cards you own\nthat go best with it.")
            hint.setObjectName("settingsDescription")
            layout.addWidget(hint)
            return column
        partners = commander_synergy.best_partners(entry, entries, PARTNERS)
        if not partners:
            return None

        row = QHBoxLayout()
        row.setSpacing(16)
        for partner in partners:
            row.addWidget(self._partner(partner), 0, Qt.AlignTop)
        layout.addLayout(row)
        return column

    def _partner(self, partner) -> QWidget:
        """One partner: its image (click: the card), name and why."""
        box = QWidget()
        box.setObjectName("popoutBlock")  # transparent
        box.setFixedWidth(PARTNER_W)
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        card = partner.copies.printing
        tile = picture_tile(card.image_url, card.image_cache_name, partner.copies,
                            width=PARTNER_W, height=PARTNER_H)
        tile.setToolTip("Click for the card")
        tile.clicked.connect(self._home.card_clicked.emit)
        layout.addWidget(tile)
        name = QLabel(partner.copies.name)
        name.setObjectName("bodyText")
        name.setWordWrap(True)
        layout.addWidget(name)
        mine, theirs = partner.reason
        more = len(partner.links) - 1
        # one line when it fits, wrapping only at spaces: a tag keeps its hyphens
        # (non-breaking ones), so the column stays about as tall as the commander
        def keep(tag): return tag.replace("-", "‑")
        why = QLabel(f"{keep(mine)} → {keep(theirs)}" + (f" +{more}" if more else ""))
        why.setObjectName("settingsDescription")
        why.setWordWrap(True)
        why.setToolTip("\n".join(
            [f"Fits {len(partner.links)} of the commander's tags (tag synergy score {partner.score:.0f}):"]
            + [f"{a} → {b}" for a, b in partner.links]))
        layout.addWidget(why)
        return box


class HomeScreen(QWidget):
    card_clicked = Signal(object)  # a card was clicked (commander of the day, its partners): its Copies

    def __init__(self, app: MTGApp):
        """Builds and populates the screen from `app`'s current state —
        rebuilt from scratch (not updated in place) whenever the
        underlying data changes, see MainWindow._rebuild_data_screens.
        The commander card checks for a new day each time Home is shown."""
        super().__init__()
        self.app = app

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(20)

        welcome_text = f"Welcome, {app.username}" if app.is_logged_in else "Welcome"
        title = QLabel(welcome_text)
        title.setObjectName("homeTitle")
        layout.addWidget(title)

        if not app.is_logged_in:
            hint = QLabel("Log in via the avatar in the sidebar to load your collection.")
            hint.setObjectName("homeHint")
            layout.addWidget(hint)

        if app.is_logged_in:
            layout.addWidget(self._value_card(app))

        # the commander of the day: only as wide as its contents
        self._commander_card = _CommanderOfTheDay(self)
        layout.addWidget(self._commander_card, 0, Qt.AlignLeft)
        # Built now as well as on every show (a new day: a new commander):
        # built only in showEvent, it would grow the window mid-show and
        # Windows then drops the maximized size.
        self._commander_card.refresh()

        # KEPT FOR LATER, NOT IN USE: the showcases (ui/components/showcase_panel.py,
        # models/showcases.py). To show them again, add here:
        #     self.showcases = ShowcasePanel(app)
        #     self.showcases.card_clicked.connect(self.card_clicked.emit)
        #     layout.addWidget(self.showcases, 1)
        # (and no addStretch below). Don't delete them in a cleanup.

        layout.addStretch(1)  # keep everything at the top

    def showEvent(self, event):
        super().showEvent(event)
        self._commander_card.refresh()  # a new day: a new commander

    @staticmethod
    def _value_card(app: MTGApp) -> SectionCard:
        """"Collection value": today's total in € over its history — the
        shared card (SectionCard) and line graph (LineChart)."""
        card = SectionCard("Collection value", width=None)
        total = QLabel(euro(value_history.collection_value(app.collection.cards)))
        total.setObjectName("statValue")
        card.body.addWidget(total)
        chart = LineChart(value_history.load(app.username),
                          empty_text="No value history yet — refresh the collection to add the first point.")
        chart.setFixedHeight(VALUE_CHART_H)
        card.body.addWidget(chart)
        return card
