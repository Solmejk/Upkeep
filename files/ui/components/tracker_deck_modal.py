"""TrackerDeckModal: a Game Tracker deck's popout (like the player
popout) — Elo / games / wins / win rate tiles, its Elo over time (see
TrackerPopout), its nemesis (the deck that has beaten it most), its prey
(the deck it has beaten most) and who has piloted it. Opened by clicking
a deck name in the Game Tracker's Decks table, your best deck on Home or
the Elo block on a deck page (MainWindow owns the one instance).
"""

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from models import game_tracker as gt
from core.text_format import plural
from ui.components.tracker_popout import TrackerPopout
from ui.theme import LOSS, MUTED, WIN


class _RivalCard(QFrame):
    """Nemesis / prey: a title, the deck + owner, and the head-to-head."""

    def __init__(self, title: str, color: str, tooltip: str):
        super().__init__()
        self.setObjectName("settingsSection")
        self.setToolTip(tooltip)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)
        heading = QLabel(title)
        heading.setStyleSheet(f"color: {color}; font-weight: bold; background: transparent;")
        layout.addWidget(heading)
        self._body = QLabel()
        self._body.setObjectName("settingsLabel")
        self._body.setWordWrap(True)
        self._body.setTextFormat(Qt.RichText)
        layout.addWidget(self._body)

    def set_matchup(self, m: dict | None, none_text: str):
        if m is None:
            self._body.setText(f"<span style='color:{MUTED}'>{none_text}</span>")
            return
        self._body.setText(
            f"<b>{html.escape(m['deck'].name)}</b><br>"
            f"<span style='color:{MUTED}'>{html.escape(m['owner'].display_name)}'s deck<br>"
            f"Record against it: {m['wins']}–{m['losses']}</span>")


class TrackerDeckModal(TrackerPopout):
    def __init__(self, parent=None):
        super().__init__(parent)
        rivals = QHBoxLayout()
        rivals.setSpacing(8)
        self._nemesis = _RivalCard("Nemesis", LOSS, "The deck that has beaten this deck the most")
        self._prey = _RivalCard("Prey", WIN, "The deck this deck has beaten the most")
        rivals.addWidget(self._nemesis)
        rivals.addWidget(self._prey)
        self._layout.addLayout(rivals)

        self.add_section("Pilots")
        self._pilots = self.add_text()
        self.finish()

    def show_deck(self, tracker: gt.GameTracker, deck_key: tuple, player_label=None):
        """Fills the popout for one deck (deck_key: DeckStats.key) and shows
        it. player_label(player) -> str: how to name players (e.g. "(you)")."""
        label = player_label or (lambda p: p.display_name)
        stats = next(s for s in tracker.deck_stats() if s.key == deck_key)
        sub = f"{label(stats.owner)}'s deck"
        if stats.deck.commander and stats.deck.commander != stats.deck.name:
            sub += f" · {stats.deck.commander}"
        self.show_stats(stats.deck.name, sub, stats, tracker.deck_elo_history(deck_key))

        matchups = tracker.deck_matchups(deck_key)
        self._nemesis.set_matchup(gt.nemesis(matchups), "No deck has beaten it yet.")
        self._prey.set_matchup(gt.prey(matchups), "It hasn't beaten a deck yet.")

        lines = []
        for player, games, wins in tracker.deck_pilots(deck_key):
            borrowed = "" if player.id == stats.owner.id else f" <span style='color:{MUTED}'>(borrowed)</span>"
            lines.append(f"{html.escape(label(player))}{borrowed} — "
                         f"<span style='color:{MUTED}'>{plural(games, 'game')}, {plural(wins, 'win')}, "
                         f"{wins / games * 100:.0f}% win rate</span>")
        self._pilots.setText("<br>".join(lines))
        self.pop_up()
