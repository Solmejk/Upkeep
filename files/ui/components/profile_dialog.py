"""ProfileDialog (Game Tracker → Profile…): your profile on Upkeep's server.

Without one: make it, or use one made on another PC (its secret key).
With one: what friends say are your games (guests handed over to you), the
phones that record games for you (approve / decline), your guest profiles,
and the profile itself (name, Moxfield username, secret key, delete).

Every change is sent through ui.profile_sync.ProfileSync, which then
fetches the result; the dialog redraws itself when that arrives.
"""

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from core.text_format import day, plural
from models import game_tracker as gt
from services import upkeep_server
from ui import theme
from ui.components.section_card import SectionCard
from ui.layout_utils import clear_layout

PHONE_STATUS = {"pending": "wants to record your games", "approved": "records your games", "declined": "declined"}
NO_KEY = 401  # the server doesn't know the key saved here (or there is none)


class ProfileDialog(QDialog):
    allows_profile_sync = True  # it only shows what's saved: new games may come in while it's open

    def __init__(self, parent, app, sync):
        super().__init__(parent)
        self.app, self._sync = app, sync
        self.setWindowTitle("Profile")
        self.resize(640, 740)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        self._status = QLabel()  # why the server couldn't be reached
        self._status.setWordWrap(True)
        self._status.setStyleSheet(f"color: {theme.LOSS}; background: transparent;")
        layout.addWidget(self._status)
        self._body = QWidget()
        self._body.setObjectName("popoutBlock")  # transparent
        self._cards = QVBoxLayout(self._body)
        self._cards.setContentsMargins(0, 0, 8, 0)
        self._cards.setSpacing(16)
        scroll = QScrollArea()
        scroll.setObjectName("decksScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(self._body)
        layout.addWidget(scroll, 1)
        row = QHBoxLayout()
        row.addStretch()
        close = QPushButton("Close")
        close.setObjectName("backButton")
        close.setAutoDefault(False)
        close.clicked.connect(self.accept)
        row.addWidget(close)
        layout.addLayout(row)

        sync.changed.connect(self._on_synced)
        self.finished.connect(lambda _: sync.changed.disconnect(self._on_synced))
        self._redraw()
        sync.refresh()

    # ------------------------------------------------------------- display
    def _on_synced(self):
        # not while a new profile is being typed in: that would empty the fields
        if self._sync.profile.exists or self._shows_profile:
            self._redraw()

    def _redraw(self):
        clear_layout(self._cards)
        profile = self._sync.profile
        self._shows_profile = profile.exists
        error = self._sync.error
        self._status.setText(str(error) if error else "")
        self._status.setVisible(error is not None)
        if not profile.exists:
            cards = [self._new_card(), self._existing_card()]
        elif error is not None and error.status == NO_KEY:
            cards = [self._lost_card()]
        else:
            cards = [*([self._offers_card()] if profile.offers else []), self._phones_card(), self._guests_card(),
                     self._profile_card()]
        for card in cards:
            self._cards.addWidget(card)
        self._cards.addStretch()
        for button in self._body.findChildren(QPushButton):
            button.setAutoDefault(False)  # Enter in a field mustn't press some other button

    def _card(self, title: str, description: str) -> SectionCard:
        return SectionCard(title, description, width=None)

    @staticmethod
    def _line(card: SectionCard, text: str, *buttons):
        """A row in a card: rich text, then buttons [(label, on_click, secondary)]."""
        row = QHBoxLayout()
        label = QLabel(text)
        label.setObjectName("settingsLabel")
        label.setTextFormat(Qt.RichText)
        label.setWordWrap(True)
        row.addWidget(label, 1)
        for name, on_click, secondary in buttons:
            button = QPushButton(name)
            if secondary:
                button.setObjectName("backButton")
            button.clicked.connect(lambda _=False, act=on_click: act())
            row.addWidget(button, 0, Qt.AlignTop)
        card.body.addLayout(row)

    # ------------------------------------------------------- no profile yet
    def _new_card(self) -> SectionCard:
        card = self._card(
            "Create your profile",
            "With a profile, the life tracker on a friend's phone can send your games straight to this "
            "Upkeep, and you get a global Elo. Anyone using the phone app can find your profile by its "
            "name; your games and ratings are only shown to people you have played with.")
        self._name = QLineEdit(self.app.username or "")
        self._name.setObjectName("searchInput")
        self._name.setPlaceholderText("Name (nobody else can have the same one)")
        self._name.setMaxLength(80)
        self._name.returnPressed.connect(self._create)
        card.body.addWidget(self._name)
        self._show_moxfield = None
        if self.app.username:
            self._show_moxfield = QCheckBox(f"Also show my Moxfield username ({self.app.username})")
            self._show_moxfield.setChecked(True)
            card.body.addWidget(self._show_moxfield)
        card.add_button("Create profile", self._create)
        return card

    def _create(self):
        name = self._name.text().strip()
        if not name:
            self._name.setFocus()
            return
        moxfield = self.app.username if self._show_moxfield and self._show_moxfield.isChecked() else ""
        self._send(lambda: upkeep_server.sign_up(name, moxfield), self._sync.begin)

    def _existing_card(self) -> SectionCard:
        card = self._card("I already have a profile",
                          "Made on another PC? Paste its secret key (Profile → Copy secret key there). Your "
                          "games are fetched again.")
        self._key = QLineEdit()
        self._key.setObjectName("searchInput")
        self._key.setEchoMode(QLineEdit.Password)
        self._key.setPlaceholderText("Secret key")
        self._key.returnPressed.connect(self._sign_in)
        card.body.addWidget(self._key)
        card.add_button("Use this profile", self._sign_in, secondary=True)
        return card

    def _sign_in(self):
        typed = self._key.text()
        self._send(lambda: upkeep_server.sign_in(typed), self._sync.begin)

    def _lost_card(self) -> SectionCard:
        card = self._card(
            f"“{html.escape(self._sync.profile.name)}” can't be used here",
            "Its secret key is missing or no longer known on the server. Forget the profile on this PC, then "
            "use the key you saved, or create a new one. Your games stay in Upkeep.")
        card.add_button("Forget on this PC", self._sync.forget)
        return card

    # ------------------------------------------------------------- sections
    def _offers_card(self) -> SectionCard:
        card = self._card("Are these your games?",
                          "Friends recorded games for you as a guest. Accept, and they become your own, with "
                          "their Elo.")
        for offer in self._sync.profile.offers:
            self._line(card, f"<b>{html.escape(offer['name'])}</b> · guest of {html.escape(offer['offered_by'])} · "
                             f"{plural(offer['games'], 'game')}",
                       ("Accept", lambda o=offer: self._send(lambda: upkeep_server.accept_offer(o["id"])), False),
                       ("Decline", lambda o=offer: self._send(lambda: upkeep_server.decline_offer(o["id"])), True))
        return card

    def _phones_card(self) -> SectionCard:
        card = self._card("Phones",
                          "A phone that adds you asks once. Approve it, and the games on it arrive by "
                          "themselves.")
        order = list(PHONE_STATUS)
        phones = sorted(self._sync.profile.phones, key=lambda p: order.index(p["status"]))
        for phone in phones:
            text = f"<b>{html.escape(phone['name'])}</b> · {PHONE_STATUS[phone['status']]}"
            if phone["waiting"]:
                text += f" · {plural(phone['waiting'], 'game')} waiting"
            for example in phone["examples"]:  # to recognize the phone by
                text += (f"<br><span style='color:{theme.MUTED}'>{day(example['date'])}: "
                         f"{html.escape(', '.join(example['players']))}</span>")
            approve = ("Approve", lambda p=phone: self._send(lambda: upkeep_server.approve_phone(p["id"])), False)
            if phone["status"] == "approved":
                buttons = [("Remove", lambda p=phone: self._remove_phone(p), True)]
            elif phone["status"] == "declined":
                buttons = [(*approve[:2], True)]
            else:
                buttons = [approve, ("Decline", lambda p=phone: self._remove_phone(p), True)]
            self._line(card, text, *buttons)
        if not phones:
            self._line(card, f"<span style='color:{theme.MUTED}'>No phone has added you yet. On the phone, type "
                             f"“{html.escape(self._sync.profile.name)}” in a player's seat.</span>")
        return card

    def _remove_phone(self, phone: dict):
        if phone["status"] == "approved":
            text = f"Stop getting games from {phone['name']}? Games you already have stay."
        elif phone["waiting"]:
            text = f"Decline {phone['name']}? Its {plural(phone['waiting'], 'waiting game')} won't count for you."
        else:
            text = f"Decline {phone['name']}? It can't ask again, but you can still approve it here later."
        if QMessageBox.question(self, "Phones", text) == QMessageBox.Yes:
            self._send(lambda: upkeep_server.decline_phone(phone["id"]))

    def _guests_card(self) -> SectionCard:
        card = self._card("Guests",
                          "Profiles for friends without Upkeep. They can be picked on every phone you approved, "
                          "have a global Elo, and their games come to you.")
        for guest in self._sync.profile.guests:
            text = f"<b>{html.escape(guest['name'])}</b>"
            if guest["offered_to"]:
                text += (f"<br><span style='color:{theme.MUTED}'>Handed over to {html.escape(guest['offered_to'])}, "
                         "who hasn't accepted yet</span>")
                hand_over = ("Take back", lambda g=guest: self._send(lambda: upkeep_server.take_back_offer(g["id"])), True)
            else:
                hand_over = ("Hand over…", lambda g=guest: self._hand_over(g), True)
            self._line(card, text, hand_over,
                       ("Rename…", lambda g=guest: self._rename_guest(g), True),
                       ("Delete", lambda g=guest: self._delete_guest(g), True))
        card.add_button("Add guest…", self._add_guest)
        return card

    def _add_guest(self):
        tracker = gt.GameTracker()
        known = [p.name for p in tracker.players_sorted() if p.kind == gt.GUEST
                 and not any(g["id"] in p.server_ids for g in self._sync.profile.guests)]
        name, ok = QInputDialog.getItem(self, "Add guest", "Name (or pick one of your Game Tracker guests):",
                                        ["", *known], 0, True)
        name = name.strip()
        if ok and name:
            self._send(lambda: upkeep_server.add_guest(name), self._remember_guest)

    @staticmethod
    def _remember_guest(guest: dict):
        """The guest here in the Game Tracker is the one on the server."""
        tracker = gt.GameTracker()
        player = tracker.find_guest(guest["name"])
        if player is not None:
            player.server_ids.append(guest["id"])
            tracker.save()

    def _rename_guest(self, guest: dict):
        name, ok = QInputDialog.getText(self, "Rename guest", "Name:", text=guest["name"])
        name = name.strip()
        if ok and name and name != guest["name"]:
            self._send(lambda: upkeep_server.rename_guest(guest["id"], name))

    def _hand_over(self, guest: dict):
        name, ok = QInputDialog.getText(
            self, "Hand over guest",
            f"Has {guest['name']} started using Upkeep? Type the name of their own profile.\nOnce they accept, "
            f"{guest['name']}'s games and Elo are theirs. Games nobody else of yours\nplayed in then leave "
            "your Upkeep.")
        if ok and name.strip():
            self._send(lambda: upkeep_server.offer_guest(guest["id"], name.strip()))

    def _delete_guest(self, guest: dict):
        if QMessageBox.question(
                self, "Delete guest",
                f"Delete {guest['name']}'s profile? Their global Elo is gone and phones can't pick them any more. "
                "The games themselves stay.") == QMessageBox.Yes:
            self._send(lambda: upkeep_server.delete_guest(guest["id"]))

    def _profile_card(self) -> SectionCard:
        profile = self._sync.profile
        card = self._card("You", "The secret key is your profile: keep a copy somewhere safe, such as a password "
                                 "manager. You need it on a new PC, it can't be recovered, and anyone who has it can "
                                 "act as you.")
        self._line(card, f"Name: <b>{html.escape(profile.name)}</b>", ("Rename…", self._rename, True))
        shown = html.escape(profile.moxfield) if profile.moxfield else "not shown"
        if profile.moxfield:
            buttons = [("Hide", lambda: self._set_moxfield(""), True)]
        elif self.app.username:
            buttons = [(f"Show {self.app.username}", lambda: self._set_moxfield(self.app.username), True)]
        else:
            buttons = []
        self._line(card, f"Moxfield username: <b>{shown}</b>", *buttons)
        delete = card.add_button("Delete profile…", self._delete)
        delete.setObjectName("dangerButton")
        card.add_button("Copy secret key", self._copy_key, secondary=True)
        return card

    def _rename(self):
        name, ok = QInputDialog.getText(self, "Rename profile", "Name:", text=self._sync.profile.name)
        name = name.strip()
        if ok and name and name != self._sync.profile.name:
            self._send(lambda: upkeep_server.update_profile(name=name))

    def _set_moxfield(self, username: str):
        self._send(lambda: upkeep_server.update_profile(moxfield=username))

    def _copy_key(self):
        QApplication.clipboard().setText(upkeep_server.key() or "")
        QMessageBox.information(self, "Secret key", "The secret key is on the clipboard. Paste it somewhere safe, "
                                                    "and don't share it.")

    def _delete(self):
        box = QMessageBox(QMessageBox.Warning, "Delete profile",
                          "Delete your profile and your guests from the server? Your global Elo is gone and phones "
                          "can't find you any more. The games stay in this Upkeep. This can't be undone.", parent=self)
        delete = box.addButton("Delete profile", QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is delete:
            self._send(upkeep_server.delete_profile, lambda _: self._sync.forget())

    # ------------------------------------------------------------- sending
    def _send(self, action, then=None):
        """Sends a change, with the dialog blocked meanwhile. then(result)
        runs if it worked; then what's new is fetched."""
        self._body.setEnabled(False)

        def done(result, error):
            self._body.setEnabled(True)
            if error is not None:
                QMessageBox.warning(self, "Profile", str(error))
            elif then is not None:
                then(result)
            self._sync.refresh()
        self._sync.send(action, done)
