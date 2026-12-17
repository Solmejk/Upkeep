"""SetCompletionPanel: how much of each set you've collected (Collection →
Set completion) — a card per set with its symbol and progress, see
logic.set_completion and ui.components.set_grid_view.

The top bar has a filter (set names and codes), the set type menu, Filter
(show sets you have nothing from) and Sort; the bottom bar sums up the sets
shown. Clicking a set shows its cards, missing ones too (set_opened →
SetCardsPage).
"""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QVBoxLayout, QWidget

from core.text_format import number, percent
from logic import set_completion
from ui.background import run_in_background
from ui.components.dropdown_button import build_filter_button, build_sort_button
from ui.components.page_bar import BottomBar, TopBar
from ui.components.set_grid_view import SetGridView, counts, type_label

_ALL_TYPES = "All set types"
FILTER_WIDTH = 240
GRID_MARGIN = 40 - 14  # the tiles' own spacing makes up the rest of the page margin (40)

SORT_COMPLETION, SORT_OWNED, SORT_NEWEST, SORT_OLDEST, SORT_NAME = (
    "completion", "owned", "newest", "oldest", "name")
SORT_LABELS = {
    SORT_COMPLETION: "Most complete",
    SORT_OWNED: "Most cards owned",
    SORT_NEWEST: "Newest",
    SORT_OLDEST: "Oldest",
    SORT_NAME: "Name",
}
SHOW_EMPTY = "show_empty"
MAIN_SET_ONLY = "main_set_only"


def _sorted(rows, mode: str, main_set_only: bool):
    if mode == SORT_NAME:
        return sorted(rows, key=lambda r: r.name.lower())
    if mode in (SORT_NEWEST, SORT_OLDEST):
        return sorted(rows, key=lambda r: r.released or "0", reverse=mode == SORT_NEWEST)
    def key(r):
        owned, _, share = counts(r, main_set_only)
        return (owned, share) if mode == SORT_OWNED else (share, owned)
    return sorted(rows, key=key, reverse=True)


class SetCompletionPanel(QWidget):
    set_opened = Signal(object)  # a set's SetProgress: show its cards

    def __init__(self, cards: list, on_back=None):
        """cards: the collection (Copies). on_back: the top bar's "← Back"."""
        super().__init__()
        self._cards = cards
        self._tasks = []  # background fetch (see ui.background)
        self._rows: list[set_completion.SetProgress] = []
        self._sort_mode = SORT_COMPLETION
        self._show_empty = False
        self._main_set_only = False  # default: every card, variants (showcase, borderless, …) included

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Top bar: ← Back, title | filter, set type, Filter, Sort
        top = TopBar("Set completion", on_back=on_back)
        self._filter = top.add(QLineEdit())
        self._filter.setObjectName("searchInput")
        self._filter.setPlaceholderText("Filter sets… name or code")
        self._filter.setFixedWidth(FILTER_WIDTH)
        self._filter.textChanged.connect(self._apply_filter)
        self._type = top.add(QComboBox())
        self._type.currentIndexChanged.connect(self._apply_filter)
        top.add(build_filter_button({
            SHOW_EMPTY: ("Show sets I have nothing from", False),
            MAIN_SET_ONLY: ("Count the main set only (no variants)", False),
        }, self._on_filter_changed))
        top.add(build_sort_button(SORT_LABELS, self._sort_mode, self._on_sort_changed))
        layout.addWidget(top)

        # The sets
        grid_box = QWidget()
        grid_layout = QVBoxLayout(grid_box)
        grid_layout.setContentsMargins(GRID_MARGIN, GRID_MARGIN, GRID_MARGIN, 0)
        self._grid = SetGridView()
        self._grid.set_opened.connect(self.set_opened.emit)
        grid_layout.addWidget(self._grid)
        layout.addWidget(grid_box, 1)

        # Bottom bar: fetch status | summary
        bottom = BottomBar()
        self._status = bottom.add_left(QLabel())
        self._status.setObjectName("settingsDescription")
        self._summary = bottom.add(QLabel())
        self._summary.setObjectName("settingsLabel")
        layout.addWidget(bottom)

        sets, fetched = set_completion.cached_sets()
        self._show(sets)
        if set_completion.needs_fetch(sets, fetched, cards):
            self._status.setText("Getting the sets from Scryfall…")
            run_in_background(set_completion.fetch_sets, self._tasks,
                              on_finished=self._on_fetched, on_failed=self._on_fetch_failed, quick=True)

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
        """(Re)reads every set's progress from the collection and the set list."""
        self._rows = set_completion.progress(self._cards, sets)
        current = self._type.currentText()
        self._type.blockSignals(True)
        self._type.clear()
        self._type.addItem(_ALL_TYPES)
        for t in sorted({type_label(r.set_type) for r in self._rows}):
            self._type.addItem(t)
        self._type.setCurrentText(current if self._type.findText(current) >= 0 else _ALL_TYPES)
        self._type.blockSignals(False)
        self._apply_filter()

    # ---------------------------------------------------------- view
    def _on_filter_changed(self, key: str, on: bool):
        if key == SHOW_EMPTY:
            self._show_empty = on
        elif key == MAIN_SET_ONLY:
            self._main_set_only = on
            self._grid.set_main_set_only(on)
        self._apply_filter()

    def _on_sort_changed(self, mode: str):
        self._sort_mode = mode
        self._apply_filter()

    def _apply_filter(self):
        text = self._filter.text().strip().lower()
        kind = self._type.currentText()
        shown = [r for r in self._rows
                 if (r.owned or self._show_empty)
                 and (not text or text in r.name.lower() or text == r.code)
                 and (kind == _ALL_TYPES or type_label(r.set_type) == kind)]
        self._grid.set_rows(_sorted(shown, self._sort_mode, self._main_set_only))
        self._render_summary(shown)

    def _render_summary(self, shown):
        started = [r for r in shown if r.owned]
        numbers = [counts(r, self._main_set_only) for r in started]
        complete = sum(1 for owned, total, _ in numbers if total and owned >= total)
        owned = sum(n[0] for n in numbers)
        total = sum(n[1] for n in numbers)
        share = f" ({percent(100 * owned / total)})" if total else ""
        kind = "main-set cards" if self._main_set_only else "cards"
        self._summary.setText(
            f"{number(len(started))} sets started  ·  {number(complete)} complete  ·  "
            f"{number(owned)} of {number(total)} {kind} in those sets{share}")
