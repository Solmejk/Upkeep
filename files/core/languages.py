"""Language codes (Scryfall / Moxfield's: "en", "ja", …) and their
display names. Which language a copy is in: Copies.language (models.card);
which copies a deck uses: models.deck_languages.
"""

DEFAULT_LANGUAGE = "en"

LANGUAGE_NAMES = {
    "en": "English", "ja": "Japanese", "fr": "French", "de": "German",
    "es": "Spanish", "it": "Italian", "pt": "Portuguese", "ru": "Russian",
    "ko": "Korean", "zhs": "Chinese (Simplified)", "zht": "Chinese (Traditional)",
    "he": "Hebrew", "la": "Latin", "grc": "Ancient Greek", "ar": "Arabic",
    "sa": "Sanskrit", "ph": "Phyrexian",
}


def language_name(code: str) -> str:
    """"ja" -> "Japanese" (unknown codes are shown as-is, upper-cased)."""
    code = str(code or DEFAULT_LANGUAGE).lower()
    return LANGUAGE_NAMES.get(code, code.upper())
