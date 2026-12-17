"""SetGridView: sets as small cards in a grid (Set completion) — each with
its set symbol, name, code · year · type, and how much of it you own
(count, percentage, a bar): every card in it, variants included, or just
the main set (set_main_set_only). Painted by a delegate in a QListView, like
CardGridView: there can be a thousand sets, too many for a widget each.

Clicking a set (or Enter) emits set_opened with its SetProgress.
"""

from PySide6.QtCore import QAbstractListModel, QModelIndex, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QListView, QStyle, QStyledItemDelegate

from core.text_format import number, percent
from logic.set_completion import SetProgress, icon_cache_name
from ui import theme
from ui.image_loader import ImageLoader

TILE_W, TILE_H = 264, 112
SPACING = 14  # between tiles (as the card grids' GRID_SPACING)
PADDING = 14  # inside a tile
RADIUS = 12
ICON = 40  # the set symbol's box
BAR_H = 6
EMPTY_OPACITY = 0.45  # a set you own nothing from: its tile faded
SCROLL_STEP = 40  # pixels per scroll step (a wheel tick is 3)

# A set you own this share of (or more) gets this tier's color: a wash over
# its card, fading from the top-left corner, its border and its bar. Highest first.
TIERS = (
    (1.00, theme.TIER_DIAMOND),
    (0.75, theme.TIER_GOLD),
    (0.50, theme.TIER_SILVER),
    (0.25, theme.TIER_BRONZE),
)
TIER_WASH_ALPHA = 70  # the wash's strength at its corner (0-255) — text stays readable on it
TIER_BORDER_ALPHA = 160


def tier_color(share: float) -> str | None:
    """The tier color for owning `share` (0-1) of a set; None below the lowest tier."""
    return next((color for least, color in TIERS if share >= least), None)


def counts(row: SetProgress, main_set_only: bool) -> tuple[int, int, float]:
    """(owned, total, share) of a set: its main set, or every card in it
    (variants included). total 0 = size unknown."""
    if main_set_only:
        return row.main_owned, row.main_total, row.main_share
    return row.owned, row.total, row.share


def type_label(set_type: str) -> str:
    """Scryfall's set type for display: "draft_innovation" → "Draft innovation"."""
    return set_type.replace("_", " ").capitalize() if set_type else "Unknown"


class _SetModel(QAbstractListModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[SetProgress] = []

    def set_rows(self, rows: list[SetProgress]):
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self._rows):
            return None
        row = self._rows[index.row()]
        if role == Qt.UserRole:
            return row
        if role == Qt.DisplayRole:
            return row.name
        if role == Qt.ToolTipRole:
            return (f"{row.name} ({row.code.upper()}) · {type_label(row.set_type)}\n"
                    f"With variants: {number(row.owned)} / {number(row.total) if row.total else '?'}\n"
                    f"Main set: {number(row.main_owned)} / {number(row.main_total) if row.main_total else '?'}")
        return None


class _SetTileDelegate(QStyledItemDelegate):
    """Paints one set tile; loads set symbols through ImageLoader."""

    def __init__(self, view: QListView):
        super().__init__(view)
        self._view = view
        self._icons: dict[str, QPixmap] = {}  # set code -> its symbol, drawn at ICON size
        self._requested: set[str] = set()
        self.main_set_only = False  # count the main set, not every card in the set

    def sizeHint(self, option, index):
        return QSize(TILE_W, TILE_H)

    def paint(self, painter: QPainter, option, index):
        row: SetProgress = index.data(Qt.UserRole)
        if row is None:
            return
        rect = QRectF(option.rect).adjusted(0.5, 0.5, -0.5, -0.5)
        hovered = bool(option.state & QStyle.State_MouseOver)
        owned, total, share = counts(row, self.main_set_only)
        tier = tier_color(share) if total else None
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)

        # the card: its tier's wash over it, fading out toward the bottom right
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(theme.SURFACE))
        painter.drawRoundedRect(rect, RADIUS, RADIUS)
        if tier:
            wash = QLinearGradient(rect.topLeft(), rect.bottomRight())
            start = QColor(tier)
            start.setAlpha(TIER_WASH_ALPHA)
            end = QColor(tier)
            end.setAlpha(TIER_WASH_ALPHA // 6)
            wash.setColorAt(0, start)
            wash.setColorAt(1, end)
            painter.setBrush(wash)
            painter.drawRoundedRect(rect, RADIUS, RADIUS)
        if hovered:
            border = QPen(QColor(theme.PRIMARY), 1.5)
        elif tier:
            edge = QColor(tier)
            edge.setAlpha(TIER_BORDER_ALPHA)
            border = QPen(edge, 1)
        else:
            border = QPen(QColor(theme.BORDER), 1)
        painter.setPen(border)
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect, RADIUS, RADIUS)
        if not row.owned:
            painter.setOpacity(EMPTY_OPACITY)

        left, top = option.rect.x() + PADDING, option.rect.y() + PADDING
        width = option.rect.width() - 2 * PADDING

        # set symbol, centered in its box
        icon = self._icon(row)
        if icon is not None:
            painter.drawPixmap(left + (ICON - icon.width()) // 2, top + (ICON - icon.height()) // 2, icon)

        # name, and code · year · type under it
        text_x = left + ICON + 12
        text_w = width - ICON - 12
        name_font = QFont(painter.font())
        name_font.setPointSize(10)
        name_font.setBold(True)
        painter.setFont(name_font)
        painter.setPen(QColor(theme.TEXT))
        name = QFontMetrics(name_font).elidedText(row.name, Qt.ElideRight, text_w)
        painter.drawText(QRect(text_x, top, text_w, 20), Qt.AlignLeft | Qt.AlignVCenter, name)

        meta_font = QFont(painter.font())
        meta_font.setPointSize(8)
        meta_font.setBold(False)
        painter.setFont(meta_font)
        painter.setPen(QColor(theme.MUTED))
        meta = " · ".join(x for x in (row.code.upper(), row.released[:4], type_label(row.set_type)) if x)
        meta = QFontMetrics(meta_font).elidedText(meta, Qt.ElideRight, text_w)
        painter.drawText(QRect(text_x, top + 20, text_w, 18), Qt.AlignLeft | Qt.AlignVCenter, meta)

        # "157 / 198" left, "79%" right, the bar under them
        bar_y = option.rect.bottom() - PADDING - BAR_H
        label_rect = QRect(left, bar_y - 22, width, 18)
        count = f"{number(owned)} / {number(total) if total else '?'}"
        painter.setPen(QColor(theme.SUBTLE))
        painter.drawText(label_rect, Qt.AlignLeft | Qt.AlignVCenter, count)
        if total:
            share_font = QFont(meta_font)
            share_font.setBold(True)
            painter.setFont(share_font)
            painter.setPen(QColor(tier or theme.TEXT))
            painter.drawText(label_rect, Qt.AlignRight | Qt.AlignVCenter, percent(100 * share))

        track = QRectF(left, bar_y, width, BAR_H)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(theme.CONTROL_BG))
        painter.drawRoundedRect(track, BAR_H / 2, BAR_H / 2)
        share = min(1.0, share)
        if share > 0:
            fill = QRectF(track.x(), track.y(), max(BAR_H, track.width() * share), BAR_H)
            painter.setBrush(QColor(tier or theme.PRIMARY))
            painter.drawRoundedRect(fill, BAR_H / 2, BAR_H / 2)
        painter.restore()

    # ------------------------------------------------------------ icons
    def _icon(self, row: SetProgress) -> QPixmap | None:
        """The set's symbol if loaded — else starts loading it (once)."""
        icon = self._icons.get(row.code)
        if icon is None and row.icon_url and row.code not in self._requested:
            self._requested.add(row.code)
            ImageLoader.instance().submit(
                token=row.code, url=row.icon_url, cache_name=icon_cache_name(row.code),
                width=ICON, height=ICON, radius=0, tint=theme.TEXT,
                on_ready=self._on_icon_ready, on_failed=self._on_icon_failed)
        return icon

    def _on_icon_ready(self, code: str, image: QImage):
        self._icons[code] = QPixmap.fromImage(image)
        self._view.viewport().update()

    def _on_icon_failed(self, code: str):
        pass  # (stays without a symbol; tried again next time the page opens)


class SetGridView(QListView):
    set_opened = Signal(object)  # a set's SetProgress

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setViewMode(QListView.IconMode)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Static)
        self.setUniformItemSizes(True)
        self.setSpacing(SPACING)
        self.setSelectionMode(QListView.NoSelection)
        self.setMouseTracking(True)  # hover borders
        self.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.setFrameShape(QListView.NoFrame)
        self._model = _SetModel(self)
        self.setModel(self._model)
        self.setItemDelegate(_SetTileDelegate(self))
        self.clicked.connect(self._open)
        self.activated.connect(self._open)

    def set_rows(self, rows: list[SetProgress]):
        """Shows these sets, in this order."""
        self._model.set_rows(rows)

    def set_main_set_only(self, on: bool):
        """Counts each set's main set only (True), or every card in it."""
        self.itemDelegate().main_set_only = on
        self.viewport().update()

    def indexAt(self, point: QPoint) -> QModelIndex:
        """Only on a tile itself — not the spacing around it."""
        index = super().indexAt(point)
        return index if index.isValid() and self.visualRect(index).contains(point) else QModelIndex()

    def updateGeometries(self):
        super().updateGeometries()
        self.verticalScrollBar().setSingleStep(SCROLL_STEP)

    def _open(self, index: QModelIndex):
        row = index.data(Qt.UserRole)
        if row is not None:
            self.set_opened.emit(row)
