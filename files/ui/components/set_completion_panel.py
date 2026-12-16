"""SetCompletionPanel: how much of each set you've collected (Collection →
Sets) — one row per set with a progress bar, see logic.set_completion.

Sorted by any column (click its header; "Main set" sorts by share). A
filter box matches set names and codes, the type menu narrows to one kind
of set (expansions, commander, …), and sets you have no cards from are
hidden unless "Show sets I have nothing from" is on. Double-click a set
(or press Enter) to see its cards, missing ones too (set_opened → SetCardsPage).
"""

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QStyledItemDelegate,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from logic import set_completion
from ui import theme
from ui.background import run_in_background

_SORT_ROLE = Qt.UserRole
COL_SET, COL_CODE, COL_RELEASED, COL_MAIN, COL_BAR, COL_ALL = range(6)
_ALL_TYPES = "All set types"
_BAR_ROLE = Qt.UserRole + 2  # (owned, total) for the progress bar


class _Item(QTreeWidgetItem):
    """Sorts by each column's _SORT_ROLE value (numbers as numbers)."""

    def __lt__(self, other):
        col = self.treeWidget().sortColumn() if self.treeWidget() else 0
        mine, theirs = self.data(col, _SORT_ROLE), other.data(col, _SORT_ROLE)
        if mine is None or theirs is None:
            return super().__lt__(other)
        return mine < theirs


class _BarDelegate(QStyledItemDelegate):
    """Paints the progress column as a bar with its percentage — painted,
    not a QProgressBar per row: a thousand styled widgets take seconds."""

    def paint(self, painter: QPainter, option, index):
        owned, total = index.data(_BAR_ROLE) or (0, 0)
        rect = QRectF(option.rect).adjusted(4, 4, -4, -4)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(theme.CONTROL_BG))
        painter.drawRoundedRect(rect, 4, 4)
        if total:
            share = min(1.0, owned / total)
            if share > 0:
                fill = QRectF(rect.x(), rect.y(), max(rect.height(), rect.width() * share), rect.height())
                painter.setBrush(QColor(theme.WIN if share >= 1 else theme.ACCENT))
                painter.drawRoundedRect(fill, 4, 4)
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(rect, Qt.AlignCenter, f"{100 * owned / total:.0f}%" if total else "?")
        painter.restore()


def _type_label(set_type: str) -> str:
    return set_type.replace("_", " ").capitalize() if set_type else "Unknown"


class SetCompletionPanel(QWidget):
    set_opened = Signal(object)  # a set's SetProgress: show its cards

    def __init__(self, cards: list):
        super().__init__()
        self._cards = cards
        self._tasks = []  # background fetch (see ui.background)
        self._rows: list[set_completion.SetProgress] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        self._summary = QLabel()
        self._summary.setObjectName("collectionStats")
        self._summary.setWordWrap(True)
        layout.addWidget(self._summary)

        controls = QHBoxLayout()
        self._filter = QLineEdit()
        self._filter.setObjectName("searchInput")
        self._filter.setPlaceholderText("Filter sets… name or code")
        self._filter.setFixedWidth(260)
        self._filter.textChanged.connect(self._apply_filter)
        controls.addWidget(self._filter)
        self._type = QComboBox()
        self._type.currentIndexChanged.connect(self._apply_filter)
        controls.addWidget(self._type)
        self._show_empty = QCheckBox("Show sets I have nothing from")
        self._show_empty.toggled.connect(self._apply_filter)
        controls.addWidget(self._show_empty)
        controls.addStretch()
        self._status = QLabel()
        self._status.setObjectName("settingsDescription")
        controls.addWidget(self._status)
        layout.addLayout(controls)

        self._tree = QTreeWidget()
        self._tree.setRootIsDecorated(False)
        self._tree.setUniformRowHeights(True)
        self._tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self._tree.setHeaderLabels(["Set", "Code", "Released", "Main set", "", "With variants"])
        header = self._tree.header()
        header.setSectionResizeMode(COL_SET, QHeaderView.Stretch)
        for col in (COL_CODE, COL_RELEASED, COL_MAIN, COL_ALL):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(COL_BAR, QHeaderView.Fixed)
        header.resizeSection(COL_BAR, 220)
        self._tree.setItemDelegateForColumn(COL_BAR, _BarDelegate(self._tree))
        header.setStretchLastSection(False)
        self._tree.setSortingEnabled(True)
        self._tree.itemActivated.connect(self._on_activated)
        self._tree.setToolTip("Double-click a set to see its cards — and what you're missing")
        layout.addWidget(self._tree, 1)

        sets, fetched = set_completion.cached_sets()
        self._show(sets)
        if set_completion.needs_fetch(sets, fetched, cards):
            self._status.setText("Getting set sizes from Scryfall…")
            run_in_background(set_completion.fetch_sets, self._tasks,
                              on_finished=self._on_fetched, on_failed=self._on_fetch_failed, quick=True)

    def _on_activated(self, item, _col):
        code = item.data(COL_CODE, Qt.UserRole + 1)
        row = next((r for r in self._rows if r.code == code), None)
        if row is not None:
            self.set_opened.emit(row)

    # ---------------------------------------------------------- data
    def _on_fetched(self, sets: dict):
        self._status.setText("")
        self._show(sets)

    def _on_fetch_failed(self, error: str):
        known = any(r.total for r in self._rows)
        self._status.setText("Couldn't reach Scryfall — " + ("set sizes may be out of date" if known
                                                             else "set sizes unknown for now"))
        self._status.setToolTip(error)

    def _show(self, sets: dict):
        """(Re)builds the rows from the collection and the set list."""
        self._rows = set_completion.progress(self._cards, sets)
        current = self._type.currentText()
        self._type.blockSignals(True)
        self._type.clear()
        self._type.addItem(_ALL_TYPES)
        for t in sorted({_type_label(r.set_type) for r in self._rows}):
            self._type.addItem(t)
        self._type.setCurrentText(current if self._type.findText(current) >= 0 else _ALL_TYPES)
        self._type.blockSignals(False)

        sort_col = self._tree.sortColumn() if self._tree.topLevelItemCount() else COL_BAR
        order = self._tree.header().sortIndicatorOrder() if self._tree.topLevelItemCount() else Qt.DescendingOrder
        self._tree.setSortingEnabled(False)
        self._tree.clear()
        for r in self._rows:
            item = _Item()
            item.setText(COL_SET, r.name)
            item.setData(COL_SET, _SORT_ROLE, r.name.lower())
            item.setText(COL_CODE, r.code.upper())
            item.setData(COL_CODE, _SORT_ROLE, r.code)
            item.setData(COL_CODE, Qt.UserRole + 1, r.code)
            item.setText(COL_RELEASED, r.released[:4])
            item.setData(COL_RELEASED, _SORT_ROLE, r.released or "0")
            item.setText(COL_MAIN, f"{r.main_owned} / {r.main_total}" if r.main_total else f"{r.main_owned} / ?")
            item.setData(COL_MAIN, _SORT_ROLE, (r.main_share, r.main_owned))
            item.setTextAlignment(COL_MAIN, Qt.AlignRight | Qt.AlignVCenter)
            item.setData(COL_BAR, _SORT_ROLE, (r.main_share, r.main_owned))
            item.setData(COL_BAR, _BAR_ROLE, (r.main_owned, r.main_total))
            item.setText(COL_ALL, f"{r.owned} / {r.total}" if r.total else f"{r.owned} / ?")
            item.setData(COL_ALL, _SORT_ROLE, (r.share, r.owned))
            item.setTextAlignment(COL_ALL, Qt.AlignRight | Qt.AlignVCenter)
            item.setToolTip(COL_SET, f"{r.name} ({r.code.upper()}) · {_type_label(r.set_type)}")
            self._tree.addTopLevelItem(item)
        self._tree.setSortingEnabled(True)
        self._tree.sortItems(sort_col, order)
        self._apply_filter()

    # ---------------------------------------------------------- view
    def _apply_filter(self):
        text = self._filter.text().strip().lower()
        kind = self._type.currentText()
        by_code = {r.code: r for r in self._rows}
        shown = []
        for k in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(k)
            r = by_code[item.data(COL_CODE, Qt.UserRole + 1)]
            visible = ((r.owned or self._show_empty.isChecked())
                       and (not text or text in r.name.lower() or text == r.code)
                       and (kind == _ALL_TYPES or _type_label(r.set_type) == kind))
            item.setHidden(not visible)
            if visible:
                shown.append(r)
        self._render_summary(shown)

    def _render_summary(self, shown):
        started = [r for r in shown if r.owned]
        complete = sum(1 for r in started if r.main_total and r.main_owned >= r.main_total)
        owned = sum(r.main_owned for r in started)
        total = sum(r.main_total for r in started)
        share = f" ({100 * owned / total:.0f}%)" if total else ""
        self._summary.setText(
            f"<b>{len(started)}</b> sets started · <b>{complete}</b> complete · "
            f"<b>{owned:,}</b> of <b>{total:,}</b> main-set cards in those sets{share}")
