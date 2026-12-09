"""TagManagerPanel: every tag you've made (Settings → Tagger → All tags),
as a tree by parent tag, with how many cards have each. Drag a tag onto
another to put it under that one ("Saboteur" under "Card advantage"), or
onto the empty space below to give it no parent. Click a tag to rename it,
choose its parent and write a short description, shown when you hover the
tag in the tag window, give it a rule (a search: every card it finds in
your collection and decks gets the tag, see logic.tag_rules), or delete it
(every card loses it). New tags
can be made here too, e.g. a parent that's only a heading. Every change
is saved right away (models.card_tags).
"""

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from core.text_format import plural
from logic import card_search, tag_rules
from models import card_tags
from ui import theme

_TAG_ROLE = Qt.UserRole


class _TagTree(QTreeWidget):
    """The tag tree, with drag and drop: dropping a tag onto another puts it
    under that tag, between two tags puts it next to them (same parent),
    on the empty space gives it no parent. It only reports the move
    (moved); the panel saves it and rebuilds the tree."""

    moved = Signal(str, str)  # tag, new parent ("" = none)

    def __init__(self):
        super().__init__()
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setSelectionMode(QAbstractItemView.SingleSelection)

    def dropEvent(self, event):
        dragged = self.currentItem()
        event.ignore()  # Qt doesn't move the item: the panel rebuilds the tree
        if dragged is None:
            return
        target = self.itemAt(event.position().toPoint())
        position = self.dropIndicatorPosition()
        if target is None or position == QAbstractItemView.OnViewport:
            parent = ""
        elif position == QAbstractItemView.OnItem:
            parent = target.data(0, _TAG_ROLE)
        else:  # above / below: a sibling of the target
            parent = target.parent().data(0, _TAG_ROLE) if target.parent() else ""
        tag = dragged.data(0, _TAG_ROLE)
        QTimer.singleShot(0, lambda: self.moved.emit(tag, parent))  # after Qt's drag has ended


class TagManagerPanel(QWidget):
    def __init__(self, app=None):
        super().__init__()
        self.app = app
        self._selected = ""  # the tag being edited

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        note = QLabel("Tags belong to the card name. Drag a tag onto another to put it under that one "
                      "(drop it on the empty space to take it out). Click a tag to rename it, pick its "
                      "parent or write a short description — shown when you hover the tag in the tag "
                      "window. Searching tag: for a tag also finds the cards with the tags under it. "
                      "A rule tags every card it finds automatically, now and whenever your collection "
                      "or decks are loaded; take the tag off a card by hand and the rule leaves that "
                      "card alone.")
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

        self._tree = _TagTree()
        self._tree.moved.connect(self._moved)
        self._tree.setColumnCount(4)
        self._tree.setHeaderLabels(["Tag", "Cards", "Description", "Rule"])
        self._tree.setColumnWidth(0, 260)
        self._tree.setColumnWidth(1, 60)
        self._tree.setColumnWidth(2, 300)
        self._tree.itemSelectionChanged.connect(self._selection_changed)
        layout.addWidget(self._tree, 1)

        self._editor = QWidget()
        form = QFormLayout(self._editor)
        form.setContentsMargins(0, 4, 0, 0)
        self._name = QLineEdit()
        self._name.setPlaceholderText("Tag name — Enter to rename")
        self._name.editingFinished.connect(self._rename)
        form.addRow("Name", self._name)
        self._parent = QComboBox()
        self._parent.activated.connect(self._parent_chosen)
        form.addRow("Parent", self._parent)
        self._description = QLineEdit()
        self._description.setMaxLength(card_tags.MAX_DESCRIPTION_LENGTH)
        self._description.setPlaceholderText("Short description, shown when you hover the tag")
        self._description.editingFinished.connect(self._save_description)
        form.addRow("Description", self._description)
        rule_row = QHBoxLayout()
        self._rule = QLineEdit()
        self._rule.setPlaceholderText('A search, e.g. o:/whenever you cast or copy an instant or sorcery/')
        self._rule.setToolTip("Every card in your collection and decks this search finds gets the tag. "
                              "Same syntax as the search fields (Settings → Search syntax). "
                              "Empty it and press Enter to remove the rule.")
        self._rule.returnPressed.connect(self._save_rule)
        rule_row.addWidget(self._rule, 1)
        rule_btn = QPushButton("Apply rule")
        rule_btn.setAutoDefault(False)
        rule_btn.clicked.connect(self._save_rule)
        rule_row.addWidget(rule_btn)
        form.addRow("Rule", rule_row)
        self._rule_status = QLabel()
        self._rule_status.setStyleSheet(f"color: {theme.MUTED};")
        self._rule_status.hide()
        form.addRow(self._rule_status)
        delete_row = QHBoxLayout()
        delete_row.addStretch()
        delete_btn = QPushButton("Delete tag…")
        delete_btn.setObjectName("backButton")
        delete_btn.setAutoDefault(False)
        delete_btn.clicked.connect(self._delete)
        delete_row.addWidget(delete_btn)
        form.addRow(delete_row)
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
                rule = card_tags.rule_of(tag)
                item = QTreeWidgetItem([tag, str(counts.get(tag, 0)), card_tags.description_of(tag), rule])
                item.setToolTip(3, rule)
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
        self._rule_status.hide()
        if not self._selected:
            return
        tag = self._selected
        self._name.setText(tag)
        # its parent can be any tag except itself and the tags under it
        blocked = {t.lower() for t in [tag, *card_tags.descendants(tag)]}
        self._parent.clear()
        self._parent.addItem("No parent", "")
        for other in sorted(card_tags.known_tags(), key=str.lower):
            if other.lower() not in blocked:
                self._parent.addItem(" › ".join(card_tags.lineage(other)), other)
        self._parent.setCurrentIndex(max(self._parent.findData(card_tags.parent_of(tag)), 0))
        self._description.setText(card_tags.description_of(tag))
        self._rule.setText(card_tags.rule_of(tag))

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
        if self._selected:
            self._moved(self._selected, self._parent.currentData() or "")

    def _moved(self, tag: str, parent: str):
        if parent.lower() == card_tags.parent_of(tag).lower():
            return
        self._selected = tag
        try:
            card_tags.set_parent(tag, parent)
        except ValueError as e:
            self.reload()
            self._show_error(str(e))
            return
        self.reload()

    def _rename(self):
        new = self._name.text()
        if not self._selected or new.strip() == self._selected:
            return
        try:
            self._selected = card_tags.rename(self._selected, new)
        except ValueError as e:
            self._show_error(str(e))
            return
        self.reload()

    def _save_rule(self):
        tag = self._selected
        if not tag:
            return
        rule = self._rule.text().strip()
        if rule == card_tags.rule_of(tag) and not rule:
            return
        if rule:
            try:
                tag_rules.check(rule)
            except card_search.SearchError as e:
                self._show_error(f"That rule isn't a valid search: {e}")
                return
            before = card_tags.known_tags().get(tag, 0)
            card_tags.set_rule(tag, rule)
            added, removed = tag_rules.apply(self.app, [tag]).get(tag, (0, 0))
            status = f"The rule found {plural(added, 'new card')}"
            if removed:
                status += f" and took the tag off {plural(removed, 'card')} that no longer match"
            status += f" · “{tag}” is on {plural(card_tags.known_tags().get(tag, before), 'card')} now."
        else:
            before = card_tags.known_tags().get(tag, 0)
            card_tags.set_rule(tag, "")
            taken = before - card_tags.known_tags().get(tag, 0)
            status = f"Rule removed — the {plural(taken, 'card')} it had tagged lost the tag."
        self.reload()
        self._rule_status.setText(status)
        self._rule_status.show()

    def _delete(self):
        tag = self._selected
        if not tag:
            return
        count = card_tags.known_tags().get(tag, 0)
        children = card_tags.children_of(tag)
        text = f"Delete the tag “{tag}”? {plural(count, 'card')} will lose it."
        if children:
            parent = card_tags.parent_of(tag)
            text += (f" The tags under it ({', '.join(children)}) move up to "
                     + (f"“{parent}”." if parent else "the top."))
        if QMessageBox.question(self, "Delete tag", text) != QMessageBox.Yes:
            return
        card_tags.delete(tag)
        self._selected = ""
        self.reload()

    def _show_error(self, text: str):
        self._error.setText(text)
        self._error.show()

    def _save_description(self):
        if not self._selected or self._description.text() == card_tags.description_of(self._selected):
            return
        card_tags.set_description(self._selected, self._description.text())
        item = self._tree.currentItem()
        if item is not None:
            text = card_tags.description_of(self._selected)
            item.setText(2, text)
            item.setToolTip(2, text)
