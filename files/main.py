"""Entry point for the GUI app. Starts the session log, builds the
QApplication and MainWindow, and wires up a clean-shutdown handler so
background image/deck-load threads don't get torn down mid-flight. Run
this file directly to launch the app (add --self-test to check a build
instead — see self_test.py).
"""

import sys

from core import paths


def main():
    """Builds and runs the application: loads the last-logged-in user (if
    any) from session.py, creates the QApplication/MainWindow, and blocks
    until the window closes."""
    # imported here, after the session log has started, so anything that
    # goes wrong while the app's modules load is in the log too
    from PySide6.QtCore import QThreadPool
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from core import session
    from app import MTGApp
    from ui.main_window import MainWindow
    from ui import theme

    mtg_app = MTGApp(session.get_saved_username())
    # No eager deck.load() — each deck loads on demand when its detail screen opens

    if sys.platform == "win32" and not getattr(sys, "frozen", False):
        # From source the process is python.exe: without an app id of its
        # own, the taskbar files the window under Python and shows Python's
        # (or a stale cached) icon instead of Upkeep's. The built Upkeep.exe
        # doesn't need one — the taskbar uses the exe's icon — and mustn't
        # get one: its Start Menu shortcut has none, so a pinned Upkeep
        # wouldn't group with its running window.
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Upkeep.Source")

    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName(paths.APP_NAME)
    qt_app.setWindowIcon(QIcon(str(paths.APP_ICON_PATH)))
    qt_app.setStyleSheet(theme.stylesheet())  # style.qss with the theme's colors

    window = MainWindow(mtg_app)
    window.showMaximized()
    # a later start of Upkeep brings this window forward (single_instance.py)
    from core import single_instance
    window._show_requests = single_instance.ShowRequests(lambda: single_instance.bring_to_front(window), parent=window)

    def _shutdown():
        # Background image/deck-load tasks (ui/image_loader.py, ui/background.py)
        # hold Qt signal objects that must not be destroyed while a worker
        # thread is still using them. Drop anything not yet started and let
        # the few still-running tasks finish before Qt tears down.
        pool = QThreadPool.globalInstance()
        pool.clear()
        pool.waitForDone()

    qt_app.aboutToQuit.connect(_shutdown)
    sys.exit(qt_app.exec())


if __name__ == "__main__":
    if "--self-test" in sys.argv:  # check a build without opening a window — see self_test.py
        from core import self_test
        sys.exit(self_test.run())
    # Only one Upkeep at a time — Moxfield's 1 request/second covers them
    # all (single_instance.py). Checked before the session log starts, so a
    # second start doesn't rotate the running Upkeep's log.
    from core import single_instance
    if single_instance.acquire() is None:
        if not single_instance.notify_running():
            from PySide6.QtWidgets import QApplication, QMessageBox
            _app = QApplication(sys.argv)
            QMessageBox.information(
                None, paths.APP_NAME,
                f"{paths.APP_NAME} is already running, or still closing. If no window shows up, "
                f"end {paths.APP_NAME} in Task Manager and start it again.")
        sys.exit(0)
    # your folder (files/ from source, %APPDATA% for the .exe) — see paths.py
    paths.USER_ROOT.mkdir(parents=True, exist_ok=True)
    from core import session_log
    session_log.start()  # logs/current.log (+ previous.log) — see session_log.py
    main()
