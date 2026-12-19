"""MainWindow: the app's top-level window. Owns the sidebar, the screen
stack (Home/Decks/Collection/Game Tracker/Availability/Other Apps/Settings + the on-demand
DeckDetail screen), and the two shared popouts (CardModal, ExportModal).
Also owns every cross-screen flow that doesn't belong to a single
screen: login, logout, cache-clear, Moxfield refresh, and rebuilding the
data-snapshotting screens after any of those.
"""

import random
import traceback
from pathlib import Path

from PySide6.QtCore import QThreadPool, QTimer
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QStackedWidget, QMessageBox, QFileDialog,
)

from app import MTGApp
from models.user import User
from ui.sidebar import Sidebar
from ui.screens.home import HomeScreen
from ui.screens.decks import DecksScreen
from ui.screens.deck_detail import DeckDetailScreen
from ui.screens.collection import CollectionScreen
from ui.screens.settings import SettingsScreen
from ui.screens.other_apps import OtherAppsScreen
from ui.screens.availability import AvailabilityScreen
from ui.screens.game_tracker import GameTrackerScreen
from models import card_tags
from models.card import merge_languages
from logic import tag_rules
from ui.components.card_modal import USED_IN, CardModal
from ui.components.export_modal import ExportModal
from ui.components.profile_dialog import ProfileDialog
from ui.components.player_modal import PlayerModal
from ui.components.tracker_deck_modal import TrackerDeckModal
from ui.background import run_in_background
from ui.profile_sync import ProfileSync
from ui.update_flow import UpdateFlow
from core import clear_cache
from core import paths
from core import progress
from core import session
from services import sync, upkeep_server
from core import image_prefetch
from core.image_prefetch import ImagePrefetcher


class MainWindow(QMainWindow):
    def __init__(self, app: MTGApp):
        """Builds every screen, wires up navigation and cross-screen
        signals, and kicks off the background deck-content load. app:
        the MTGApp facade, already loaded (or logged-out) by main.py."""
        super().__init__()
        self.app = app
        self.setWindowTitle("Upkeep")
        self.resize(1100, 750)
        self._bg_tasks = []  # keeps background tasks alive — see ui/background.py
        self._login_in_progress = False
        self._refresh_in_progress = False
        self._image_prefetcher = ImagePrefetcher()

        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.sidebar = Sidebar(app)
        self.stack = QStackedWidget()

        self.home_screen = self._new_home_screen()
        self.decks_screen = self._new_decks_screen()
        self.collection_screen = self._new_collection_screen()
        self.profile_sync = ProfileSync(app, self)  # your profile on Upkeep's server, for games from phones
        self.game_tracker_screen = GameTrackerScreen(app, self.profile_sync)
        self.availability_screen = AvailabilityScreen(app)
        self.other_apps_screen = OtherAppsScreen(app)
        self.settings_screen = SettingsScreen(app)

        self.deck_detail_screen = DeckDetailScreen(app)

        self._add_page("Home",         self.home_screen)
        self._add_page("Decks",        self.decks_screen)
        self._add_page("Collection",   self.collection_screen)
        self._add_page("Game Tracker", self.game_tracker_screen)
        self._add_page("Availability", self.availability_screen)
        self._add_page("Other Apps",   self.other_apps_screen)
        self._add_page("Settings",     self.settings_screen)

        self.stack.addWidget(self.deck_detail_screen)

        self.profile_sync.changed.connect(self._show_profile_questions)
        self.profile_sync.changed.connect(lambda: self.sidebar.set_account(self._account_name()))
        self.sidebar.set_account(self._account_name())
        self._show_profile_questions()
        self.profile_sync.start()

        self.sidebar.nav_changed.connect(self.stack.setCurrentIndex)
        self.sidebar.set_current(0)
        self.sidebar.login_requested.connect(self._open_account)
        self.game_tracker_screen.account_requested.connect(self._open_account)

        self.deck_detail_screen.back_requested.connect(self._close_deck_detail)

        # Artist proofs changed (settings screen): show the new images
        self.settings_screen.proofs_changed.connect(self._on_proofs_changed)

        # Full Moxfield refresh (settings screen: Sync → Refresh all) — the
        # settings screen isn't rebuilt, so this is connected once
        self.settings_screen.refresh_requested.connect(
            lambda: self._start_refresh(sync.refresh_all, "Settings", "settings_screen"))
        self.settings_screen.refresh_prices_requested.connect(
            lambda: self._start_refresh(sync.refresh_prices, "Settings", "settings_screen"))
        self.settings_screen.import_collection_requested.connect(self._import_collection)
        self.settings_screen.tagger_requested.connect(self._start_tagger)
        # new tag synergy links: Home's commander of the day picks its partners again
        self.settings_screen.synergy_changed.connect(
            lambda: self._replace_screen("home_screen", self._new_home_screen()))
        self._tagger_queue = []  # Settings → Tagger: cards still to show

        # Cache clearing (settings screen)
        self.settings_screen.clear_cache_requested.connect(self._clear_cache)
        self.settings_screen.reset_requested.connect(self._reset_app)

        root_layout.addWidget(self.sidebar)
        root_layout.addWidget(self.stack, 1)

        self.setCentralWidget(root)

        # Card modal — shared by every screen that shows a clickable card
        self.card_modal = CardModal(self.app, self)
        # every card on a deck page is in a deck: no "Used in" there
        self.deck_detail_screen.shared_settings_changed.connect(self.profile_sync.refresh)  # your phones see it
        self.deck_detail_screen.card_clicked.connect(lambda copies: self.card_modal.show_card(copies, hide={USED_IN}))
        self.deck_detail_screen.tracker_deck_clicked.connect(self._show_tracker_deck)
        self.card_modal.token_printing_changed.connect(self._on_token_printing_changed)
        self.card_modal.tags_changed.connect(lambda: self.collection_screen.refilter())  # a tag: search
        self.other_apps_screen.card_clicked.connect(self.card_modal.show_card)
        self.availability_screen.card_clicked.connect(self.card_modal.show_card)

        # Export modal (availability screen)
        self.export_modal = ExportModal(self)
        self.availability_screen.export_requested.connect(self.export_modal.show_export)

        # Player popout (Game Tracker: click a player's name)
        self.player_modal = PlayerModal(self)
        self.game_tracker_screen.player_clicked.connect(self._show_player)
        self.tracker_deck_modal = TrackerDeckModal(self.app, self)
        self.game_tracker_screen.deck_clicked.connect(self._show_tracker_deck)

        QTimer.singleShot(50, self._lazy_load_decks)

        # Updates (ui/update_flow.py): checked shortly after every start of
        # the built app; a newer release shows the sidebar's update button
        self.update_flow = UpdateFlow(self)
        self.update_flow.available.connect(lambda release: self.sidebar.show_update(release.version))
        self.update_flow.available.connect(self.settings_screen.show_update_available)
        self.update_flow.status_changed.connect(self.settings_screen.set_update_status)
        self.sidebar.update_requested.connect(self.update_flow.offer)
        self.settings_screen.install_update_requested.connect(self.update_flow.offer)
        self.settings_screen.check_updates_requested.connect(lambda: self.update_flow.check(manual=True))
        # Prices: from Scryfall on their own, whenever it has published new
        # ones (once a day, at no fixed time) — the collection itself only
        # changes when you refresh / import it. Checked shortly after
        # startup, then every half hour (one small request when nothing's new).
        QTimer.singleShot(2000, self._daily_prices)
        self._price_timer = QTimer(self)
        self._price_timer.setInterval(30 * 60 * 1000)
        self._price_timer.timeout.connect(self._daily_prices)
        self._price_timer.start()

        # Sync progress in the sidebar: the background syncs report into
        # progress.py; this shows the latest (a cheap read, a few times a second)
        self._progress_timer = QTimer(self)
        self._progress_timer.setInterval(250)
        self._progress_timer.timeout.connect(lambda: self.sidebar.set_progress(progress.snapshot()))
        self._progress_timer.start()

        if paths.FROZEN:
            QTimer.singleShot(1500, self.update_flow.report_last_update)  # did last time's update arrive?
            QTimer.singleShot(3000, self.update_flow.check)

    def _add_page(self, name: str, widget: QWidget):
        """Registers `widget` as a navigable screen: adds a sidebar entry
        labeled `name` and a matching page in the stack (same index in
        both, since Sidebar.nav_changed drives stack.setCurrentIndex)."""
        self.sidebar.add_item(name)
        self.stack.addWidget(widget)

    def _account_name(self) -> str:
        """Your Upkeep account's username, "" when signed out (or no server)."""
        profile = self.profile_sync.profile
        return profile.name if self.profile_sync.available and profile.exists else ""

    def _show_profile_questions(self):
        """Phones (or friends) waiting for an answer: a count in the sidebar."""
        waiting = self.profile_sync.profile.questions if self.profile_sync.available else 0
        self.sidebar.set_badge(self.stack.indexOf(self.game_tracker_screen), "Game Tracker", waiting)

    # ------------------------------------------------- rebuilt screens
    # Home, Decks and Collection snapshot the app's data when they're built,
    # so they're replaced (not updated) after refreshes, logins and cache
    # clears. Each is built AND wired in exactly one place — its factory —
    # so a rebuilt screen can never come back missing a connection.

    def _new_home_screen(self) -> HomeScreen:
        screen = HomeScreen(self.app)
        screen.card_clicked.connect(self._show_card)  # the commander of the day or a partner
        return screen

    def _new_decks_screen(self) -> DecksScreen:
        screen = DecksScreen(self.app)
        screen.deck_selected.connect(self._open_deck_detail)
        screen.refresh_requested.connect(
            lambda: self._start_refresh(sync.refresh_decks, "Decks page", "decks_screen"))
        return screen

    def _new_collection_screen(self) -> CollectionScreen:
        screen = CollectionScreen(self.app)
        screen.card_clicked.connect(self._show_card)
        screen.refresh_requested.connect(
            lambda: self._start_refresh(sync.refresh_collection, "Collection page", "collection_screen"))
        return screen

    def _show_card(self, card):
        """Opens the card popout (a method, so screens built before the
        popout exists can connect to it)."""
        self.card_modal.show_card(card)

    def _start_tagger(self):
        """Settings → Tagger: one collection card per untagged card name
        (its first version), in random order, shown one at a time. Lands
        are left out (an MDFC with a spell on the front is not a land)."""
        first = {}
        for tile in merge_languages(self.app.collection.cards):
            if not tile.printing.is_land:
                first.setdefault(tile.name, tile)
        self._tagger_queue = [first[name] for name in card_tags.untagged(first)]
        random.shuffle(self._tagger_queue)
        self._next_tagger_card()

    def _next_tagger_card(self):
        """The popout's Next card: the next card that still has no tags."""
        while self._tagger_queue:
            copies = self._tagger_queue.pop()
            if not card_tags.tags_for(copies.name):  # (tagged elsewhere meanwhile)
                self.card_modal.show_card(copies, on_next=self._next_tagger_card)
                return
        QMessageBox.information(self, "Tagger", "No more untagged cards in your collection.")

    def _open_deck_detail(self, deck):
        """Slot for DecksScreen.deck_selected: ensures `deck`'s contents
        are loaded (cache-only first, then a forced fetch if the cache
        was empty/cleared) and switches to the detail screen."""
        try:
            deck.ensure_loaded()
        except Exception as e:
            QMessageBox.warning(self, "Load failed", str(e))
        self.deck_detail_screen.show_deck(deck)
        self.stack.setCurrentWidget(self.deck_detail_screen)

    def _close_deck_detail(self):
        """Slot for DeckDetailScreen.back_requested: returns to the Decks
        screen. The deck's active/archived flag may have been toggled on
        the detail screen, so the Decks grid (active-only filter) and
        Home (active/archived counts) are rebuilt to reflect it."""
        self.decks_screen.rebuild_grid()
        self._replace_screen("home_screen", self._new_home_screen())
        self.stack.setCurrentWidget(self.decks_screen)

    def _show_tracker_deck(self, deck_key):
        """Game Tracker / Home: a deck was clicked — its popout."""
        if self.stack.currentWidget() is not self.game_tracker_screen:
            self.game_tracker_screen.reload()  # fresh data (e.g. clicked from Home)
        self.tracker_deck_modal.show_deck(
            self.game_tracker_screen.tracker, deck_key, self.game_tracker_screen.player_label)

    def _show_player(self, player_id: str):
        """Game Tracker / Home: a player's name was clicked — their popout."""
        if self.stack.currentWidget() is not self.game_tracker_screen:
            self.game_tracker_screen.reload()  # fresh data (e.g. clicked from Home)
        tracker = self.game_tracker_screen.tracker
        player = tracker.players[player_id]
        self.player_modal.show_player(tracker, player_id, self.app.is_me(player))

    def _on_token_printing_changed(self):
        """A token's default printing changed (card popup): redraw the
        open deck's Tokens section with it."""
        if self.deck_detail_screen.deck is not None:
            self.deck_detail_screen.rebuild_sections()

    def _on_proofs_changed(self):
        """Artist proofs were added / changed / removed: rebuild the data
        screens (fresh image loads)."""
        self._rebuild_data_screens()

    def _start_refresh(self, job, source: str, screen_attr: str):
        """Runs a sync.refresh_* job for the current user in the
        background. source: label for the sync log. screen_attr: the
        screen whose button was clicked (e.g. "decks_screen") — looked
        up by name since the screen object is replaced on rebuild.
        Ignored while another refresh is running; warns if logged out."""
        if not self.app.is_logged_in:
            QMessageBox.information(self, "Not logged in", "Log in first via the sidebar avatar.")
            return
        if self._refresh_in_progress:
            return
        self._refresh_in_progress = True
        self._refreshing_screen_attr = screen_attr
        getattr(self, screen_attr).set_refresh_enabled(False)
        user = self.app.user
        run_in_background(
            lambda: job(user, source),
            self._bg_tasks,
            on_finished=self._on_refresh_finished,
            on_failed=self._on_refresh_failed,
        )

    def _daily_prices(self):
        """In the background: asks Scryfall whether it has new prices and
        fetches them if so (sync.daily_prices) — quietly: no message, a
        failure is only logged and tried again at the next check. Skipped
        while logged out, without a collection, or while another sync runs."""
        user = self.app.user if self.app.is_logged_in else None
        collection = user.collection if user is not None else None
        if collection is None or not collection.cards or self._refresh_in_progress:
            return
        self._refresh_in_progress = True
        self.settings_screen.set_refresh_enabled(False)
        run_in_background(lambda: sync.daily_prices(user), self._bg_tasks,
                          on_finished=self._on_daily_prices_done, on_failed=self._on_daily_prices_failed)

    def _on_daily_prices_done(self, summary):
        self._refresh_in_progress = False
        self.settings_screen.set_refresh_enabled(True)
        if summary is not None:  # None: Scryfall had nothing new
            self._rebuild_data_screens()  # show the new prices

    def _on_daily_prices_failed(self, _message):
        self._refresh_in_progress = False  # (the error is in the session and sync logs)
        self.settings_screen.set_refresh_enabled(True)

    def _import_collection(self):
        """Settings → Import collection (CSV)…: pick Moxfield's export
        file, then import it in the background (sync.import_collection)."""
        if not self.app.is_logged_in:
            QMessageBox.information(self, "Not logged in", "Log in first via the sidebar avatar.")
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Moxfield collection export", str(Path.home() / "Downloads"), "CSV files (*.csv);;All files (*)")
        if path:
            self._start_refresh(lambda user, source: sync.import_collection(user, source, path),
                                "Settings", "settings_screen")

    def _on_refresh_finished(self, result):
        """Background-task callback: rebuilds the data screens to show
        the freshly-fetched data (the rebuilt screens come with their
        refresh buttons enabled). A job that returns a message (prices,
        CSV import) has it shown."""
        self._refresh_in_progress = False
        self._apply_tag_rules()
        self._rebuild_data_screens()
        self.settings_screen.set_refresh_enabled(True)  # not rebuilt, unlike the others
        if isinstance(result, str) and result:
            QMessageBox.information(self, "Done", result)

    def _on_refresh_failed(self, message: str):
        """Background-task callback: re-enables the refresh button and
        surfaces the error. message: str(exception) from the failed fetch
        (Moxfield's own errors already say what to do — see moxfield.py)."""
        self._refresh_in_progress = False
        getattr(self, self._refreshing_screen_attr).set_refresh_enabled(True)
        QMessageBox.warning(self, "Refresh failed", message)

    def _open_account(self):
        """Slot for Sidebar.login_requested (clicking the avatar/name) and
        the Game Tracker's Account… button: the account window — your
        Moxfield username and your Upkeep account (ProfileDialog)."""
        ProfileDialog(self, self.app, self.profile_sync, on_moxfield=self._start_login).exec()
        self.game_tracker_screen.reload()

    def _start_login(self, username: str):
        """Loads a Moxfield username in the background (the account
        window's Moxfield card); doubles as "switch Moxfield user".
        Ignored while a login is already in flight."""
        if self._login_in_progress:
            return
        self._login_in_progress = True
        self._pending_login_username = username
        self.sidebar.set_login_pending(True)
        run_in_background(
            lambda: sync.login(username),
            self._bg_tasks,
            on_finished=self._on_login_finished,
            on_failed=self._on_login_failed,
        )

    def _on_login_finished(self, user: User):
        """Background-task callback for a successful login: commits the
        fetched user, persists the session, and rebuilds the data
        screens. user: the fully-loaded User from sync.login."""
        self._login_in_progress = False
        self.app.set_user(user)
        session.save_username(self._pending_login_username)
        self._rebuild_data_screens()
        self._link_moxfield(self._pending_login_username)

    def _link_moxfield(self, username: str):
        """Your Upkeep account shows your Moxfield username, if you linked
        one: switching Moxfield user updates it (an unlinked one stays so)."""
        profile = self.profile_sync.profile
        if (self.profile_sync.available and profile.exists and profile.moxfield
                and profile.moxfield.lower() != username.lower()):
            self.profile_sync.send(lambda: upkeep_server.update_profile(moxfield=username),
                                   lambda _result, _error: self.profile_sync.refresh())

    def _on_login_failed(self, message: str):
        """Background-task callback for a failed login: restores the
        sidebar's prior display (untouched by the failed attempt) and
        surfaces the error. message: str(exception) from the failed fetch."""
        self._login_in_progress = False
        self.sidebar.set_login_pending(False)
        self.sidebar.refresh_profile(self.app)  # untouched by the failed attempt — just restore its display
        QMessageBox.warning(self, "Login failed", message)

    def _clear_cache(self, targets: list):
        """Slot for SettingsScreen.clear_cache_requested: clears each
        selected cache category on disk, then rebuilds the data screens
        to reflect it. targets: clear_cache.CATEGORIES names. Clearing
        "profile" also logs the user out — see the comment below for why
        that's necessary."""
        for target in targets:
            clear_cache.clear(target)

        if "profile" in targets:
            # The username itself lives in session.py, independent of the
            # user_<name>.json cache file — clearing profile data without
            # this would leave the sidebar showing the old username with no
            # way to tell the app has actually forgotten everything about them.
            self.app.logout()
            session.clear_username()
        if "saved" in targets:
            self.availability_screen.refresh_saved()

        self._rebuild_data_screens()

    def _reset_app(self):
        """Slot for SettingsScreen.reset_requested (already confirmed there):
        deletes the cache and all your data, then closes Upkeep — what it
        holds in memory belongs to the old state, so the next start begins
        fresh."""
        pool = QThreadPool.globalInstance()  # background loads mustn't write files back mid-reset
        pool.clear()
        pool.waitForDone()
        clear_cache.reset_app()
        QMessageBox.information(
            self, "Upkeep reset", "Everything has been deleted. Upkeep will now close — start it again "
            "to begin fresh.")
        QApplication.instance().quit()

    def _rebuild_data_screens(self):
        """Reflect whatever is currently on disk (after a cache clear or a
        Moxfield refresh) without requiring an app restart. Home, Decks, and
        Collection each snapshot app data once at construction time, so they
        need to be rebuilt; the sidebar's avatar/username and each deck's
        contents are refreshed in place instead."""
        if self.app.username:  # nothing to (re)read if no one's logged in
            self.app.load(self.app.username)
        self.sidebar.refresh_profile(self.app)

        self._replace_screen("home_screen", self._new_home_screen())
        self._replace_screen("decks_screen", self._new_decks_screen())
        self._replace_screen("collection_screen", self._new_collection_screen())

        self._lazy_load_decks()  # re-fetch each deck's contents in the background

    def _replace_screen(self, attr_name: str, new_widget: QWidget):
        """Swaps the screen stored at self.<attr_name> for `new_widget` in
        both the stack and the instance attribute, preserving the stack's
        page order and which page is currently visible. attr_name: e.g.
        "home_screen". new_widget: the freshly-built replacement screen."""
        old_widget = getattr(self, attr_name)
        was_current = self.stack.currentWidget() is old_widget
        index = self.stack.indexOf(old_widget)

        self.stack.insertWidget(index, new_widget)
        self.stack.removeWidget(old_widget)
        old_widget.deleteLater()
        if was_current:
            self.stack.setCurrentWidget(new_widget)

        setattr(self, attr_name, new_widget)

    def _lazy_load_decks(self):
        """Kicks off loading every deck's contents in the background, so
        startup (or a post-refresh/login/clear-cache rebuild) doesn't
        block the UI. Scheduled via QTimer.singleShot after __init__ and
        called again directly from _rebuild_data_screens()."""
        run_in_background(
            self._load_all_deck_contents,
            self._bg_tasks,
            on_finished=self._on_decks_loaded,
        )

    def _load_all_deck_contents(self):
        """Background-task body: loads every deck that isn't already
        loaded, cache-only first, falling back to a forced fetch if the
        cache is missing (e.g. cleared) or in an older format (see
        Deck.outdated). One deck failing to fetch doesn't stop the rest."""
        for deck in self.app.decks:
            try:
                deck.ensure_loaded(refetch_outdated=True)
            except Exception:
                pass  # one deck failing to fetch shouldn't block the rest

    def _on_decks_loaded(self, _result):
        """Background-task callback: refreshes the Decks screen's grid
        now that deck contents (format, in particular) are available.
        _result is unused (_load_all_deck_contents returns None)."""
        self._apply_tag_rules()  # the decks' cards count too
        # Trigger the decks screen to refresh now that data is available
        self.decks_screen.rebuild_grid()
        self._prefetch_images()

    def _apply_tag_rules(self):
        """Tags the cards that match a tag's rule (logic.tag_rules) — after
        the collection and decks are loaded or refreshed."""
        try:
            tag_rules.apply(self.app)
        except Exception:
            traceback.print_exc()  # (to the session log) — never stops loading

    def _prefetch_images(self):
        """Starts downloading every deck and collection image that isn't
        cached yet, in the background (see image_prefetch.py) — decks
        first, since they're fewer. Runs once deck contents are loaded:
        after startup and after every refresh/login/cache-clear rebuild
        (each restart cancels the previous run)."""
        self._image_prefetcher.start(image_prefetch.app_images(self.app.decks, self.app.collection.cards))
