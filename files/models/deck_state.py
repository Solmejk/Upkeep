"""Persists each deck's own settings — its active/archived flag, and the
counters the phone's life tracker shows for it — independent of the
deck's cached contents (clearing the deck cache doesn't forget them).
Keyed by deck_id in a single deck_states.json file.
"""

from core import cache_io
from core.paths import DECK_STATES_PATH

def _load_states() -> dict:
    """Reads the full deck_states.json file. Returns {} if it doesn't
    exist yet (no deck has ever been explicitly archived/reactivated)."""
    return cache_io.read_json(DECK_STATES_PATH) or {}

def _save_states(states: dict):
    """Overwrites deck_states.json with `states`."""
    cache_io.write_json(DECK_STATES_PATH, states, indent=2)

def is_active(deck_id: str) -> bool:
    """Whether `deck_id` is active. Default: True — only returns False if
    it was explicitly archived via set_active(deck_id, False)."""
    states = _load_states()
    return states.get(deck_id, {}).get("active", True)

# The counters the phone's life tracker knows (COUNTERS in the phone app's
# src/game/live.ts), and their names; the keys are what is sent.
TRACKER_COUNTERS = {"poison": "Poison", "tax": "Commander tax", "experience": "Experience",
                    "energy": "Energy", "rad": "Rad"}


def counters(deck_id: str) -> list[str]:
    """The counters the phone shows for `deck_id` even where it hides
    them (in TRACKER_COUNTERS order); [] by default."""
    chosen = _load_states().get(deck_id, {}).get("counters", [])
    return [key for key in TRACKER_COUNTERS if key in chosen]


def set_counters(deck_id: str, keys: list[str]):
    """Records the counters `deck_id` uses (keys of TRACKER_COUNTERS)."""
    states = _load_states()
    states.setdefault(deck_id, {})["counters"] = [key for key in TRACKER_COUNTERS if key in keys]
    _save_states(states)


def set_active(deck_id: str, active: bool):
    """Records `deck_id`'s active/archived state, creating its entry in
    deck_states.json if this is the first time it's been changed."""
    states = _load_states()
    if deck_id not in states:
        states[deck_id] = {}
    states[deck_id]["active"] = active
    _save_states(states)
