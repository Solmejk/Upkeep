"""TagManagerPanel: every tag you've made (Settings → Tagger → All tags),
as a tree by parent tag, with how many cards have each. Click a tag to
choose its parent ("Saboteur" under "Card advantage") and write a short
description, shown when you hover the tag in the tag window. New tags
can be made here too, e.g. a parent that's only a heading. Every change
is saved right away (models.card_tags).
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from models import card_tags
from ui import theme

_TAG_ROLE = Qt.UserRole


class TagManagerPanel(QWidget):
    def __init__(self):
        super().__init__()
        self._selected = ""  # the tag being edited

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        note = QLabel("Tags belong to the card name. Click a tag to give it a parent tag and a short "
                      "description — the description shows when you hover the tag in the tag window, "
                      "and the tag window can show just the tags under one parent.")
        note.setObjectName("settingsDescription")
        note.setWordWrap(True)
        layout.addWidget(note)

        new_row = QHBoxLayout()
        self._new_input = QLineEdit()
        self._new_input.setPlaceholderText("New tag, e.g. a parent like Card advantage — Enter to add")
        self._new_input.returnPressed.connect(self._create)
        new_row.addWidget(self._new_input, 1)
        new_btn = QPushButton("Add tag")
        new_btn.clicked.connect(self._create)
        new_row.addWidget(new_btn)
        layout.addLayout(new_row)

        self._tree = QTreeWidget()
        self._tree.setColumnCount(3)
        self._tree.setHeaderLabels(["Tag", "Cards", "Description"])
        self._tree.setColumnWidth(0, 260)
        self._tree.setColumnWidth(1, 60)
        self._tree.itemSelectionChanged.connect(self._selection_changed)
        layout.addWidget(self._tree, 1)

        self._editor = QWidget()
        form = QFormLayout(self._editor)
        form.setContentsMargins(0, 4, 0, 0)
        self._editor_title = QLabel()
        self._editor_title.setObjectName("settingsSectionTitle")
        form.addRow(self._editor_title)
        self._parent = QComboBox()
        self._parent.activated.connect(self._parent_chosen)
        form.addRow("Parent", self._parent)
        self._description = QLineEdit()
        self._description.setMaxLength(card_tags.MAX_DESCRIPTION_LENGTH)
        self._description.setPlaceholderText("Short description, shown when you hover the tag")
        self._description.editingFinished.connect(self._save_description)
        form.addRow("Description", self._description)
        self._error = QLabel()
        self._error.setStyleSheet(f"color: {theme.LOSS};")
        self._error.hide()
        form.addRow(self._error)
        layout.addWidget(self._editor)

        self._empty = QLabel("No tags yet — tag cards from the card popout or the Tagger, or add one above.")
        self._empty.setStyleSheet(f"color: {theme.MUTED};")
        layout.addWidget(self._empty)

        self.reload()

    def showEvent(self, event):
        super().showEvent(event)
        self.reload()  # tags may have been added in the tag window meanwhile

    # ---------------------------------------------------------------- view
    def reload(self):
        """Rebuilds the tree (keeping the selected tag selected)."""
        counts = card_tags.known_tags()
        keep = self._selected
        self._tree.blockSignals(True)
        self._tree.clear()

        def add(parent_item, parent_tag):
            for tag in card_tags.children_of(parent_tag):
                item = QTreeWidgetItem([tag, str(counts.get(tag, 0)), card_tags.description_of(tag)])
                item.setData(0, _TAG_ROLE, tag)
                item.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
                item.setToolTip(2, card_tags.description_of(tag))
                (parent_item.addChild if parent_item else self._tree.addTopLevelItem)(item)
                add(item, tag)
                if tag.lower() == keep.lower():
                    self._tree.setCurrentItem(item)

        add(None, "")
        self._tree.expandAll()
        self._tree.blockSignals(False)
        self._empty.setVisible(not counts)
        self._tree.setVisible(bool(counts))
        self._selection_changed()

    def _selection_changed(self):
        item = self._tree.currentItem()
        self._selected = item.data(0, _TAG_ROLE) if item and item.isSelected() else ""
        self._editor.setVisible(bool(self._selected))
        self._error.hide()
        if not self._selected:
            return
        tag = self._selected
        self._editor_title.setText(tag)
        # its parent can be any tag except itself and the tags under it
        blocked = {t.lower() for t in [tag, *card_tags.descendants(tag)]}
        self._parent.clear()
        self._parent.addItem("No parent", "")
        for other in sorted(card_tags.known_tags(), key=str.lower):
            if other.lower() not in blocked:
                self._parent.addItem(" › ".join(card_tags.lineage(other)), other)
        self._parent.setCurrentIndex(max(self._parent.findData(card_tags.parent_of(tag)), 0))
        self._description.setText(card_tags.description_of(tag))

    # ------------------------------------------------------------ actions
    def _create(self):
        try:
            tag = card_tags.create(self._new_input.text())
        except ValueError:
            return
        self._new_input.clear()
        self._selected = tag
        self.reload()

    def _parent_chosen(self):
        if not self._selected:
            return
        try:
            card_tags.set_parent(self._selected, self._parent.currentData() or "")
        except ValueError as e:
            self._error.setText(str(e))
            self._error.show()
            return
        self.reload()

    def _save_description(self):
        if not self._selected or self._description.text() == card_tags.description_of(self._selected):
            return
        card_tags.set_description(self._selected, self._description.text())
        item = self._tree.currentItem()
        if item is not None:
            text = card_tags.description_of(self._selected)
            item.setText(2, text)
            item.setToolTip(2, text)
