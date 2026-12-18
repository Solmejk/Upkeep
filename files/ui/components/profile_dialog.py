"""ProfileDialog (click the sidebar's avatar, or Game Tracker → Account…):
your Moxfield username and your Upkeep account.

At the top, Moxfield: the username Upkeep loads your collection and decks
from (on_moxfield starts that; without it the card is left out).
Not signed in: sign in to your account, create one (linked to your Moxfield
username if you like), or use a secret key from before passwords existed.
Signed in: what friends say are your games (guests handed over to you), the
phones that record games for you (approve / decline), your guest profiles,
the account itself (name, Moxfield username, password, sign out, delete)
and the devices signed in to it.

Every change is sent through ui.profile_sync.ProfileSync, which then
fetches the result; the dialog redraws itself when that arrives.
"""

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from core.text_format import day, plural
from models import game_tracker as gt
from services import upkeep_server
from ui import theme
from ui.components.section_card import SectionCard
from ui.layout_utils import clear_layout

PHONE_STATUS = {"pending": "wants to record your games", "approved": "records your games", "declined": "declined"}
NO_KEY = 401  # the server doesn't know the key saved here (or there is none): signed out
MIN_PASSWORD = 8  # as the server asks


class ProfileDialog(QDialog):
    allows_profile_sync = True  # it only shows what's saved: new games may come in while it's open

    def __init__(self, parent, app, sync, on_moxfield=None):
        """on_moxfield(username): loads a Moxfield username (MainWindow's
        login); None leaves the Moxfield card out."""
        super().__init__(parent)
        self.app, self._sync, self._on_moxfield = app, sync, on_moxfield
        self.setWindowTitle("Account")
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
        cards = [self._moxfield_card()] if self._on_moxfield else []
        if not self._sync.available:
            pass  # a build without a server: only Moxfield
        elif not profile.exists:
            cards += [self._sign_in_card(), self._new_card(), self._existing_card()]
        elif error is not None and error.status == NO_KEY:
            cards += [self._lost_card()]
        else:
            cards += [self._profile_card(), *([self._offers_card()] if profile.offers else []), self._phones_card(),
                      self._guests_card(), self._devices_card()]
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

    @staticmethod
    def _field(card: SectionCard, placeholder: str, password: bool = False, text: str = "") -> QLineEdit:
        field = QLineEdit(text)
        field.setObjectName("searchInput")
        field.setPlaceholderText(placeholder)
        field.setMaxLength(200 if password else 80)
        if password:
            field.setEchoMode(QLineEdit.Password)
        card.body.addWidget(field)
        return field

    # ------------------------------------------------------------ Moxfield
    def _moxfield_card(self) -> SectionCard:
        card = self._card("Moxfield",
                          "Your Moxfield username: Upkeep loads your public profile, collection and decks from it.")
        self._moxfield = self._field(card, "Moxfield username", text=self.app.username or "")
        self._moxfield.returnPressed.connect(self._load_moxfield)
        card.add_button("Switch" if self.app.username else "Load", self._load_moxfield)
        return card

    def _load_moxfield(self):
        username = self._moxfield.text().strip()
        if username:
            self._on_moxfield(username)

    # ------------------------------------------------------- not signed in
    def _sign_in_card(self, name: str = "", title: str = "Sign in to your Upkeep account",
                      description: str = "Your account keeps your games and global Elo, and the life tracker on a "
                                         "friend's phone can send your games straight to it.") -> SectionCard:
        card = self._card(title, description)
        self._login_name = self._field(card, "Username", text=name or self.app.username or "")
        self._login_password = self._field(card, "Password", password=True)
        self._login_name.returnPressed.connect(self._login_password.setFocus)
        self._login_password.returnPressed.connect(self._sign_in)
        card.add_button("Sign in", self._sign_in)
        return card

    def _sign_in(self):
        name, password = self._login_name.text().strip(), self._login_password.text()
        if not name or not password:
            (self._login_password if name else self._login_name).setFocus()
            return
        self._send(lambda: upkeep_server.sign_in(name, password), self._signed_in)

    def _signed_in(self, account: dict):
        if self._sync.profile.exists and self._sync.profile.id != account["id"]:
            self._sync.forget()  # another account than the one that was signed out here
        self._sync.begin(account)

    def _new_card(self) -> SectionCard:
        card = self._card(
            "Create an account",
            "Anyone using the phone app can find you by your username; your games and ratings are only shown "
            "to people you have played with. Keep your password safe: it can't be reset yet.")
        self._name = self._field(card, "Username (nobody else can have the same one)", text=self.app.username or "")
        self._password = self._field(card, f"Password (at least {MIN_PASSWORD} characters)", password=True)
        self._repeat = self._field(card, "Password again", password=True)
        self._name.returnPressed.connect(self._password.setFocus)
        self._password.returnPressed.connect(self._repeat.setFocus)
        self._repeat.returnPressed.connect(self._create)
        self._show_moxfield = None
        if self.app.username:
            self._show_moxfield = QCheckBox(f"Link Moxfield username {self.app.username}")
            self._show_moxfield.setToolTip("Shown with your account, so friends can find you by it")
            self._show_moxfield.setChecked(True)
            card.body.addWidget(self._show_moxfield)
        card.add_button("Create account", self._create)
        return card

    def _create(self):
        name, password = self._name.text().strip(), self._password.text()
        problem = _password_problem(password, self._repeat.text())
        if not name:
            self._name.setFocus()
            return
        if problem:
            QMessageBox.warning(self, "Create account", problem)
            return
        moxfield = self.app.username if self._show_moxfield and self._show_moxfield.isChecked() else ""
        self._send(lambda: upkeep_server.sign_up(name, password, moxfield), self._sync.begin)

    def _existing_card(self) -> SectionCard:
        card = self._card("A profile from before passwords",
                          "Made your profile with an earlier version of Upkeep? Paste its secret key, then set a "
                          "password under Account.")
        self._key = self._field(card, "Secret key", password=True)
        self._key.returnPressed.connect(self._sign_in_with_key)
        card.add_button("Use this profile", self._sign_in_with_key, secondary=True)
        return card

    def _sign_in_with_key(self):
        typed = self._key.text()
        self._send(lambda: upkeep_server.sign_in_with_key(typed), self._signed_in)

    def _lost_card(self) -> SectionCard:
        card = self._sign_in_card(self._sync.profile.name, "You're signed out",
                                  "Your account was signed out on this PC (from another device, or after a password "
                                  "change). Sign in again to get new games; the ones here stay.")
        card.add_button("Forget the account on this PC", self._forget, secondary=True)
        return card

    def _forget(self):
        if QMessageBox.question(self, "Forget account",
                                "Forget the account on this PC? Its games stay in Upkeep as your own.") == QMessageBox.Yes:
            self._sync.forget()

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
                          "have a global Elo, and their games come to you. Link a guest to their Moxfield player "
                          "in the Game Tracker, and phones offer their public Moxfield decks.")
        tracker = gt.GameTracker()
        for guest in self._sync.profile.guests:
            text = f"<b>{html.escape(guest['name'])}</b>"
            player = self._sync.profile.guest_player(guest, tracker)
            text += f"<br><span style='color:{theme.MUTED}'>{html.escape(self._guest_note(guest, player))}</span>"
            if guest["offered_to"]:
                text += (f"<br><span style='color:{theme.MUTED}'>Handed over to {html.escape(guest['offered_to'])}, "
                         "who hasn't accepted yet</span>")
                hand_over = ("Take back", lambda g=guest: self._send(lambda: upkeep_server.take_back_offer(g["id"])), True)
            else:
                hand_over = ("Hand over…", lambda g=guest: self._hand_over(g), True)
            self._line(card, text, hand_over,
                       ("Link…", lambda g=guest: self._link_guest(g), True),
                       ("Rename…", lambda g=guest: self._rename_guest(g), True),
                       ("Delete", lambda g=guest: self._delete_guest(g), True))
        card.add_button("Add guest…", self._add_guest)
        return card

    def _guest_note(self, guest: dict, player) -> str:
        """Who the guest is in the Game Tracker, and what phones get from it."""
        if player is None:
            return "Not linked to a Game Tracker player yet"
        if player.kind != gt.MOXFIELD:
            return f"Game Tracker: {player.display_name} (no Moxfield username, so no decks on phones)"
        decks = self._sync.profile.guest_decks(guest["id"])
        shared = ("their decks are sent at the next refresh" if decks is None
                  else f"{len(decks)} public deck{'s' * (len(decks) != 1)} on your phones")
        return f"Game Tracker: {_player_label(player)} · {shared}"

    def _unlinked_players(self, tracker) -> list:
        """Game Tracker players who could be a guest: not you, not already one."""
        guest_ids = {g["id"] for g in self._sync.profile.guests}
        return [p for p in tracker.players_sorted()
                if not self.app.is_me(p) and self._sync.profile.id not in p.server_ids
                and not guest_ids.intersection(p.server_ids)]

    def _add_guest(self):
        tracker = gt.GameTracker()
        players = self._unlinked_players(tracker)
        labels = [_player_label(p) for p in players]
        picked, ok = QInputDialog.getItem(self, "Add guest", "Name (or pick one of your Game Tracker players):",
                                          ["", *labels], 0, True)
        picked = picked.strip()
        if not ok or not picked:
            return
        player = players[labels.index(picked)] if picked in labels else None
        if player is None:  # a typed name: the guest with that name, if there is one
            name, moxfield = picked, ""
        else:
            name, moxfield = player.display_name, player.username if player.kind == gt.MOXFIELD else ""
        self._send(lambda: upkeep_server.add_guest(name, moxfield),
                   lambda guest: self._remember_guest(guest, player.id if player else None))

    @staticmethod
    def _remember_guest(guest: dict, player_id: str | None = None):
        """The player here in the Game Tracker is the guest on the server."""
        tracker = gt.GameTracker()
        player = tracker.players.get(player_id) if player_id else tracker.find_guest(guest["name"])
        if player is not None and guest["id"] not in player.server_ids:
            player.server_ids.append(guest["id"])
            tracker.save()

    def _link_guest(self, guest: dict):
        """Says which Game Tracker player a guest is (their games then
        come in as that player, and a Moxfield player's decks go to phones)."""
        tracker = gt.GameTracker()
        current = self._sync.profile.guest_player(guest, tracker)
        players = self._unlinked_players(tracker)
        labels = [_player_label(p) for p in players]
        if not labels:
            QMessageBox.information(self, "Link guest", "Every Game Tracker player is already linked. Add the "
                                    "friend as a Moxfield player in the Game Tracker (Players…) first.")
            return
        question = (f"{guest['name']} is now {current.display_name} in the Game Tracker. Link to:" if current
                    else f"Which Game Tracker player is {guest['name']}?")
        picked, ok = QInputDialog.getItem(self, "Link guest", question, labels, 0, False)
        if not ok:
            return
        if current is not None:
            current.server_ids.remove(guest["id"])
        player = tracker.players[players[labels.index(picked)].id]
        player.server_ids.append(guest["id"])
        tracker.save()
        self._sync.refresh()  # sends their Moxfield username and decks
        self._redraw()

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
        card = self._card("Your account", "Signed in on this PC.")
        self._line(card, f"Username: <b>{html.escape(profile.name)}</b>", ("Rename…", self._rename, True))
        shown = html.escape(profile.moxfield) if profile.moxfield else "not linked"
        if profile.moxfield:
            buttons = [("Unlink", lambda: self._set_moxfield(""), True)]
        elif self.app.username:
            buttons = [(f"Link {self.app.username}", lambda: self._set_moxfield(self.app.username), True)]
        else:
            buttons = []
        self._line(card, f"Moxfield username: <b>{shown}</b>", *buttons)
        if profile.has_password:
            self._line(card, "Password: <b>set</b>", ("Change…", self._change_password, True))
        else:
            self._line(card, f"Password: <b>none yet</b><br><span style='color:{theme.MUTED}'>Set one to sign in on "
                             "other devices with your username</span>", ("Set password…", self._change_password, False))
        delete = card.add_button("Delete account…", self._delete)
        delete.setObjectName("dangerButton")
        if not profile.has_password:  # the old secret key is still the only way in
            card.add_button("Copy secret key", self._copy_key, secondary=True)
        card.add_button("Sign out", self._sign_out, secondary=True)
        return card

    def _devices_card(self) -> SectionCard:
        card = self._card("Signed-in devices",
                          "Where your account is signed in. Sign out a device you don't use or don't recognize.")
        devices = self._sync.profile.devices
        if not devices:
            self._line(card, f"<span style='color:{theme.MUTED}'>Only this PC (with the secret key from before "
                             "passwords)</span>")
        for device in devices:
            text = f"<b>{html.escape(device['device'])}</b>"
            if device["current"]:
                text += " · this PC"
            text += (f"<br><span style='color:{theme.MUTED}'>Signed in {day(device['created_at'])} · last used "
                     f"{day(device['used_at'])}</span>")
            buttons = [] if device["current"] else [
                ("Sign out", lambda d=device: self._send(lambda: upkeep_server.sign_out_device(d["id"])), True)]
            self._line(card, text, *buttons)
        return card

    def _rename(self):
        name, ok = QInputDialog.getText(self, "Rename account", "Username:", text=self._sync.profile.name)
        name = name.strip()
        if ok and name and name != self._sync.profile.name:
            self._send(lambda: upkeep_server.update_profile(name=name))

    def _set_moxfield(self, username: str):
        self._send(lambda: upkeep_server.update_profile(moxfield=username))

    def _change_password(self):
        asked = _ask_password(self, self._sync.profile.has_password)
        if asked:
            current, new = asked
            self._send(lambda: upkeep_server.set_password(current, new),
                       lambda _: QMessageBox.information(self, "Password", "The password is set. Your other devices "
                                                                           "are signed out."))

    def _copy_key(self):
        QApplication.clipboard().setText(upkeep_server.key() or "")
        QMessageBox.information(self, "Secret key", "The secret key is on the clipboard. Paste it somewhere safe, "
                                                    "and don't share it.")

    def _sign_out(self):
        if QMessageBox.question(self, "Sign out", "Sign out of your Upkeep account on this PC? Your games stay in "
                                                  "Upkeep; sign in again to get new ones.") != QMessageBox.Yes:
            return
        if not self._sync.profile.has_password:
            QMessageBox.warning(self, "Sign out", "Set a password first: without one, the secret key is the only way "
                                                  "back in to this account.")
            return

        def done(_result, _error):  # signed out here even if the server couldn't be told
            self._sync.forget()
        self._sync.send(upkeep_server.sign_out, done)

    def _delete(self):
        box = QMessageBox(QMessageBox.Warning, "Delete account",
                          "Delete your account and your guests from the server? Your global Elo is gone and phones "
                          "can't find you any more. The games stay in this Upkeep. This can't be undone.", parent=self)
        delete = box.addButton("Delete account", QMessageBox.DestructiveRole)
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
                QMessageBox.warning(self, "Account", str(error))
            elif then is not None:
                then(result)
            self._sync.refresh()
        self._sync.send(action, done)


def _player_label(player) -> str:
    """A Game Tracker player in a pick list: "Nick (Moxfield: nick123)"."""
    if player.kind == gt.MOXFIELD and player.display_name.lower() != player.username.lower():
        return f"{player.display_name} (Moxfield: {player.username})"
    return f"{player.display_name} (Moxfield)" if player.kind == gt.MOXFIELD else player.display_name


def _password_problem(password: str, repeated: str) -> str:
    """What's wrong with a new password, "" if nothing."""
    if len(password) < MIN_PASSWORD:
        return f"The password needs at least {MIN_PASSWORD} characters."
    if password != repeated:
        return "The two passwords aren't the same."
    return ""


def _ask_password(parent, has_current: bool) -> tuple | None:
    """Asks for the current password (if there is one) and a new one, twice.
    Returns (current, new), or None if cancelled."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("Change password" if has_current else "Set a password")
    form = QFormLayout(dialog)
    fields = {}
    for key, label in (("current", "Current password:"), ("new", "New password:"), ("repeat", "New password again:")):
        if key == "current" and not has_current:
            continue
        fields[key] = QLineEdit()
        fields[key].setObjectName("searchInput")
        fields[key].setEchoMode(QLineEdit.Password)
        fields[key].setMaxLength(200)
        form.addRow(label, fields[key])
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    form.addRow(buttons)

    def check():
        problem = _password_problem(fields["new"].text(), fields["repeat"].text())
        if problem:
            QMessageBox.warning(dialog, dialog.windowTitle(), problem)
        else:
            dialog.accept()
    buttons.accepted.connect(check)
    buttons.rejected.connect(dialog.reject)
    if dialog.exec() != QDialog.Accepted:
        return None
    return (fields["current"].text() if has_current else ""), fields["new"].text()
