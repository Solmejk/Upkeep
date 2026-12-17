"""PlayerModal: a Game Tracker player's popout (see TrackerPopout) —
name, Elo / games / wins / win rate, their Elo over time and their decks
(best first). Opened by clicking a player's name on the Game Tracker
screen or your Elo on Home (MainWindow owns the one instance).
"""

import html

from core.text_format import percent, plural
from models import game_tracker as gt
from models.profile import Profile
from ui.components.tracker_popout import TrackerPopout
from ui.theme import MUTED, elo_color

MAX_OTHER_DECKS = 6


class PlayerModal(TrackerPopout):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._decks, _ = self.add_rows("Decks")
        self.finish()

    def show_player(self, tracker: gt.GameTracker, player_id: str, you: bool = False):
        """Fills the popout for one player and shows it. you: mark as "(you)"."""
        player = tracker.players[player_id]
        stats = next(s for s in tracker.player_stats() if s.player.id == player_id)
        if player.kind == gt.MOXFIELD:
            sub = f"Moxfield: {html.escape(player.username)}" if player.nickname else "Moxfield player"
        else:
            sub = "Guest"
        if you:
            sub = f"You · {sub}"
        self.show_stats(player.display_name, sub, stats, tracker.player_elo_history(player_id),
                        Profile().player_rating(player))

        decks = tracker.player_decks(player_id)
        rows = [[f"<b>{html.escape(d.deck.name)}</b>" if i == 0 else html.escape(d.deck.name),
                 (f"{d.elo:.0f}", elo_color(d.elo)), percent(d.win_rate * 100), plural(d.games, "game")]
                for i, d in enumerate(decks[:MAX_OTHER_DECKS + 1])]
        if len(decks) > MAX_OTHER_DECKS + 1:
            rows.append([f"<span style='color:{MUTED}'>+ {len(decks) - MAX_OTHER_DECKS - 1} more</span>"])
        self._decks.set_rows(rows, "No games with their own decks yet.")
        self.pop_up()
