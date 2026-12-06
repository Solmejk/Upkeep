"""Formatting numbers for display, the same way everywhere: counted
words ("3 cards") and euro amounts ("€1,234.50")."""


def plural(count: int, word: str, plural_word: str | None = None) -> str:
    """"1 card" / "3 cards" (plural_word for irregular plurals,
    e.g. plural(n, "match", "matches"))."""
    return f"{count} {word if count == 1 else plural_word or word + 's'}"


def search_results(results: int, copies: int) -> str:
    """A search's count: "3 results · 7 cards" — the tiles shown, and the
    copies they stand for (a tile can be several copies of one printing)."""
    return f"{plural(results, 'result')} · {plural(copies, 'card')}"


def euro(amount: float, decimals: int = 2) -> str:
    """"€1,234.50": thousands separated, `decimals` places."""
    return f"€{amount:,.{decimals}f}"
