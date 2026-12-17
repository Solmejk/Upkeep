"""Formatting for display, the same way everywhere: numbers ("1 234"),
counted words ("3 cards"), euro amounts ("€1 234.50") and dates
("16-12-2026")."""

from datetime import date as _date

DATE_FORMAT = "%d-%m-%Y"      # how every date is shown (saved data stays ISO: YYYY-MM-DD)
QT_DATE_FORMAT = "dd-MM-yyyy"  # the same, for Qt date pickers (QDateEdit.setDisplayFormat)
THOUSANDS_SEPARATOR = " "  # a space that doesn't break a line: "4 435", never "4" / "435"


def number(value: float, decimals: int = 0) -> str:
    """"1 234" / "1 234.50" (decimals places): thousands split by a space."""
    return f"{value:,.{decimals}f}".replace(",", THOUSANDS_SEPARATOR)


def percent(value: float, decimals: int = 0) -> str:
    """"1 234.5%" — `value` already in percent (12.5 for 12.5%), thousands
    split as number() does."""
    return f"{number(value, decimals)}%"


def plural(count: int, word: str, plural_word: str | None = None) -> str:
    """"1 card" / "3 cards" (plural_word for irregular plurals,
    e.g. plural(n, "match", "matches"))."""
    return f"{number(count)} {word if count == 1 else plural_word or word + 's'}"


def search_results(results: int, copies: int) -> str:
    """A search's count: "3 results · 7 cards" — the tiles shown, and the
    copies they stand for (a tile can be several copies of one printing)."""
    return f"{plural(results, 'result')} · {plural(copies, 'card')}"


def day(value) -> str:
    """A date for display, "16-12-2026" (DATE_FORMAT): from a date or an
    ISO string ("2026-12-16", or a timestamp "2026-12-16T10:00:00" — only
    the date is shown). Anything else (empty, unparseable) comes back as is."""
    if isinstance(value, _date):
        return value.strftime(DATE_FORMAT)
    try:
        return _date.fromisoformat(str(value)[:10]).strftime(DATE_FORMAT)
    except ValueError:
        return value


def day_time(value: str) -> str:
    """A timestamp for display, "16-12-2026 10:00:00": the date as day()
    shows it, then the time as given (from "2026-12-16 10:00:00" or
    "2026-12-16T10:00:00"). Anything else comes back as is."""
    text = str(value)
    shown = day(text[:10])
    if shown == text[:10]:  # not a date
        return value
    return f"{shown} {text[11:]}".rstrip()


def euro(amount: float, decimals: int = 2) -> str:
    """"€1 234.50": thousands split by a space, `decimals` places."""
    return f"€{number(amount, decimals)}"
