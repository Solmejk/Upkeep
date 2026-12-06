"""TrackerPopout: what the Game Tracker's player and deck popouts share
(PlayerModal, TrackerDeckModal) — a title and subtitle, Elo / Games /
Wins / Win rate tiles, the Elo chart (one point per game) and Close. Each
popout adds its own sections in between (add_section, add_text) and
fills them in its show_* method.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ui import theme
from ui.components.overlay_modal import OverlayModal
from ui.components.value_chart import ValueChart

CONTENT_WIDTH = 580


class StatTile(QFrame):
    """A stat tile: big value, small label under it."""

    def __init__(self, label: str):
        super().__init__()
        self.setObjectName("settingsSection")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(0)
        self.value = QLabel()
        self.value.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.value)
        caption = QLabel(label)
        caption.setAlignment(Qt.AlignCenter)
        caption.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px; background: transparent;")
        layout.addWidget(caption)
        self.set("")

    def set(self, text: str, color: str = theme.TEXT):
        self.value.setText(text)
        self.value.setStyleSheet(f"color: {color}; font-size: 20px; font-weight: bold; background: transparent;")


class TrackerPopout(OverlayModal):
    def __init__(self, parent=None):
        """Builds the shared top (title, subtitle, tiles, chart). The
        subclass then adds its sections and calls finish()."""
        super().__init__(parent)
        self._panel = QWidget()
        self._panel.setObjectName("cardModalContent")
        self._panel.setFixedWidth(CONTENT_WIDTH)
        self._layout = QVBoxLayout(self._panel)
        self._layout.setContentsMargins(28, 24, 28, 16)
        self._layout.setSpacing(12)

        self._name = QLabel()
        self._name.setObjectName("screenTitle")
        self._name.setWordWrap(True)
        self._layout.addWidget(self._name)
        self._sub = QLabel()
        self._sub.setObjectName("settingsDescription")
        self._sub.setWordWrap(True)
        self._layout.addWidget(self._sub)

        tiles = QHBoxLayout()
        tiles.setSpacing(8)
        self._elo, self._games, self._wins, self._rate = (
            StatTile("Elo"), StatTile("Games"), StatTile("Wins"), StatTile("Win rate"))
        for tile in (self._elo, self._games, self._wins, self._rate):
            tiles.addWidget(tile)
        self._layout.addLayout(tiles)

        self._chart = ValueChart(title="Elo", money=False, by_index=True, empty_text="No games yet.")
        self._chart.setFixedHeight(190)
        self._layout.addWidget(self._chart)

    # ------------------------------------------------- building (subclass)
    def add_section(self, title: str, muted: bool = False) -> QLabel:
        """A section heading (muted: the smaller grey style)."""
        heading = QLabel(title)
        heading.setObjectName("settingsDescription" if muted else "settingsSectionTitle")
        self._layout.addWidget(heading)
        return heading

    def add_text(self) -> QLabel:
        """A rich-text, wrapping label for a section's content."""
        label = QLabel()
        label.setObjectName("settingsLabel")
        label.setWordWrap(True)
        label.setTextFormat(Qt.RichText)
        self._layout.addWidget(label)
        return label

    def finish(self):
        """Adds Close at the bottom; call last in the subclass's __init__."""
        close_btn = QPushButton("Close")
        close_btn.setObjectName("backButton")
        close_btn.clicked.connect(self._dismiss)
        self._layout.addWidget(close_btn, alignment=Qt.AlignCenter)
        self._init_overlay(self._panel)

    # ------------------------------------------------------------ showing
    def show_stats(self, title: str, subtitle: str, stats, history: list):
        """Fills the shared top: stats has elo / games / wins / win_rate
        (PlayerStats or DeckStats); history: the Elo chart's points."""
        self._name.setText(title)
        self._sub.setText(subtitle)
        self._elo.set(f"{stats.elo:.0f}", theme.elo_color(stats.elo))
        self._games.set(str(stats.games))
        self._wins.set(str(stats.wins))
        self._rate.set(f"{stats.win_rate * 100:.0f}%" if stats.games else "–")
        self._chart.setHistory(history)

    def pop_up(self):
        """Shows the popout, sized to what was just filled in."""
        self._content.adjustSize()
        self._show_overlay()
