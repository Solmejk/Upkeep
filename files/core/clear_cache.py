"""Clears cached data by category (CATEGORIES: collection, prices, decks,
profile, images, sets, saved, sync_log, updates, synergy — together every file in
the cache folder), and reset_app() deletes your own data as well.
Used both by the Settings screen's Cache / Reset cards and as a standalone
CLI: `python clear_cache.py [<category>|all]`.
"""

import os
import shutil

from core import paths
from core.paths import CACHE_DIR, DECKS_DIR, IMAGES_DIR


def clear_collection():
    """Deletes every cached collection_*.json file."""
    if not os.path.exists(CACHE_DIR):
        return
    for filename in os.listdir(CACHE_DIR):
        if filename.startswith("collection_") and filename.endswith(".json"):
            os.remove(os.path.join(CACHE_DIR, filename))
    print("Cleared collection cache.")


def clear_decks():
    """Deletes the cached deck list(s) (decks_*.json), any leftover
    single-deck cache files (deck_*.json), and the whole per-deck content
    folder (DECKS_DIR)."""
    if not os.path.exists(CACHE_DIR):
        return
    # Deck-list files at top level
    for filename in os.listdir(CACHE_DIR):
        if (filename.startswith("decks_") or filename.startswith("deck_")) and filename.endswith(".json"):
            os.remove(os.path.join(CACHE_DIR, filename))
    # Per-deck folder
    if DECKS_DIR.exists():
        shutil.rmtree(DECKS_DIR)
    print("Cleared deck caches.")


def clear_profile():
    """Deletes every cached user_*.json profile file. Note: this does not
    forget which username is logged in — that's session.py's job, handled
    separately by MainWindow._clear_cache when "profile" is cleared."""
    if not os.path.exists(CACHE_DIR):
        return
    for filename in os.listdir(CACHE_DIR):
        if filename.startswith("user_") and filename.endswith(".json"):
            os.remove(os.path.join(CACHE_DIR, filename))
    print("Cleared profile cache.")


def clear_images():
    """Deletes the entire cached-images folder (card art, commander art,
    profile pictures)."""
    if IMAGES_DIR.exists():
        shutil.rmtree(IMAGES_DIR)
    print("Cleared image cache.")


def _remove(*targets):
    """Deletes each file or folder in `targets` that exists."""
    for target in targets:
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
        elif target.exists():
            target.unlink()


def clear_prices():
    """Deletes the collection's cached Scryfall prices (fetched again on
    the next price refresh)."""
    _remove(paths.COLLECTION_PRICES_PATH)
    print("Cleared price cache.")


def clear_sets():
    """Deletes the set list and each opened set's cards (Set completion)."""
    _remove(paths.SETS_PATH, paths.SET_CARDS_DIR)
    print("Cleared set cache.")


def clear_saved():
    """Forgets the Availability Checker's saved decks and which decks are
    archived."""
    _remove(paths.SAVED_AVAILABILITY_DECKS_PATH, paths.DECK_STATES_PATH)
    print("Cleared saved decks and archive flags.")


def clear_sync_log():
    """Deletes the sync log (when each sync ran)."""
    _remove(paths.SYNC_LOG_PATH)
    print("Cleared sync log.")


def clear_updates():
    """Deletes downloaded app updates."""
    _remove(CACHE_DIR / "updates")
    print("Cleared downloaded updates.")


def clear_synergy():
    """Deletes the card and precon lists Tag synergy downloaded (fetched
    again on the next Calculate; the calculated links stay)."""
    _remove(CACHE_DIR / "tag_synergy")
    print("Cleared tag synergy downloads.")


CATEGORIES = {  # name (as Settings and the command line use it) -> what clears it
    "collection": clear_collection,
    "prices": clear_prices,
    "decks": clear_decks,
    "profile": clear_profile,
    "images": clear_images,
    "sets": clear_sets,
    "saved": clear_saved,
    "sync_log": clear_sync_log,
    "updates": clear_updates,
    "synergy": clear_synergy,
}


def clear(category: str):
    """Clears one cache category (a CATEGORIES name). Raises KeyError for
    an unknown one."""
    CATEGORIES[category]()


def clear_all():
    """Clears every cache category, then anything else left in the cache
    folder (the login, any file no category knows yet)."""
    for clear_category in CATEGORIES.values():
        clear_category()
    _remove(CACHE_DIR)


def reset_app():
    """Deletes everything Upkeep keeps — the whole cache and all your own
    data (tags, game tracker, purchases, custom images, showcases, price
    history, default token printings, Moxfield access…) — so the next
    start is like the first. The logs folder stays (this session writes
    to it)."""
    from services import moxfield, upkeep_server  # their keys may live in the system keychain
    moxfield.clear_user_agent()
    upkeep_server.clear_key()
    clear_all()
    _remove(paths.DATA_DIR)


if __name__ == "__main__":
    import sys
    target = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    if target == "all":
        clear_all()
    elif target in CATEGORIES:
        clear(target)
    else:
        print(f"Usage: python clear_cache.py [{'|'.join(CATEGORIES)}|all]")
        sys.exit(1)
