"""TagDialog: edit one card's tags (models.card_tags), opened from the tag
button on the card popout. Shows the card's tags (click one to remove
it), a box to type a new one (it suggests tags you've used before), and
your other tags to add with a click (filterable by parent tag; hovering
a tag shows its parents and description). Every change is saved right away.
"""

from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QCompleter, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from models import card_tags
from core.text_format import plural
from ui import theme
from ui.flow_layout import FlowLayout
from ui.layout_utils import clear_layout

CHIP_STYLE = f"""
QPushButton {{
    background-color: {theme.SURFACE};
    color: {theme.TEXT};
    border: 1px solid #3a3a3a;
    border-radius: 12px;
    padding: 3px 10px;
}}
QPushButton:hover {{ border-color: {theme.ACCENT}; }}
"""
OWN_CHIP_STYLE = CHIP_STYLE.replace(f"color: {theme.TEXT};", f"color: {theme.ACCENT};").replace(
    "border: 1px solid #3a3a3a;", f"border: 1px solid {theme.ACCENT};")


class TagDialog(QDialog):
    tags_changed = Signal()  # a tag was added / removed (already saved)
    _last_filter = ""  # the parent filter, kept for the next card (Tagger)

    def __init__(self, parent, card_name: str):
        super().__init__(parent)
        self._name = card_name
        self.setWindowTitle(f"Tags · {card_name}")
        self.resize(460, 420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)

        title = QLabel(card_name)
        title.setObjectName("settingsSectionTitle")
        title.setWordWrap(True)
        layout.addWidget(title)
        note = QLabel("Tags belong to the card name, so every printing shares them. "
                      "Search with tag:name.")
        note.setObjectName("settingsDescription")
        note.setWordWrap(True)
        layout.addWidget(note)

        self._own_box = QWidget()
        self._own = FlowLayout(self._own_box, margin=0, spacing=6)
        layout.addWidget(self._own_box)

        row = QHBoxLayout()
        self._input = QLineEdit()
        self._input.setPlaceholderText("New tag — Enter to add")
        self._input.returnPressed.connect(self._add_typed)
        self._completer = QCompleter([], self)
        self._completer.setCaseSensitivity(Qt.CaseInsensitive)
        self._completer.setFilterMode(Qt.MatchContains)
        self._input.setCompleter(self._completer)
        row.addWidget(self._input, 1)
        add_btn = QPushButton("Add")
        add_btn.clicked.connect(self._add_typed)
        row.addWidget(add_btn)
        layout.addLayout(row)
        self._error = QLabel()
        self._error.setStyleSheet(f"color: {theme.LOSS};")
        self._error.hide()
        layout.addWidget(self._error)

        others_row = QHBoxLayout()
        self._others_title = QLabel("Your other tags — click to add")
        self._others_title.setObjectName("settingsDescription")
        others_row.addWidget(self._others_title, 1)
        self._filter = QComboBox()
        self._filter.setToolTip("Show only the tags under this parent tag")
        self._filter.currentIndexChanged.connect(self._filter_changed)
        others_row.addWidget(self._filter)
        layout.addLayout(others_row)
        others_box = QWidget()
        self._others = FlowLayout(others_box, margin=0, spacing=6)
        scroll = QScrollArea()
        scroll.setObjectName("decksScroll")  # transparent, borderless
        scroll.setWidgetResizable(True)
        scroll.setWidget(others_box)
        layout.addWidget(scroll, 1)

        close_row = QHBoxLayout()
        close_row.addStretch()
        close_btn = QPushButton("Close")
        close_btn.setObjectName("backButton")
        close_btn.setAutoDefault(False)  # Enter adds a tag, it doesn't close
        close_btn.clicked.connect(self.accept)
        close_row.addWidget(close_btn)
        layout.addLayout(close_row)

        self._reload()
        self._input.setFocus()

    # ------------------------------------------------------------ actions
    def _add_typed(self):
        text = self._input.text()
        if self._completer.popup().isVisible():
            return  # Enter picked a suggestion: it's in the box now, Enter again adds it
        if not text.strip():
            return
        try:
            for part in text.split(","):  # "ramp, cheap" adds both
                if part.strip():
                    card_tags.add(self._name, part)
        except ValueError as e:
            self._error.setText(str(e))
            self._error.show()
            return
        self._input.clear()
        self._changed()

    def _add(self, tag: str):
        card_tags.add(self._name, tag)
        self._changed()

    def _remove(self, tag: str):
        card_tags.remove(self._name, tag)
        self._changed()

    def _filter_changed(self):
        if self._filter.signalsBlocked():
            return
        TagDialog._last_filter = self._filter.currentData() or ""
        self._reload()

    def _changed(self):
        self._error.hide()
        self._reload()
        self.tags_changed.emit()

    # ---------------------------------------------------------------- view
    def _reload(self):
        own = card_tags.tags_for(self._name)
        everything = card_tags.known_tags()
        self._fill_filter()
        clear_layout(self._own)
        if own:
            for tag in own:
                chip = _chip(f"{tag}  ✕", _tooltip(tag, "Click to remove this tag"), OWN_CHIP_STYLE)
                chip.clicked.connect(lambda _=False, t=tag: self._remove(t))
                self._own.addWidget(chip)
        else:
            empty = QLabel("No tags on this card yet.")
            empty.setStyleSheet(f"color: {theme.MUTED};")
            self._own.addWidget(empty)

        own_lower = {t.lower() for t in own}
        clear_layout(self._others)
        others = [(t, n) for t, n in everything.items() if t.lower() not in own_lower]
        parent = self._filter.currentData() or ""
        if parent:
            under = {t.lower() for t in [parent, *card_tags.descendants(parent)]}
            shown = [(t, n) for t, n in others if t.lower() in under]
        else:
            shown = others
        for tag, count in shown:
            chip = _chip(f"{tag}  {count}", _tooltip(tag, f"Click to add (on {plural(count, 'card')})"), CHIP_STYLE)
            chip.clicked.connect(lambda _=False, t=tag: self._add(t))
            self._others.addWidget(chip)
        if parent and not shown:
            self._others_title.setText(f"No other tags under “{parent}”.")
        else:
            self._others_title.setText("Your other tags — click to add" if others
                                       else "Tags you add here are suggested for your other cards.")
        self._completer.model().setStringList([t for t, _ in others])  # QCompleter([]) has a QStringListModel


    def _fill_filter(self):
        """The parent filter: All tags + every tag that has children
        (hidden while there are none). Keeps the current choice."""
        wanted = (self._filter.currentData() if self._filter.count() else TagDialog._last_filter) or ""
        parents = card_tags.parents()
        self._filter.blockSignals(True)
        self._filter.clear()
        self._filter.addItem("All tags", "")
        for parent in parents:
            depth = len(card_tags.lineage(parent)) - 1
            self._filter.addItem("    " * depth + parent, parent)
        index = self._filter.findData(wanted)
        self._filter.setCurrentIndex(max(index, 0))
        self._filter.blockSignals(False)
        self._filter.setVisible(bool(parents))


def _tooltip(tag: str, action: str) -> str:
    """Hover text for a tag chip: its parents, its description, then what a
    click does."""
    lines = []
    chain = card_tags.lineage(tag)
    if len(chain) > 1:
        lines.append(escape(" › ".join(chain)))
    description = card_tags.description_of(tag)
    if description:
        lines.append(f"<b>{escape(description)}</b>")
    lines.append(f"<i>{escape(action)}</i>")
    return "<br>".join(lines)


def _chip(text: str, tooltip: str, style: str) -> QPushButton:
    chip = QPushButton(text)
    chip.setCursor(Qt.PointingHandCursor)
    chip.setToolTip(tooltip)
    chip.setAutoDefault(False)
    chip.setStyleSheet(style)
    return chip
