"""ColorPie/ColorLegend: a mana-color doughnut chart and its matching
text legend — the collection's colors (Collection screen), a deck's color
balance and mana production (deck page). Colors: theme.MANA_COLORS; the
ring and each legend dot have a thin outline (theme.CHART_OUTLINE), so dark
ones (Black) show on a dark page — none between the slices.
"""

from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QPainter, QPainterPath, QColor, QFont, QPen
from PySide6.QtWidgets import QWidget
from core.text_format import number, percent
from ui import theme

COLOR_NAMES = {"W": "White", "U": "Blue", "B": "Black", "R": "Red", "G": "Green", "C": "Colorless"}
HOLE = 0.55  # the doughnut's hole, as a share of its width
OUTLINE_WIDTH = 2.0


def _swatch(key: str) -> tuple[str, str]:
    """(color, label) for a mana color key ("W", ...); unknown keys muted."""
    return theme.MANA_COLORS.get(key, theme.MUTED), COLOR_NAMES.get(key, key)


def _outline() -> QPen:
    pen = QPen(QColor(theme.CHART_OUTLINE), OUTLINE_WIDTH)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


class _Clickable(QWidget):
    """Sends clicked on a left click (whoever connects it shows a hand cursor)."""
    clicked = Signal()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class ColorPie(_Clickable):
    """Doughnut chart of MTG color distribution."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._counts = {}  # key -> int (e.g. {"W": 826, "U": 521, ...})
        self.setMinimumSize(180, 180)

    def setCounts(self, counts: dict):
        """Replaces the chart's data and repaints. counts: {color_code:
        card_count}, e.g. {"W": 12, "U": 0, ...} — matches CollectionScreen's
        color_counts."""
        self._counts = dict(counts)
        self.update()

    def paintEvent(self, event):
        """Draws one ring segment per nonzero color count,
        clockwise from 12 o'clock (a real hole: whatever is behind the
        widget shows through it). Draws nothing (but still properly ends
        the painter) if there's no data yet."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        total = sum(self._counts.values()) if self._counts else 0
        if total == 0:
            painter.end()
            return

        # Square area centered in the widget, inset so the outline isn't clipped
        side = min(self.width(), self.height()) - 2 * OUTLINE_WIDTH
        center = QPointF(self.width() / 2, self.height() / 2)
        outer = QRectF(center.x() - side / 2, center.y() - side / 2, side, side)
        hole = QPainterPath()
        hole.addEllipse(center, side * HOLE / 2, side * HOLE / 2)

        # Ring segments, clockwise from 12 o'clock — no lines between them
        painter.setPen(Qt.NoPen)
        start = 90.0  # degrees; 90 = top
        for key, count in self._counts.items():
            if count == 0:
                continue
            span = -360.0 * count / total  # negative = clockwise
            segment = QPainterPath(center)
            segment.arcTo(outer, start, span)
            segment.closeSubpath()
            painter.setBrush(QColor(_swatch(key)[0]))
            painter.drawPath(segment.subtracted(hole))
            start += span

        # One outline round the ring: its outer and inner edge
        painter.setPen(_outline())
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(outer)
        painter.drawPath(hole)

        painter.end()


class ColorLegend(_Clickable):
    """Text legend matching the pie chart."""

    def __init__(self, parent=None, show_percent: bool = False):
        """show_percent: also show each color's share of the pie, e.g.
        "White: 26 (29%)"."""
        super().__init__(parent)
        self._counts = {}
        self._show_percent = show_percent

    def setCounts(self, counts: dict):
        """Replaces the legend's data and repaints. counts: same shape as
        ColorPie.setCounts."""
        self._counts = dict(counts)
        self.update()

    def paintEvent(self, event):
        """Draws one swatch-dot + "Label: count" line per color, stacked
        vertically in insertion order."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        font = QFont()
        font.setPointSize(10)
        painter.setFont(font)

        total = sum(self._counts.values())
        y = 4
        for key, count in self._counts.items():
            color_hex, label = _swatch(key)

            # Swatch (outlined like the pie's ring)
            painter.setPen(_outline())
            painter.setBrush(QColor(color_hex))
            painter.drawEllipse(QRectF(1, y + 2, 10, 10))

            # Text
            painter.setPen(QColor(theme.TEXT))
            text = f"{label}: {number(count)}"
            if self._show_percent and total:
                text += f" ({percent(100 * count / total)})"
            painter.drawText(18, y + 12, text)
            y += 20

        painter.end()
