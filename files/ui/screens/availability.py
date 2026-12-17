"""AvailabilityScreen: paste a Moxfield deck URL, fetch it, and cross-
reference every card against the collection/other decks (via the root
availability.py module) — showing what's free to use, tied up elsewhere,
or not owned, with saved decks as commander cards, a results page with a hover
preview of each card's availability, colored tiles, a status legend that doubles as a
filter, a price sort, and an Export button (ui.components.export_modal).
"""

import html

from PySide6.QtCore import Qt, QSize, Signal
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QToolButton, QMessageBox, QFrame, QStackedWidget,
)

from logic import availability
from services import moxfield
from app import MTGApp
from models import saved_availability_decks
from core.paths import ASSETS_DIR
from core.text_format import euro
from ui.components.page_bar import BottomBar, TopBar
from ui.components.card_preview import CardPreview
from ui.background import run_in_background
from ui.components.card_section import rebuild_card_sections, quantity_caption
from ui.components.clickable_label import ClickableLabel
from ui.components.dropdown_button import build_sort_button
from ui.icon_utils import tinted_icon, tinted_pixmap
from ui.layout_utils import clear_layout
from ui.flow_layout import FlowLayout
from ui.components.image_tile import picture_tile
from models.deck import Deck
from ui import theme

ICON_SIZE = QSize(16, 16)


STATUS_COLORS = {
    availability.FREE: QColor(theme.WIN),
    availability.USED: QColor(theme.WARN),
    availability.UNOWNED: QColor(theme.LOSS),
}
STATUS_LABELS = {
    availability.FREE: "Free",
    availability.USED: "Used elsewhere",
    availability.UNOWNED: "Not owned",
}

SORT_PRICE_DESC = "price_desc"
SORT_PRICE_ASC = "price_asc"
SORT_NAME = "name"
SORT_LABELS = {
    SORT_PRICE_DESC: "Price high-low",
    SORT_PRICE_ASC: "Price low-high",
    SORT_NAME: "Name",
}
INACTIVE_COLOR = QColor(theme.INACTIVE)  # a switched-off filter chip's swatch


class _LegendChip(QWidget):
    """A swatch + label that doubles as a status filter toggle — click to
    show/hide that status in the grid below."""

    toggled = Signal(str, bool)  # status, is_active

    def __init__(self, status: str, color: QColor, label_text: str, parent=None):
        """status: one of availability.FREE/USED/UNOWNED, identifying
        which bucket this chip filters. color: swatch color when active.
        label_text: text shown next to the swatch. Starts active."""
        super().__init__(parent)
        self._status = status
        self._color = color
        self._active = True
        self.setCursor(Qt.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(6)

        self._swatch = QLabel()
        self._swatch.setFixedSize(12, 12)
        layout.addWidget(self._swatch)

        self._label = QLabel(label_text)
        layout.addWidget(self._label)

        self._refresh_style()

    def is_active(self) -> bool:
        return self._active

    def mousePressEvent(self, event):
        """Left-click flips the active state, updates the chip's own
        appearance, and emits `toggled` for AvailabilityScreen to
        re-filter the grid."""
        if event.button() == Qt.LeftButton:
            self._active = not self._active
            self._refresh_style()
            self.toggled.emit(self._status, self._active)
        super().mousePressEvent(event)

    def _refresh_style(self):
        """Repaints the swatch/label colors to match the current active
        state (full color when active, dimmed gray when inactive)."""
        color = self._color if self._active else INACTIVE_COLOR
        self._swatch.setStyleSheet(f"background-color: {color.name()}; border-radius: 3px;")
        text_color = theme.TEXT if self._active else theme.DIMMED
        self._label.setStyleSheet(f"color: {text_color};")


SAVED_SPACING = 14
SAVED_CARD_W = 440              # a saved deck's card
SAVED_ART_W, SAVED_ART_H = 110, 154  # its commander, on the left
STATUS_BAR_H = 6


class _StatusBar(QWidget):
    """A thin bar split into the free / used / not owned shares of a deck,
    in their status colors."""

    def __init__(self, counts: list):
        """counts: [(count, QColor)], in drawing order."""
        super().__init__()
        self._counts = counts
        self.setFixedHeight(STATUS_BAR_H)

    def paintEvent(self, event):
        total = sum(n for n, _ in self._counts)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, STATUS_BAR_H / 2, STATUS_BAR_H / 2)
        painter.setClipPath(clip)
        painter.fillRect(rect, QColor(theme.BORDER))
        x = rect.left()
        for n, color in self._counts:
            if total and n:
                w = rect.width() * n / total
                painter.fillRect(QRectF(x, rect.top(), w, rect.height()), color)
                x += w


def _icon_button(icon_file: str, color: str, tooltip: str) -> QToolButton:
    """A small borderless icon button (QToolButton#cardIconButton)."""
    btn = QToolButton()
    btn.setObjectName("cardIconButton")
    btn.setIcon(tinted_icon(ASSETS_DIR / icon_file, color, size=16))
    btn.setIconSize(ICON_SIZE)
    btn.setToolTip(tooltip)
    btn.setCursor(Qt.PointingHandCursor)
    return btn


class _SavedDeckCard(QFrame):
    """A saved deck as a card: its commander's picture, its name, what the
    missing cards cost, a free / used / not owned bar with the counts, and
    reload / remove buttons — all from the deck's last check. Click the
    card (outside the buttons) to load & re-check that deck; reload re-runs
    the check against the current collection without re-fetching the deck
    itself; remove asks for confirmation before forgetting it."""

    load_requested = Signal(str)  # deck_id
    reload_requested = Signal(str)  # deck_id
    remove_requested = Signal(str)  # deck_id

    def __init__(self, entry: dict, parent=None):
        """entry: one saved-decks record — {deck_id, name, url, summary}
        where summary is {"free", "used", "unowned", "missing_cost"}."""
        super().__init__(parent)
        self._deck_id = entry["deck_id"]
        self._name = entry["name"]
        self.setObjectName("savedDeckCard")
        self.setFixedWidth(SAVED_CARD_W)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Open this deck's check")
        summary = entry.get("summary") or {}

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 12, 12, 12)
        row.setSpacing(14)
        art = self._commander_art()
        if art is not None:
            row.addWidget(picture_tile(*art, payload=self._deck_id, width=SAVED_ART_W,
                                       height=SAVED_ART_H, hover=False), 0, Qt.AlignTop)  # the card highlights
            # (the picture's own click: load the deck too)
            row.itemAt(0).widget().clicked.connect(lambda _id: self.load_requested.emit(self._deck_id))

        info = QVBoxLayout()
        info.setSpacing(4)
        info.addStretch()  # name + cost centered in the room above the bar
        name = QLabel(entry["name"])
        name.setObjectName("savedDeckName")
        name.setWordWrap(True)
        info.addWidget(name)
        cost = QLabel(f"Missing cards ≈ {euro(summary.get('missing_cost', 0))}")
        cost.setObjectName("settingsDescription")
        info.addWidget(cost)
        info.addStretch()

        counts = [(summary.get(key, 0), STATUS_COLORS[status]) for key, status in
                  (("free", availability.FREE), ("used", availability.USED), ("unowned", availability.UNOWNED))]
        info.addWidget(_StatusBar(counts))
        legend = QLabel("&nbsp;&nbsp;&nbsp;".join(
            f"<span style='color:{color.name()}'>●</span> {n} {STATUS_LABELS[status].lower()}"
            for (n, color), status in zip(counts, (availability.FREE, availability.USED, availability.UNOWNED))))
        legend.setObjectName("settingsDescription")
        legend.setTextFormat(Qt.RichText)
        info.addWidget(legend)

        buttons = QHBoxLayout()
        buttons.setSpacing(2)
        buttons.addStretch()
        self._reload_btn = _icon_button("reload.png", theme.MUTED,
                                        "Refresh against your current collection (doesn't re-fetch the deck)")
        self._reload_btn.clicked.connect(self._on_reload_clicked)
        buttons.addWidget(self._reload_btn)
        delete_btn = _icon_button("trash-bin.png", theme.LOSS, "Remove this saved deck")
        delete_btn.clicked.connect(self._on_delete_clicked)
        buttons.addWidget(delete_btn)
        info.addLayout(buttons)
        row.addLayout(info, 1)
        self.setMinimumHeight(SAVED_ART_H + 24)

    def _commander_art(self) -> tuple | None:
        """(url, cache name) of the deck's commander, from its cached copy
        (saved decks were checked, so it's cached — no Moxfield request);
        None if it isn't cached (e.g. after clearing the cache)."""
        deck = Deck(self._deck_id, "")
        deck.load()  # cache only
        return deck.commander_art()

    def _on_reload_clicked(self):
        """Slot for the reload button: asks the screen to re-run the
        availability check against the current collection, keeping the
        already-fetched deck contents (no Moxfield re-fetch)."""
        self._reload_btn.setEnabled(False)
        self.reload_requested.emit(self._deck_id)

    def _on_delete_clicked(self):
        """Slot for the remove button: confirms before forgetting this
        saved deck."""
        answer = QMessageBox.question(
            self,
            "Remove saved deck",
            f"Remove \"{self._name}\" from your saved decks?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer == QMessageBox.Yes:
            self.remove_requested.emit(self._deck_id)

    def mouseReleaseEvent(self, event):
        """Clicking anywhere on the card outside its buttons loads that
        deck (buttons consume their own clicks and never reach here)."""
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.load_requested.emit(self._deck_id)
        super().mouseReleaseEvent(event)


class AvailabilityScreen(QWidget):
    """Paste a Moxfield deck URL and see which of its cards are free to
    use, already tied up in another active deck, or not owned at all."""

    card_clicked = Signal(object)
    export_requested = Signal(list)

    def __init__(self, app: MTGApp):
        """Builds the (initially empty) screen chrome — URL input, Check/
        Sort/Export buttons, the status summary + legend-filter row, and
        the scrollable section container. Nothing is fetched until the
        user clicks Check."""
        super().__init__()
        self.app = app
        self._bg_tasks = []  # keeps background tasks alive — see ui/background.py

        # Cached from the last successful check, so toggling a legend chip
        # or the sort order re-renders instantly instead of re-fetching.
        self._last_deck_name = None
        self._last_commander_names = set()
        self._last_results = None
        self._last_deck_id = None
        self._last_url = ""
        self._active_statuses = {availability.FREE, availability.USED, availability.UNOWNED}
        self._sort_mode = SORT_NAME

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self._pages = QStackedWidget()  # the check screen | a deck's results
        root.addWidget(self._pages)

        # ------------------------------------------------ the check screen
        start = QWidget()
        outer = QVBoxLayout(start)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        title_area = QWidget()
        title_layout = QVBoxLayout(title_area)
        title_layout.setContentsMargins(40, 30, 40, 10)
        header = QLabel("Availability Checker")
        header.setObjectName("screenTitle")
        title_layout.addWidget(header)
        outer.addWidget(title_area)

        # URL input + Check
        input_row = QWidget()
        input_layout = QHBoxLayout(input_row)
        input_layout.setContentsMargins(40, 0, 40, 16)
        input_layout.setSpacing(12)
        self._url_input = QLineEdit()
        self._url_input.setObjectName("searchInput")
        self._url_input.setPlaceholderText("Paste a Moxfield deck URL…")
        self._url_input.returnPressed.connect(self._on_check_clicked)
        input_layout.addWidget(self._url_input, 1)
        self._check_btn = QPushButton("Check")
        self._check_btn.clicked.connect(lambda: self._on_check_clicked())
        input_layout.addWidget(self._check_btn)
        outer.addWidget(input_row)

        # "Checking…" / errors
        self._status_label = QLabel()
        self._status_label.setObjectName("resultCount")
        self._status_label.setWordWrap(True)
        self._status_label.setContentsMargins(40, 0, 40, 8)
        outer.addWidget(self._status_label)

        # Saved decks as cards (_SavedDeckCard), wrapping left to right —
        # each summarizes that deck's last check
        self._saved_row = QWidget()
        self._saved_layout = FlowLayout(self._saved_row, spacing=SAVED_SPACING)
        self._saved_layout.setContentsMargins(40, 8, 40, 16)
        outer.addWidget(self._saved_row)
        outer.addStretch()
        self._pages.addWidget(start)

        # ------------------------------------------- a deck's results page
        results = QWidget()
        page = QVBoxLayout(results)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)

        # Top bar: ← Back, the deck's name | the status filter (legend
        # chips), Sort, the Save bookmark, Export
        self._top_bar = TopBar(on_back=self._on_new_check_clicked)
        self._legend_chips = {}
        for status in (availability.FREE, availability.USED, availability.UNOWNED):
            chip = _LegendChip(status, STATUS_COLORS[status], STATUS_LABELS[status])
            chip.setToolTip(f"Show / hide the {STATUS_LABELS[status].lower()} cards")
            chip.toggled.connect(self._on_legend_toggled)
            self._top_bar.add(chip)
            self._legend_chips[status] = chip
        self._sort_btn = self._top_bar.add(self._build_sort_button())
        self._save_btn = ClickableLabel()  # a bare bookmark icon; filled once saved (_refresh_save_icon)
        self._save_btn.clicked.connect(self._on_save_clicked)
        self._top_bar.add(self._save_btn)
        self._export_btn = self._top_bar.add(QPushButton("Export"))
        self._export_btn.clicked.connect(self._on_export_clicked)
        page.addWidget(self._top_bar)

        # Middle: the hovered card, large, with how it stands against your
        # collection | the cards, in sections by type
        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(0)
        self._preview = CardPreview()
        self._card_info = self._preview.add_below(QLabel())
        self._card_info.setObjectName("settingsLabel")
        self._card_info.setTextFormat(Qt.RichText)
        self._card_info.setWordWrap(True)
        middle.addWidget(self._preview)

        scroll = self._scroll = QScrollArea()
        scroll.setObjectName("decksScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._sections_container = QWidget()
        self._sections_layout = QVBoxLayout(self._sections_container)
        self._sections_layout.setContentsMargins(40, 16, 40, 40)
        self._sections_layout.setSpacing(24)
        self._sections_layout.setAlignment(Qt.AlignTop)
        scroll.setWidget(self._sections_container)
        middle.addWidget(scroll, 1)
        page.addLayout(middle, 1)

        # Bottom bar: what the missing cards cost | free / used / not owned
        bottom = BottomBar()
        self._cost_label = bottom.add_left(QLabel())
        self._cost_label.setObjectName("deckDetailValue")
        self._counts_label = bottom.add(QLabel())
        self._counts_label.setObjectName("settingsLabel")
        self._counts_label.setTextFormat(Qt.RichText)
        page.addWidget(bottom)
        self._pages.addWidget(results)

        self._refresh_saved_row()

    def _build_sort_button(self) -> QToolButton:
        """Builds the "Sort" dropdown button (price-high-low/price-low-
        high/name — see ui.components.dropdown_button). Returns the button."""
        return build_sort_button(SORT_LABELS, self._sort_mode, self._on_sort_changed)

    def _on_sort_changed(self, mode: str):
        """Slot for the Sort menu: records the new mode and re-renders
        (from cached results, no re-fetch) if there's anything to show.
        mode: one of SORT_PRICE_DESC/SORT_PRICE_ASC/SORT_NAME."""
        self._sort_mode = mode
        if self._last_results is not None:
            self._apply_filter()

    def _on_legend_toggled(self, status: str, is_active: bool):
        """Slot for a _LegendChip's `toggled` signal: updates which
        statuses are shown and re-renders (from cached results, no
        re-fetch). status: availability.FREE/USED/UNOWNED. is_active:
        the chip's new state."""
        if is_active:
            self._active_statuses.add(status)
        else:
            self._active_statuses.discard(status)
        if self._last_results is not None:
            self._apply_filter()

    def _on_check_clicked(self, refetch: bool = True):
        """Slot for the Check button (and Enter in the URL box): parses
        the URL, validates login state, then runs the fetch+check in the
        background. refetch=False (a saved deck) uses its cached copy."""
        url = self._url_input.text().strip()
        deck_id = moxfield.extract_deck_id(url)
        if not deck_id:
            self._status_label.setText("That doesn't look like a Moxfield deck URL.")
            return
        if refetch and not self.app.is_logged_in:
            self._status_label.setText("Log in first via the sidebar avatar.")
            return

        self._last_url = url
        self._last_deck_id = deck_id
        self._check_btn.setEnabled(False)
        self._status_label.setText("Checking…")
        run_in_background(
            lambda: self._fetch_and_check(deck_id, refetch),
            self._bg_tasks,
            on_finished=self._on_check_finished,
            on_failed=self._on_check_failed,
        )

    def _fetch_and_check(self, deck_id: str, refetch: bool = True):
        """Background-task body: fetches the deck (fresh, or its cached copy
        when refetch is False) and checks it.
        Returns (deck_name, commander_names, results) for _on_check_finished."""
        deck, results = availability.check_deck(self.app, deck_id, refetch=refetch)
        return deck.name, {c.name for c in deck.commanders}, results

    def _on_check_finished(self, result):
        """Background-task callback for a successful check: caches the
        result, reveals the Export button, and renders it. result: the
        (deck_name, commander_names, results) tuple from
        _fetch_and_check."""
        self._check_btn.setEnabled(True)
        self._last_deck_name, self._last_commander_names, self._last_results = result
        self._status_label.clear()  # ("Checking…")
        self._set_viewing_deck(True)
        self._apply_filter()
        self._refresh_saved_row()

    def _set_viewing_deck(self, is_viewing: bool):
        """Shows the check screen (URL box, saved decks) or the checked
        deck's results page."""
        self._pages.setCurrentIndex(1 if is_viewing else 0)
        self._refresh_save_icon()

    def _refresh_save_icon(self):
        """Swaps the Save bookmark between its unchecked (not yet saved)
        and checked (already saved) icon for the currently-viewed deck."""
        already_saved = self._last_deck_id is not None and saved_availability_decks.is_saved(self._last_deck_id)
        icon_name = "bookmark-checked.png" if already_saved else "bookmark-unchecked.png"
        self._save_btn.setPixmap(tinted_pixmap(ASSETS_DIR / icon_name, theme.PRIMARY, size=20))
        self._save_btn.setToolTip("Saved — click to remove" if already_saved else "Save this deck")

    def _on_check_failed(self, message: str):
        """Background-task callback for a failed check: surfaces the
        error in the status line. message: str(exception) from the
        failed fetch."""
        self._check_btn.setEnabled(True)
        self._status_label.setText(f"Couldn't load that deck: {message}")

    def _on_export_clicked(self):
        """Slot for the Export button: emits export_requested with the
        last check's full (unfiltered) results, for ExportModal to
        display. No-ops if nothing's been checked yet."""
        if self._last_results is not None:
            self.export_requested.emit(self._last_results)

    def _on_save_clicked(self):
        """Slot for the Save bookmark: toggles the currently-viewed deck's
        saved state. If it's not saved yet, stores its URL and result
        summary so it shows up as a row on the blank check screen; if
        it's already saved, clicking again forgets it. No-ops if nothing's
        been checked."""
        if self._last_deck_id is None or self._last_results is None:
            return
        if saved_availability_decks.is_saved(self._last_deck_id):
            saved_availability_decks.remove_deck(self._last_deck_id)
        else:
            saved_availability_decks.save_deck(
                self._last_deck_id,
                self._last_deck_name or self._last_deck_id,
                self._last_url,
                availability.summarize(self._last_results),
            )
        self._refresh_save_icon()
        self._refresh_saved_row()

    def _refresh_saved_row(self):
        """Rebuilds the saved-deck rows from disk. Only visible on the
        blank check screen (no deck currently displayed) and when there's
        at least one saved deck."""
        clear_layout(self._saved_layout)

        saved = saved_availability_decks.get_saved()
        for entry in saved:
            row = _SavedDeckCard(entry)
            row.load_requested.connect(self._on_saved_row_load)
            row.reload_requested.connect(self._on_saved_row_reload)
            row.remove_requested.connect(self._on_saved_row_remove)
            self._saved_layout.addWidget(row)

        self._saved_row.setVisible(bool(saved) and self._last_results is None)

    def _on_saved_row_load(self, deck_id: str):
        """Slot for a saved row's click: puts its URL back in the input
        box and checks the deck's cached copy (no Moxfield fetch unless
        the cache was cleared)."""
        for entry in saved_availability_decks.get_saved():
            if entry["deck_id"] == deck_id:
                self._url_input.setText(entry["url"])
                break
        self._on_check_clicked(refetch=False)

    def refresh_saved(self):
        """Re-reads the saved decks from disk (e.g. after they were cleared
        in Settings)."""
        self._refresh_saved_row()

    def _on_saved_row_remove(self, deck_id: str):
        """Slot for a saved row's Delete button (after confirmation):
        forgets that deck and refreshes the row list."""
        saved_availability_decks.remove_deck(deck_id)
        self._refresh_saved_row()

    def _on_saved_row_reload(self, deck_id: str):
        """Slot for a saved row's reload button: re-runs the
        price/availability check against the current collection, reusing
        the deck's already-cached card list (no Moxfield re-fetch) —
        just picks up changes made to the collection since it was saved."""
        entry = next((e for e in saved_availability_decks.get_saved() if e["deck_id"] == deck_id), None)
        if entry is None:
            return
        run_in_background(
            lambda: self._recheck_saved_deck(deck_id, entry["name"], entry["url"]),
            self._bg_tasks,
            on_finished=self._on_saved_reload_finished,
            on_failed=self._on_saved_reload_failed,
        )

    def _recheck_saved_deck(self, deck_id: str, name: str, url: str):
        """Background-task body: re-checks a saved deck against the current
        collection, from its cached copy (fetched if the cache was cleared).
        Returns (deck_id, name, url, summary) for _on_saved_reload_finished."""
        deck, results = availability.check_deck(self.app, deck_id, refetch=False)
        return deck_id, deck.name or name, url, availability.summarize(results)

    def _on_saved_reload_finished(self, result):
        """Background-task callback for a successful reload: persists the
        refreshed summary and re-renders the saved rows."""
        deck_id, name, url, summary = result
        saved_availability_decks.save_deck(deck_id, name, url, summary)
        self._refresh_saved_row()

    def _on_saved_reload_failed(self, message: str):
        """Background-task callback for a failed reload: surfaces the
        error in the status line and re-enables the row's reload button
        (via a full refresh)."""
        self._status_label.setText(f"Couldn't refresh that deck: {message}")
        self._refresh_saved_row()

    def _on_new_check_clicked(self):
        """Slot for the Back button: clears the currently-displayed deck
        and returns to the blank check screen (URL box + saved-deck
        rows)."""
        self._last_results = None
        self._last_deck_name = None
        self._last_commander_names = set()
        self._last_deck_id = None
        self._last_url = ""
        self._url_input.clear()
        self._status_label.clear()
        self._set_viewing_deck(False)
        rebuild_card_sections(
            self._sections_layout, [], set(),
            caption_fn=self._caption_with_cost,
            on_click=self.card_clicked.emit,
            color_fn=lambda card: STATUS_COLORS[card.status],
            sort_fn=self._sorted_cards,
        )
        self._refresh_saved_row()

    def _apply_filter(self):
        """Narrows self._last_results to the currently-active legend
        statuses and re-renders. Called after a check completes or
        whenever a legend chip / sort mode changes."""
        filtered = [r for r in self._last_results if r.status in self._active_statuses]
        self._render_results(self._last_deck_name, self._last_commander_names, filtered)

    def _render_results(self, deck_name: str, commander_names: set, results: list[dict]):
        """Updates the summary line and rebuilds the type-grouped card
        grid from `results` (already filtered by _apply_filter to the
        active legend statuses). deck_name/commander_names come from the
        last check; the summary counts always use self._last_results
        (unfiltered) — see the comment below."""
        # Counts/cost always reflect the full check, not just what's shown
        # after filtering — "how much would it cost to finish this deck"
        # shouldn't change just because you hid the free cards.
        stats = availability.summarize(self._last_results or [])
        self._top_bar.set_title(html.escape(deck_name or ""))
        self._cost_label.setText(f"{euro(stats['missing_cost'])} "
                                 f"<span style='color:{theme.MUTED}; font-size:13px; font-weight:normal'>"
                                 f"to buy the missing cards</span>")
        self._counts_label.setText("&nbsp;&nbsp;&nbsp;".join(
            f"<span style='color:{STATUS_COLORS[status].name()}'>●</span> {stats[key]} {STATUS_LABELS[status].lower()}"
            for key, status in (("free", availability.FREE), ("used", availability.USED),
                                ("unowned", availability.UNOWNED))))
        # the preview starts on the commander (else the first card), until a card is hovered
        first = next((r for r in results if r.name in commander_names), results[0] if results else None)
        if first is not None:
            self._show_card(first)

        rebuild_card_sections(
            self._sections_layout,
            results,
            commander_names,
            caption_fn=self._caption_with_cost,
            on_click=self.card_clicked.emit,
            color_fn=lambda card: STATUS_COLORS[card.status],
            sort_fn=self._sorted_cards,
            on_hover=self._show_card,
        )

    def _show_card(self, card):
        """The preview: `card` (a CheckedCard), large, and under it how it
        stands — owned / used by your other decks / missing and what
        buying those costs."""
        self._preview.show_card(card)
        color = STATUS_COLORS[card.status].name()
        lines = [f"<b>{html.escape(card.name)}</b>",
                 f"<span style='color:{color}'>● {STATUS_LABELS[card.status]}</span>",
                 f"<span style='color:{theme.MUTED}'>Needs {card.quantity} · you own {card.owned}"
                 + (f" · {card.used} in other decks" if card.used else "") + "</span>"]
        if card.missing:
            lines.append(f"<span style='color:{theme.MUTED}'>Missing {card.missing} ≈ {euro(card.missing_cost)}"
                         + (f" (cheapest: {html.escape(card.cheapest_set.upper())})" if card.cheapest_set else "")
                         + "</span>")
        self._card_info.setText("<br>".join(lines))

    @staticmethod
    def _caption_with_cost(card: dict) -> str:
        """Tile caption: quantity_caption() plus a "(€X.XX)" suffix when
        this card has a nonzero missing_cost (i.e. some/all copies still
        need buying)."""
        caption = quantity_caption(card)
        if card.missing_cost > 0:
            caption += f" ({euro(card.missing_cost)})"
        return caption

    def _sorted_cards(self, cards: list[dict]) -> list[dict]:
        """Orders one section's cards per the current Sort menu choice:
        by missing_cost (high-low or low-high) or alphabetically by name."""
        if self._sort_mode == SORT_PRICE_DESC:
            return sorted(cards, key=lambda c: c.missing_cost, reverse=True)
        if self._sort_mode == SORT_PRICE_ASC:
            return sorted(cards, key=lambda c: c.missing_cost)
        return sorted(cards, key=lambda c: c.name.lower())

