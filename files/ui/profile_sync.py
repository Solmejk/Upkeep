"""ProfileSync: keeps your profile on Upkeep's server and this Upkeep in
step (MainWindow owns the one instance, as app.profile_sync). Fetches what's
new shortly after startup, every few minutes and when the Game Tracker
opens (refresh), and sends what you change (send). Requests run on a
background thread; saving happens here, on the main thread.

Guests who are Moxfield players in the Game Tracker get their Moxfield
username and public decks sent too (_share_guests), so your phones offer
their decks and a game's deck counts for that deck's Elo.

Your Game Tracker players are sent to your account (_share_players), with
their decks, so the phone you're signed in on offers them at the table;
their games come back as the same players (models.game_tracker.shared).
"""

import sys
import time

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from models import game_tracker as gt
from models.profile import Profile, guest_deck_list
from services import upkeep_server
from ui.background import run_in_background

FIRST_MS, EVERY_MS = 4_000, 5 * 60 * 1000
NOT_AGAIN_WITHIN = 20  # seconds: opening the Game Tracker repeatedly asks once
DIALOG_OPEN_RETRY_MS = 2_000


class ProfileSync(QObject):
    changed = Signal()         # new games, phones, guests or ratings (or a failed try: see error)

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.profile = Profile()
        self.error: upkeep_server.ServerError | None = None  # why the last refresh failed
        self._tasks = []
        self._running = False
        self._again = False
        self._last = float("-inf")
        self._callback = None
        self._guests_shared = set()  # (guest id, Moxfield username) done this session
        self._public_decks = {}  # Moxfield username (lower case) -> [DeckRef], fetched this session
        self._fetching_decks = False
        self._sending_players = False
        self._timer = QTimer(self)
        self._timer.setInterval(EVERY_MS)
        self._timer.timeout.connect(self.refresh)

    @property
    def available(self) -> bool:
        return upkeep_server.available()

    def start(self):
        if self.available:
            QTimer.singleShot(FIRST_MS, self.refresh)
            self._timer.start()

    # ------------------------------------------------------------ fetching
    def refresh_if_old(self):
        if time.monotonic() - self._last > NOT_AGAIN_WITHIN:
            self.refresh()

    def refresh(self):
        if not self.available or not self.profile.exists:
            return
        if self._running:
            self._again = True  # something was sent meanwhile: look once more
            return
        self._running, self._again = True, False
        self._last = time.monotonic()
        since = self.profile.last_seen
        # your active decks, for the phones you approved (only when logged in:
        # logged out, the list would wrongly be empty)
        decks = self.profile.decks_to_send(self.app.decks) if self.app.is_logged_in and self.app.decks else None
        run_in_background(lambda: _try(lambda: upkeep_server.fetch_news(since, decks)), self._tasks, self._on_news)

    def _on_news(self, result):
        """Saves what came in — once no dialog is open: one may be changing
        the same games or players."""
        news, error = result
        if news and QApplication.activeModalWidget() and not _allows_saving(QApplication.activeModalWidget()):
            QTimer.singleShot(DIALOG_OPEN_RETRY_MS, lambda: self._on_news(result))
            return
        self._running = False
        if error is not None and (self.error is None or str(self.error) != str(error)):
            print(f"Upkeep's server: {error}", file=sys.stderr)  # once, not at every try
        self.error = error
        if news and news["me"]["id"] == self.profile.id:  # (not if the profile was changed meanwhile)
            self.profile.take_in(news, self.app.username)
            self._share_guests()
            self._share_players()
        self.changed.emit()
        if self._again:
            self.refresh()

    def _share_guests(self):
        """Sends a guest's Moxfield username and public decks once a
        session (Moxfield is asked once per guest), and again when the
        guest is linked to another Moxfield player."""
        tracker = gt.GameTracker()
        for guest in self.profile.guests:
            player = Profile.guest_player(guest, tracker)
            if player is None or player.kind != gt.MOXFIELD or self.app.is_me(player):
                continue
            key = (guest["id"], player.username.lower())
            if key in self._guests_shared:
                continue
            self._guests_shared.add(key)
            sent = self.profile.guest_decks(guest["id"])
            run_in_background(lambda g=guest, u=player.username, s=sent: _share_guest(g, u, s),
                              self._tasks, self._on_guest_shared)

    def _on_guest_shared(self, result):
        guest_id, decks, relabelled, error = result
        if error is not None:  # tried again next session
            print(f"Upkeep's server: couldn't share a guest's Moxfield decks ({error})", file=sys.stderr)
            return
        if any(g["id"] == guest_id for g in self.profile.guests):
            self.profile.sent_guest_decks(guest_id, decks)
            self.changed.emit()
            if relabelled:
                self.refresh()  # the guests list shows the new Moxfield username

    def _share_players(self):
        """Sends your Game Tracker players when they changed. Moxfield
        players' public decks are fetched first, once a session each."""
        if self._fetching_decks or self._sending_players or not self.profile.exists:
            return
        tracker = gt.GameTracker()
        missing = sorted({p.username for p in tracker.players.values() if p.kind == gt.MOXFIELD
                          and not self.app.is_me(p) and p.username.lower() not in self._public_decks})
        if missing:
            self._fetching_decks = True
            run_in_background(lambda: _fetch_public_decks(missing), self._tasks, self._on_public_decks)
            return
        players = self.profile.players_to_send(tracker, self._public_decks, self.app.is_me)
        if players is not None:
            self._sending_players = True
            run_in_background(lambda: _try(lambda: upkeep_server.send_players(players) or players),
                              self._tasks, self._on_players_sent)

    def _on_public_decks(self, fetched: dict):
        self._fetching_decks = False
        self._public_decks.update(fetched)
        self._share_players()

    def _on_players_sent(self, result):
        self._sending_players = False
        players, error = result
        if error is not None:  # tried again at the next refresh
            print(f"Upkeep's server: couldn't send your players ({error})", file=sys.stderr)
        elif self.profile.exists:
            self.profile.sent_players(players)

    # ------------------------------------------------------------- sending
    def send(self, action, on_done):
        """Runs action() (upkeep_server calls) in the background, then
        on_done(its result, None) or on_done(None, the ServerError) on the
        main thread. One at a time: the caller blocks its buttons."""
        self._callback = on_done
        run_in_background(lambda: _try(action), self._tasks, self._on_sent, quick=True)

    def _on_sent(self, result):
        callback, self._callback = self._callback, None
        if callback:
            callback(*result)

    # --------------------------------------------------------- the profile
    def begin(self, me: dict):
        """A profile was made or signed in to."""
        self.profile.start(me)
        self.error = None
        self.changed.emit()
        self.refresh()

    def forget(self):
        """The profile is gone (or not usable here): the games stay as your own."""
        upkeep_server.clear_key()
        self.profile.forget()
        self.error = None
        gt.release(gt.GameTracker())
        self.changed.emit()


def _fetch_public_decks(usernames: list) -> dict:
    """(Worker thread.) Moxfield players' public decks, one Moxfield request
    each (through moxfield._get); a player whose decks can't be fetched gets
    none this session (logged), so their decks from games are still sent."""
    fetched = {}
    for username in usernames:
        try:
            fetched[username.lower()] = gt.fetch_moxfield_decks(username)
        except Exception as e:
            print(f"Upkeep's server: couldn't fetch {username}'s Moxfield decks ({e})", file=sys.stderr)
            fetched[username.lower()] = []
    return fetched


def _share_guest(guest: dict, username: str, sent: list | None) -> tuple:
    """(Worker thread.) Sends what changed: the guest's Moxfield username,
    then their public decks (one Moxfield request, through moxfield._get).
    Returns (guest id, the decks, whether the username changed, None) or
    (guest id, None, False, the error)."""
    try:
        relabelled = guest.get("moxfield") != username
        if relabelled:
            upkeep_server.set_guest_moxfield(guest["id"], username)
        decks = guest_deck_list(gt.fetch_moxfield_decks(username))
        if decks != sent:
            upkeep_server.send_guest_decks(guest["id"], decks)
        return guest["id"], decks, relabelled, None
    except Exception as e:  # Moxfield or the server unreachable: logged by the caller
        return guest["id"], None, False, e


def _try(action) -> tuple:
    """(Worker thread.) (result, None) or (None, the ServerError)."""
    try:
        return action(), None
    except upkeep_server.ServerError as e:
        return None, e


def _allows_saving(dialog) -> bool:
    return getattr(dialog, "allows_profile_sync", False)
