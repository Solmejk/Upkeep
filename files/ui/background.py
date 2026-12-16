"""Generic "run this on a worker thread" helper (run_in_background), used
by every screen/window that does a blocking Moxfield/Scryfall call
without freezing the UI. See BackgroundTask's docstring for the
autoDelete/use-after-free pitfall this exists to avoid.
"""

import traceback

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot


class _WorkerSignals(QObject):
    """Signals can only live on QObject, not QRunnable — BackgroundTask
    owns one of these to report back to the main thread."""
    finished = Signal(object)  # result of fn()
    failed = Signal(str)


class BackgroundTask(QRunnable):
    """Runs fn() on a QThreadPool worker thread, reports back via signals.

    autoDelete is disabled: QThreadPool deletes QRunnables the instant run()
    returns, from the worker thread, which races the queued finished/failed
    signal's delivery to the main thread and crashes (use-after-free — see
    ImageLoader). Callers must keep a reference to the task alive; pass
    keep_alive_list to run_in_background to do that automatically.
    """

    def __init__(self, fn):
        """fn: a zero-argument callable to run on the worker thread."""
        super().__init__()
        self.fn = fn
        self.signals = _WorkerSignals()
        self.setAutoDelete(False)

    @Slot()
    def run(self):
        """Entry point QThreadPool calls on the worker thread: runs fn()
        and emits finished(result) or failed(str(exception))."""
        try:
            result = self.fn()
        except Exception as e:
            # the UI only gets the message; the full traceback goes to stderr,
            # so it's in the session log (session_log.py)
            traceback.print_exc()
            self.signals.failed.emit(str(e))
        else:
            self.signals.finished.emit(result)


_quick_pool = None  # see run_in_background(quick=True)


def _quick() -> QThreadPool:
    global _quick_pool
    if _quick_pool is None:
        _quick_pool = QThreadPool()
        _quick_pool.setMaxThreadCount(2)
    return _quick_pool


def run_in_background(fn, keep_alive_list, on_finished=None, on_failed=None, quick: bool = False):
    """Submit fn to the shared QThreadPool.

    keep_alive_list: a list the caller owns, holding task references for the
    caller's lifetime (required — see BackgroundTask for why).
    on_finished/on_failed should be bound methods of a QObject (e.g. a
    QWidget), not plain functions/lambdas — only those get correctly queued
    onto the main thread for cross-thread signal delivery.
    quick: run on a small pool of its own instead of the shared one — for
    a short fetch the user is waiting on, which would otherwise wait
    behind the card images (ImageLoader) and deck loads filling the
    shared pool's threads.
    """
    task = BackgroundTask(fn)
    keep_alive_list.append(task)
    if on_finished:
        task.signals.finished.connect(on_finished)
    if on_failed:
        task.signals.failed.connect(on_failed)
    (_quick() if quick else QThreadPool.globalInstance()).start(task)
    return task
