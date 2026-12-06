"""Clears cached data by category (collection/decks/profile/images).
Used both by the Settings screen's "Clear cache" checkboxes and as a
standalone CLI: `python clear_cache.py [collection|decks|profile|images|all]`.
"""

import os
import shutil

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


CATEGORIES = {  # name (as Settings and the command line use it) -> what clears it
    "collection": clear_collection,
    "decks": clear_decks,
    "profile": clear_profile,
    "images": clear_images,
}


def clear(category: str):
    """Clears one cache category (a CATEGORIES name). Raises KeyError for
    an unknown one."""
    CATEGORIES[category]()


def clear_all():
    """Clears every cache category."""
    for clear_category in CATEGORIES.values():
        clear_category()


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
