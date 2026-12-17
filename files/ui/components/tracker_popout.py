"""TrackerPopout: what the Game Tracker's player and deck popouts share
(PlayerModal, TrackerDeckModal) — a header (an optional picture, a small
subtitle, the title, the Elo on its own line, Games / Wins / Win rate
tiles and ×), the Elo-over-time chart (one point per game), then each
popout's own sections (add_block, add_rows), filled in its show_* method.
Closes on ×, Esc or a click outside.
"""

import html

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)

from core.text_format import percent
from ui import theme
from ui.components.line_chart import LineChart
from ui.components.overlay_modal import OverlayModal
from ui.components.titled import titled
from ui.icon_utils import cross_icon
from ui.layout_utils import clear_layout
from ui.theme import MUTED, elo_color

CONTENT_WIDTH = 580
CHART_HEIGHT = 190
GAP_UNDER_NAME, GAP_UNDER_ELO = 8, 14  # header: title → Elo → tiles
ELO_FONT_PX = 30  # the Elo under the title (the tiles' values: 20px)
CLOSE_ICON_SIZE = 14


def global_elo_html(rating: dict | None) -> str:
    """" · 1516 global" after an Elo, "" without a rating (models.profile)."""
    if rating is None:
        return ""
    return (f" <span style='color:{MUTED}'>·</span> <b style='font-size:18px; color:{elo_color(rating['elo'])}'>"
            f"{rating['elo']:.0f}</b> <span style='color:{MUTED}'>global</span>")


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


class StatRows(QWidget):
    """Rows of a popout section, table-like: the first column (a name)
    left-aligned, the rest right-aligned and muted. set_rows replaces them."""

    def __init__(self):
        super().__init__()
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(18)
        self._grid.setVerticalSpacing(6)

    def set_rows(self, rows: list, empty_text: str = ""):
        """rows: [[cell, ...]] — rich-text strings, or (text, color)."""
        clear_layout(self._grid)
        if not rows and empty_text:
            rows = [[f"<span style='color:{MUTED}'>{html.escape(empty_text)}</span>"]]
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                text, color = cell if isinstance(cell, tuple) else (cell, None)
                label = QLabel(text)
                label.setTextFormat(Qt.RichText)
                label.setObjectName("settingsLabel")
                if color or c:
                    label.setStyleSheet(f"color: {color or MUTED}; background: transparent;")
                label.setAlignment(Qt.AlignVCenter | (Qt.AlignLeft if c == 0 else Qt.AlignRight))
                self._grid.addWidget(label, r, c)
        self._grid.setColumnStretch(0, 1)


class TrackerPopout(OverlayModal):
    def __init__(self, parent=None):
        """Builds the shared top (picture, subtitle, title, tiles, × and the
        Elo chart). The subclass then adds its sections and calls finish()."""
        super().__init__(parent)
        self._panel = QWidget()
        self._panel.setObjectName("cardModalContent")
        self._panel.setFixedWidth(CONTENT_WIDTH)
        # as tall as its contents, never more (the header's stretch would
        # otherwise grow it to the window's height)
        self._panel.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._layout = QVBoxLayout(self._panel)
        self._layout.setContentsMargins(28, 24, 20, 24)
        self._layout.setSpacing(14)

        # header: an optional picture (set_art), then the subtitle, title and
        # tiles at its bottom, and × in the corner
        header = QHBoxLayout()
        header.setSpacing(20)
        self._art_slot = QHBoxLayout()
        self._art_slot.setContentsMargins(0, 0, 0, 0)
        header.addLayout(self._art_slot)
        info = QVBoxLayout()
        info.setSpacing(4)
        self._sub = QLabel()
        self._sub.setObjectName("settingsDescription")
        self._sub.setWordWrap(True)
        info.addWidget(self._sub)
        self._name = QLabel()
        self._name.setObjectName("screenTitle")
        self._name.setWordWrap(True)
        info.addWidget(self._name)
        info.addSpacing(GAP_UNDER_NAME)
        self._elo = QLabel()  # big, on its own line (show_stats)
        self._elo.setTextFormat(Qt.RichText)
        self._elo.setStyleSheet("background: transparent;")
        info.addWidget(self._elo)
        info.addSpacing(GAP_UNDER_ELO)
        tiles = QHBoxLayout()
        tiles.setSpacing(8)
        self._games, self._wins, self._rate = StatTile("Games"), StatTile("Wins"), StatTile("Win rate")
        for tile in (self._games, self._wins, self._rate):
            tiles.addWidget(tile)
        info.addLayout(tiles)
        info.addStretch()  # all of it at the top, beside the picture
        header.addLayout(info, 1)

        close_btn = QToolButton()
        close_btn.setObjectName("popoutClose")
        close_btn.setToolTip("Close (Esc)")
        close_btn.setIcon(cross_icon(theme.MUTED, CLOSE_ICON_SIZE))
        close_btn.setIconSize(QSize(CLOSE_ICON_SIZE, CLOSE_ICON_SIZE))
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.clicked.connect(self._dismiss)
        header.addWidget(close_btn, 0, Qt.AlignTop)
        self._layout.addLayout(header)

        self._chart = LineChart(money=False, by_index=True, empty_text="No games yet.")
        self._chart.setFixedHeight(CHART_HEIGHT)
        self._chart_block, _ = titled("Elo over time", self._chart)
        self.add_block(self._chart_block)

    # ------------------------------------------------- building (subclass)
    def add_block(self, widget: QWidget) -> QWidget:
        """Adds a section below the header, inset like the header's text
        (the panel's right margin leaves room for ×)."""
        widget.setContentsMargins(0, 0, 8, 0)
        widget.setObjectName("popoutBlock")  # a plain container: transparent (style.qss)
        self._layout.addWidget(widget)
        return widget

    def add_rows(self, title: str) -> tuple[StatRows, QWidget]:
        """A titled StatRows section. Returns (rows, the whole block)."""
        rows = StatRows()
        block, _ = titled(title, rows)
        return rows, self.add_block(block)

    def finish(self):
        """Call last in the subclass's __init__."""
        self._init_overlay(self._panel)

    # ------------------------------------------------------------ showing
    def set_art(self, widget: QWidget | None):
        """Shows `widget` (e.g. a commander's card image) left of the title;
        None for no picture."""
        clear_layout(self._art_slot)
        if widget is not None:
            self._art_slot.addWidget(widget, 0, Qt.AlignTop)

    def show_stats(self, title: str, subtitle: str, stats, history: list, rating: dict | None = None):
        """Fills the shared top: stats has elo / games / wins / win_rate
        (PlayerStats or DeckStats); history: the Elo chart's points.
        rating: the global one (models.profile), shown after the Elo."""
        self._name.setText(html.escape(title))
        self._sub.setText(subtitle)
        self._elo.setText(f"<span style='font-size:{ELO_FONT_PX}px; font-weight:bold; "
                          f"color:{elo_color(stats.elo)}'>{stats.elo:.0f}</span>"
                          f" <span style='color:{MUTED}'>Elo</span>" + global_elo_html(rating))
        self._games.set(str(stats.games))
        self._wins.set(str(stats.wins))
        self._rate.set(percent(stats.win_rate * 100) if stats.games else "–")
        self._chart.set_points(history)

    def pop_up(self):
        """Shows the popout, sized to what was just filled in."""
        self._content.adjustSize()
        self._show_overlay()
