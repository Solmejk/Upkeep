"""DeckStatsRow: a deck's statistics side by side (or stacked: vertical)
— color balance pie, mana production pie, mana curve (each with its
title above it), optionally with the "Avg. mana value (nonland)" line
under the curve.
Shown on the deck detail screen; the numbers come from
deck_stats. Call set_cards() with models.deck.Deck.cards-shaped cards.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QBoxLayout, QWidget, QVBoxLayout, QHBoxLayout, QLabel

from logic import deck_stats
from ui.components.color_pie import ColorLegend, ColorPie
from ui.components.mana_curve import ManaCurveChart
from ui.components.titled import titled

PIE_SIZE = 100
LEGEND_WIDTH = 150  # fits "Colorless: 100 (100%)"


class DeckStatsRow(QWidget):
    mana_value_clicked = Signal(int)  # a mana curve bar: its mana value (the last, CURVE_MAX, means "and up")
    mana_production_clicked = Signal()  # the mana production pie or its legend

    def __init__(self, show_average: bool = False, vertical: bool = False, parent=None):
        """show_average: the average mana value line under the mana curve.
        vertical: the charts stacked, left-aligned (e.g. in a side panel),
        instead of side by side."""
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)


        charts = QBoxLayout(QBoxLayout.TopToBottom if vertical else QBoxLayout.LeftToRight)
        charts.setSpacing(24 if vertical else 48)
        self._charts = charts
        self._align = Qt.AlignLeft if vertical else Qt.AlignBottom

        pie, self._balance_pie, self._balance_legend = _pie_block()
        block, _ = titled("Color balance", pie)
        charts.addWidget(block, 0, self._align)
        pie, self._production_pie, self._production_legend = _pie_block()
        block, self._production_title = titled("Mana production", pie)
        for part in (self._production_pie, self._production_legend):
            part.setCursor(Qt.PointingHandCursor)
            part.clicked.connect(self.mana_production_clicked.emit)
        charts.addWidget(block, 0, self._align)

        self._mana_curve = ManaCurveChart()
        self._mana_curve.bar_clicked.connect(self.mana_value_clicked.emit)
        block, _ = titled("Mana curve", self._mana_curve)
        self._average_label = None
        if show_average:
            self._average_label = QLabel()
            self._average_label.setObjectName("settingsLabel")
            block.layout().addWidget(self._average_label)
        charts.addWidget(block, 0, self._align)

        charts.addStretch()
        outer.addLayout(charts)

    def set_cards(self, cards: list, identity: list[str]):
        """Fills every chart from `cards`. identity: the commander's color
        identity (mana production only counts those colors + colorless)."""
        if self._average_label is not None:
            self._average_label.setText(average_text(cards))
        self._mana_curve.set_counts(deck_stats.mana_curve(cards))

        balance = deck_stats.color_balance(cards)
        self._balance_pie.setCounts(balance)
        self._balance_legend.setCounts(_nonzero(balance))

        production, land_sources, ramp = deck_stats.mana_production(cards, identity)
        self._production_pie.setCounts(production)
        self._production_legend.setCounts(_nonzero(production))
        self._production_title.setText(f"Mana production · {land_sources} lands + {ramp} ramp")


def average_text(cards: list) -> str:
    """"Avg. mana value (nonland): 2.71" ("—" if unknown)."""
    average = deck_stats.average_mana_value(cards)
    return f"Avg. mana value (nonland): {average:.2f}" if average is not None else "Avg. mana value (nonland): —"


def _nonzero(counts: dict) -> dict:
    """Legend entries: just the colors that occur."""
    return {color: n for color, n in counts.items() if n}


def _pie_block():
    """A color doughnut (same as the Collection screen's) + legend with
    percentages, side by side. Returns (block, pie, legend)."""
    block = QWidget()
    row = QHBoxLayout(block)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(12)
    pie = ColorPie()
    pie.setMinimumSize(0, 0)
    pie.setFixedSize(PIE_SIZE, PIE_SIZE)
    row.addWidget(pie)
    legend = ColorLegend(show_percent=True)
    legend.setFixedSize(LEGEND_WIDTH, 6 * 20)  # room for all six colors (20px per line)
    row.addWidget(legend)
    return block, pie, legend
