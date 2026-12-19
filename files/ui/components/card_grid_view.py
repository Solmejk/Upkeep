"""CardGridView: the Collection screen's card grid. Unlike the tile-based
grids elsewhere (Decks, DeckDetail, Availability — see ImageTile), this
one is a virtualized QListView + custom delegate, since a full collection
can be thousands of cards and building a real widget per card would be
far too slow/memory-heavy.

grow=True: no scrolling of its own — the grid is as tall as its cards, for
grids inside a scrolling page (a deck's sections, see card_section).

stacked=True: a tile of more than one copy is drawn as a stack, its
copy count on a badge (no "3x" before the name), and the versions
(printings / finishes) of one card are gathered into one CardStack tile;
clicking that opens a CardStackPopup with each version (stacked there
too, but not gathered: group_versions=False).
"""

from PySide6.QtCore import (
    Qt, QAbstractListModel, QModelIndex, QSize, QRect, QRectF, Signal, QPoint, QPointF,
)
from PySide6.QtGui import (
    QPixmap, QPainter, QColor, QPen, QImage, QFontMetrics, QFontMetricsF,
)
from PySide6.QtWidgets import (
    QListView, QStyledItemDelegate, QStyle, QStyleOptionViewItem,
)

from core.text_format import search_results
from ui.image_loader import ImageLoader
from ui.components.image_tile import make_placeholder, paint_tint_overlay
from ui import theme
from models.card import FOIL, as_copies


CELL_WIDTH = 140  # default; CardGridView(cell_width=...) overrides it
IMAGE_RATIO = 196 / 140  # image height / width (card proportions)
CAPTION_SPACE = 40  # below the image, per cell
IMAGE_RADIUS = 12
CAPTION_HEIGHT = 36
CAPTION_HIT_HEIGHT = 22  # how far below the image hover / clicks reach: the name's line, not the empty space under it
HIT_MARGIN = 4  # hover / clicks reach this far past the image's top and sides (under GRID_SPACING / 2)
GRID_SPACING = 14  # px around each card (room for a stack's back cards, STACK_LAYERS * STACK_OFFSET)
SCROLL_STEP = 40  # pixels per scroll step; a mouse wheel tick is 3 steps

FOIL_COLOR = QColor(theme.FOIL)  # purple, gradient start
FOIL_COLOR2 = QColor(theme.FOIL_END)  # yellow, gradient end
FOIL_ALPHA = 50  # Foil transparency
STATUS_ALPHA = 90  # status tint (tint_fn) — same strength as ImageTile's status_color
DIM_ALPHA = 170  # dim_fn: how dark a dimmed card is (e.g. a card you don't own, see SetCardsPage)
STACK_LAYERS = 2  # cards drawn behind a stack's front card
STACK_OFFSET = 4  # px each layer sits up-right of the one in front (inside GRID_SPACING)
STACK_BADGE_H = 20  # the copy-count pill on a stack's corner


class CardStack:
    """The versions of one card, shown as one stack tile (stacked grid).
    versions: Copies in display order — the first is the front card."""

    def __init__(self, versions: list):
        self.versions = versions

    @property
    def top(self):
        return self.versions[0]

    @property
    def name(self) -> str:
        return self.top.name

    @property
    def quantity(self) -> int:
        return sum(v.quantity for v in self.versions)


def stack_by_name(entries: list) -> list:
    """`entries` with the versions of each card name gathered into a
    CardStack, at the place of the card's first version; a card with one
    version stays its own Copies."""
    groups = {}
    for entry in entries:
        copies = as_copies(entry)
        groups.setdefault(copies.name, []).append(copies)
    return [group[0] if len(group) == 1 else CardStack(group) for group in groups.values()]


def _front(entry):
    """The Copies a grid entry is painted / tinted from (a stack's front)."""
    return entry.top if isinstance(entry, CardStack) else as_copies(entry)


class CollectionModel(QAbstractListModel):
    """Wraps a list of card entries with optional filtering (a search
    predicate — see card_search / ui.components.search_box)."""

    def __init__(self, cards: list, parent=None, stacked: bool = False):
        """cards: the tiles to show — Copies (collection entries / tiles,
        purchase lines), or dictionaries Copies can read. stacked: a card's
        versions shown as one CardStack (of the versions the search
        matches, in the order given)."""
        super().__init__(parent)
        self._all_cards = cards
        self._stacked = stacked
        self._filtered = stack_by_name(cards) if stacked else cards

    def rowCount(self, parent=QModelIndex()):
        """Qt model API: number of rows currently shown (post-filter)."""
        if parent.isValid():
            return 0
        return len(self._filtered)

    def filtered_copies(self) -> int:
        """Copies the shown rows stand for (their quantities summed)."""
        return sum(entry.quantity if isinstance(entry, CardStack) else as_copies(entry).quantity
                   for entry in self._filtered)

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        """Qt model API: Qt.UserRole returns the entry itself (what the
        delegate paints from); Qt.DisplayRole returns just the card
        name (used for accessibility/sorting, not painted directly)."""
        if not index.isValid() or index.row() >= len(self._filtered):
            return None
        entry = self._filtered[index.row()]
        if role == Qt.UserRole:
            # Return the full entry; the delegate / consumers decode it
            return entry
        if role == Qt.DisplayRole:
            return _front(entry).name
        return None

    def setFilter(self, predicate):
        """Narrows the visible rows to entries for which predicate(entry)
        is true; None shows everything."""
        self.beginResetModel()
        shown = self._all_cards if predicate is None else [e for e in self._all_cards if predicate(e)]
        self._filtered = stack_by_name(shown) if self._stacked else shown
        self.endResetModel()


class CardThumbnailDelegate(QStyledItemDelegate):
    """Paints a card cell: rounded image + caption. Loads images via ImageLoader."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._view = None
        self.tint_fn = None  # entry -> QColor | None: status wash + hover border color
        self.dim_fn = None  # entry -> bool: darken the image, grey caption
        self.caption_fn = None  # Copies -> str: the caption's text in place of the card name
        self.stack_look = False  # more than one copy: drawn as a stack with a count badge, no "3x"
        self.set_cell_width(CELL_WIDTH)

    def set_cell_width(self, width: int):
        """Sets the cell (and image) width — height follows from card
        proportions. Drops already-loaded images, since they were scaled
        for the old size."""
        self.cell_width = width
        self.image_height = round(width * IMAGE_RATIO)
        self.cell_height = self.image_height + CAPTION_SPACE
        self._pixmap_cache = {}  # token -> QPixmap
        self._requested = set()  # tokens already requested
        self._placeholder = make_placeholder(width, self.image_height, IMAGE_RADIUS)

    def attach_view(self, view: QListView):
        """Used so the delegate can tell the view to repaint a specific row."""
        self._view = view

    def sizeHint(self, option, index):
        return QSize(self.cell_width, self.cell_height)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex):
        """Qt delegate API: paints one cell — the (possibly still-loading
        placeholder) image, a foil tint if applicable, a hover border,
        and the elided card-name caption. Also lazily kicks off an
        ImageLoader fetch the first time a given card's image is needed."""
        entry = index.data(Qt.UserRole)
        if entry is None:
            return
        stack = entry if isinstance(entry, CardStack) else None
        copies = _front(entry)
        entry = copies if stack else entry  # tint_fn / dim_fn see the front card
        card = copies.printing
        foil = copies.finish == FOIL and not stack  # (a stack's caption counts every finish)
        quantity = stack.quantity if stack else copies.quantity
        stacked = self.stack_look and quantity > 1

        token = card.key
        rect = option.rect
        
        # Compute paint positions
        img_x = rect.x()
        img_y = rect.y()
        caption_y = img_y + self.image_height + 4
        
        # Image
        pixmap = self._pixmap_cache.get(token, self._placeholder)
        # Center horizontally if narrower than cell
        x = img_x + (self.cell_width - pixmap.width()) // 2
        if stacked:
            self._paint_stack_layers(painter, QRectF(x, img_y, pixmap.width(), pixmap.height()))
        painter.drawPixmap(x, img_y, pixmap)

        # Foil tint — a very slight translucent purple-to-yellow fade, rounded to match the image
        if foil:
            color = QColor(FOIL_COLOR)
            color.setAlpha(FOIL_ALPHA)
            color2 = QColor(FOIL_COLOR2)
            color2.setAlpha(FOIL_ALPHA)
            paint_tint_overlay(
                painter, QRectF(x, img_y, pixmap.width(), pixmap.height()), IMAGE_RADIUS, color, color2,
            )

        # Status tint (tint_fn), same
        # wash as the Availability screen's tiles
        status_color = self.tint_fn(entry) if self.tint_fn else None
        if status_color is not None:
            wash = QColor(status_color)
            wash.setAlpha(STATUS_ALPHA)
            paint_tint_overlay(painter, QRectF(x, img_y, pixmap.width(), pixmap.height()), IMAGE_RADIUS, wash)

        dimmed = bool(self.dim_fn and self.dim_fn(entry))
        if dimmed:
            shade = QColor(theme.PAGE_BG)
            shade.setAlpha(DIM_ALPHA)
            paint_tint_overlay(painter, QRectF(x, img_y, pixmap.width(), pixmap.height()), IMAGE_RADIUS, shade)

        # Hover border around image (in the status color, if tinted)
        if option.state & QStyle.State_MouseOver:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            pen = QPen(QColor(status_color) if status_color is not None else QColor(theme.PRIMARY))
            pen.setWidth(2)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(
                QRectF(x, img_y, pixmap.width(), pixmap.height()),
                IMAGE_RADIUS + 2, IMAGE_RADIUS + 2,
            )
            painter.restore()
        
        if stacked:
            self._paint_stack_badge(painter, QRectF(x, img_y, pixmap.width(), pixmap.height()), quantity)

        # Caption
        painter.save()
        painter.setPen(QColor(theme.DIMMED if dimmed else theme.TEXT))
        font = painter.font()
        font.setBold(True)
        font.setPointSize(9)
        painter.setFont(font)
        
        qty_prefix = f"{quantity}x " if quantity > 1 and not stacked else ""
        foil_prefix = "F  " if foil else ""
        name = self.caption_fn(copies) if self.caption_fn else card.name
        caption = f"{qty_prefix}{foil_prefix}{name}"
        metrics = QFontMetrics(font)
        elided = metrics.elidedText(caption, Qt.ElideRight, self.cell_width)
        caption_rect = QRect(img_x, caption_y, self.cell_width, CAPTION_HEIGHT)

        if foil_prefix and elided.startswith(qty_prefix + foil_prefix):
            rest = elided[len(qty_prefix) + len(foil_prefix):]
            qty_width = metrics.horizontalAdvance(qty_prefix)
            foil_width = metrics.horizontalAdvance(foil_prefix)
            rest_width = metrics.horizontalAdvance(rest)
            x_cursor = img_x + (self.cell_width - qty_width - foil_width - rest_width) // 2

            if qty_prefix:
                painter.drawText(QRect(x_cursor, caption_y, qty_width, CAPTION_HEIGHT), Qt.AlignTop | Qt.AlignLeft, qty_prefix)
                x_cursor += qty_width
            painter.setPen(QColor(theme.FOIL_MARK))
            painter.drawText(QRect(x_cursor, caption_y, foil_width, CAPTION_HEIGHT), Qt.AlignTop | Qt.AlignLeft, foil_prefix)
            x_cursor += foil_width
            painter.setPen(QColor(theme.TEXT))
            painter.drawText(QRect(x_cursor, caption_y, rest_width, CAPTION_HEIGHT), Qt.AlignTop | Qt.AlignLeft, rest)
        else:
            painter.drawText(caption_rect, Qt.AlignTop | Qt.AlignHCenter, elided)
        painter.restore()
        
        # Trigger an image load if we haven't yet
        if token not in self._pixmap_cache and token not in self._requested:
            url = card.image_url
            if url:
                self._requested.add(token)
                ImageLoader.instance().submit(
                    token=(token, self.cell_width),
                    url=url,
                    cache_name=card.image_cache_name,
                    width=self.cell_width,
                    height=self.image_height,
                    radius=IMAGE_RADIUS,
                    on_ready=self._on_image_ready,
                    on_failed=self._on_image_failed,
                )

    def _paint_stack_layers(self, painter: QPainter, front: QRectF):
        """The cards behind a stack's front card: plain card shapes, each
        STACK_OFFSET further up-right, the farthest the faintest."""
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(theme.PAGE_BG), 1))  # a thin gap between the layers
        for layer in range(STACK_LAYERS, 0, -1):
            shift = layer * STACK_OFFSET
            painter.setBrush(QColor(theme.FAINT if layer == STACK_LAYERS else theme.DIMMED))
            painter.drawRoundedRect(front.translated(shift, -shift), IMAGE_RADIUS, IMAGE_RADIUS)
        painter.restore()

    def _paint_stack_badge(self, painter: QPainter, front: QRectF, count: int):
        """The stack's copy count, in a pill on the front card's top-right corner."""
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        font = painter.font()
        font.setBold(True)
        font.setPointSize(8)
        painter.setFont(font)
        text = str(count)
        width = max(STACK_BADGE_H, QFontMetrics(font).horizontalAdvance(text) + 12)
        badge = QRectF(front.right() - width - 6, front.top() + 30, width, STACK_BADGE_H)
        painter.setPen(QPen(QColor(theme.ON_PRIMARY), 1.5))
        painter.setBrush(QColor(theme.PRIMARY))
        painter.drawRoundedRect(badge, STACK_BADGE_H / 2, STACK_BADGE_H / 2)
        painter.setPen(QColor(theme.ON_PRIMARY))
        # digits are cap-height tall: centered on that (AlignCenter centers
        # the whole line box, room for descenders included — a little low)
        metrics = QFontMetricsF(font, painter.device())
        painter.drawText(QPointF(badge.center().x() - metrics.horizontalAdvance(text) / 2,
                                 badge.center().y() + metrics.capHeight() / 2), text)
        painter.restore()

    def _on_image_ready(self, packed_token, image: QImage):
        """ImageLoader callback (main thread): caches the decoded image
        and repaints the visible cells. Not just "the row it was
        requested for" — a search may have changed which row (if any)
        shows this card since, and repainting the viewport is cheap
        (only on-screen cells are painted). packed_token: (card token,
        cell width it was requested at) — results for an old width
        (the grid was resized meanwhile) are dropped."""
        token, width = packed_token
        if width != self.cell_width:
            return
        self._pixmap_cache[token] = QPixmap.fromImage(image)
        if self._view is not None:
            self._view.viewport().update()

    def _on_image_failed(self, packed_token):
        """ImageLoader callback (main thread): forgets the request so the
        next paint of this card retries it."""
        token, width = packed_token
        if width == self.cell_width:
            self._requested.discard(token)


class CardGridView(QListView):
    """Virtualized icon-grid view backed by a CollectionModel."""
    
    card_clicked = Signal(object)  # a tile was clicked: its Copies (stacked: a version picked in the popup)
    card_hovered = Signal(object)  # the mouse moved onto a tile: its (front) Copies, e.g. for a CardPreview
    entry_menu_requested = Signal(object, QPoint)  # right-click: raw entry + global position

    def __init__(self, parent=None, cell_width: int = CELL_WIDTH, tint_fn=None, dim_fn=None,
                 stacked: bool = False, group_versions: bool = True, caption_fn=None,
                 fill_width: bool = False, grow: bool = False):
        """cell_width: width of each card cell in pixels (height follows
        from card proportions). tint_fn: optional entry -> QColor | None,
        a translucent status wash over that card's image. dim_fn: optional
        entry -> bool, darkens that card (e.g. one you don't own).
        stacked: tiles of several copies drawn as stacks with a count
        badge, and (group_versions) a card's versions as one stack tile,
        opened in a popup (see CardStack). caption_fn: optional Copies ->
        str, the caption in place of the card name. fill_width: the cards
        grow (from cell_width, their smallest) so each row fills the width
        exactly — no empty strip on the right. grow: as tall as the cards
        need, without a scrollbar (the page around it scrolls)."""
        super().__init__(parent)
        self._fill_width = fill_width
        self._grow = grow
        self._grouped = stacked and group_versions
        self._cell_width = cell_width
        self.setViewMode(QListView.IconMode)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Static)
        self.setUniformItemSizes(True)
        self.setSpacing(GRID_SPACING)
        self.setSelectionMode(QListView.NoSelection)
        self.setMouseTracking(True)  # needed for State_MouseOver

        self._delegate = CardThumbnailDelegate(self)
        self._delegate.set_cell_width(cell_width)
        self._delegate.tint_fn = tint_fn
        self._delegate.dim_fn = dim_fn
        self._delegate.caption_fn = caption_fn
        self._delegate.stack_look = stacked
        self._delegate.attach_view(self)
        self.setItemDelegate(self._delegate)

        self.clicked.connect(self._on_clicked)
        self.entered.connect(self._on_entered)
        if grow:
            self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        # Scroll by pixels, not by rows: per-row scrolling moves 3 whole
        # rows per wheel tick (~1300px with 280px cards).
        self.setVerticalScrollMode(QListView.ScrollPerPixel)

    def resizeEvent(self, event):
        """fill_width: as many columns of at least cell_width as fit, then
        the cards widened to share out the rest."""
        if self._fill_width:
            self._fit_cells(self.viewport().width())
        super().resizeEvent(event)

    def _fit_cells(self, available: int):
        # IconMode puts GRID_SPACING around every cell: n cells take
        # n * width + (n + 1) * spacing (- 1 px for rounding)
        room = available - GRID_SPACING - 1
        columns = max(1, room // (self._cell_width + GRID_SPACING))
        width = max(self._cell_width, room // columns - GRID_SPACING)
        if width != self._delegate.cell_width:
            self._delegate.set_cell_width(width)
            self.scheduleDelayedItemsLayout()

    def updateGeometries(self):
        """Qt resets the scroll step whenever the layout changes — re-apply
        ours, so one wheel tick (3 steps) is 3 * SCROLL_STEP pixels. grow:
        the height follows the rows the cards now take."""
        super().updateGeometries()
        self.verticalScrollBar().setSingleStep(SCROLL_STEP)
        if self._grow:
            self._fit_height()

    def _fit_height(self):
        # IconMode puts GRID_SPACING around every cell (see _fit_cells)
        cells = self.filtered_count()
        room = self.viewport().width() - GRID_SPACING - 1
        columns = max(1, room // (self._delegate.cell_width + GRID_SPACING))
        rows = -(-cells // columns)
        height = rows * (self._delegate.cell_height + GRID_SPACING) + GRID_SPACING + 2 * self.frameWidth()
        if height != self.height():
            self.setFixedHeight(height)

    def wheelEvent(self, event):
        """grow: the page around it scrolls, not the grid."""
        if self._grow:
            event.ignore()
        else:
            super().wheelEvent(event)

    def indexAt(self, point: QPoint) -> QModelIndex:
        """Qt view API: the card under `point` (viewport coordinates) — only
        on a card's image (and HIT_MARGIN around its top and sides) or its
        name's line (CAPTION_HIT_HEIGHT), not the empty part of the cell
        under the name. Hover and clicks both go by this."""
        # the cell itself, or one up to HIT_MARGIN away (left / right / below)
        for dx, dy in ((0, 0), (HIT_MARGIN, 0), (-HIT_MARGIN, 0), (0, HIT_MARGIN)):
            index = super().indexAt(point + QPoint(dx, dy))
            if not index.isValid():
                continue
            hit = self.visualRect(index)
            hit.setHeight(self._delegate.image_height + CAPTION_HIT_HEIGHT)
            hit.adjust(-HIT_MARGIN, -HIT_MARGIN, HIT_MARGIN, 0)
            if hit.contains(point):
                return index
        return QModelIndex()

    def setCardData(self, cards: list):
        """(Re)populates the grid. cards: raw Moxfield collection entries
        (see CollectionModel)."""
        model = CollectionModel(cards, self, stacked=self._grouped)
        self.setModel(model)

    def setFilter(self, predicate):
        """Narrows the grid to entries matching `predicate` (None shows
        everything) — see CollectionModel.setFilter."""
        model = self.model()
        if isinstance(model, CollectionModel):
            model.setFilter(predicate)

    def filtered_count(self) -> int:
        """Number of cards currently visible (post-filter)."""
        model = self.model()
        return model.rowCount() if model else 0

    def result_text(self) -> str:
        """The search count for the visible cards: "3 results · 7 cards"."""
        model = self.model()
        copies = model.filtered_copies() if isinstance(model, CollectionModel) else 0
        return search_results(self.filtered_count(), copies)
    
    def contextMenuEvent(self, event):
        """Right-click on a card: emits entry_menu_requested (the
        screen decides whether to show a menu)."""
        entry = self.indexAt(event.pos()).data(Qt.UserRole)
        if entry is not None and not isinstance(entry, CardStack):
            self.entry_menu_requested.emit(entry, event.globalPos())

    def _on_clicked(self, index: QModelIndex):
        """Qt view signal handler: emits card_clicked with the clicked tile."""
        entry = index.data(Qt.UserRole)
        if isinstance(entry, CardStack):
            self._open_stack(entry, self.visualRect(index))
        elif entry is not None:
            self.card_clicked.emit(entry)

    def _on_entered(self, index: QModelIndex):
        entry = index.data(Qt.UserRole)
        if entry is not None:
            self.card_hovered.emit(_front(entry))

    def _open_stack(self, stack: CardStack, rect: QRect):
        """A stack clicked: its versions in a popup over it; picking one
        is a card click."""
        from ui.components.card_stack_popup import CardStackPopup  # (it holds a CardGridView)
        popup = CardStackPopup(stack, self._cell_width, tint_fn=self._delegate.tint_fn,
                               dim_fn=self._delegate.dim_fn, parent=self)
        popup.card_clicked.connect(self.card_clicked.emit)
        popup.show_over(self.viewport().mapToGlobal(rect.center()))
