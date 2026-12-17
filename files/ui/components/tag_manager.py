"""TagManagerPanel: every tag you've made (Settings → Tagger → All tags),
as a tree by parent tag (collapsed at first), with how many cards have
each, and at the top how many cards are tagged.

A tag can have several parents ("Saboteur" under both "Card advantage"
and "Combat"); it then shows under each. Drag a tag onto another to move
it there (from the parent it was dragged out from), hold Ctrl while
dropping to add that parent and keep the others, or drop it on the empty
space to take it out of the parent it was under.

Click a tag to rename it, edit its parents, write a short description
(shown when you hover the tag in the tag window), give it a rule (a
search: every card it finds in your collection and decks gets the tag,
see logic.tag_rules), or delete it (every card loses it). New tags can be
made here too, e.g. a parent that's only a heading. Every change is saved
right away (models.card_tags).
"""

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from core.text_format import number, plural
from logic import card_search, tag_rules
from models import card_tags
from ui import theme
from ui.components.tag_dialog import OWN_CHIP_STYLE
from ui.flow_layout import FlowLayout
from ui.layout_utils import clear_layout

_TAG_ROLE = Qt.UserRole


def _tree_parent(item) -> str:
    """The tag `item` sits under in the tree ("" = top level)."""
    return item.parent().data(0, _TAG_ROLE) if item is not None and item.parent() else ""


def _path(item) -> tuple:
    """Where `item` is in the tree: its tags from the top, lowercased —
    a tag with several parents is in the tree more than once."""
    path = []
    while item is not None:
        path.append(item.data(0, _TAG_ROLE).lower())
        item = item.parent()
    return tuple(reversed(path))


class _TagTree(QTreeWidget):
    """The tag tree, with drag and drop: dropping a tag onto another puts it
    under that tag, between two tags puts it next to them (under their
    parent), on the empty space takes it out. It moves the tag away from
    the parent it was dragged out from — with Ctrl held it adds the new
    parent and keeps the old one. It only reports the move (moved); the
    panel saves it and rebuilds the tree."""

    moved = Signal(str, str, str, bool)  # tag, from parent, to parent ("" = top), keep the old one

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
            new = ""
        elif position == QAbstractItemView.OnItem:
            new = target.data(0, _TAG_ROLE)
        else:  # above / below: a sibling of the target
            new = _tree_parent(target)
        tag, old = dragged.data(0, _TAG_ROLE), _tree_parent(dragged)
        keep = bool(event.modifiers() & Qt.ControlModifier)
        QTimer.singleShot(0, lambda: self.moved.emit(tag, old, new, keep))  # after Qt's drag has ended


class TagManagerPanel(QWidget):
    def __init__(self, app=None):
        super().__init__()
        self.app = app
        self._selected = ""  # the tag being edited
        self._selected_path = ()  # ... and where in the tree (it can be in several places)
        self._expanded: set[tuple] = set()  # the open branches, kept across rebuilds

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self._summary = QLabel()
        self._summary.setObjectName("settingsSectionTitle")
        layout.addWidget(self._summary)

        note = QLabel("Tags belong to the card name. Drag a tag onto another to move it under that one; "
                      "hold Ctrl as you drop to add it there and keep its other parents — a tag can have "
                      "several. Drop it on the empty space to take it out. Click a tag to rename it, edit "
                      "its parents, write a short description (shown when you hover the tag in the tag "
                      "window), give it a rule or delete it. Searching tag: for a tag also finds the cards "
                      "with the tags under it. A rule tags every card it finds automatically, now and "
                      "whenever your collection or decks are loaded; take the tag off a card by hand and "
                      "the rule leaves that card alone.")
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
        self._tree.itemExpanded.connect(lambda item: self._expanded.add(_path(item)))
        self._tree.itemCollapsed.connect(lambda item: self._expanded.discard(_path(item)))
        layout.addWidget(self._tree, 1)

        self._editor = QWidget()
        form = QFormLayout(self._editor)
        form.setContentsMargins(0, 4, 0, 0)
        self._name = QLineEdit()
        self._name.setPlaceholderText("Tag name — Enter to rename")
        self._name.editingFinished.connect(self._rename)
        form.addRow("Name", self._name)
        parents_row = QHBoxLayout()
        self._parents_box = QWidget()
        self._parents = FlowLayout(self._parents_box, margin=0, spacing=6)
        parents_row.addWidget(self._parents_box, 1)
        self._add_parent = QComboBox()
        self._add_parent.setToolTip("Put this tag under another one too")
        self._add_parent.activated.connect(self._parent_chosen)
        parents_row.addWidget(self._add_parent)
        form.addRow("Parents", parents_row)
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
        """Rebuilds the tree: collapsed, except the branches you opened and
        the way to the selected tag, which stays selected."""
        counts = card_tags.known_tags()
        keep, keep_path = self._selected, self._selected_path
        self._tree.blockSignals(True)
        self._tree.clear()
        selected = first = None

        def add(parent_item, parent_tag, path):
            nonlocal selected, first
            for tag in card_tags.children_of(parent_tag):
                if tag.lower() in path:
                    continue  # (a loop in a hand-edited file)
                rule = card_tags.rule_of(tag)
                item = QTreeWidgetItem([tag, str(counts.get(tag, 0)), card_tags.description_of(tag), rule])
                item.setData(0, _TAG_ROLE, tag)
                item.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
                item.setToolTip(2, card_tags.description_of(tag))
                item.setToolTip(3, rule)
                (parent_item.addChild if parent_item else self._tree.addTopLevelItem)(item)
                item_path = (*path, tag.lower())
                add(item, tag, item_path)
                if item_path in self._expanded:
                    item.setExpanded(True)
                if tag.lower() == keep.lower():
                    first = first or item
                    if item_path == keep_path:
                        selected = item

        add(None, "", ())
        selected = selected or first
        if selected is not None:
            self._tree.setCurrentItem(selected)
            up = selected.parent()
            while up is not None:  # show it
                up.setExpanded(True)
                self._expanded.add(_path(up))
                up = up.parent()
        self._tree.blockSignals(False)
        self._empty.setVisible(not counts)
        self._tree.setVisible(bool(counts))
        self._update_summary(counts)
        self._selection_changed()

    def _update_summary(self, counts):
        text = f"{plural(card_tags.tagged_card_count(), 'unique card')} tagged"
        if self.app is not None and self.app.is_logged_in:
            owned = {c.name for c in self.app.collection.cards if not c.printing.is_land}
            if owned:
                done = len(owned & card_tags.tagged_names())
                text += f" · {number(done)} of the {number(len(owned))} unique non-land cards in your collection"
        text += f" · {plural(len(counts), 'tag')}"
        self._summary.setText(text)

    def _selection_changed(self):
        item = self._tree.currentItem()
        selected = item is not None and item.isSelected()
        self._selected = item.data(0, _TAG_ROLE) if selected else ""
        self._selected_path = _path(item) if selected else ()
        self._editor.setVisible(bool(self._selected))
        self._error.hide()
        self._rule_status.hide()
        if not self._selected:
            return
        tag = self._selected
        self._name.setText(tag)
        self._fill_parents(tag)
        self._description.setText(card_tags.description_of(tag))
        self._rule.setText(card_tags.rule_of(tag))

    def _fill_parents(self, tag: str):
        """The tag's parents as chips (click one to take the tag out of it)
        and a list to add another — any tag but itself and those under it."""
        clear_layout(self._parents)
        current = card_tags.parents_of(tag)
        for parent in current:
            chip = QPushButton(f"{parent}  ✕")
            chip.setCursor(Qt.PointingHandCursor)
            chip.setToolTip(f"Take “{tag}” out of “{parent}”")
            chip.setAutoDefault(False)
            chip.setStyleSheet(OWN_CHIP_STYLE)
            chip.clicked.connect(lambda _=False, p=parent: self._remove_parent(p))
            self._parents.addWidget(chip)
        if not current:
            none = QLabel("None — it's at the top")
            none.setStyleSheet(f"color: {theme.MUTED};")
            self._parents.addWidget(none)
        blocked = {t.lower() for t in [tag, *card_tags.descendants(tag), *current]}
        self._add_parent.clear()
        self._add_parent.addItem("Add a parent…", "")
        for other in sorted(card_tags.known_tags(), key=str.lower):
            if other.lower() not in blocked:
                self._add_parent.addItem(other, other)

    # ------------------------------------------------------------ actions
    def _create(self):
        try:
            tag = card_tags.create(self._new_input.text())
        except ValueError:
            return
        self._new_input.clear()
        self._selected, self._selected_path = tag, ()
        self.reload()

    def _parent_chosen(self):
        parent = self._add_parent.currentData()
        if self._selected and parent:
            self._change_parents(lambda: card_tags.add_parent(self._selected, parent), self._selected, parent)

    def _remove_parent(self, parent: str):
        self._change_parents(lambda: card_tags.remove_parent(self._selected, parent), self._selected, "")

    def _moved(self, tag: str, old: str, new: str, keep: bool):
        if (old or "").lower() == (new or "").lower():
            return
        if keep:
            if not new:
                return  # (Ctrl-dropping on the empty space: nothing to add)
            change = lambda: card_tags.add_parent(tag, new)  # noqa: E731
        else:
            change = lambda: card_tags.move_parent(tag, old, new)  # noqa: E731
        self._change_parents(change, tag, new)

    def _change_parents(self, change, tag: str, shown_under: str):
        """Runs `change` (a card_tags parents edit), then rebuilds the tree
        with `tag` selected where it now sits under `shown_under`."""
        try:
            change()
        except ValueError as e:
            self.reload()
            self._show_error(str(e))
            return
        self._selected = tag
        self._selected_path = ()
        if shown_under:  # select it under the parent it just got, not the first place it shows
            chain = next((c for c in card_tags.paths_to(shown_under)), [shown_under])
            self._selected_path = (*(c.lower() for c in chain), tag.lower())
        self.reload()

    def _rename(self):
        new = self._name.text()
        if not self._selected or new.strip() == self._selected:
            return
        try:
            renamed = card_tags.rename(self._selected, new)
            was, now = self._selected.lower(), renamed.lower()
            self._expanded = {tuple(now if part == was else part for part in path) for path in self._expanded}
            self._selected_path = tuple(now if part == was else part for part in self._selected_path)
            self._selected = renamed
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
            up = card_tags.parents_of(tag)
            text += (f" The tags under it ({', '.join(children)}) move up to "
                     + (", ".join(f"“{p}”" for p in up) + "." if up else "the top."))
        if QMessageBox.question(self, "Delete tag", text) != QMessageBox.Yes:
            return
        card_tags.delete(tag)
        self._selected, self._selected_path = "", ()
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
