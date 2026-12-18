"""GameTrackerScreen: record games and see results. A top bar (Players…,
Record game); then your summary card (TrackerCard) and your Elo over
time; below, the Players table (games, wins, win %, Elo) and the Decks
table (owner, games, win %, Elo — borrowed games count for the owner's
deck), both sortable by clicking a header, and right of them every game,
newest first (click to edit, right-click to edit / delete). Clicking a
player's name (tables or games) opens their popout (player_clicked ->
MainWindow's PlayerModal); clicking a deck opens its popout (deck_clicked
-> TrackerDeckModal).
Other players' Moxfield decks get their commander looked up once
(_fetch_commanders), for the decks' commander pictures.
With an Upkeep account (Account…: ui.components.profile_dialog),
games recorded on phones arrive by themselves, the tables get a Global
column (Elo over everyone's games), and changing or deleting such a game
does so for everyone who played.
Data: models.game_tracker, models.profile; dialogs:
ui.components.game_dialog (record / edit) and players_dialog (manage
players).
"""

import html
import sys

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget, QTableWidgetItem,
    QHeaderView, QScrollArea, QFrame, QMenu, QMessageBox, QAbstractItemView,
)

from core.text_format import day, percent, plural
from models import game_tracker as gt
from models.profile import Profile
from services import moxfield, upkeep_server
from ui.background import run_in_background
from ui.components.clickable_label import ClickableLabel
from ui.components.game_dialog import GameDialog
from ui.components.players_dialog import PlayersDialog
from ui.components.page_bar import TopBar
from ui.components.line_chart import LineChart
from ui.components.titled import titled
from ui.components.tracker_card import TrackerCard
from ui import theme
from ui.layout_utils import clear_layout

WIN_COLOR = theme.WIN
MUTED = theme.MUTED
TEXT = theme.TEXT
GAMES_COLUMN_WIDTH = 440
ELO_CHART_HEIGHT = 268  # about as tall as the summary card beside it
SUMMARY_MAX_W = 540
TABLE_MAX_ROWS = 12  # taller tables scroll
PLAYER_ID_ROLE = Qt.UserRole + 1  # table cells naming a player carry their id
DECK_KEY_ROLE = Qt.UserRole + 2   # Decks table name cells carry the deck's key
NAME_COLUMN_MIN = 170  # player / deck names: at least this wide, else as wide as the longest…
NAME_COLUMN_MAX = 340  # …up to this; longer names end in "…" (the full name is in the tooltip)


def _name_label(text: str, color: str, bold: bool, on_click) -> ClickableLabel:
    """A clickable player name in the games log (ClickableLabel keeps the
    click, so the game card underneath doesn't also open its editor)."""
    label = ClickableLabel(text)
    label.setTextFormat(Qt.PlainText)  # names can come from phones: never read as HTML
    label.setToolTip("Click for their stats")
    weight = "bold" if bold else "normal"
    label.setStyleSheet(f"QLabel {{ color: {color}; font-weight: {weight}; background: transparent; }}"
                        f"QLabel:hover {{ text-decoration: underline; }}")
    label.clicked.connect(on_click)
    return label


class _GameRow(QFrame):
    """One game in the list: date, then one line per seat (winner in
    green with a ✓)."""

    def __init__(self, screen, game: gt.Game):
        super().__init__()
        self.setObjectName("settingsSection")
        self.setCursor(Qt.PointingHandCursor)
        self._screen, self._game = screen, game
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(4)

        players = screen.tracker.players
        head = f"<b>{html.escape(day(game.date))}</b>  <span style='color:{MUTED}'>· {plural(len(game.seats), 'player')}"
        head += " · no winner" if game.winner_id is None else ""
        head += f" · from {html.escape(game.shared['phone'])}" if game.shared else ""
        head += "</span>"
        top = QLabel(head)
        top.setObjectName("settingsLabel")
        top.setWordWrap(True)  # never wider than the (narrow) games column
        layout.addWidget(top)

        # one line per seat — fits the narrow column better than one long line.
        # Names (and a borrowed deck's owner) are clickable: that player's
        # popout. Clicking anywhere else on the card edits the game.
        def open_player(player_id):
            return lambda: screen.player_clicked.emit(player_id)

        for seat in game.seats:
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(4)
            won = seat.player_id == game.winner_id
            label = screen.player_label(players[seat.player_id])
            if won:
                line.addWidget(_name_label("✓ " + label, WIN_COLOR, True, open_player(seat.player_id)))
            else:
                line.addSpacing(16)  # lines up with the winner's name after its ✓
                line.addWidget(_name_label(label, TEXT, False, open_player(seat.player_id)))
            deck = QLabel((f"— {seat.deck.name}" if seat.deck.name else "") + (" ·" if seat.borrowed else ""))
            deck.setTextFormat(Qt.PlainText)
            deck.setStyleSheet(f"color: {MUTED}; background: transparent;")
            line.addWidget(deck)
            if seat.borrowed:  # e.g. "— Edgar Markov · Solmejk's"
                owner = players[seat.owner_id].display_name + "'s"
                line.addWidget(_name_label(owner, MUTED, False, open_player(seat.owner_id)))
            line.addStretch()
            layout.addLayout(line)
        if game.notes:
            notes = QLabel(html.escape(game.notes))
            notes.setObjectName("settingsDescription")
            notes.setWordWrap(True)
            layout.addWidget(notes)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._screen.edit_game(self._game.id)
        elif event.button() == Qt.RightButton:
            self._screen.game_menu(self._game.id, event.globalPosition().toPoint())


class _SortItem(QTableWidgetItem):
    """A cell that sorts by its Qt.UserRole value — numbers as numbers
    ("67%" by 0.67), names case-insensitively."""

    def __lt__(self, other):
        a, b = self.data(Qt.UserRole), other.data(Qt.UserRole)
        if a is not None and b is not None and type(a) is type(b):
            return a < b
        return super().__lt__(other)


def _cell(text: str, sort_value, color: str = TEXT, align=Qt.AlignCenter, tooltip: str = "") -> _SortItem:
    item = _SortItem(text)
    item.setData(Qt.UserRole, sort_value)
    item.setTextAlignment(align | Qt.AlignVCenter)
    item.setForeground(QColor(color))
    if tooltip:
        item.setToolTip(tooltip)
    return item


def _name_cell(text: str, color: str = TEXT, tooltip: str = "") -> _SortItem:
    return _cell(text, text.lower(), color, Qt.AlignLeft, tooltip)


def _global_cell(rating: dict | None) -> _SortItem:
    """The Global column: the Elo over everyone's games (Profile.player_rating
    / deck_rating), "–" for who isn't rated there."""
    if rating is None:
        return _cell("–", -1.0, MUTED, tooltip="No games with a profile on Upkeep's server")
    return _cell(f"{rating['elo']:.0f}", float(rating["elo"]), theme.elo_color(rating["elo"]),
                 tooltip=f"{plural(rating['games'], 'game')} recorded on phones")


def _stats_table(headers: list) -> QTableWidget:
    """A themed, read-only, sortable stats table (style: QTableWidget#statsTable),
    sized to its columns (see GameTrackerScreen._fill_table)."""
    table = QTableWidget(0, len(headers))
    table.setObjectName("statsTable")
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(34)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionMode(QAbstractItemView.NoSelection)
    table.setFocusPolicy(Qt.NoFocus)
    table.setShowGrid(False)
    table.setAlternatingRowColors(True)
    table.setWordWrap(False)
    table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    header = table.horizontalHeader()
    header.setHighlightSections(False)
    header.setDefaultAlignment(Qt.AlignCenter)
    header.setSectionResizeMode(QHeaderView.Fixed)  # widths set in _fill_table / _match_widths
    header.setMinimumSectionSize(48)
    header.setStretchLastSection(False)
    return table


class GameTrackerScreen(QWidget):
    player_clicked = Signal(str)  # a player's name was clicked (their id)
    deck_clicked = Signal(object)  # a deck in the Decks table was clicked (its DeckStats.key)
    account_requested = Signal()  # Account…: MainWindow opens the account window

    def __init__(self, app, profile_sync=None):
        """profile_sync: ui.profile_sync.ProfileSync; None (or a build
        without a server address) leaves everything about profiles out."""
        super().__init__()
        self.app = app
        self._sync = profile_sync if profile_sync is not None and profile_sync.available else None
        self.tracker = gt.GameTracker()
        self._bg_tasks = []
        self._commanders_asked = set()  # deck ids looked up this session (found or not)

        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)

        top_bar = TopBar("Game Tracker")
        self._profile_btn = QPushButton("Account…")
        self._profile_btn.setObjectName("backButton")
        self._profile_btn.setToolTip("Your Upkeep account: phones, guests, devices and global Elo")
        self._profile_btn.clicked.connect(self._open_profile)
        self._profile_btn.setVisible(self._sync is not None)
        top_bar.add(self._profile_btn)
        players_btn = QPushButton("Players…")
        players_btn.setObjectName("backButton")
        players_btn.clicked.connect(self._open_players)
        top_bar.add(players_btn)
        record_btn = QPushButton("Record game")
        record_btn.clicked.connect(self._record_game)
        top_bar.add(record_btn)
        page.addWidget(top_bar)

        outer = QVBoxLayout()
        outer.setContentsMargins(40, 24, 40, 30)
        outer.setSpacing(16)
        page.addLayout(outer, 1)

        outer.addWidget(self._build_questions())

        # Top: my summary card, then my Elo over time (one point per game)
        top = QHBoxLayout()
        top.setSpacing(28)
        self._elo_chart = LineChart(money=False, by_index=True,
                                    empty_text="Your Elo shows here once you've played a game.")
        self._elo_chart.setFixedHeight(ELO_CHART_HEIGHT)
        chart_block, _ = titled("My Elo over time", self._elo_chart)
        self._summary = TrackerCard(self, heading="Your stats")
        self._summary.setMaximumWidth(SUMMARY_MAX_W)
        top.addWidget(self._summary, 0, Qt.AlignTop)
        top.addWidget(chart_block, 1, Qt.AlignTop)
        outer.addLayout(top)
        outer.addSpacing(8)

        body = QHBoxLayout()
        body.setSpacing(28)

        # Right of the tables: the games log (narrow)
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        self._games_title = QLabel("Games")
        self._games_title.setObjectName("settingsSectionTitle")
        left.addWidget(self._games_title)
        scroll = QScrollArea()
        scroll.setObjectName("decksScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        container = QWidget()
        self._games_layout = QVBoxLayout(container)
        self._games_layout.setContentsMargins(0, 0, 8, 0)
        self._games_layout.setSpacing(8)
        scroll.setWidget(container)
        left.addWidget(scroll, 1)
        left_box = QWidget()
        left_box.setLayout(left)
        left_box.setFixedWidth(GAMES_COLUMN_WIDTH)

        # Left: the stats tables
        right = QVBoxLayout()
        right.setSpacing(10)
        players_title = QLabel("Players")
        players_title.setObjectName("settingsSectionTitle")
        right.addWidget(players_title)
        self._players_table = _stats_table(["#", "Player", "Games", "Wins", "Win %", "Elo", "Global"])
        self._players_table.cellClicked.connect(lambda r, c: self._on_cell_clicked(self._players_table, r, c))
        right.addWidget(self._players_table, alignment=Qt.AlignLeft)  # spare width stays empty

        right.addSpacing(14)
        decks_title = QLabel("Decks")
        decks_title.setObjectName("settingsSectionTitle")
        right.addWidget(decks_title)
        self._decks_table = _stats_table(["#", "Deck", "Owner", "Games", "Win %", "Elo", "Global"])
        self._decks_table.cellClicked.connect(lambda r, c: self._on_cell_clicked(self._decks_table, r, c))
        right.addWidget(self._decks_table, alignment=Qt.AlignLeft)
        self._no_stats = QLabel("The tables fill in once games are recorded.")
        self._no_stats.setObjectName("settingsDescription")
        right.addWidget(self._no_stats)
        right.addStretch()
        body.addLayout(right)
        body.addWidget(left_box)
        body.addStretch(1)

        outer.addLayout(body, 1)
        if self._sync is not None:
            self._sync.changed.connect(self._on_synced)
        self.reload()

    def _build_questions(self) -> QFrame:
        """The bar that says a phone or a friend waits for an answer
        (filled in and shown by reload)."""
        self._questions = QFrame()
        self._questions.setObjectName("settingsSection")
        row = QHBoxLayout(self._questions)
        row.setContentsMargins(20, 10, 14, 10)
        self._questions_text = QLabel()
        self._questions_text.setObjectName("settingsLabel")
        self._questions_text.setWordWrap(True)
        row.addWidget(self._questions_text, 1)
        review = QPushButton("Review…")
        review.clicked.connect(self._open_profile)
        row.addWidget(review)
        self._questions.hide()
        return self._questions

    # --------------------------------------------------------- display
    def player_label(self, player: gt.Player) -> str:
        return f"{player.display_name} (you)" if self.app.is_me(player) else player.display_name

    def showEvent(self, event):
        """Re-reads from disk each time the tab opens (cheap, keeps it fresh)."""
        super().showEvent(event)
        self.reload()
        if self._sync is not None:
            self._sync.refresh_if_old()

    def _on_synced(self):
        if self.isVisible():  # else it's re-read when opened
            self.reload()

    def _show_questions(self):
        """The bar and the Profile… button's count."""
        waiting = self._profile.questions if self._sync is not None else 0
        self._questions.setVisible(bool(waiting))
        self._profile_btn.setText(f"Account ({waiting})…" if waiting else "Account…")
        phones = [p for p in self._profile.phones if p["status"] == "pending"]
        texts = []
        if phones:
            games = sum(p["waiting"] for p in phones)
            names = ", ".join(p["name"] for p in phones)
            texts.append(f"{names} {'wants' if len(phones) == 1 else 'want'} to record your games"
                         + (f" ({plural(games, 'game')} waiting)" if games else "") + ".")
        if self._profile.offers:
            names = ", ".join(o["offered_by"] for o in self._profile.offers)
            texts.append(f"{names} handed over games you played as a guest.")
        self._questions_text.setText(html.escape(" ".join(texts)))

    # ------------------------------------------------- commanders (Moxfield)
    def _fetch_commanders(self):
        """Other players' Moxfield decks are recorded from their deck list,
        which doesn't say the commander: looks each one up once (one
        Moxfield request a deck, in the background; skipped without
        Moxfield access) and saves it in the games, for the decks'
        commander pictures."""
        if not moxfield.has_user_agent():
            return
        own = {d.deck_id for d in self.app.decks}  # yours: known from your loaded decks
        ids = [i for i in self.tracker.moxfield_decks_without_commander()
               if i not in own and i not in self._commanders_asked]
        if not ids:
            return
        self._commanders_asked.update(ids)
        run_in_background(lambda: _look_up_commanders(ids), self._bg_tasks,
                          on_finished=self._on_commanders)

    def _on_commanders(self, found: dict):
        """found: {deck id: commander} — saved, then the screen is refreshed."""
        if not found:
            return
        tracker = gt.GameTracker()  # fresh from disk: a game may have been recorded meanwhile
        for deck_id, commander in found.items():
            tracker.set_commander(deck_id, commander)
        self.reload()

    def reload(self):
        self.tracker = gt.GameTracker()
        self._profile = Profile()
        self._show_questions()
        for table in (self._players_table, self._decks_table):
            table.setColumnHidden(table.columnCount() - 1, not (self._sync is not None and self._profile.exists))
        self._fill_players()
        self._fill_decks()
        self._match_widths()
        me = next((p for p in self.tracker.players.values() if self.app.is_me(p)), None)
        self._summary.refresh()
        self._elo_chart.set_points(self.tracker.player_elo_history(me.id) if me else [])
        self._fetch_commanders()

        clear_layout(self._games_layout)
        games = self.tracker.games_sorted()
        self._games_title.setText(f"Games ({len(games)})" if games else "Games")
        if not games:
            empty = QLabel("No games yet — click Record game to add the first one.")
            empty.setObjectName("settingsDescription")
            empty.setWordWrap(True)
            self._games_layout.addWidget(empty)
        for game in games:
            self._games_layout.addWidget(_GameRow(self, game))
        self._games_layout.addStretch()

        has_stats = bool(games)
        for w in (self._players_table, self._decks_table):
            w.setVisible(has_stats)
        self._no_stats.setVisible(not has_stats)

    def _fill_table(self, table: QTableWidget, rows: list):
        """rows: [[cell per column after "#"]], in rank order. The table is
        as tall as its rows (scrolls past TABLE_MAX_ROWS) and as wide as its
        columns — _match_widths then evens the two tables out."""
        table.setSortingEnabled(False)
        table.setRowCount(len(rows))
        for r, cells in enumerate(rows):
            table.setItem(r, 0, _cell(str(r + 1), r + 1, MUTED))
            for c, item in enumerate(cells, start=1):
                table.setItem(r, c, item)
        table.setSortingEnabled(True)
        table.sortItems(0, Qt.AscendingOrder)  # rank order (also resets an earlier click-sort)
        visible = min(len(rows), TABLE_MAX_ROWS)
        table.setFixedHeight(table.horizontalHeader().sizeHint().height()
                             + visible * table.verticalHeader().defaultSectionSize() + 4)
        # as wide as its columns (name column at least NAME_COLUMN_MIN) — not the whole screen
        table.resizeColumnsToContents()
        table.setColumnWidth(1, max(NAME_COLUMN_MIN, min(table.columnWidth(1), NAME_COLUMN_MAX)))
        table.setFixedWidth(self._natural_width(table))

    @staticmethod
    def _natural_width(table: QTableWidget) -> int:
        width = sum(table.columnWidth(c) for c in range(table.columnCount())) + 2 * table.frameWidth()
        if table.rowCount() > TABLE_MAX_ROWS:
            width += table.verticalScrollBar().sizeHint().width()
        return width

    def _match_widths(self):
        """Both tables as wide as the wider one (usually Decks, with its
        Owner column); the narrower one's name column takes the difference
        — so they line up, and both grow when a long name appears."""
        tables = (self._players_table, self._decks_table)
        widths = [self._natural_width(t) for t in tables]
        target = max(widths)
        for table, width in zip(tables, widths):
            if width < target:
                table.setColumnWidth(1, table.columnWidth(1) + target - width)
            table.setFixedWidth(target)

    def _on_cell_clicked(self, table: QTableWidget, row: int, col: int):
        """A player's name (Players table) or a deck's owner (Decks table):
        that player's popout. A deck's name: that deck's popout."""
        item = table.item(row, col)
        if item is None:
            return
        if item.data(PLAYER_ID_ROLE):
            self.player_clicked.emit(item.data(PLAYER_ID_ROLE))
        elif item.data(DECK_KEY_ROLE):
            self.deck_clicked.emit(tuple(item.data(DECK_KEY_ROLE)))

    @staticmethod
    def _player_cell(item: QTableWidgetItem, player_id: str) -> QTableWidgetItem:
        item.setData(PLAYER_ID_ROLE, player_id)
        item.setToolTip((item.toolTip() + " — " if item.toolTip() else "") + "click for their stats")
        return item

    def _fill_players(self):
        rows = []
        for s in (s for s in self.tracker.player_stats() if s.games):
            rows.append([
                self._player_cell(_name_cell(self.player_label(s.player), tooltip=s.player.full_name),
                                  s.player.id),
                _cell(str(s.games), s.games),
                _cell(str(s.wins), s.wins),
                _cell(percent(s.win_rate * 100), s.win_rate),
                _cell(f"{s.elo:.0f}", s.elo, theme.elo_color(s.elo)),
                _global_cell(self._profile.player_rating(s.player)),
            ])
        self._fill_table(self._players_table, rows)

    def _fill_decks(self):
        rows = []
        for s in self.tracker.deck_stats():
            others = sorted(self.tracker.players[p].display_name for p in s.played_by if p != s.owner.id)
            tip = s.deck.name + (f" — also played by {', '.join(others)}" if others else "")
            deck_cell = _name_cell(s.deck.name, tooltip=tip + " — click for its stats")
            deck_cell.setData(DECK_KEY_ROLE, list(s.key))
            rows.append([
                deck_cell,
                self._player_cell(_name_cell(self.player_label(s.owner), color=MUTED), s.owner.id),
                _cell(str(s.games), s.games),
                _cell(percent(s.win_rate * 100), s.win_rate),
                _cell(f"{s.elo:.0f}", s.elo, theme.elo_color(s.elo)),
                _global_cell(self._profile.deck_rating(s)),
            ])
        self._fill_table(self._decks_table, rows)

    # --------------------------------------------------------- actions
    def _record_game(self):
        if GameDialog(self, self.app, self.tracker).exec():
            self.reload()

    def edit_game(self, game_id: str):
        game = self.tracker.game(game_id)
        if game.shared and self._sync is None:
            return  # no server to change it on
        mine = next((p.id for p in self.tracker.players.values() if self._profile.id in p.server_ids), None)
        dialog = GameDialog(self, self.app, self.tracker, game, my_player_id=mine)
        if not dialog.exec():
            return
        if not game.shared:
            self.reload()
        elif dialog.shared_change:
            self._change_shared(lambda: upkeep_server.change_game(game_id, dialog.shared_change))

    def _change_shared(self, action):
        """Changes a game on the server, then fetches the result."""
        self.setEnabled(False)

        def done(_result, error):
            self.setEnabled(True)
            self._sync.refresh()
            if error is not None:
                QMessageBox.warning(self, "Change game", str(error))
        self._sync.send(action, done)

    def game_menu(self, game_id: str, pos):
        menu = QMenu(self)
        edit = menu.addAction("Edit game…")
        delete = menu.addAction("Delete game")
        picked = menu.exec(pos)
        if picked is edit:
            self.edit_game(game_id)
        elif picked is delete:
            game = self.tracker.game(game_id)
            text = f"Delete the game from {day(game.date)}?"
            if game.shared:
                text += "\nIt was recorded on a phone, so it is deleted for everyone who played."
            if QMessageBox.question(self, "Delete game", text) != QMessageBox.Yes:
                return
            if game.shared:
                self._change_shared(lambda: upkeep_server.delete_game(game_id))
            else:
                self.tracker.delete_game(game_id)
                self.reload()

    def _open_profile(self):
        """The account window: MainWindow opens it (account_requested), so
        it has the Moxfield card; reloads this screen after."""
        self.account_requested.emit()

    def _open_players(self):
        PlayersDialog(self, self.app, self.tracker).exec()
        self.reload()


# ------------------------------------------------------------------ launcher
def _look_up_commanders(deck_ids: list) -> dict:
    """(Worker thread.) {deck id: commander} for the decks Moxfield knows a
    commander for — one request each (moxfield._get keeps them 1.5 s apart);
    a deck that fails (deleted, private, ...) is skipped."""
    found = {}
    for deck_id in deck_ids:
        try:
            commander = gt.fetch_moxfield_commander(deck_id)
        except Exception as e:  # network / Moxfield errors: try again next session
            print(f"Game Tracker: couldn't look up the commander of Moxfield deck {deck_id} ({e})",
                  file=sys.stderr)
            continue
        if commander:
            found[deck_id] = commander
    return found
