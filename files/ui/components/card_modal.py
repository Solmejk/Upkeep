"""CardModal: the card popout — one for the whole app (MainWindow.card_modal),
the same wherever a card is clicked. Give it the clicked Copies (models.card)
and it shows the card big, with everything the app knows about it:

    the card's name, set, collector number and price; the copies' language(s)
    TAGS            your tags on the card (and the tag button to edit them)
    PRICE_HISTORY   this printing's price over time (models.price_history)
    OWNED           every printing of the card you own, how many of each
    USED_IN         your active decks that use the card — and how many of
                    those are these very copies (availability.decks_using)
    MADE_BY         for a deck's token: the deck cards that make it

A section only shows when it has something to show. A screen that has no
use for one switches it off: show_card(copies, hide={USED_IN}) (the deck
page — every card there is in a deck).

show_card(copies, on_next=...) adds a "Next card" button next to Close,
for going through cards one by one (Settings → Tagger) — and opens the
tag editor for each card straight away.

The tag editor is a window beside the popout (not blocking it): it closes
when the popout shows another card or closes.
"""

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QScrollArea, QToolButton

from logic import availability
from core.image_cache import get_back_image_path, get_image_path
from core.languages import DEFAULT_LANGUAGE, language_name
from models.card import ETCHED, FOIL, Copies, as_copies
from ui.components.image_tile import round_pixmap
from ui.components.overlay_modal import OverlayModal
from ui.components.line_chart import LineChart
from models import card_tags, price_history, token_printings
from core.paths import ASSETS_DIR
from core.text_format import euro
from ui.icon_utils import tinted_icon
from ui import theme
from models.deck import DeckToken


CARD_IMG_WIDTH = 360
CARD_IMG_HEIGHT = 504  # 5:7 ratio, scaled up
CARD_IMG_RADIUS = 18
FLIP_BUTTON_SIZE = 34
FLIP_BUTTON_STYLE = f"""
QToolButton {{
    background-color: rgba(26, 26, 26, 200);
    border: 1px solid rgba(232, 232, 232, 70);
    border-radius: 17px;
    padding: 0;
}}
QToolButton:hover {{
    background-color: rgba(26, 26, 26, 240);
    border: 1px solid {theme.PRIMARY};
}}
"""

# Width stays constant; height fits each card's content exactly (never
# below the min, so short cards don't look cramped). The only limit is the
# window: the popout keeps WINDOW_MARGIN free above and below, and only if
# the window is too short for the content does it scroll, as one unit.
MODAL_CONTENT_WIDTH = CARD_IMG_WIDTH + 60
MODAL_MIN_HEIGHT = 650
WINDOW_MARGIN = 20

# The popout's sections a screen can switch off — see show_card's hide.
TAGS = "tags"
PRICE_HISTORY = "price_history"
OWNED = "owned"
USED_IN = "used_in"
MADE_BY = "made_by"


class CardModal(OverlayModal):
    """Popout showing one card at large size. Call show_card(copies) to
    populate and display it. See OverlayModal for dismissal/resize
    behavior (outside-click, Esc, close button)."""

    token_printing_changed = Signal()  # a token's default printing was set / removed
    tags_changed = Signal()  # the shown card's tags were edited (already saved)

    def __init__(self, app, parent=None):
        """Builds the (initially empty/hidden) popout chrome — image slot,
        name/meta labels, a scrollable owned/used-in info area, and a
        Close button. Content is filled in later by show_card(). app: the
        MTGApp — the collection and decks the sections are read from."""
        super().__init__(parent)
        self._app = app

        content = QWidget()
        content.setObjectName("cardModalContent")
        content.setFixedWidth(MODAL_CONTENT_WIDTH)
        content.setFixedHeight(MODAL_MIN_HEIGHT)

        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(30, 30, 30, 16)
        content_layout.setSpacing(12)

        # Everything above Close scrolls together as one unit — image, name,
        # meta, owned, used-in — with static spacing between them. Only
        # kicks in if a card has enough owned-printings/used-in text to not
        # fit the fixed popout height.
        self._scroll = QScrollArea()
        self._scroll.setObjectName("cardModalScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # QSS on the QScrollArea itself doesn't reach its viewport (a
        # separate internal widget) — without this the viewport falls back
        # to the app-wide background color, visibly darker than the card.
        self._scroll.viewport().setStyleSheet("background: transparent;")

        self._inner = QWidget()
        self._inner.setStyleSheet("background: transparent;")
        inner_layout = QVBoxLayout(self._inner)
        inner_layout.setContentsMargins(0, 0, 0, 0)
        inner_layout.setSpacing(16)

        self._image_label = QLabel()
        self._image_label.setFixedSize(CARD_IMG_WIDTH, CARD_IMG_HEIGHT)
        self._image_label.setAlignment(Qt.AlignCenter)
        inner_layout.addWidget(self._image_label, alignment=Qt.AlignCenter)

        # Flip: a small round button in the image's top-right corner
        self._flip_btn = QToolButton(self._image_label)
        self._flip_btn.setObjectName("flipCardButton")
        self._flip_btn.setIcon(tinted_icon(ASSETS_DIR / "arrow.png", theme.TEXT, size=18))
        self._flip_btn.setIconSize(QSize(18, 18))
        self._flip_btn.setFixedSize(FLIP_BUTTON_SIZE, FLIP_BUTTON_SIZE)
        self._flip_btn.setCursor(Qt.PointingHandCursor)
        self._flip_btn.setToolTip("Flip to see the back")
        self._flip_btn.move(CARD_IMG_WIDTH - FLIP_BUTTON_SIZE - 10, 10)
        self._flip_btn.clicked.connect(self._flip)
        # Its own style: the inner panel's selector-less "background:
        # transparent" would otherwise cascade onto it and drop the dark
        # circle (an ancestor's widget style beats the app stylesheet).
        self._flip_btn.setStyleSheet(FLIP_BUTTON_STYLE)

        # Tags: the same round button, under Flip — your own tags on the card
        self._tag_btn = QToolButton(self._image_label)
        self._tag_btn.setObjectName("tagCardButton")
        self._tag_btn.setIconSize(QSize(18, 18))
        self._tag_btn.setFixedSize(FLIP_BUTTON_SIZE, FLIP_BUTTON_SIZE)
        self._tag_btn.setCursor(Qt.PointingHandCursor)
        self._tag_btn.move(CARD_IMG_WIDTH - FLIP_BUTTON_SIZE - 10, 10 + FLIP_BUTTON_SIZE + 8)
        self._tag_btn.clicked.connect(self._edit_tags)
        self._tag_btn.setStyleSheet(FLIP_BUTTON_STYLE)
        self._tag_dialog = None  # the open tag editor, if any
        self._tag_dialog_pos = None  # where the last one was (while the popout stays open)
        self._copies: Copies | None = None
        self._hidden = set()  # sections switched off for the shown card
        self._flipped = False

        self._name_label = QLabel()
        self._name_label.setObjectName("cardModalName")
        self._name_label.setAlignment(Qt.AlignCenter)
        self._name_label.setWordWrap(True)
        inner_layout.addWidget(self._name_label)

        self._meta_label = QLabel()
        self._meta_label.setObjectName("cardModalMeta")
        self._meta_label.setAlignment(Qt.AlignCenter)
        inner_layout.addWidget(self._meta_label)

        self._language_label = QLabel()
        self._language_label.setObjectName("cardModalMeta")
        self._language_label.setAlignment(Qt.AlignCenter)
        inner_layout.addWidget(self._language_label)

        self._tags_label = QLabel()  # "Tags: ramp · cheap" — hidden without tags
        self._tags_label.setObjectName("cardModalMeta")
        self._tags_label.setAlignment(Qt.AlignCenter)
        self._tags_label.setWordWrap(True)
        inner_layout.addWidget(self._tags_label)

        # Price over time for this printing (+ finish) — collection cards
        # only (others have no history); see models.price_history
        self._price_chart = LineChart(
            title="Price history",
            empty_text="No price history yet — it starts with the next collection refresh.")
        self._price_chart.setFixedSize(CARD_IMG_WIDTH, 170)
        inner_layout.addWidget(self._price_chart, alignment=Qt.AlignCenter)

        # Deck tokens only: pick which printing to show for this token
        self._token_printing_btn = QPushButton("Set default printing…")
        self._token_printing_btn.setObjectName("backButton")  # yellow text, like Close
        self._token_printing_btn.setToolTip("Choose the art shown for this token in every deck")
        self._token_printing_btn.clicked.connect(self._choose_token_printing)
        inner_layout.addWidget(self._token_printing_btn, alignment=Qt.AlignCenter)

        self._owned_label = QLabel()
        self._owned_label.setObjectName("cardModalMeta")
        self._owned_label.setAlignment(Qt.AlignCenter)
        self._owned_label.setWordWrap(True)
        inner_layout.addWidget(self._owned_label)

        self._used_in_label = QLabel()
        self._used_in_label.setObjectName("cardModalMeta")
        self._used_in_label.setAlignment(Qt.AlignCenter)
        self._used_in_label.setWordWrap(True)
        inner_layout.addWidget(self._used_in_label)

        self._scroll.setWidget(self._inner)
        content_layout.addWidget(self._scroll, 1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self._close_btn = QPushButton("Close")
        self._close_btn.setObjectName("backButton")
        self._close_btn.clicked.connect(self._dismiss)
        buttons.addWidget(self._close_btn)
        self._next_btn = QPushButton("Next card")  # only with show_card's on_next
        self._next_btn.clicked.connect(lambda: self._on_next and self._on_next())
        self._next_btn.hide()
        self._on_next = None
        buttons.addWidget(self._next_btn)
        buttons.addStretch()
        content_layout.addLayout(buttons)

        self._init_overlay(content)

    def show_card(self, copies, hide=frozenset(), on_next=None):
        """Fills the popout for `copies` (Copies, or a dictionary Copies
        can read) and shows it. hide: sections (TAGS, PRICE_HISTORY, OWNED,
        USED_IN, MADE_BY) to leave out. on_next(): shows a "Next card"
        button that calls it, and opens the tag editor for the card."""
        self._close_tag_dialog()  # it belongs to the previous card
        copies = as_copies(copies)
        card = copies.printing
        self._copies, self._hidden = copies, set(hide)
        self._on_next = on_next
        self._next_btn.setVisible(on_next is not None)
        self._flipped = False
        self._flip_btn.setToolTip("Flip to see the back")
        self._set_image(self._front_path())  # always the front first

        self._name_label.setText(copies.name)
        self._meta_label.setText(f"{card.set_code.upper()} · #{card.cn} · {euro(copies.price() or 0)}")
        # the copies' language — as the collection records it; Moxfield
        # decks don't, so theirs are the confirmed ones (deck_languages)
        languages = copies.languages
        if len(languages) > 1:
            breakdown = ", ".join(f"{n}x {language_name(code)}" for code, n in languages.items())
            self._language_label.setText(f"Languages: {breakdown}")
        else:
            self._language_label.setText(f"Language: {language_name(copies.language)}")

        self._token_printing_btn.setVisible(isinstance(copies, DeckToken))
        self._show_tags()

        history = []
        if PRICE_HISTORY not in self._hidden and card.scryfall_id:
            history = price_history.series(card.scryfall_id, copies.is_foil)
        self._price_chart.set_points(history)
        self._price_chart.setVisible(bool(history))

        owned = [] if OWNED in self._hidden else availability.owned_printings(self._app.collection, copies.name)
        self._set_section(self._owned_label, [f"Owned {sum(p['quantity'] for p in owned)}"]
                          + [_owned_line(p) for p in owned] if owned else [])

        used = [] if USED_IN in self._hidden else availability.decks_using(self._app.decks, copies)
        made_by = copies.made_by if isinstance(copies, DeckToken) and MADE_BY not in self._hidden else []
        if used:
            self._set_section(self._used_in_label, ["Used in:"] + [_used_line(u) for u in used])
        else:  # a token isn't in any deck list — it's made by cards that are
            self._set_section(self._used_in_label, ["Made by:"] + made_by if made_by else [])

        self._show_overlay()  # covers the window first: its height is the limit
        self._resize_to_fit()
        self._scroll.verticalScrollBar().setValue(0)  # each card starts at the top
        if on_next is not None and TAGS not in self._hidden:
            self._edit_tags()  # going through cards to tag them

    @staticmethod
    def _set_section(label: QLabel, lines: list[str]):
        """Shows `lines` in `label`, or hides it when there are none."""
        label.setText("\n".join(lines))
        label.setVisible(bool(lines))

    def _front_path(self):
        card = self._copies.printing
        return get_image_path(card.image_url, card.image_cache_name)

    def _choose_token_printing(self):
        """Opens the printing picker for the shown token; after a change,
        shows the token again with its new printing and tells the deck
        screen to refresh."""
        from ui.components.token_printing_dialog import TokenPrintingDialog  # avoids an import cycle
        if TokenPrintingDialog(self.window(), self._copies).exec():
            self.show_card(token_printings.apply(self._copies), self._hidden, self._on_next)
            self.token_printing_changed.emit()

    def _show_tags(self):
        """The card's tags under its details, and the tag button lit
        (PRIMARY) when it has any."""
        tags = card_tags.tags_for(self._copies.name)
        self._tag_btn.setVisible(TAGS not in self._hidden)
        self._tags_label.setText("Tags: " + " · ".join(tags))
        self._tags_label.setVisible(bool(tags) and TAGS not in self._hidden)
        self._tag_btn.setIcon(tinted_icon(ASSETS_DIR / "tag.png", theme.PRIMARY if tags else theme.TEXT, size=18))
        self._tag_btn.setToolTip("Tags: " + ", ".join(tags) + " — click to edit" if tags else "Add tags")

    def _edit_tags(self):
        """Tag button: the tag editor for this card, beside the popout.
        Saved as you go; the popout stays usable (Next card, Flip)."""
        from ui.components.tag_dialog import TagDialog
        if self._copies is None:
            return
        self._close_tag_dialog()
        dialog = TagDialog(self.window(), self._copies.name)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.tags_changed.connect(self._on_tags_changed)
        dialog.finished.connect(lambda _result: self._forget_tag_dialog(dialog))
        if self._tag_dialog_pos is not None:
            dialog.move(self._tag_dialog_pos)  # where the last card's was (or where you dragged it)
        else:
            self._place_beside(dialog)
        self._tag_dialog = dialog
        dialog.show()
        dialog.activateWindow()  # ready to type a tag

    def _close_tag_dialog(self):
        # (getattr: OverlayModal hides itself while still being built, before there is one)
        dialog, self._tag_dialog = getattr(self, "_tag_dialog", None), None
        if dialog is not None:
            try:
                dialog.close()
            except RuntimeError:  # already deleted (the app is shutting down)
                pass

    def _forget_tag_dialog(self, dialog):
        """A tag editor closed (Close, Esc, or replaced by the next card's):
        the next one opens where it was."""
        self._tag_dialog_pos = dialog.pos()
        if self._tag_dialog is dialog:
            self._tag_dialog = None

    def hideEvent(self, event):
        """The popout closed: so does its tag editor, and the next popout
        places its editor beside itself again."""
        self._close_tag_dialog()
        self._tag_dialog_pos = None
        super().hideEvent(event)

    def _place_beside(self, dialog):
        """Moves `dialog` next to the popout — right of it, or left if the
        screen has no room there — level with its top, so the card stays
        readable. Left where Qt puts it if neither side fits."""
        self.layout().activate()  # the popout's new size/position for this card, not the last one's
        box = QRect(self._content.mapToGlobal(QPoint(0, 0)), self._content.size())  # on screen
        screen = (self.window().screen() or QGuiApplication.primaryScreen()).availableGeometry()
        frame = dialog.frameGeometry().size() - dialog.size()  # the title bar and borders
        width = dialog.width() + frame.width()
        gap = 16
        if box.right() + gap + width <= screen.right():
            x = box.right() + gap
        elif box.left() - gap - width >= screen.left():
            x = box.left() - gap - width
        else:
            return
        y = max(screen.top(), min(box.top(), screen.bottom() - dialog.height() - frame.height()))
        dialog.move(x, y)

    def _on_tags_changed(self):
        self._show_tags()
        self._resize_to_fit()  # the tags line may have appeared / wrapped
        self.tags_changed.emit()

    def _set_image(self, path):
        if not path:
            return
        pixmap = QPixmap(str(path)).scaled(
            CARD_IMG_WIDTH, CARD_IMG_HEIGHT, Qt.KeepAspectRatio, Qt.SmoothTransformation,
        )
        self._image_label.setPixmap(round_pixmap(pixmap, CARD_IMG_RADIUS))

    def _flip(self):
        """Flip button: front <-> back."""
        if self._copies is None:
            return
        self._flipped = not self._flipped
        self._flip_btn.setToolTip("Flip to see the front" if self._flipped else "Flip to see the back")
        self._set_image(get_back_image_path(self._copies.printing) if self._flipped else self._front_path())

    def resizeEvent(self, event):
        """The window was resized while shown: refit to the new height."""
        super().resizeEvent(event)
        if self.isVisible() and self._copies is not None:
            self._resize_to_fit()

    def _resize_to_fit(self):
        """Sets the popout's height to fit this card's whole content (at
        least MODAL_MIN_HEIGHT), as long as the window has room for it;
        only a too-short window makes the content scroll."""
        content_layout = self._content.layout()
        margins = content_layout.contentsMargins()
        chrome = (
            margins.top() + margins.bottom()
            + content_layout.spacing()
            + self._close_btn.sizeHint().height()
        )
        # measured at the real width, so wrapped text counts all its lines
        inner_width = MODAL_CONTENT_WIDTH - margins.left() - margins.right()
        inner_layout = self._inner.layout()
        inner_layout.activate()
        needed = (inner_layout.totalHeightForWidth(inner_width) if inner_layout.hasHeightForWidth()
                  else inner_layout.totalSizeHint().height())
        desired = max(MODAL_MIN_HEIGHT, needed + chrome)
        if self.parent() is not None:
            desired = min(desired, self.parent().height() - 2 * WINDOW_MARGIN)
        self._content.setFixedHeight(desired)


def _used_line(use: dict) -> str:
    """One "Used in" line (see availability.decks_using): the deck and how
    many of these copies it uses — by language when not English — then
    any copies of another version: "Deck (1x)", "Deck (1x Japanese)",
    "Deck (2x, other version)", "Deck (1x, +1x other version)"."""
    parts = [f"{n}x" if language == DEFAULT_LANGUAGE else f"{n}x {language_name(language)}"
             for language, n in use["this"].items()]
    if use["other"]:
        parts.append(f"{'+' if parts else ''}{use['other']}x other version")
    return f"{use['deck_name']} ({', '.join(parts)})"


_FINISH_MARKS = {FOIL: "F", ETCHED: "E"}  # non-foil has no mark


def _owned_line(printing: dict) -> str:
    """One "Owned" line: "2x CMM #1", with the collector number so
    printings from the same set can be told apart, F for foil / E for
    etched ("1x CMM #1 F"), and the language for non-English copies
    ("1x CMM #1 F · Japanese")."""
    line = f"{printing['quantity']}x {printing['set'].upper()}"
    if printing.get("cn"):
        line += f" #{printing['cn']}"
    finish = _FINISH_MARKS.get(printing.get("finish"))
    if finish:
        line += f" {finish}"
    language = printing.get("language", DEFAULT_LANGUAGE)
    if language != DEFAULT_LANGUAGE:
        line += f" · {language_name(language)}"
    return line
