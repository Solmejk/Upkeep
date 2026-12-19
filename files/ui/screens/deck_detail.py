"""DeckDetailScreen: full-page view of a single deck, opened from
DecksScreen.

    Top bar     ← Back, the deck's name (+ Game Tracker Elo), the language
                check | Active switch, Sort (how the cards are grouped:
                type / mana value / color / tag / mana sources), search.
    Left panel  the hovered card, large (CardPreview), with the deck's
                charts under it — clicking a mana curve bar jumps to those
                cards, clicking mana production puts the mana sources on top —
                and its Game Tracker Elo graph (with games) at the bottom.
    Middle      the cards in sections (ui.components.card_section).
    Bottom bar  the deck's value | how many cards of each type.
"""

import html

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
)

from logic import availability
from logic import deck_stats
from core.text_format import euro, plural, search_results
from models import deck_languages
from models import deck_state
from models import token_printings
from ui.components.card_preview import CardPreview
from ui.components.page_bar import BottomBar, TopBar
from ui.components.card_section import GROUPINGS, build_card_grid_section, rebuild_card_sections, quantity_caption, type_counts
from ui.components.dropdown_button import build_sort_button, build_toggles_button, set_sort_mode, set_toggles
from ui.components.deck_stats_row import DeckStatsRow
from ui.components.deck_elo_block import DeckEloBlock
from ui import theme
from ui.theme import elo_color
from ui.components.language_check_dialog import LanguageCheckDialog
from ui.components.search_box import SearchBox
from ui.components.toggle_switch import ToggleSwitch
from models.card import as_copies

FOLLOW_MS = 1500  # how long a chart click's section is kept on top while the page settles

class DeckDetailScreen(QWidget):
    """Detail view for a single deck. Call show_deck(deck) to swap
    content — the same instance is reused for whichever deck was clicked
    in DecksScreen (see MainWindow._open_deck_detail)."""

    back_requested = Signal()  # emitted when the Back button is clicked
    card_clicked = Signal(object)  # emitted with a card dict when a tile is clicked
    tracker_deck_clicked = Signal(object)  # the Elo block was clicked — the deck's Game Tracker popout
    shared_settings_changed = Signal()  # active / its phone counters changed: what your phones see of it

    def __init__(self, app=None):
        """Builds the (initially empty) screen chrome — back button,
        name/value header, active/archived toggle, and the scrollable
        section container. Populated later by show_deck(). app: the
        MTGApp, for checking deck cards against the collection."""
        super().__init__()
        self.app = app
        self.deck = None
        self._search_predicate = None  # card filter from the search box, or None
        self._group_by = "type"  # how the cards are split into sections (GROUPINGS) — kept from deck to deck
        self._sections = {}  # {section name: widget} on screen (rebuild_sections)
        self._scroll_target = None  # the section _scroll_to keeps at the top, while the page settles

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        # Top bar: ← Back, the deck's name (+ Elo), language check |
        # Active, Sort, search. Always on screen, above the scrolling page.
        self._top_bar = TopBar(on_back=self.back_requested.emit)
        self.active_label = self._top_bar.add(QLabel("Active"))
        self.active_label.setObjectName("activeLabel")
        self.active_toggle = self._top_bar.add(ToggleSwitch())
        self.active_toggle.toggled.connect(self._toggle_active)
        self._sort_btn = self._top_bar.add(build_sort_button(GROUPINGS, self._group_by, self._on_group_by_changed))
        # The counters the phone's life tracker shows for this deck, even
        # where they're switched off (e.g. experience for an experience deck)
        self._counters_btn = self._top_bar.add(build_toggles_button(
            "Counters on the phone", "heart.png",
            {key: (label, False) for key, label in deck_state.TRACKER_COUNTERS.items()},
            self._on_counter_toggled, title="Shown on the phone for this deck"))
        # Card search within this deck (Scryfall syntax)
        self._search = self._top_bar.add(
            SearchBox("Search this deck… e.g. t:creature mv<=2", context_fn=self._search_context))
        self._search.search_changed.connect(self._on_search_changed)
        # Moxfield decks: cards whose printing is owned in another / several
        # languages — click to confirm which copies the deck uses (after the name)
        self._language_btn = self._top_bar.add_left(QPushButton())
        self._language_btn.setObjectName("languageWarning")
        self._language_btn.setCursor(Qt.PointingHandCursor)
        self._language_btn.clicked.connect(self._open_language_check)
        outer.addWidget(self._top_bar)

        # Scrollable card sections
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
        bar = scroll.verticalScrollBar()
        bar.rangeChanged.connect(self._follow)  # the sections grew: keep _scroll_to's section on top
        bar.actionTriggered.connect(self._stop_following)  # you scrolled (wheel, drag, keys)

        # Middle: the hovered card, large, on the left | the cards
        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(0)
        self._preview = CardPreview()
        # under the card: color balance, mana production, mana curve
        self._stats_row = self._preview.add_below(DeckStatsRow(show_average=True, vertical=True))
        # a curve bar: its cards; mana production: the deck's mana sources, on top
        self._stats_row.mana_value_clicked.connect(self._show_mana_value)
        self._stats_row.mana_production_clicked.connect(self._show_mana_sources)
        # at the bottom: the Game Tracker Elo graph (hidden without games)
        self._elo_block = self._preview.add_below(DeckEloBlock())
        self._elo_block.clicked.connect(self.tracker_deck_clicked.emit)
        middle.addWidget(self._preview)
        middle.addWidget(scroll, 1)
        outer.addLayout(middle, 1)

        # Bottom bar: the deck's value | its card types. Always on screen,
        # below the scrolling page.
        bottom = BottomBar()
        self.value_label = bottom.add_left(QLabel())
        self.value_label.setObjectName("deckDetailValue")
        self._type_summary = bottom.add(QLabel())
        self._type_summary.setObjectName("settingsLabel")
        outer.addWidget(bottom)

    def show_deck(self, deck):
        """Swaps the screen to show `deck`: updates the header/toggle and
        rebuilds the card grid. `deck` is a models.deck.Deck with its
        contents already loaded (callers load it first if needed)."""
        self.deck = deck
        self._search.clear()
        self._search_predicate = None
        self._scroll.verticalScrollBar().setValue(0)  # a new deck starts at the top
        self.value_label.setText(euro(deck.value))
        commander_names = {c.name for c in deck.commanders}
        self._stats_row.set_cards(deck.cards, deck_stats.commander_identity(deck.cards, commander_names))
        tracker_stats = self._elo_block.show_deck(self.app, deck)
        # the title: "Deck name  1522 Elo" (just the name without recorded games)
        if tracker_stats is None:
            self._top_bar.set_title(html.escape(deck.name))
        else:
            self._top_bar.set_title(
                f"{html.escape(deck.name)}&nbsp;&nbsp;"
                f"<span style='color:{elo_color(tracker_stats.elo)}'>{tracker_stats.elo:.0f}</span>"
                f"<span style='color:{theme.MUTED}; font-size:14px; font-weight:normal'> Elo</span>")
        self._display_cards = deck_languages.cards_by_language(self.deck)
        # the preview starts on the commander (else the first card), until a card is hovered
        first = next((c for c in self._display_cards if as_copies(c).name in commander_names),
                     self._display_cards[0] if self._display_cards else None)
        if first is not None:
            self._preview.show_card(first)
        # the whole deck's card types, as its sections count them (not the search's)
        counts = type_counts(self._display_cards, commander_names)
        self._type_summary.setText("  ·  ".join(f"{name} {n}" for name, n in counts.items())
                                   + f"  ·  {plural(sum(counts.values()), 'card')}")
        self._refresh_language_warning()
        self._refresh_active_button()
        set_toggles(self._counters_btn, deck_state.counters(deck.deck_id))
        self._counters_btn.setVisible(bool(deck.deck_id))  # (the phone gets decks by their id)
        self.rebuild_sections()

    def _search_context(self) -> dict:
        """card_search context: is:unique — the collection holds exactly
        one copy of the card (is:used isn't meaningful here: every card in
        a deck is in a deck)."""
        if not self.app:
            return {}
        return availability.search_context(self.app)

    def _language_conflicts(self) -> list:
        if not self.deck or not self.app:
            return []
        return deck_languages.conflicts(self.deck, self.app.collection.cards)

    def _refresh_language_warning(self):
        """Shows "⚠ N cards need a language check" while any card's
        language is unconfirmed; once all are, a quiet "Card languages
        confirmed" (still clickable, to change answers); hidden if the
        deck has no such cards."""
        conflicts = self._language_conflicts()
        unconfirmed = sum(1 for c in conflicts if c["answer"] is None)
        if not conflicts:
            self._language_btn.hide()
            return
        if unconfirmed:
            self._language_btn.setText(
                f"⚠  {plural(unconfirmed, 'card')} need{'s' if unconfirmed == 1 else ''} a language check"
            )
            self._language_btn.setProperty("confirmed", False)
        else:
            self._language_btn.setText("✓  Card languages confirmed")
            self._language_btn.setProperty("confirmed", True)
        self._language_btn.style().unpolish(self._language_btn)  # re-apply [confirmed] style
        self._language_btn.style().polish(self._language_btn)
        self._language_btn.show()

    def _open_language_check(self):
        """Warning click: asks which language of copy the deck uses for
        each conflicting card, and stores the answers."""
        conflicts = self._language_conflicts()
        if not conflicts:
            return
        dialog = LanguageCheckDialog(self, self.deck.name, conflicts)
        if dialog.exec() != LanguageCheckDialog.Accepted:
            return
        deck_languages.save_answers(self.deck.deck_id, dialog.answers())
        self._refresh_language_warning()
        self._display_cards = deck_languages.cards_by_language(self.deck)
        self.rebuild_sections()  # tiles/popups/search use the new languages


    def _refresh_active_button(self):
        """Syncs the active/archived toggle and label to self.deck's
        current state, without re-triggering _toggle_active (blocked
        signals) since this is a display update, not a user action."""
        self.active_toggle.blockSignals(True)
        self.active_toggle.setChecked(self.deck.active)
        self.active_toggle.blockSignals(False)
        self.active_label.setText("Active" if self.deck.active else "Archived")

    def _toggle_active(self, is_active: bool):
        """Slot for the active/archived toggle: persists the change on
        the deck (Deck.set_active writes it to deck_states.json) and
        updates the label. is_active: the toggle's new checked state."""
        if not self.deck:
            return
        self.deck.set_active(is_active)
        self.active_label.setText("Active" if is_active else "Archived")
        self.shared_settings_changed.emit()

    def _on_counter_toggled(self, key: str, on: bool):
        """A counter ticked / unticked for this deck: saved, and your
        phones hear of it (shared_settings_changed)."""
        if not self.deck:
            return
        chosen = set(deck_state.counters(self.deck.deck_id))
        chosen = chosen | {key} if on else chosen - {key}
        deck_state.set_counters(self.deck.deck_id, list(chosen))
        self.shared_settings_changed.emit()

    def _on_group_by_changed(self, group_by: str):
        """The Sort menu: split the cards by type / mana value / color / tag / mana sources."""
        self._group_by = group_by
        if self.deck:
            self.rebuild_sections()

    def _set_group_by(self, group_by: str):
        """Switches the grouping from elsewhere (a chart click), Sort menu included."""
        if group_by != self._group_by:
            set_sort_mode(self._sort_btn, group_by)
            self._on_group_by_changed(group_by)

    def _show_mana_value(self, value: int):
        """A mana curve bar was clicked: the cards grouped by mana value,
        scrolled to that bar's (the last bar: the first at or above it)."""
        self._set_group_by("mana_value")
        last = value == deck_stats.CURVE_MAX
        for name in self._sections:
            if name.startswith("Mana value "):
                mv = int(float(name.split()[-1]))  # as the curve counts it
                if mv == value or (last and mv >= value):
                    self._scroll_to(name)
                    return

    def _show_mana_sources(self):
        """Mana production was clicked: the Ramp and Land sections on top."""
        self._set_group_by("mana_sources")
        self._scroll_to(next((n for n in ("Ramp", "Land") if n in self._sections), None))

    def _scroll_to(self, name):
        """Scrolls the section called `name` to the top. Just rebuilt, the
        sections still grow for a moment as their tiles settle into rows,
        so it's kept there whenever the page's height changes (_follow) —
        until you scroll yourself, or after FOLLOW_MS."""
        self._scroll_target = self._sections.get(name)
        if self._scroll_target is not None:
            self._follow()
            QTimer.singleShot(FOLLOW_MS, self._stop_following)

    def _follow(self, *_):
        if self._scroll_target is not None:
            self._scroll.verticalScrollBar().setValue(self._scroll_target.y())

    def _stop_following(self, *_):
        self._scroll_target = None

    def _on_search_changed(self, predicate):
        """Slot for SearchBox.search_changed: re-filters the deck's cards
        (None shows them all)."""
        self._search_predicate = predicate
        if self.deck:
            self.rebuild_sections()

    def rebuild_sections(self):
        """Rebuilds the type-grouped card grid for the current deck —
        only cards matching the search, if there is one. Its commanders
        form their own bucket; the rest are grouped by type."""
        cards = self._display_cards
        if self._search_predicate is not None:
            cards = [c for c in cards if self._search_predicate(c)]
            self._search.set_result_text(search_results(len(cards), sum(c.quantity for c in cards)))
        commander_names = {c.name for c in self.deck.commanders}
        self._sections = rebuild_card_sections(  # {section name: widget}, for _scroll_to
            self._sections_layout,
            cards,
            commander_names,
            caption_fn=quantity_caption,
            on_click=self.card_clicked.emit,
            on_hover=self._preview.show_card,
            group_by=self._group_by,
            stacked=True,  # as in the collection: stacks (basic lands) and foils
        )
        # Tokens the deck makes (Moxfield decks), below the cards — hidden
        # while searching, since the search is over the deck's cards
        tokens = [token_printings.apply(t) for t in self.deck.tokens]  # your default printings
        if tokens and self._search_predicate is None:
            self._sections_layout.addWidget(build_card_grid_section(
                "Tokens", len(tokens), tokens, self.card_clicked.emit, on_hover=self._preview.show_card))
