"""Tag rules: a tag's rule is a search (card_search syntax) and every card
it finds in your collection and decks gets the tag automatically — e.g.
Magecraft: o:/whenever you cast or copy an instant or sorcery/. Rules are
set in Settings → Tagger → All tags and stored with the tag
(models.card_tags); this runs them. MainWindow runs them all when the
collection and decks are loaded or refreshed, the All tags page runs one
when its rule is saved.
"""

from logic import card_search
from logic.availability import search_context
from models import card_tags


def check(rule: str):
    """Raises card_search.SearchError if the rule isn't a valid search."""
    card_search.compile_query(rule)


def _cards(app) -> list:
    cards = list(app.collection.cards) if app.collection else []
    for deck in app.decks:
        cards.extend(deck.cards)  # (decks not loaded yet have none)
    return cards


def apply(app, tags=None) -> dict[str, tuple[int, int]]:
    """Runs the rules of `tags` (default: every tag with a rule) over the
    collection and decks. Returns {tag: (cards added, cards removed)}.
    A rule that isn't a valid search is skipped."""
    rules = card_tags.tags_with_rules()
    if tags is not None:
        wanted = {t.lower() for t in tags}
        rules = {t: r for t, r in rules.items() if t.lower() in wanted}
    if not rules or app is None or not app.is_logged_in:
        return {}
    cards = _cards(app)
    checked = {c.name for c in cards}
    context = search_context(app)
    results = {}
    for tag, rule in rules.items():
        try:
            match = card_search.compile_query(rule, context)
        except card_search.SearchError:
            continue
        matching = {c.name for c in cards if match(c)}
        results[tag] = card_tags.apply_rule(tag, matching, checked)
    return results
