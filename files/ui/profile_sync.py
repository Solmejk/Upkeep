"""ProfileSync: keeps your profile on Upkeep's server and this Upkeep in
step (MainWindow owns the one instance, as app.profile_sync). Fetches what's
new shortly after startup, every few minutes and when the Game Tracker
opens (refresh), and sends what you change (send). Requests run on a
background thread; saving happens here, on the main thread.
"""

import sys
import time

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from models import game_tracker as gt
from models.profile import Profile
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
        self.changed.emit()
        if self._again:
            self.refresh()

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


def _try(action) -> tuple:
    """(Worker thread.) (result, None) or (None, the ServerError)."""
    try:
        return action(), None
    except upkeep_server.ServerError as e:
        return None, e


def _allows_saving(dialog) -> bool:
    return getattr(dialog, "allows_profile_sync", False)
