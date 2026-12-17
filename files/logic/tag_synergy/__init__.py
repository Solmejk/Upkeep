"""Tag synergy, calculated in Upkeep (Settings → Cards → Tag synergy):
which of your tags go together in real decks — see engine.py for how —
saved for the commander of the day's "Goes well with" cards
(models.tag_synergy, logic.commander_synergy).

    calculate(report)  downloads what's missing (sources.py), measures,
                       saves the links and returns them

DeckMaker's tag_synergy.py runs the same engine (sources + analyse) and
writes its text reports from the Analysis.
"""

from datetime import date

from core import paths
from logic.tag_synergy import engine, sources
from logic.tag_synergy.engine import STEPS, Analysis, analyse
from models import tag_synergy

__all__ = ["CACHE_DIR", "STEPS", "Analysis", "analyse", "calculate", "links_data", "sources"]

CACHE_DIR = paths.CACHE_DIR / "tag_synergy"  # the compact card / deck files (clear_cache "synergy")


def links_data(analysis: Analysis) -> dict:
    """The links as models.tag_synergy saves them."""
    return {
        "made": date.today().isoformat(),
        "decks": len(analysis.decks),
        "tags": len(analysis.tags),
        "links": [{"a": c["a"], "b": c["b"], "strength": round(float(c["strength"]), 1), "type": c["type"]}
                  for c in analysis.combined if c["strength"] > 0],
    }


def calculate(report=None, refresh: bool = False) -> dict:
    """Measures tag synergy on the precons + your cached Moxfield decks and
    saves the links (models.tag_synergy.save). Downloads the card / deck
    files first when they're missing or old (refresh: always). Slow (a
    minute or more, plus the downloads): run it on a background thread.
    report(text, done, total) hears how far it is. Returns the saved data."""
    oracle = sources.load_oracle_cards(CACHE_DIR, refresh, report)
    precons = sources.playable(sources.load_precons(CACHE_DIR, refresh, report))
    mine = sources.load_my_decks(paths.DECKS_DIR)
    data = links_data(engine.analyse(oracle, precons, mine, report=report))
    tag_synergy.save(data)
    return data
