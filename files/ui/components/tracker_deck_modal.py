"""TrackerDeckModal: a Game Tracker deck's popout (see TrackerPopout) —
its commander's card, Elo / games / wins / win rate, its Elo over time,
its nemesis (the deck that has beaten it most) and prey (the deck it has
beaten most) — click either to open that deck — its recent games and who
has piloted it. Opened by clicking a deck in the Game Tracker, your best
deck on Home or the Elo block on a deck page (MainWindow owns the one
instance).
"""

import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from core.text_format import day, percent, plural
from models import game_tracker as gt
from models.profile import Profile
from ui.components.tracker_card import commander_tile, has_commander_art
from ui.components.tracker_popout import TrackerPopout
from ui.layout_utils import clear_layout
from ui.theme import LOSS, MUTED, WIN

ART_W, ART_H = 150, 210            # the deck's commander, top left
RIVAL_ART_W, RIVAL_ART_H = 60, 84  # nemesis / prey commanders
RECENT_GAMES = 5


class _RivalCard(QFrame):
    """Nemesis / prey: a title, the deck's commander, the deck + owner and
    the head-to-head. Clicking it opens that deck (clicked: its key)."""

    clicked = Signal(object)

    def __init__(self, title: str, color: str, tooltip: str):
        super().__init__()
        self.setObjectName("settingsSection")
        self.setToolTip(tooltip)
        self._key = None
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 12, 12, 12)
        row.setSpacing(12)
        self._art_slot = QHBoxLayout()
        self._art_slot.setContentsMargins(0, 0, 0, 0)
        row.addLayout(self._art_slot)
        text = QVBoxLayout()
        text.setSpacing(2)
        heading = QLabel(title)
        heading.setStyleSheet(f"color: {color}; font-weight: bold; background: transparent;")
        text.addWidget(heading)
        self._body = QLabel()
        self._body.setObjectName("settingsLabel")
        self._body.setWordWrap(True)
        self._body.setTextFormat(Qt.RichText)
        text.addWidget(self._body)
        text.addStretch()  # heading and text at the top, whatever the other card's height
        row.addLayout(text, 1)

    def set_matchup(self, app, m: dict | None, none_text: str):
        clear_layout(self._art_slot)
        self._key = m["key"] if m else None
        self.setCursor(Qt.PointingHandCursor if m else Qt.ArrowCursor)
        if m is None:
            self._body.setText(f"<span style='color:{MUTED}'>{none_text}</span>")
            return
        if has_commander_art(app, m["deck"]):
            art = commander_tile(app, m["deck"], m["key"], RIVAL_ART_W, RIVAL_ART_H, radius=4)
            art.clicked.connect(self.clicked.emit)
            self._art_slot.addWidget(art, 0, Qt.AlignTop)
        self._body.setText(
            f"<b>{html.escape(m['deck'].name)}</b><br>"
            f"<span style='color:{MUTED}'>{html.escape(m['owner'].display_name)}'s deck<br>"
            f"Record against it: {m['wins']}–{m['losses']}</span>")

    def mouseReleaseEvent(self, event):
        if self._key is not None and event.button() == Qt.LeftButton:
            self.clicked.emit(self._key)
        super().mouseReleaseEvent(event)


class TrackerDeckModal(TrackerPopout):
    def __init__(self, app, parent=None):
        """app: for the commanders' card images and who "you" are."""
        super().__init__(parent)
        self._app = app
        self._tracker = None
        self._player_label = None

        rivals = QWidget()
        row = QHBoxLayout(rivals)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self._nemesis = _RivalCard("Nemesis", LOSS, "The deck that has beaten this deck the most — click to open it")
        self._prey = _RivalCard("Prey", WIN, "The deck this deck has beaten the most — click to open it")
        for card in (self._nemesis, self._prey):
            card.clicked.connect(self._open_deck)
            row.addWidget(card, 1)
        self.add_block(rivals)

        self._recent, _ = self.add_rows("Recent games")
        self._pilots, _ = self.add_rows("Pilots")
        self.finish()

    def show_deck(self, tracker: gt.GameTracker, deck_key: tuple, player_label=None):
        """Fills the popout for one deck (deck_key: DeckStats.key) and shows
        it. player_label(player) -> str: how to name players (e.g. "(you)")."""
        self._tracker, self._player_label = tracker, player_label
        label = player_label or (lambda p: p.display_name)
        stats = next(s for s in tracker.deck_stats() if s.key == deck_key)
        owner = "Your deck" if self._app.is_me(stats.owner) else f"{html.escape(stats.owner.display_name)}'s deck"
        sub = owner
        if stats.deck.commander and stats.deck.commander != stats.deck.name:
            sub += f" · {html.escape(stats.deck.commander)}"
        self.show_stats(stats.deck.name, sub, stats, tracker.deck_elo_history(deck_key),
                        Profile().deck_rating(stats))
        art = None
        if has_commander_art(self._app, stats.deck):
            art = commander_tile(self._app, stats.deck, deck_key, ART_W, ART_H,
                                 hover=False)
            art.setCursor(Qt.ArrowCursor)  # nothing to click: it's the deck shown
        self.set_art(art)

        matchups = tracker.deck_matchups(deck_key)
        self._nemesis.set_matchup(self._app, gt.nemesis(matchups), "No deck has beaten it yet.")
        self._prey.set_matchup(self._app, gt.prey(matchups), "It hasn't beaten a deck yet.")

        self._recent.set_rows(self._recent_rows(tracker, deck_key, stats.owner, label), "No games yet.")
        self._pilots.set_rows([
            [html.escape(label(player)) + ("" if player.id == stats.owner.id
                                           else f" <span style='color:{MUTED}'>(borrowed)</span>"),
             plural(games, "game"), plural(wins, "win"), percent(wins / games * 100)]
            for player, games, wins in tracker.deck_pilots(deck_key)])
        self.pop_up()

    @staticmethod
    def _recent_rows(tracker, deck_key, owner, label) -> list:
        """The deck's last games: date, who else was at the table, (the pilot
        if it was borrowed) and won / lost."""
        rows = []
        for game, seat in tracker.deck_games(deck_key)[:RECENT_GAMES]:
            others = [s.deck.name or "unknown deck" for s in game.seats if s is not seat]
            text = f"<span style='color:{MUTED}'>{day(game.date)}</span> &nbsp;vs {html.escape(', '.join(others))}"
            if seat.player_id != owner.id:
                text += f" <span style='color:{MUTED}'>· played by {html.escape(label(tracker.players[seat.player_id]))}</span>"
            if game.winner_id is None:
                result = ("Draw", MUTED)
            else:
                result = ("Won", WIN) if game.winner_id == seat.player_id else ("Lost", LOSS)
            rows.append([text, result])
        return rows

    def _open_deck(self, deck_key):
        """A nemesis / prey was clicked: show that deck instead."""
        if self._tracker is not None:
            self.show_deck(self._tracker, deck_key, self._player_label)
