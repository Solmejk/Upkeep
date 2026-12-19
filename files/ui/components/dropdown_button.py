"""Dropdown buttons: an icon button that pops up a menu, its name as the
hover tooltip. One look for all of them (QToolButton in style.qss), built
here:

    dropdown_button     — the bare button (icon, menu on click).
    build_sort_button   — Sort: pick one of several sort modes.
    build_filter_button — Filter: switch filters on and off.
    build_toggles_button — the same for any set of switches (e.g. a deck's
                           counters on the phone), with set_toggles.
"""

from PySide6.QtCore import QSize
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QToolButton, QMenu

from core.paths import ASSETS_DIR
from ui.icon_utils import tinted_icon
from ui import theme

ICON_SIZE = 14


class _StayOpenMenu(QMenu):
    """A menu that stays open when a checkable entry is clicked, so several
    can be switched in one go (a click elsewhere / Esc closes it)."""

    def mouseReleaseEvent(self, event):
        action = self.activeAction()
        if action is not None and action.isCheckable() and action.isEnabled():
            action.trigger()
            return
        super().mouseReleaseEvent(event)


def set_icon_color(button: QToolButton, icon: str, color: str):
    """(Re)draws the button's `icon` asset in `color` — e.g. PRIMARY to
    show it's in effect (a filter is on)."""
    button.setIcon(tinted_icon(ASSETS_DIR / icon, color, size=ICON_SIZE))


def dropdown_button(text: str, icon: str, menu_class=QMenu) -> QToolButton:
    """A button showing the `icon` asset (e.g. "sort.png") with `text` as
    its tooltip, popping up its menu on click: a new, empty `menu_class` —
    fill it via button.menu()."""
    button = QToolButton()
    button.setText(text)  # (icon only on screen — QToolButton's default style)
    button.setToolTip(text)
    set_icon_color(button, icon, theme.TEXT)
    button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
    button.setPopupMode(QToolButton.InstantPopup)
    button.setMenu(menu_class(button))
    return button


def build_sort_button(modes: dict, current: str, on_changed) -> QToolButton:
    """modes: mode -> menu label, in menu order. current: the initially
    checked mode. on_changed(mode): called when another mode is picked."""
    button = dropdown_button("Sort", "sort.png")
    menu = button.menu()
    group = QActionGroup(menu)
    group.setExclusive(True)
    for mode, label in modes.items():
        action = QAction(label, menu)
        action.setCheckable(True)
        action.setChecked(mode == current)
        action.setData(mode)
        action.triggered.connect(lambda checked, m=mode: on_changed(m))
        group.addAction(action)
        menu.addAction(action)
    return button


def set_sort_mode(button: QToolButton, mode: str):
    """Checks `mode` in a build_sort_button's menu — when the mode was
    changed some other way (on_changed isn't called)."""
    for action in button.menu().actions():
        action.setChecked(action.data() == mode)


def build_filter_button(filters: dict, on_changed) -> QToolButton:
    """filters: key -> (menu label, initially on), in menu order.
    on_changed(key, on): called when a filter is switched. The menu stays
    open while filters are switched. The icon is PRIMARY while any is on,
    MUTED (quiet) while none is."""
    return build_toggles_button("Filter", "filter.png", filters, on_changed)


def build_toggles_button(text: str, icon: str, toggles: dict, on_changed, title: str = "") -> QToolButton:
    """Like build_filter_button, with its own tooltip `text` and `icon`
    asset; `title`, if given, heads the menu (greyed, not clickable)."""
    button = dropdown_button(text, icon, _StayOpenMenu)
    menu = button.menu()
    button.setProperty("toggles_icon", icon)
    if title:
        menu.addAction(title).setEnabled(False)
        menu.addSeparator()
    for key, (label, on) in toggles.items():
        action = QAction(label, menu)
        action.setCheckable(True)
        action.setChecked(on)
        action.setData(key)
        action.toggled.connect(lambda checked, k=key: on_changed(k, checked))
        action.toggled.connect(lambda _checked: _show_toggles_state(button))
        menu.addAction(action)
    _show_toggles_state(button)
    return button


def _show_toggles_state(button: QToolButton):
    on = any(a.isChecked() for a in button.menu().actions() if a.isCheckable())
    set_icon_color(button, button.property("toggles_icon"), theme.PRIMARY if on else theme.MUTED)


def set_toggles(button: QToolButton, keys_on):
    """Switches a build_toggles_button's entries to `keys_on` (on_changed
    isn't called: the change came from elsewhere, e.g. another deck)."""
    for action in button.menu().actions():
        if action.isCheckable():
            action.blockSignals(True)
            action.setChecked(action.data() in keys_on)
            action.blockSignals(False)
    _show_toggles_state(button)
