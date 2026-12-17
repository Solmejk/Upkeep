"""TrackerCard: your Game Tracker summary — your best deck's commander
art, your Elo and record, and that deck's stats. Shown at the top of the
Game Tracker."""

import html
from urllib.parse import quote

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from core.text_format import plural
from models import game_tracker as gt
from models.profile import Profile
from ui import theme
from ui.components.clickable_label import ClickableLabel
from ui.components.image_tile import ImageTile, picture_tile
from ui.layout_utils import clear_layout
from ui.theme import elo_color

MUTED = theme.MUTED
ART_W, ART_H = 180, 252  # the best deck's commander art
NAMED_IMAGE_URL = "https://api.scryfall.com/cards/named?format=image&version=normal&fuzzy={}"


def _own_deck(app, deck: gt.DeckRef):
    """Your loaded deck a tracked deck refers to, or None."""
    return next((d for d in app.decks if deck.deck_id and d.deck_id == deck.deck_id), None)


def has_commander_art(app, deck: gt.DeckRef) -> bool:
    """True if a tracked deck's commander card can be found: it's one of
    your decks or its commander is known — a deck name alone (e.g.
    "Terra combat reanimator") isn't a card."""
    return bool(deck.commander) or _own_deck(app, deck) is not None


def commander_art(app, deck: gt.DeckRef) -> tuple:
    """(image url, cache name) of a tracked deck's commander: from your
    loaded deck when it's one of yours, else Scryfall by the commander's
    (or the deck's) name."""
    mine = _own_deck(app, deck)
    if mine is not None:
        if not mine.cards:
            mine.load()
        if mine.commander_art():
            return mine.commander_art()
    name = deck.commander or deck.name
    return NAMED_IMAGE_URL.format(quote(name)), f"named_{name.lower().replace(' ', '_')}"


def commander_tile(app, deck: gt.DeckRef, payload=None, width: int = ART_W, height: int = ART_H,
                   radius: int = 8, hover: bool = True) -> ImageTile:
    """A tracked deck's commander card image (no caption); clicked emits
    payload. Starts loading the image."""
    url, cache_name = commander_art(app, deck)
    return picture_tile(url, cache_name, payload, width, height, radius, hover)


class TrackerCard(QFrame):
    """Your Game Tracker summary: commander art of your best deck, your Elo
    and record, and that deck's stats. Re-read with refresh()."""

    def __init__(self, screen, heading: str = "Game Tracker"):
        """screen: the screen showing it — has .app and the player_clicked /
        deck_clicked signals, which the card's clicks emit. heading: the
        card's title."""
        super().__init__()
        self._heading = heading
        self.setObjectName("settingsSection")
        self._home = screen
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(24, 22, 24, 22)
        self._layout.setSpacing(28)

    def refresh(self):
        clear_layout(self._layout)

        app = self._home.app
        tracker = gt.GameTracker()
        me = tracker.find_moxfield(app.username) if app.is_logged_in else None
        stats = next((s for s in tracker.player_stats() if me and s.player.id == me.id), None)
        if stats is None or not stats.games:
            note = QLabel("Record games in the Game Tracker to see your Elo and best deck here.")
            note.setObjectName("settingsDescription")
            note.setWordWrap(True)
            self._layout.addWidget(note, 0, Qt.AlignTop)
            return

        decks = tracker.player_decks(me.id)
        best = decks[0] if decks else None
        if best is not None:
            art = commander_tile(app, best.deck, best.key)
            art.setToolTip("Click for the deck's stats")
            art.clicked.connect(lambda key: self._home.deck_clicked.emit(key))
            self._layout.addWidget(art, 0, Qt.AlignTop)  # at the top when the card is stretched taller

        text = QVBoxLayout()
        text.setSpacing(4)
        heading = QLabel(self._heading)
        heading.setObjectName("settingsSectionTitle")
        text.addWidget(heading)

        elo = ClickableLabel()
        elo.clicked.connect(lambda: self._home.player_clicked.emit(me.id))
        elo.setTextFormat(Qt.RichText)
        rating = Profile().player_rating(stats.player)
        shown = rating["elo"] if rating else stats.elo  # the global Elo is the main one, once you have it
        elo.setText(f"<span style='font-size:44px; font-weight:bold; color:{elo_color(shown)}'>"
                    f"{shown:.0f}</span> <span style='color:{MUTED}'>{'global Elo' if rating else 'Elo'}</span>")
        elo.setToolTip("Click for your stats and Elo chart")
        text.addWidget(elo)
        if rating:
            own = QLabel(f"{stats.elo:.0f} from the games in this Upkeep")
            own.setObjectName("settingsDescription")
            own.setWordWrap(True)
            text.addWidget(own)
        record = QLabel(f"{plural(stats.games, 'game')} · {plural(stats.wins, 'win')} · "
                        f"{stats.win_rate * 100:.0f}% win rate")
        record.setObjectName("settingsDescription")
        text.addWidget(record)

        if best is not None:
            text.addSpacing(8)
            deck = ClickableLabel()
            deck.clicked.connect(lambda: self._home.deck_clicked.emit(best.key))
            deck.setTextFormat(Qt.RichText)
            deck.setWordWrap(True)
            deck.setText(
                f"<span style='color:{MUTED}'>Best deck</span><br>"
                f"<b style='font-size:22px'>{html.escape(best.deck.name)}</b><br>"
                f"<span style='color:{elo_color(best.elo)}'><b>{best.elo:.0f}</b></span>"
                f"<span style='color:{MUTED}'> Elo · {best.win_rate * 100:.0f}% win rate · "
                f"{plural(best.games, 'game')}</span>")
            deck.setToolTip("Click for the deck's stats")
            text.addWidget(deck)
        text.addStretch()
        self._layout.addLayout(text, 1)
