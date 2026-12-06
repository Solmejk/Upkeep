"""PlayerModal: a Game Tracker player's popout (like the card popout) —
name, Elo / games / wins / win rate tiles, their Elo over time (see
TrackerPopout), their best deck (highest deck Elo) and the rest of their
decks. Opened by clicking a player's name on the Game Tracker screen or
your Elo on Home (MainWindow owns the one instance).
"""

import html

from models import game_tracker as gt
from core.text_format import plural
from ui.components.tracker_popout import TrackerPopout
from ui.theme import MUTED, elo_color

MAX_OTHER_DECKS = 6


class PlayerModal(TrackerPopout):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.add_section("Best deck")
        self._best = self.add_text()
        self._others_title = self.add_section("Other decks", muted=True)
        self._others = self.add_text()
        self.finish()

    def show_player(self, tracker: gt.GameTracker, player_id: str, you: bool = False):
        """Fills the popout for one player and shows it. you: mark as "(you)"."""
        player = tracker.players[player_id]
        stats = next(s for s in tracker.player_stats() if s.player.id == player_id)
        if player.kind == gt.MOXFIELD:
            sub = f"Moxfield: {player.username}" if player.nickname else "Moxfield player"
        else:
            sub = "Guest"
        self.show_stats(player.display_name + ("  (you)" if you else ""), sub, stats,
                        tracker.player_elo_history(player_id))

        decks = tracker.player_decks(player_id)
        if decks:
            self._best.setText(self._deck_html(decks[0], tracker, big=True))
        else:
            self._best.setText(f"<span style='color:{MUTED}'>No games with their own decks yet.</span>")
        others = decks[1:MAX_OTHER_DECKS + 1]
        text = "<br>".join(self._deck_html(d, tracker) for d in others)
        if len(decks) > MAX_OTHER_DECKS + 1:
            text += f"<br><span style='color:{MUTED}'>+ {len(decks) - MAX_OTHER_DECKS - 1} more</span>"
        self._others.setText(text)
        self._others_title.setVisible(bool(others))
        self._others.setVisible(bool(others))
        self.pop_up()

    @staticmethod
    def _deck_html(s: gt.DeckStats, tracker: gt.GameTracker, big: bool = False) -> str:
        """One deck: name, Elo (colored), win rate and games — plus who else
        has played it."""
        name = html.escape(s.deck.name)
        name = f"<span style='font-size:15px'><b>{name}</b></span>" if big else name
        line = (f"{name} &nbsp; <span style='color:{elo_color(s.elo)}'><b>{s.elo:.0f}</b></span>"
                f" <span style='color:{MUTED}'>Elo · {s.win_rate * 100:.0f}% win rate · "
                f"{plural(s.games, 'game')}</span>")
        others = sorted(tracker.players[p].display_name for p in s.played_by if p != s.owner.id)
        if big and others:
            line += f"<br><span style='color:{MUTED}'>Also played by {html.escape(', '.join(others))}</span>"
        return line
