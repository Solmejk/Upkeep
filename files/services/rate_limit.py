"""RateLimiter: keeps requests to an online service at a fixed pace,
across every thread of the app. Used by scryfall.py (2 per second) and
moxfield.py (Moxfield's strict 1 per second).
"""

import threading
import time


class RateLimiter:
    """Throttles calls to at most one per `interval` seconds, shared
    across threads: however many threads are waiting, the requests they
    send still land no closer together than that. Services ban IPs that
    go over their limits, so this is not optional."""

    def __init__(self, max_per_second: float | None = None, *, interval: float | None = None):
        """Give either max_per_second or interval (seconds between calls)."""
        if interval is None:
            interval = 1.0 / max_per_second
        self._interval = interval
        self._lock = threading.Lock()
        self._last = float("-inf")  # when the last caller was let through (monotonic)

    @property
    def interval(self) -> float:
        return self._interval

    def wait(self) -> float:
        """Blocks the calling thread until its turn: call immediately
        before each outbound request. Returns the moment it was let through
        (time.monotonic()).

        The wait happens while holding the lock, and the next turn counts
        from when the previous caller was actually let through, not from
        when it was due: a sleep that overshoots (a busy machine) then only
        delays the following callers, it can never squeeze two requests
        closer together than the interval."""
        with self._lock:
            delay = self._last + self._interval - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self._last = time.monotonic()
            return self._last
