"""TokenSheetPreview: the Token Printer's page preview — the A4 pages the
document will have, drawn to scale with the same layout as token_print.py
(images turned 90° clockwise, two per row, centred, square corners, crop
marks). Painted from the normal-size card images (loaded through
ImageLoader, so it never blocks), not the full-size print images.
"""

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import QWidget

from importers import token_print as tp
from ui.image_loader import ImageLoader
from ui import theme
from models.card import as_copies

MIN_PAGE_PX_W, MAX_PAGE_PX_W = 300, 640  # page width range — it grows with the window (set_available_width)
PAGE_GAP = 34             # below each page (room for the "Page n of m" label)
COLUMN_GAP = 24           # between pages side by side
PAPER = QColor(theme.PRINT_PAPER)
PLACEHOLDER = QColor(theme.PRINT_PLACEHOLDER)
TEXT_MUTED = QColor(theme.MUTED)
MARK = QColor("black")  # crop marks
NORMAL_CORNER_PX = 22   # corner radius of Scryfall's normal images (488 px wide)


class TokenSheetPreview(QWidget):
    """The pages side by side, as many to a row as fit the available
    width (each at least MIN_PAGE_PX_W wide), then wrapping; a single
    row's pages grow to fill the width, up to MAX_PAGE_PX_W each."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._slots = []  # one token per printed copy, in document order
        self._pixmaps = {}  # cache name -> rotated QPixmap
        self._requested = set()
        self._available_w = MIN_PAGE_PX_W
        self._resize_for_pages()

    def set_available_width(self, px: int):
        """Lays the pages out to fit `px` wide."""
        self._available_w = max(MIN_PAGE_PX_W, int(px))
        self._resize_for_pages()

    def set_items(self, tokens_with_counts: list):
        """[(token, copies)] — repaints the pages for these counts."""
        self._slots = [token for token, n in tokens_with_counts for _ in range(max(n, 0))]
        for token in {as_copies(t).printing.image_cache_name: t for t in self._slots}.values():
            self._request_image(token)
        self._resize_for_pages()
        self.update()

    def page_count(self) -> int:
        return -(-len(self._slots) // tp.PER_PAGE)  # ceil

    def _resize_for_pages(self):
        """Picks the columns and page size for the available width and the
        page count, then sizes the widget to hold them."""
        pages = max(self.page_count(), 1)
        avail = self._available_w
        fit = max(1, (avail + COLUMN_GAP) // (MIN_PAGE_PX_W + COLUMN_GAP))
        self._columns = min(pages, fit)
        page_w = (avail - (self._columns - 1) * COLUMN_GAP) // self._columns
        self._page_px_w = max(MIN_PAGE_PX_W, min(MAX_PAGE_PX_W, page_w))
        self._scale = self._page_px_w / tp.PAGE_W_MM  # px per mm
        self._page_px_h = round(tp.PAGE_H_MM * self._scale)
        rows = -(-pages // self._columns)  # ceil
        self.setFixedSize(self._columns * self._page_px_w + (self._columns - 1) * COLUMN_GAP,
                          rows * (self._page_px_h + PAGE_GAP))
        self.update()

    def _page_origin(self, page: int) -> tuple[float, float]:
        """The top-left corner of page `page` (0-based) in the grid."""
        row, col = divmod(page, self._columns)
        return col * (self._page_px_w + COLUMN_GAP), row * (self._page_px_h + PAGE_GAP)

    # ---------------------------------------------------------- images
    def _request_image(self, token):
        card = as_copies(token).printing
        name = card.image_cache_name
        if name in self._requested:
            return
        self._requested.add(name)
        w, h = 488, 680  # the normal image's own size — sharp at any preview size
        ImageLoader.instance().submit(name, card.image_url, name, w, h, 0, self._on_image_ready)

    def _on_image_ready(self, name, image):
        pixmap = QPixmap.fromImage(_square_corners(image)).transformed(QTransform().rotate(90),
                                                                        Qt.SmoothTransformation)
        self._pixmaps[name] = pixmap
        self.update()

    # -------------------------------------------------------- painting
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        s = self._scale
        pages = self.page_count()

        if pages == 0:
            self._paint_page(painter, 0)
            painter.setPen(TEXT_MUTED)
            painter.drawText(QRectF(0, 0, self._page_px_w, self._page_px_h), Qt.AlignCenter,
                             "Nothing to print")
            painter.end()
            return

        # the grid's / crop marks' origin on the page: the printable area's
        # corner (the margins) plus the grid's offset in it — as token_print
        ox, oy = tp.MARGIN_MM + tp.GRID_X_MM, tp.MARGIN_MM + tp.GRID_Y_MM
        for page in range(pages):
            left, top = self._paint_page(painter, page)
            on_page = min(tp.PER_PAGE, len(self._slots) - page * tp.PER_PAGE)
            for slot in range(on_page):
                i = page * tp.PER_PAGE + slot
                row, col = divmod(slot, tp.PER_ROW)
                rect = QRectF(left + (ox + col * tp.IMAGE_WIDTH_MM) * s,
                              top + (oy + row * tp.IMAGE_HEIGHT_MM) * s,
                              tp.IMAGE_WIDTH_MM * s, tp.IMAGE_HEIGHT_MM * s)
                card = as_copies(self._slots[i]).printing
                pixmap = self._pixmaps.get(card.image_cache_name)
                if pixmap is not None:
                    painter.drawPixmap(rect, pixmap, QRectF(pixmap.rect()))
                else:
                    painter.fillRect(rect, PLACEHOLDER)
                    painter.setPen(QColor(theme.FAINT))
                    painter.drawText(rect, Qt.AlignCenter | Qt.TextWordWrap, card.name)

            # crop marks (token_print.crop_marks is relative to the printable area)
            painter.setPen(QPen(MARK, max(1.0, tp.MARK_WIDTH_MM * s)))
            for x1, y1, x2, y2 in tp.crop_marks(on_page):
                painter.drawLine(QPointF(left + (tp.MARGIN_MM + x1) * s, top + (tp.MARGIN_MM + y1) * s),
                                 QPointF(left + (tp.MARGIN_MM + x2) * s, top + (tp.MARGIN_MM + y2) * s))

            painter.setPen(TEXT_MUTED)
            painter.drawText(QRectF(left, top + self._page_px_h + 4, self._page_px_w, 20),
                             Qt.AlignHCenter | Qt.AlignTop, f"Page {page + 1} of {pages}")
        painter.end()

    def _paint_page(self, painter, page: int) -> tuple[float, float]:
        """Draws one blank sheet; returns its top-left corner."""
        left, top = self._page_origin(page)
        painter.setPen(Qt.NoPen)
        painter.setBrush(PAPER)
        painter.drawRect(QRectF(left, top, self._page_px_w, self._page_px_h))
        return left, top


def _square_corners(image: QImage) -> QImage:
    """The preview's version of token_print.square_corners, for Scryfall's
    normal images (their rounded corners are filled with white): each
    corner square painted in the card's colour next to it, then the card
    drawn on top clipped to its rounded shape."""
    w, h = image.width(), image.height()
    if w < 4 * NORMAL_CORNER_PX or h < 4 * NORMAL_CORNER_PX:
        return image
    r = NORMAL_CORNER_PX * w / 488
    out = QImage(w, h, QImage.Format_RGB32)
    out.fill(QColor("white"))
    painter = QPainter(out)
    painter.setRenderHint(QPainter.Antialiasing)
    ri = round(r)
    for cx, cy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        dx, dy = (1 if cx == 0 else -1), (1 if cy == 0 else -1)
        a = image.pixelColor(cx + dx * (ri + 6), cy + dy * 4)
        b = image.pixelColor(cx + dx * 4, cy + dy * (ri + 6))
        colour = QColor((a.red() + b.red()) // 2, (a.green() + b.green()) // 2, (a.blue() + b.blue()) // 2)
        size = ri + 2
        painter.fillRect(QRectF(0 if dx > 0 else w - size, 0 if dy > 0 else h - size, size, size), colour)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0, 0, w, h), r, r)
    painter.setClipPath(shape)
    painter.drawImage(0, 0, image)
    painter.end()
    return out
