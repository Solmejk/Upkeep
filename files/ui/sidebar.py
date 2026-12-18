"""Sidebar: the left-hand navigation column — your Moxfield avatar and
username, the Upkeep account you're signed in to (clicking any of them
opens the account window), the page nav list MainWindow builds via
add_item(), and an "Update to vX" button when a new version is out.
"""

from PySide6.QtCore import Qt, Signal, QRect
from PySide6.QtGui import QPixmap, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QLabel, QProgressBar,
)

from core.image_cache import get_image_path
from ui.components.clickable_label import ClickableLabel
from ui.components.image_tile import make_placeholder


def make_circular(pixmap: QPixmap, size: int) -> QPixmap:
    """Crops and masks `pixmap` into a circle of side length `size`
    (scaling to fill, center-cropping any excess). Used for the sidebar
    avatar."""
    scaled = pixmap.scaled(
        size, size,
        Qt.KeepAspectRatioByExpanding,
        Qt.SmoothTransformation,
    )
    x = (scaled.width() - size) // 2
    y = (scaled.height() - size) // 2
    scaled = scaled.copy(QRect(x, y, size, size))

    result = QPixmap(size, size)
    result.fill(Qt.transparent)

    painter = QPainter(result)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)

    path = QPainterPath()
    path.addEllipse(0, 0, size, size)
    painter.setClipPath(path)

    painter.drawPixmap(0, 0, scaled)
    painter.end()

    return result


class Sidebar(QWidget):
    nav_changed = Signal(int)  # emitted with the clicked nav row's index
    login_requested = Signal()  # the avatar / names were clicked: open the account window
    update_requested = Signal()  # the "Update to vX" button (only shown when there's one)

    def __init__(self, app):
        """Builds the profile header and (initially empty) nav list.
        app: the MTGApp facade, used to populate the header immediately."""
        super().__init__()
        self.setObjectName("sidebar")
        self.setAttribute(Qt.WA_StyledBackground)  # paint its QSS background (a QWidget subclass doesn't by default)
        self.setFixedWidth(180)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._build_header(app))
        self._list = self._build_nav_list()
        layout.addWidget(self._list, 1)

        # Sync progress (progress.py) — shown only while a sync runs, from
        # any screen: what's being fetched, how far, about how long is left
        self._sync_box = QWidget()
        self._sync_box.setObjectName("syncStatus")
        sync_layout = QVBoxLayout(self._sync_box)
        sync_layout.setContentsMargins(16, 8, 16, 8)
        sync_layout.setSpacing(4)
        self._sync_label = QLabel()
        self._sync_label.setObjectName("syncStatusText")
        self._sync_label.setWordWrap(True)
        sync_layout.addWidget(self._sync_label)
        self._sync_bar = QProgressBar()
        self._sync_bar.setObjectName("syncStatusBar")
        self._sync_bar.setTextVisible(False)
        self._sync_bar.setFixedHeight(6)
        sync_layout.addWidget(self._sync_bar)
        self._sync_box.hide()
        layout.addWidget(self._sync_box)

        # Shown only when a newer version is out (ui/update_flow.py)
        self._update_btn = QPushButton()
        self._update_btn.setObjectName("sidebarUpdateButton")
        self._update_btn.setCursor(Qt.PointingHandCursor)
        self._update_btn.clicked.connect(self.update_requested.emit)
        # in its own box, hidden with the button — a bare layout would keep
        # its margins (a gap at the bottom) while the button is hidden
        self._update_box = QWidget()
        update_row = QHBoxLayout(self._update_box)
        update_row.setContentsMargins(16, 8, 16, 16)
        update_row.addWidget(self._update_btn)
        self._update_box.hide()
        layout.addWidget(self._update_box)

    def set_progress(self, snapshot):
        """snapshot: progress.snapshot() — (text, done, total), or None
        to hide the panel. total 0: a moving "busy" bar."""
        if snapshot is None:
            self._sync_box.hide()
            return
        text, done, total = snapshot
        self._sync_label.setText(text)
        if total:
            self._sync_bar.setRange(0, total)
            self._sync_bar.setValue(done)
        else:
            self._sync_bar.setRange(0, 0)
        self._sync_box.show()

    def show_update(self, version: str):
        """Shows the "Update to vX" button at the bottom."""
        self._update_btn.setText(f"Update to v{version}")
        self._update_btn.setToolTip("A new version of Upkeep is available")
        self._update_box.show()

    def _build_header(self, app) -> QWidget:
        """Builds the avatar + username block and populates it via
        refresh_profile(). Both are clickable (login_requested)."""
        header = QWidget()
        header.setObjectName("sidebarHeader")
        layout = QVBoxLayout(header)
        layout.setContentsMargins(16, 20, 16, 20)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignCenter)

        self._avatar = ClickableLabel()
        self._avatar.setObjectName("sidebarAvatar")
        self._avatar.setFixedSize(64, 64)
        self._avatar.setAlignment(Qt.AlignCenter)
        self._avatar.setCursor(Qt.PointingHandCursor)
        self._avatar.clicked.connect(self.login_requested.emit)

        self._name_label = ClickableLabel()
        self._name_label.setObjectName("sidebarUsername")
        self._name_label.setAlignment(Qt.AlignCenter)
        self._name_label.setCursor(Qt.PointingHandCursor)
        self._name_label.clicked.connect(self.login_requested.emit)

        self._account_label = ClickableLabel()  # your Upkeep account, when signed in
        self._account_label.setObjectName("sidebarAccount")
        self._account_label.setAlignment(Qt.AlignCenter)
        self._account_label.setCursor(Qt.PointingHandCursor)
        self._account_label.setWordWrap(True)
        self._account_label.clicked.connect(self.login_requested.emit)
        self._account_label.hide()

        layout.addWidget(self._avatar, alignment=Qt.AlignCenter)
        layout.addWidget(self._name_label)
        layout.addWidget(self._account_label)

        self.refresh_profile(app)

        return header

    def refresh_profile(self, app):
        """Re-read the profile pic/username — call after a cache clear,
        Moxfield refresh, or login so the sidebar doesn't need an app
        restart. Clicking the avatar/name opens the account window."""
        if app.is_logged_in:
            self._name_label.setText(app.username)
            img_path = get_image_path(app.user.profile_image_url, app.username)
            if img_path:
                raw = QPixmap(str(img_path))
                self._avatar.setPixmap(make_circular(raw, 64))
            else:
                self._avatar.setPixmap(make_placeholder(64, 64, 32))
        else:
            self._name_label.setText("Sign in")
            self._avatar.setPixmap(make_placeholder(64, 64, 32))

    def set_account(self, name: str):
        """The Upkeep account you're signed in to ("" when signed out)."""
        self._account_label.setText(f"Upkeep: {name}" if name else "")
        self._account_label.setToolTip("Your Upkeep account" if name else "")
        self._account_label.setVisible(bool(name))

    def set_login_pending(self, pending: bool):
        """Immediate feedback while a login fetch is in flight — it can take
        a few seconds (profile + collection + decks), and without this the
        UI looks unresponsive after submitting a username."""
        if pending:
            self._name_label.setText("Logging in…")

    def _build_nav_list(self) -> QListWidget:
        """Builds the (initially empty) nav list — pages are added later
        via add_item(), one per MainWindow._add_page() call."""
        nav = QListWidget()
        nav.setObjectName("sidebarList")
        nav.setFocusPolicy(Qt.NoFocus)
        nav.currentRowChanged.connect(self.nav_changed.emit)
        return nav

    def add_item(self, label: str):
        """Appends a nav entry labeled `label` (its row index becomes the
        page's index in MainWindow's stack)."""
        QListWidgetItem(label, self._list)

    def set_badge(self, index: int, label: str, count: int):
        """Shows "label (2)" on the nav row at `index` while something waits
        for the user there; just the label at 0."""
        self._list.item(index).setText(f"{label} ({count})" if count else label)

    def set_current(self, index: int):
        """Selects the nav row at `index`, switching the visible page."""
        self._list.setCurrentRow(index)
