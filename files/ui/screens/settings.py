"""SettingsScreen: a top bar, then the settings in four titled columns —
Moxfield (access, Sync with last-synced times, import from an export),
Cards (Tagger, Tag synergy, custom card images, the Search syntax guide), App
(Updates with the version, Logs) and Storage (the Cache card's switch per
clear_cache category, emitting clear_cache_requested for MainWindow;
Reset Upkeep, emitting reset_requested). Sub-pages (Sync log, Search
syntax, All tags, Custom card images) have a top bar with Back.
"""

import re

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QGridLayout, QLabel, QLineEdit, QMessageBox,
    QStackedWidget, QPlainTextEdit, QTextBrowser, QScrollArea,
)

from services import moxfield
from core import paths
from core import progress
from core import sync_log
from core.text_format import day, day_time, number
from models import tag_synergy
from ui.background import run_in_background
from ui.components.page_bar import TopBar
from ui.components.section_card import SECTION_WIDTH, SectionCard
from ui.flow_layout import FlowLayout
from ui.components.artist_proofs_panel import ArtistProofsPanel
from ui.components.tag_manager import TagManagerPanel
from ui.search_help import SEARCH_HELP_HTML
from ui.components.toggle_switch import ToggleSwitch
from ui.update_flow import version_label
from ui import theme

SYNC_KINDS = ("Collection", "Prices", "Decks", "Profile")
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")  # a date in the sync log
# the Cache card's switches: clear_cache.CATEGORIES name -> label
CACHE_CATEGORIES = {
    "collection": "Collection",
    "prices": "Prices",
    "decks": "Decks",
    "profile": "Profile (logs you out)",
    "images": "Images",
    "sets": "Set lists",
    "saved": "Saved decks",
    "sync_log": "Sync log",
    "updates": "Downloaded updates",
    "synergy": "Synergy downloads",
}
GROUP_SPACING = 28  # between the columns of sections (and their rows, when they wrap)
SECTION_SPACING = 16  # between the sections in a column


class SettingsScreen(QWidget):
    """User settings: cache controls, plus the Sync log and Search
    syntax sub-pages."""

    clear_cache_requested = Signal(list)  # clear_cache.CATEGORIES names (CACHE_CATEGORIES)
    reset_requested = Signal()  # Reset Upkeep (confirmed): delete the cache and all your data
    proofs_changed = Signal()  # artist proofs added / changed / removed
    refresh_requested = Signal()  # "Refresh all" (Sync section): profile, collection, prices, decks
    refresh_prices_requested = Signal()  # "Refresh prices" (Sync section): Scryfall only
    import_collection_requested = Signal()  # "Import collection (CSV)…" (Moxfield export)
    check_updates_requested = Signal()  # Updates → Check for updates
    install_update_requested = Signal()  # Updates → Update to vX (shown once one is found)
    tagger_requested = Signal()  # Tagger → Start tagging
    synergy_changed = Signal()  # Tag synergy → Calculate finished: new links saved

    def __init__(self, app=None):
        """Builds the main settings page and its sub-pages (Sync log,
        Search syntax) as pages of a stack, main page shown first."""
        super().__init__()
        self.app = app
        self._refreshing = False
        self._tasks = []  # background work kept alive (run_in_background)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._pages = QStackedWidget()
        layout.addWidget(self._pages)

        self._main_page = self._build_main_page()
        self._log_page = self._build_log_page()
        self._search_help_page = self._build_search_help_page()
        self._proofs_page = self._build_proofs_page()
        self._tags_page = self._build_tags_page()
        self._pages.addWidget(self._main_page)
        self._pages.addWidget(self._log_page)
        self._pages.addWidget(self._search_help_page)
        self._pages.addWidget(self._proofs_page)
        self._pages.addWidget(self._tags_page)

    def _build_main_page(self) -> QWidget:
        """The top-level settings page: a top bar, then the sections in
        titled columns side by side (wrapping in a narrow window)."""
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(TopBar("Settings"))

        groups = QWidget()
        groups.setObjectName("popoutBlock")  # transparent
        flow = FlowLayout(groups, margin=0, spacing=GROUP_SPACING)
        flow.setContentsMargins(40, 24, 40, 40)
        # in the order you'd need them: connect to Moxfield, your cards,
        # the app itself, then clearing / resetting (the risky part) last
        flow.addWidget(self._group("Moxfield", (
            self._build_moxfield_access_section(), self._build_sync_log_section(),
            self._build_import_section())))
        flow.addWidget(self._group("Cards", (
            self._build_tagger_section(), self._build_synergy_section(), self._build_proofs_section(),
            self._build_search_help_section())))
        flow.addWidget(self._group("App", (
            self._build_updates_section(), self._build_logs_section())))
        flow.addWidget(self._group("Storage", (
            self._build_cache_section(), self._build_reset_section())))

        # Scrollable — the sections don't all fit in a short window
        scroll = QScrollArea()
        scroll.setObjectName("decksScroll")  # transparent, borderless
        scroll.setWidgetResizable(True)
        scroll.setWidget(groups)
        outer.addWidget(scroll, 1)
        return page

    @staticmethod
    def _group(title: str, sections) -> QWidget:
        """A column: a small title, then its SectionCards stacked."""
        column = QWidget()
        column.setObjectName("popoutBlock")  # transparent
        column.setFixedWidth(SECTION_WIDTH)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SECTION_SPACING)
        heading = QLabel(title.upper())
        heading.setObjectName("settingsGroupTitle")
        layout.addWidget(heading)
        for section in sections:
            layout.addWidget(section)  # SectionCards: fixed height
        layout.addStretch()
        return column

    def _sub_page(self, title: str) -> tuple[QWidget, QVBoxLayout]:
        """A sub-page: a top bar with Back (to the main page) and its
        title, then a body layout for its content."""
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(TopBar(title, on_back=lambda: self._pages.setCurrentWidget(self._main_page)))
        body = QVBoxLayout()
        body.setContentsMargins(40, 20, 40, 40)
        body.setSpacing(16)
        outer.addLayout(body, 1)
        return page, body

    def _build_sync_log_section(self) -> QWidget:
        """The "Sync" card on the main page: Refresh all (everything from
        Moxfield, prices from Scryfall) and a button to the log sub-page."""
        section = SectionCard(
            "Sync",
            "Refresh all fetches your profile, collection and decks from Moxfield, and your "
            "collection's prices from Scryfall. Refresh prices only asks Scryfall — your cards "
            "stay as last synced or imported.")
        self._last_synced = QLabel()
        self._last_synced.setObjectName("settingsLabel")
        self._last_synced.setWordWrap(True)
        section.body.addWidget(self._last_synced)
        self._refresh_last_synced()
        section.add_button("View log", self._show_log_page, secondary=True)
        self._refresh_prices_btn = section.add_button("Refresh prices", self.refresh_prices_requested.emit,
                                                      secondary=True)
        self._refresh_all_btn = section.add_button("Refresh all", self.refresh_requested.emit)
        self._update_refresh_button()
        return section

    def _refresh_last_synced(self):
        """The Sync card's "Last synced" lines, one per kind."""
        self._last_synced.setText("<br>".join(
            f"{kind}: <span style='color:{theme.MUTED}'>{day_time(sync_log.last_success(kind) or 'never')}</span>"
            for kind in SYNC_KINDS))

    def _build_import_section(self) -> QWidget:
        """The "Import from Moxfield export" card: the backup for when
        Moxfield's API can't be reached."""
        section = SectionCard(
            "Import from Moxfield export",
            "If refreshing from Moxfield fails, bring your collection in from a file instead: on "
            "moxfield.com open your Collection → Export → CSV, then import that file here. Card "
            "data and prices come from Scryfall.")
        self._import_btn = section.add_button("Import collection (CSV)…", self.import_collection_requested.emit)
        return section

    def _build_moxfield_access_section(self) -> QWidget:
        """The "Moxfield access" card: the private user-agent Moxfield
        issued for Upkeep. Saved encrypted for this Windows user (see
        moxfield.py); once saved it is never shown again, only replaced
        or removed."""
        section = SectionCard(
            "Moxfield access",
            "Moxfield only answers Upkeep with the private user-agent they issued. Paste it here "
            "once: it is stored encrypted for your Windows account on this PC and never shown, "
            "logged or uploaded. Keep it secret — don't share it. Upkeep makes at most one "
            "Moxfield request per second, as Moxfield requires.")
        self._access_status = QLabel()
        self._access_status.setObjectName("settingsLabel")
        self._access_status.setWordWrap(True)
        section.body.addWidget(self._access_status)
        self._access_input = QLineEdit()
        self._access_input.setEchoMode(QLineEdit.Password)
        self._access_input.setPlaceholderText("Paste the user-agent from Moxfield")
        self._access_input.returnPressed.connect(self._save_moxfield_access)
        section.body.addWidget(self._access_input)
        self._access_remove_btn = section.add_button("Remove", self._remove_moxfield_access, secondary=True)
        self._access_save_btn = section.add_button("Save", self._save_moxfield_access)
        self._refresh_moxfield_access()
        return section

    def _refresh_moxfield_access(self):
        has = moxfield.has_user_agent()
        self._access_status.setText(
            "✓ Set up — Upkeep can reach Moxfield." if has
            else "Not set up — Upkeep won't contact Moxfield. You can still import a Moxfield export below.")
        self._access_input.clear()
        self._access_input.setPlaceholderText(
            "Paste a new user-agent to replace it" if has else "Paste the user-agent from Moxfield")
        self._access_remove_btn.setVisible(has)
        self._access_save_btn.setText("Replace" if has else "Save")

    def _save_moxfield_access(self):
        try:
            moxfield.set_user_agent(self._access_input.text())
        except ValueError as e:
            QMessageBox.warning(self, "Moxfield access", str(e))
            return
        except OSError as e:
            QMessageBox.warning(self, "Moxfield access", f"Couldn't save it: {e}")
            return
        self._refresh_moxfield_access()

    def _remove_moxfield_access(self):
        reply = QMessageBox.question(
            self, "Moxfield access",
            "Remove the saved user-agent? Upkeep then stops contacting Moxfield until you add it again.")
        if reply == QMessageBox.Yes:
            moxfield.clear_user_agent()
            self._refresh_moxfield_access()

    def set_refresh_enabled(self, enabled: bool):
        """Toggles the Sync / import buttons between normal and busy
        (disabled) — called by MainWindow around background syncs."""
        self._refreshing = not enabled
        self._update_refresh_button()

    def _update_refresh_button(self):
        """Disabled while logged out or refreshing. (This screen isn't
        rebuilt on login / logout, so it's re-checked whenever it's shown.)"""
        ready = bool(self.app and self.app.is_logged_in) and not self._refreshing
        for button in (self._refresh_all_btn, self._refresh_prices_btn, getattr(self, "_import_btn", None)):
            if button is not None:
                button.setEnabled(ready)
        self._refresh_all_btn.setText("Refreshing…" if self._refreshing else "Refresh all")

    def showEvent(self, event):
        super().showEvent(event)
        self._update_refresh_button()
        self._refresh_last_synced()

    def _build_logs_section(self) -> QWidget:
        """The "Logs" card: where session_log.py writes, and a button to
        open that folder."""
        section = SectionCard(
            "Logs",
            "Everything Upkeep reports while it runs — messages, errors, crashes — is written to "
            "current.log (this session) and previous.log (the one before). Handy when something goes wrong.")
        section.add_button("Open log folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.LOGS_DIR))))
        return section

    def _build_updates_section(self) -> QWidget:
        """The "Updates" card: this version, the last check's result, and
        Check for updates / Update now (MainWindow's UpdateFlow does the
        work, via the two signals)."""
        section = SectionCard(
            "Updates",
            "New versions come from the GitHub releases page; Upkeep checks for one every time "
            "it starts.")
        version = QLabel(f"Version <b>{version_label()}</b>")
        version.setObjectName("settingsLabel")
        section.body.insertWidget(1, version)  # under the title, above the description
        self._update_status = QLabel("Not checked yet.")
        self._update_status.setObjectName("settingsLabel")
        self._update_status.setWordWrap(True)
        section.body.addWidget(self._update_status)
        section.add_button("Check for updates", self.check_updates_requested.emit, secondary=True)
        self._install_update_btn = section.add_button("Update now", self.install_update_requested.emit)
        self._install_update_btn.hide()
        return section

    def set_update_status(self, text: str):
        self._update_status.setText(text)

    def show_update_available(self, release):
        self._install_update_btn.setText(f"Update to v{release.version}")
        self._install_update_btn.show()

    def _build_tagger_section(self) -> QWidget:
        """The "Tagger" card: tag your untagged cards one at a time."""
        section = SectionCard(
            "Tagger",
            "Go through the cards in your collection that have no tags yet (lands left out), one "
            "at a time, in random order: each opens in the card popout — tag it with the tag button, then "
            "Next card. Cards you skip don't come back until you start again. All tags lists "
            "every tag, where you can give each a parent tag and a short description.")
        section.add_button("All tags", lambda: self._pages.setCurrentWidget(self._tags_page), secondary=True)
        section.add_button("Start tagging", self.tagger_requested.emit)
        return section

    def _build_synergy_section(self) -> QWidget:
        """The "Tag synergy" card: when the links were last calculated, and
        Calculate (in the background, progress in the sidebar)."""
        section = SectionCard(
            "Tag synergy",
            "Measures which of your tags go together in real decks — every precon plus your own "
            "Moxfield decks (they count extra) — for the cards Home suggests beside the commander of the day. Downloads "
            "Scryfall's card texts and MTGJSON's precons the first time (about 430 MB), then "
            "takes under a minute.")
        self._synergy_status = QLabel()
        self._synergy_status.setObjectName("settingsLabel")
        self._synergy_status.setWordWrap(True)
        section.body.addWidget(self._synergy_status)
        self._synergy_btn = section.add_button("Calculate", self._on_calculate_synergy)
        self._update_synergy_status()
        return section

    def _update_synergy_status(self, text: str | None = None):
        if text is None:
            info = tag_synergy.summary()
            text = (f"Last calculated <b>{day(info['made'])}</b>: {info['links']} links between "
                    f"{info['tags']} tags, from {number(info['decks'])} decks"
                    if info else "Not calculated yet.")
        self._synergy_status.setText(text)

    def _on_calculate_synergy(self):
        """Runs logic.tag_synergy.calculate on a background thread."""
        self._synergy_btn.setEnabled(False)
        self._update_synergy_status("Calculating… (see the sidebar)")
        run_in_background(_calculate_synergy, self._tasks,
                          self._on_synergy_finished, self._on_synergy_failed)

    def _on_synergy_finished(self, _result=None):
        self._synergy_btn.setEnabled(True)
        self._update_synergy_status()
        self.synergy_changed.emit()

    def _on_synergy_failed(self, error=None):
        self._synergy_btn.setEnabled(True)
        self._update_synergy_status()
        QMessageBox.warning(self, "Tag synergy", f"Calculating tag synergy failed:\n{error}")

    def _build_tags_page(self) -> QWidget:
        """The All tags sub-page: back button + TagManagerPanel."""
        page, outer = self._sub_page("All tags")
        outer.addWidget(TagManagerPanel(self.app), 1)
        return page

    def _build_proofs_section(self) -> QWidget:
        """The "Artist proofs" card on the main page: what they are and a
        button to the management page."""
        section = SectionCard(
            "Custom card images",
            "Artist proofs, signed or altered cards — your own front and / or back image for a "
            "printing, shown instead of the normal image everywhere and flippable in showcases.")
        section.add_button("Edit cards", lambda: self._pages.setCurrentWidget(self._proofs_page))
        return section

    def _build_proofs_page(self) -> QWidget:
        """The Artist proofs sub-page: back button + ArtistProofsPanel."""
        page, outer = self._sub_page("Custom card images")

        self.proofs_panel = ArtistProofsPanel(self.app)
        self.proofs_panel.proofs_changed.connect(self.proofs_changed.emit)
        outer.addWidget(self.proofs_panel, 1)
        return page

    def _build_search_help_section(self) -> QWidget:
        """The "Search syntax" card on the main page: a one-line summary
        and a button that opens the full guide."""
        section = SectionCard(
            "Search syntax",
            "The Collection and deck card searches use Scryfall's syntax, "
            "e.g. t:creature c:g mv<=3. See every filter with examples.")
        section.add_button("Open guide", lambda: self._pages.setCurrentWidget(self._search_help_page))
        return section

    def _build_search_help_page(self) -> QWidget:
        """The Search syntax sub-page: back button + the guide."""
        page, outer = self._sub_page("Search syntax")

        guide = QTextBrowser()
        guide.setObjectName("searchHelp")
        guide.setOpenExternalLinks(True)
        guide.setHtml(SEARCH_HELP_HTML)
        outer.addWidget(guide, 1)

        return page

    def _build_log_page(self) -> QWidget:
        """The Sync log sub-page: back button, last-synced summary, and
        the full log (newest first). Filled in by _show_log_page each
        time it's opened, so it's never stale."""
        page, outer = self._sub_page("Sync log")

        self._last_synced_label = QLabel()
        self._last_synced_label.setObjectName("settingsLabel")
        outer.addWidget(self._last_synced_label)

        self._log_text = QPlainTextEdit()
        self._log_text.setObjectName("syncLogText")
        self._log_text.setReadOnly(True)
        self._log_text.setLineWrapMode(QPlainTextEdit.NoWrap)
        outer.addWidget(self._log_text, 1)

        return page

    def _show_log_page(self):
        """Reloads the log from disk and switches to the log sub-page."""
        rows = []
        for kind in SYNC_KINDS:
            when = sync_log.last_success(kind) or "never"
            rows.append(f"<b>{kind}:</b> {day_time(when)}")
        self._last_synced_label.setText("Last synced — " + " · ".join(rows))

        lines = sync_log.read_lines()
        self._log_text.setPlainText(
            "\n".join(_log_line(line) for line in reversed(lines)) if lines else "No syncs recorded yet."
        )
        self._pages.setCurrentWidget(self._log_page)

    def _build_cache_section(self) -> QWidget:
        """The "Cache" card: a switch per cache category (all off to start),
        two to a row, Select all, and Clear selected (after a confirm)."""
        section = SectionCard(
            "Cache",
            "Pick what to clear. Collection, prices, decks, profile, images and sets are fetched "
            "again from Moxfield and Scryfall (synergy downloads on the next Calculate); saved decks, archive "
            "flags and the sync log are gone.")
        grid = QGridLayout()
        grid.setContentsMargins(0, 4, 0, 4)
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(10)
        self._cache_toggles = {}
        for i, (name, label) in enumerate(CACHE_CATEGORIES.items()):
            row, col = divmod(i, 2)
            text = QLabel(label)
            text.setObjectName("settingsLabel")
            toggle = ToggleSwitch(checked=False)
            toggle.toggled.connect(self._update_clear_button)
            grid.addWidget(text, row, col * 2)
            grid.addWidget(toggle, row, col * 2 + 1)
            self._cache_toggles[name] = toggle
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(2, 1)
        section.body.addLayout(grid)
        self._select_all_btn = section.add_button("Select all", self._on_select_all, secondary=True)
        self._clear_btn = section.add_button("Clear selected", self._on_clear_clicked)
        self._update_clear_button()
        return section

    def _selected_cache(self) -> list[str]:
        return [name for name, toggle in self._cache_toggles.items() if toggle.isChecked()]

    def _update_clear_button(self, *_):
        """Clear selected only with something selected; Select all flips to
        Select none once everything is."""
        selected = self._selected_cache()
        self._clear_btn.setEnabled(bool(selected))
        everything = len(selected) == len(self._cache_toggles)
        self._select_all_btn.setText("Select none" if everything else "Select all")

    def _on_select_all(self):
        on = len(self._selected_cache()) < len(self._cache_toggles)
        for toggle in self._cache_toggles.values():
            toggle.setChecked(on)
        self._update_clear_button()

    def _on_clear_clicked(self):
        """Slot for "Clear selected": confirms, then emits
        clear_cache_requested with the selected categories and switches
        them off again."""
        targets = self._selected_cache()
        if not targets:
            return
        names = ", ".join(CACHE_CATEGORIES[t] for t in targets)
        reply = QMessageBox.question(self, "Clear cache", f"Clear {names}?")
        if reply != QMessageBox.Yes:
            return
        self.clear_cache_requested.emit(targets)
        for toggle in self._cache_toggles.values():
            toggle.setChecked(False)
        self._update_clear_button()
        self._refresh_last_synced()

    def _build_reset_section(self) -> QWidget:
        """The "Reset Upkeep" card: delete everything, after a warning."""
        section = SectionCard(
            "Reset Upkeep",
            "Deletes everything Upkeep keeps: the whole cache and all your own data — tags, game "
            "tracker, purchases, custom card images, showcases, price history, token printings and "
            "the saved Moxfield access and profile key. Upkeep then closes, and starts like the first time.")
        button = section.add_button("Reset everything…", self._on_reset_clicked)
        button.setObjectName("dangerButton")
        return section

    def _on_reset_clicked(self):
        box = QMessageBox(QMessageBox.Warning, "Reset Upkeep",
                          "Delete all of Upkeep's data, including your tags, games, purchases and "
                          "custom images? This can't be undone.", parent=self)
        reset = box.addButton("Reset everything", QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is reset:
            self.reset_requested.emit()


def _calculate_synergy():
    """Background: the tag synergy calculation, reporting into the sidebar."""
    from logic import tag_synergy as synergy  # numpy etc. only when it's used
    with progress.stage("Tag synergy") as stage:
        def report(text, done, total):
            stage.name = text.split("…")[0]  # "Downloading cards… 34 MB" -> "Downloading cards"
            if total > 100_000:  # a download, in bytes: count MB
                stage.name += " (MB)"
                done, total = done // 1_000_000, total // 1_000_000
            stage.update(done, total)
        return synergy.calculate(report=report)


def _log_line(line: str) -> str:
    """A sync log line for display: every date in it as day() shows it
    (the log itself keeps them ISO, YYYY-MM-DD)."""
    return _ISO_DATE.sub(lambda m: day(m.group(0)), line)
