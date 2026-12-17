"""The decks tag synergy is measured on, and the card data to tag them:

  - Scryfall's "Oracle Cards" bulk file (every card's rules text, ~160 MB),
    kept as a compact {name: card} file;
  - MTGJSON's AllDeckFiles.zip (every official preconstructed deck:
    Commander precons, Jumpstart, theme / intro / challenger decks …,
    ~270 MB), kept as a compact deck list;
  - your own Moxfield decks, from Upkeep's deck cache.

The compact files live in `cache_dir` (Upkeep: cache/tag_synergy) and are
downloaded again once they're MAX_AGE_DAYS old (or with refresh=True);
the big downloads themselves are deleted once read.

report(text, done, total) — optional — hears how a download is going.
"""

import gzip
import json
import time
import zipfile
from collections import Counter
from pathlib import Path

from core.download import download_file
from services import mtgjson, scryfall

MAX_AGE_DAYS = 30  # the precons and card texts barely change: fetch them again monthly
# MTGJSON "decks" that aren't built to be played: promos, card piles, land packs
NOT_DECKS = {"secret lair drop", "mtgo redemption", "box set", "bundle land pack", "deck builder's toolkit",
             "san diego comic con promos", "arena promotional deck", "addon", "dandan deck", "halfdeck",
             "booster battle pack packet", "welcome booster", "demo deck", "sample deck"}
SKIPPED_LAYOUTS = ("token", "double_faced_token", "emblem", "art_series")


def _fresh(path: Path, refresh: bool) -> bool:
    return path.exists() and not refresh and time.time() - path.stat().st_mtime < MAX_AGE_DAYS * 86400


def _download(url: str, target: Path, what: str, report, headers: dict):
    def progress(done, total):
        if report:
            report(f"Downloading {what}… {done / 1e6:.0f} MB", done, total or done)
    download_file(url, target, headers=headers, progress=progress, timeout=60)


def _read_cards(path: Path):
    """The cards in a Scryfall bulk file: .jsonl(.gz) — one card per line —
    or the older single JSON list."""
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as f:
        if ".jsonl" in path.name:
            for line in f:
                if line.strip():
                    yield json.loads(line)
        else:
            yield from json.load(f)


def load_oracle_cards(cache_dir: Path, refresh: bool = False, report=None) -> dict:
    """{name: card (as a collection entry's "card")} for every real card,
    also under each face's name (MTGJSON sometimes names only the front)."""
    compact = cache_dir / "oracle_compact.json"
    if _fresh(compact, refresh):
        return json.loads(compact.read_text(encoding="utf-8"))
    url = scryfall.oracle_cards_download()
    raw = cache_dir / Path(url).name
    _download(url, raw, "card texts from Scryfall", report, scryfall.HEADERS)
    if report:
        report("Reading the card texts…", 0, 0)
    cards = {}
    for sc in _read_cards(raw):
        if sc.get("layout") in SKIPPED_LAYOUTS or sc.get("set_type") == "memorabilia":
            continue
        card = scryfall.as_collection_card(sc)
        cards[card["name"]] = card
        for face in sc.get("card_faces") or []:
            cards.setdefault(face.get("name", ""), card)
    compact.write_text(json.dumps(cards), encoding="utf-8")
    raw.unlink()  # the compact file is all that's needed
    return cards


def load_precons(cache_dir: Path, refresh: bool = False, report=None) -> list[dict]:
    """[{name, type, code, date, cards: {name: count}}] — every MTGJSON deck."""
    compact = cache_dir / "decks_compact.json"
    if _fresh(compact, refresh):
        return json.loads(compact.read_text(encoding="utf-8"))
    raw = cache_dir / "AllDeckFiles.zip"
    _download(mtgjson.ALL_DECKS_URL, raw, "precon decks from MTGJSON", report, mtgjson.HEADERS)
    decks = []
    with zipfile.ZipFile(raw) as z:
        for name in z.namelist():
            if not name.endswith(".json"):
                continue
            data = json.loads(z.read(name)).get("data") or {}
            cards = Counter()
            for board in ("commander", "mainBoard"):
                for c in data.get(board) or []:
                    cards[c.get("name", "")] += int(c.get("count", 1) or 1)
            if cards:
                decks.append({"name": data.get("name", name), "type": data.get("type", "?"),
                              "code": data.get("code", ""), "date": data.get("releaseDate", ""),
                              "cards": dict(cards)})
    compact.write_text(json.dumps(decks), encoding="utf-8")
    raw.unlink()
    return decks


def playable(precons: list[dict], types: str = "") -> list[dict]:
    """The precons to measure on: only those of `types` (comma separated
    MTGJSON deck types) when given, else all but NOT_DECKS."""
    if types:
        wanted = {t.strip().lower() for t in types.split(",")}
        return [d for d in precons if d["type"].lower() in wanted]
    return [d for d in precons if d["type"].lower() not in NOT_DECKS]


def load_my_decks(decks_dir: Path) -> list[dict]:
    """Your Moxfield decks from the deck cache (one JSON per deck), as
    {name, type: "Your deck", cards: {name: count}}."""
    decks = []
    for f in sorted(decks_dir.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        cards = Counter()
        for c in d.get("cards") or []:
            cards[c.get("name", "")] += int(c.get("quantity", 1) or 1)
        if cards:
            decks.append({"name": d.get("name", f.stem), "type": "Your deck", "code": "", "date": "",
                          "cards": dict(cards)})
    return decks
