"""LineChart: the app's one line graph — every value-over-time chart is
this widget, given its data points: the collection's value (Home,
Collection; models.value_history), a printing's price (card popup;
models.price_history), a deck's / player's Elo (Game Tracker).

    chart = LineChart(points, empty_text="No games yet.", money=False, by_index=True)
    chart.set_points(new_points)  # later, to show other data

Each point is a dict, oldest first: {"date": "YYYY-MM-DD", "value": float}
plus, optionally, "label" (tooltip title / x labels instead of the date),
"detail" (an extra tooltip line) and "cards" (a card count line).

Hand-painted: a single PRIMARY-colored series with rounded corners and a
fade-out fill under it, recessive grid, x spaced by real dates (or evenly),
and a hover crosshair + marker + tooltip with the date, value and change
from the point before. Its look is set by the constants below and
ui/theme.py, so a change here changes every graph in the app.
"""

import math
from datetime import date

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QPainter, QColor, QPen, QPainterPath, QFontMetrics, QLinearGradient
from PySide6.QtWidgets import QWidget
from core.text_format import day, euro, number, percent
from ui import theme

LINE_COLOR = QColor(theme.PRIMARY)   # app main color
SURFACE = QColor(theme.PAGE_BG)      # page background (marker ring)
GRID_COLOR = QColor(theme.BORDER)
CROSSHAIR_COLOR = QColor(theme.FAINT)
TEXT_PRIMARY = QColor(theme.TEXT)
TEXT_MUTED = QColor(theme.MUTED)
TOOLTIP_BG = QColor(theme.SURFACE)

PAD_LEFT, PAD_RIGHT, PAD_TOP, PAD_BOTTOM = 64, 16, 34, 24
PAD_TOP_UNTITLED = 10  # top padding without a title (room for the top axis label)
MARKER_D = 8          # hover marker diameter
CORNER_RADIUS = 24    # px: how round the line turns where it changes direction
FILL_TOP_ALPHA = 0.5  # the fill under the line: LINE_COLOR at this opacity at the top, fading to 0 at the bottom


def _rounded_path(points: list, radius: float) -> QPainterPath:
    """A line through `points` whose corners are rounded: at each point
    where it turns, the two segments are cut back by up to `radius` (never
    more than half a segment) and joined by a curve through the corner's
    control point. Straight runs stay straight and the curve stays inside
    the corner, so it never over- or undershoots the real values."""
    path = QPainterPath(points[0])
    for prev, pt, nxt in zip(points, points[1:], points[2:]):
        a, b = pt - prev, nxt - pt
        len_a = math.hypot(a.x(), a.y())
        len_b = math.hypot(b.x(), b.y())
        if len_a < 1e-6 or len_b < 1e-6:
            path.lineTo(pt)
            continue
        cut = min(radius, len_a / 2, len_b / 2)
        path.lineTo(pt - a * (cut / len_a))
        path.quadTo(pt, pt + b * (cut / len_b))
    path.lineTo(points[-1])
    return path


def _nice_step(span: float, ticks: int = 4) -> float:
    """A round tick step (1/2/5 × 10^n) giving about `ticks` gridlines."""
    raw = span / max(ticks, 1)
    magnitude = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 5, 10):
        if raw <= m * magnitude:
            return m * magnitude
    return 10 * magnitude


class LineChart(QWidget):
    def __init__(self, points: list | None = None, *, title: str = "",
                 empty_text: str = "No data yet.", money: bool = True,
                 by_index: bool = False, parent=None):
        """points: the data to show (see the module docstring; set_points
        replaces it later). title: a small heading above the plot ("" for
        none). empty_text: shown when there are no points. money: values
        are € (axis "€1 200", tooltip with % change); False for plain
        numbers like Elo ("1 516", change without %). by_index: space
        points evenly, one step each (e.g. one per game, several on a day)
        instead of by date."""
        super().__init__(parent)
        self._money = money
        self._by_index = by_index
        self._title = title
        self._empty_text = empty_text
        self._points = []  # oldest first — see the module docstring
        self._hover = None  # index of the hovered point
        self.setMouseTracking(True)
        self.setMinimumSize(280, 160)
        self.set_points(points or [])

    def set_points(self, points: list):
        """Shows `points` (replacing what was shown)."""
        self._points = list(points)
        self._hover = None
        self.update()

    # ----------------------------------------------------------- geometry
    def _plot_rect(self) -> QRectF:
        top = PAD_TOP if self._title else PAD_TOP_UNTITLED
        return QRectF(PAD_LEFT, top, self.width() - PAD_LEFT - PAD_RIGHT,
                      self.height() - top - PAD_BOTTOM)

    def _y_range(self):
        values = [p["value"] for p in self._points]
        lo, hi = min(values), max(values)
        if hi - lo < 1e-9:  # flat line: give it some room (proportional — cards can cost €0.05)
            pad = abs(hi) * 0.2 or 0.01
            lo, hi = lo - pad, hi + pad
        step = _nice_step(hi - lo)
        lo = max(math.floor(lo / step) * step, 0.0)  # € values are never negative
        return lo, math.ceil(hi / step) * step, step

    def _positions(self) -> list:
        """Each point's pixel position — x by real date (gaps show), or one
        even step per point (by_index); y by value."""
        rect = self._plot_rect()
        if self._by_index:
            days = list(range(len(self._points)))
        else:
            days = [date.fromisoformat(p["date"]).toordinal() for p in self._points]
        d0, d1 = days[0], days[-1]
        lo, hi, _ = self._y_range()
        out = []
        for d, p in zip(days, self._points):
            x = rect.center().x() if d1 == d0 else rect.left() + (d - d0) / (d1 - d0) * rect.width()
            y = rect.bottom() - (p["value"] - lo) / (hi - lo) * rect.height()
            out.append(QPointF(x, y))
        return out

    # ------------------------------------------------------------ painting
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        self._paint_title(painter)

        if not self._points:
            self._paint_message(painter, self._empty_text)
            painter.end()
            return

        rect = self._plot_rect()
        lo, hi, step = self._y_range()
        self._paint_grid(painter, rect, lo, hi, step)
        pos = self._positions()
        self._paint_x_labels(painter, rect, pos)

        if len(pos) > 1:
            line = _rounded_path(pos, CORNER_RADIUS)
            self._paint_fill(painter, rect, line, pos)
            painter.setPen(QPen(LINE_COLOR, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(line)
        else:  # a single point has no line: its marker is all there is
            self._paint_marker(painter, pos[0])
            painter.setPen(TEXT_MUTED)
            painter.drawText(QRectF(rect.left(), pos[0].y() + 10, rect.width(), 20),
                             Qt.AlignHCenter | Qt.AlignTop, "Each refresh adds a point")

        if self._hover is not None:
            self._paint_hover(painter, rect, pos[self._hover], self._hover)
        painter.end()

    def _paint_title(self, painter):
        if not self._title:
            return
        painter.setPen(TEXT_MUTED)
        painter.drawText(QRectF(PAD_LEFT, 4, self.width() - PAD_LEFT, 20),
                         Qt.AlignLeft | Qt.AlignVCenter, self._title)

    def _paint_message(self, painter, text):
        painter.setPen(TEXT_MUTED)
        painter.drawText(self._plot_rect(), Qt.AlignCenter | Qt.TextWordWrap, text)

    def _paint_grid(self, painter, rect, lo, hi, step):
        decimals = 0 if step >= 1 else 2
        v = lo
        while v <= hi + step / 2:
            y = rect.bottom() - (v - lo) / (hi - lo) * rect.height()
            painter.setPen(QPen(GRID_COLOR, 1))
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            painter.setPen(TEXT_MUTED)
            painter.drawText(QRectF(0, y - 8, PAD_LEFT - 8, 16),
                             Qt.AlignRight | Qt.AlignVCenter, self._fmt(v, decimals))
            v += step

    def _paint_x_labels(self, painter, rect, pos):
        """First and last date (one label for a single point), skipping
        the last if it would overlap the first."""
        painter.setPen(TEXT_MUTED)
        fm = QFontMetrics(painter.font())
        y = rect.bottom() + 4
        first = day(self._points[0]["date"])
        if self._by_index:  # e.g. "Start" … "Game 12"
            first = self._points[0].get("label", first)
        if len(pos) == 1:
            painter.drawText(QRectF(pos[0].x() - 50, y, 100, 18), Qt.AlignHCenter, first)
            return
        painter.drawText(QRectF(rect.left(), y, 100, 18), Qt.AlignLeft, first)
        last = day(self._points[-1]["date"])
        if self._by_index:
            last = self._points[-1].get("label", last).split(" · ")[0]
        if rect.width() > 2 * fm.horizontalAdvance(last) + 20:
            painter.drawText(QRectF(rect.right() - 100, y, 100, 18), Qt.AlignRight, last)

    def _paint_fill(self, painter, rect, line, pos):
        """The area under the line, LINE_COLOR fading from FILL_TOP_ALPHA
        at the line's highest point to transparent at the plot's bottom."""
        area = QPainterPath(line)
        area.lineTo(pos[-1].x(), rect.bottom())
        area.lineTo(pos[0].x(), rect.bottom())
        area.closeSubpath()
        top, bottom = QColor(LINE_COLOR), QColor(LINE_COLOR)
        top.setAlphaF(FILL_TOP_ALPHA)
        bottom.setAlphaF(0.0)
        gradient = QLinearGradient(0, min(p.y() for p in pos), 0, rect.bottom())
        gradient.setColorAt(0.0, top)
        gradient.setColorAt(1.0, bottom)
        painter.setPen(Qt.NoPen)
        painter.setBrush(gradient)
        painter.drawPath(area)

    def _paint_marker(self, painter, pt, big=False):
        d = MARKER_D + (4 if big else 0)
        painter.setPen(QPen(SURFACE, 2))  # surface ring
        painter.setBrush(LINE_COLOR)
        painter.drawEllipse(pt, d / 2, d / 2)

    def _paint_hover(self, painter, rect, pt, i):
        painter.setPen(QPen(CROSSHAIR_COLOR, 1, Qt.DashLine))
        painter.drawLine(QPointF(pt.x(), rect.top()), QPointF(pt.x(), rect.bottom()))
        self._paint_marker(painter, pt, big=True)

        p = self._points[i]
        lines = [p.get("label", day(p["date"])), self._fmt(p["value"], 2)]
        if p.get("detail"):
            lines.append(p["detail"])
        if "cards" in p:
            lines.append(f"{number(p['cards'])} cards")
        change_line = None  # (index, color) of the "+1.2%" line, if any
        if i > 0:
            prev = self._points[i - 1]["value"]
            diff = p["value"] - prev
            sign = "+" if diff >= 0 else "−"
            # just the change from the point before — kept short so the box stays narrow
            # rounded as shown, so a change that shows as 0 is colored neutral
            if self._money:
                shown = round(abs(diff) / prev * 100, 1) if prev else None
                text = f"{sign}{percent(shown, 1)}" if prev else None
            else:
                shown = round(abs(diff))  # Elo: points, no %
                text = f"{sign}{number(shown)}"
            if text:
                change_line = (len(lines), theme.change_color(shown if diff >= 0 else -shown))
                lines.append(text)

        fm = QFontMetrics(painter.font())
        w = max(fm.horizontalAdvance(t) for t in lines) + 20
        h = fm.height() * len(lines) + 12
        x = pt.x() + 12 if pt.x() + 12 + w <= self.width() else pt.x() - 12 - w
        y = min(max(pt.y() - h / 2, 0), self.height() - h)
        box = QRectF(x, y, w, h)
        painter.setPen(QPen(GRID_COLOR, 1))
        painter.setBrush(TOOLTIP_BG)
        painter.drawRoundedRect(box, 6, 6)
        for n, text in enumerate(lines):
            if change_line and n == change_line[0]:
                painter.setPen(QColor(change_line[1]))  # up / down / flat
            else:
                painter.setPen(TEXT_PRIMARY if n == 1 else TEXT_MUTED)  # value stands out
            painter.drawText(QRectF(x + 10, y + 6 + n * fm.height(), w - 20, fm.height()),
                             Qt.AlignLeft | Qt.AlignVCenter, text)

    def _fmt(self, value: float, decimals: int) -> str:
        """€ amounts, or plain whole numbers (Elo)."""
        return euro(value, decimals) if self._money else number(value)

    # --------------------------------------------------------------- hover
    def mouseMoveEvent(self, event):
        """Hover snaps to the nearest point by x (a big hit area, not just
        the dot)."""
        if not self._points:
            return
        x = event.position().x()
        pos = self._positions()
        nearest = min(range(len(pos)), key=lambda i: abs(pos[i].x() - x))
        if nearest != self._hover:
            self._hover = nearest
            self.update()

    def leaveEvent(self, event):
        if self._hover is not None:
            self._hover = None
            self.update()

