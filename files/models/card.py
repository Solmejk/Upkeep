"""Card objects: what a card is, in one place.

    Printing  one printing of a card, the same for everyone: name, set,
              collector number, types, rules text, colors, prices, image.
              Moxfield's / Scryfall's card object.
    Copies    some copies of one printing: how many, which finish, which
              language, and what they're worth. A collection entry, a
              line in a deck, a purchase line, a token, a collection tile.

    copies = Copies(entry)
    copies.quantity, copies.finish, copies.language, copies.price()
    copies.printing.name, copies.printing.front_type, copies.printing.image_url

Both wrap the dictionaries the app already keeps (the cache, the data
files, Moxfield's and Scryfall's JSON) — nothing is copied or converted,
so the files on disk stay exactly as they are. Read cards through their
properties; the dictionary itself (`raw`) is for the code that stores or
updates it (the models, the price updates, the purchase import).

Copies made for one purpose carry that purpose's own fields as a
subclass: a deck's token (models.deck.DeckToken), a purchase line
(models.purchases.PurchaseLine), a checked deck card
(availability.CheckedCard).

The dictionary shapes they read:

    collection entry   {"quantity", "isFoil", "finish", "language":
                        {"code", "name"}, "condition", "isProxy",
                        "isAlter", "card": {…the printing…}}
                       (also purchases and the CSV import)
    collection tile    a collection entry plus "languages" {code: copies}:
                       one printing + finish, every language together
    deck card          {"name", "set", "cn", "quantity", "price",
                        "image_url", "type_line", "isFoil", "finish",
                        "card": {…the printing…}}
    flat card          no "card" inside — the dictionary is its own
                       printing: a deck's tokens, and very old deck files

Double-faced cards (transform, MDFC, adventure, …) list both faces in
their type line ("Sorcery // Land") and keep their text, cost, colors and
power on each face under "card_faces", with the top-level field empty:
Printing reads across the faces where that's what the question needs.

These are only the card data. What you've added about a card lives with
the rest of your data and is looked up by whoever needs it: tags in
models.card_tags (by name), custom images and proof / signed / altered
marks in models.artist_proofs (by set + collector number). Language
names ("ja" -> "Japanese") are in languages.
"""

import re

from services import scryfall
from core.languages import DEFAULT_LANGUAGE, language_name

# Layouts with a second face on the back of the card
DOUBLE_FACED_LAYOUTS = {"transform", "modal_dfc", "meld", "reversible_card"}

# A copy's finish (Copies.finish). Moxfield writes "nonFoil" / "foil" /
# "etched" plus an isFoil flag (older data has only the flag).
NONFOIL, FOIL, ETCHED = "nonfoil", "foil", "etched"


def normalize_finish(is_foil: bool, finish: str) -> str:
    """NONFOIL / FOIL / ETCHED from Moxfield's isFoil flag and finish text."""
    finish = str(finish or "").lower()
    if finish == ETCHED:
        return ETCHED
    return FOIL if is_foil or finish == FOIL else NONFOIL


class _Wrapper:
    """Holds the wrapped dictionary (`raw`). Two wrappers are equal when
    they wrap the very same dictionary."""

    def __init__(self, raw: dict):
        self.raw = raw

    def __eq__(self, other):
        return type(other) is type(self) and other.raw is self.raw

    def __hash__(self):
        return id(self.raw)

    def __repr__(self):
        return f"{type(self).__name__}({self.raw.get('name') or self.raw.get('card', {}).get('name', '')!r})"


class Printing(_Wrapper):
    """One printing of a card: a card as it was printed in one set, the
    same for every player who owns it.

    "Sol Ring" is one card with many printings: Sol Ring from Commander
    Masters #410 is one Printing, Sol Ring from Commander 2021 #263
    another. A Printing knows everything that is true of that printed
    card whoever holds it: its name, set and collector number, its types
    and rules text, colors, legalities, market prices and its image. It
    knows nothing about anyone's copies of it — how many, foil or not,
    which language: that's Copies.

    Wraps the card dictionary from Moxfield (or one from Scryfall shaped
    the same way, see scryfall.as_collection_card); you usually get one
    from copies.printing rather than making it yourself."""

    # ------------------------------------------------------------ identity
    @property
    def name(self) -> str:
        return self.raw.get("name", "")

    @property
    def names(self) -> list[str]:
        """The full name and each face's ("Fire // Ice", "Fire", "Ice")."""
        return [self.name] + [face.get("name", "") for face in self.faces]

    @property
    def set_code(self) -> str:
        return self.raw.get("set", "")

    @property
    def cn(self) -> str:
        """Collector number (text: "123", "45a", "★7")."""
        return str(self.raw.get("cn", ""))

    @property
    def scryfall_id(self) -> str:
        return self.raw.get("scryfall_id", "")

    @property
    def lang(self) -> str:
        """The printing's language (Moxfield's data: English for almost
        every card — what your copies are is Copies.language)."""
        return str(self.raw.get("lang") or DEFAULT_LANGUAGE).lower()

    @property
    def rarity(self) -> str:
        return self.raw.get("rarity", "")

    @property
    def released_at(self) -> str:
        """"2021-04-23" ("" if unknown)."""
        return self.raw.get("released_at", "")

    @property
    def layout(self) -> str:
        return self.raw.get("layout", "")

    @property
    def is_double_faced(self) -> bool:
        """A card with a second face printed on its back (transform, modal
        double-faced, meld, reversible) — Scryfall's is:dfc."""
        return self.layout in DOUBLE_FACED_LAYOUTS

    # --------------------------------------------------------------- faces
    @property
    def faces(self) -> list[dict]:
        """Each face's own fields (double-faced cards; [] otherwise)."""
        return self.raw.get("card_faces") or []

    def face_field(self, field: str):
        """`field` of the card — of its front face if the top-level value
        is empty (double-faced cards). None if neither has it."""
        value = self.raw.get(field)
        if value in (None, "") and self.faces:
            value = self.faces[0].get(field)
        return value

    def every_face(self, field: str) -> list:
        """Non-empty values of `field` on the card and on each face."""
        values = [self.raw.get(field)] + [face.get(field) for face in self.faces]
        return [v for v in values if v not in (None, "")]

    # ----------------------------------------------------------- the card
    @property
    def type_line(self) -> str:
        return self.raw.get("type_line", "")

    @property
    def front_type(self) -> str:
        """The front face's type line ("Sorcery // Land" -> "Sorcery")."""
        return self.type_line.split("//")[0]

    @property
    def is_land(self) -> bool:
        """The front face is a land (so an MDFC spell // land counts as a
        spell, and a land // spell as a land)."""
        return "Land" in self.front_type

    @property
    def is_legendary_creature(self) -> bool:
        front = self.front_type
        return "Legendary" in front and "Creature" in front

    @property
    def oracle_text(self) -> str:
        """Rules text of every face, one per line."""
        return "\n".join(self.every_face("oracle_text"))

    @property
    def flavor_text(self) -> str:
        return "\n".join(self.every_face("flavor_text"))

    @property
    def mana_cost(self) -> str:
        """The front face's mana cost ("{2}{G}{G}")."""
        return self.face_field("mana_cost") or ""

    @property
    def mana_symbols(self) -> list[str]:
        """The front face's cost as symbols: "{2}{G}{G}" -> ["2", "G", "G"]."""
        return [s.upper() for s in re.findall(r"\{([^}]+)\}", self.mana_cost)]

    @property
    def mana_value(self) -> float | None:
        """None if unknown (decks cached before full card data was kept)."""
        cmc = self.raw.get("cmc")
        return None if cmc is None else float(cmc)

    @property
    def colors(self) -> set[str]:
        """Colors of every face together, as "W" / "U" / "B" / "R" / "G"."""
        return {c.upper() for colors in self.every_face("colors") for c in colors}

    @property
    def color_identity(self) -> set[str] | None:
        """None if the card data doesn't say (decks cached before the full
        card was kept) — not the same as colorless ({})."""
        if "color_identity" not in self.raw:
            return None
        return {c.upper() for c in self.raw["color_identity"] or []}

    @property
    def legalities(self) -> dict:
        return self.raw.get("legalities") or {}

    # Scryfall's other fields (what search filters on: a:, border:, is:reserved, …)
    @property
    def artist(self) -> str:
        return self.raw.get("artist", "")

    @property
    def border_color(self) -> str:
        return str(self.raw.get("border_color", ""))

    @property
    def frame(self) -> str:
        return str(self.raw.get("frame", ""))

    @property
    def frame_effects(self) -> list[str]:
        return [str(e) for e in self.raw.get("frame_effects") or []]

    @property
    def is_reserved(self) -> bool:
        """On the Reserved List."""
        return bool(self.raw.get("reserved"))

    @property
    def is_reprint(self) -> bool:
        return bool(self.raw.get("reprint"))

    @property
    def is_digital(self) -> bool:
        return bool(self.raw.get("digital"))

    # -------------------------------------------------------------- prices
    @property
    def prices(self) -> dict:
        """{"eur", "eur_foil", "usd", "usd_foil", …}: numbers or None —
        Scryfall's daily prices once scryfall_prices.apply has run."""
        return self.raw.get("prices") or {}

    @property
    def prices_updated(self) -> str:
        """When the prices were last updated ("2026-12-06T00:00:00Z"; ""
        if unknown) — Moxfield's, or the day of Scryfall's fetch."""
        return str(self.prices.get("lastUpdatedAtUtc") or "")

    def update_prices(self, values: dict):
        """Overwrites some of the printing's prices (scryfall_prices lays
        Scryfall's daily prices over Moxfield's this way)."""
        self.raw.setdefault("prices", {}).update(values)

    def price(self, currency: str = "eur", foil: bool = False):
        """The price in `currency` ("eur", "usd", "tix"): the foil price for
        foil = True when there is one, else the regular price. None if
        unknown."""
        if foil and self.prices.get(f"{currency}_foil"):
            return self.prices[f"{currency}_foil"]
        return self.prices.get(currency)

    # -------------------------------------------------------------- images
    @property
    def key(self) -> str:
        """Unique per printing: "set_cn" (see scryfall.card_key)."""
        return scryfall.card_key(self.raw)

    @property
    def image_url(self) -> str:
        """The card image on Scryfall ("" without a Scryfall id)."""
        return scryfall.image_url(self.scryfall_id) or self.raw.get("image_url", "")

    @property
    def image_cache_name(self) -> str:
        """The image's name in the on-disk cache — shared by every copy of
        the printing, so a custom image (artist proof) shows everywhere."""
        return scryfall.card_image_cache_name(self.raw)

    @property
    def back_image_url(self) -> str:
        """The back face's image on Scryfall, for a double-faced card ("" for
        single-faced cards, and for meld cards: Scryfall has no image of
        their backs — the back is half of the melded card)."""
        if not self.is_double_faced or self.layout == "meld":
            return ""
        return scryfall.back_image_url(self.scryfall_id)

    @property
    def back_cache_name(self) -> str:
        """The back image's name in the on-disk cache (also a custom back's,
        see models.artist_proofs)."""
        return scryfall.back_cache_name(self.raw)


class Copies(_Wrapper):
    """Some physical copies of one printing, all alike: the same finish
    and (normally) the same language.

    "3 foil Japanese Sol Ring from Commander Masters" is one Copies: its
    printing is that Sol Ring, its quantity 3, finish foil, language "ja".
    The things that differ between your copies and someone else's live
    here — quantity, finish, language, condition, proxy / altered — and
    so does what they're worth, because the price depends on the finish
    (foil copies sell at the foil price).

    A collection entry is a Copies, and so is a line in a deck, a
    purchase line or a token; see the module docstring for the dictionary
    shapes it reads. Two Copies of the same exact version (same printing,
    finish and language) have the same printing_key — that's how the
    collection and the decks are matched up."""

    @property
    def printing(self) -> Printing:
        """The printing these are copies of (the dictionary itself for a
        flat card)."""
        if "_printing" not in self.__dict__:
            inner = self.raw.get("card")
            self.__dict__["_printing"] = Printing(inner if isinstance(inner, dict) else self.raw)
        return self.__dict__["_printing"]

    # A deck card also keeps the printing's name, set and collector number
    # on itself (models.deck._trim_raw_deck): those win, as they always have.
    @property
    def name(self) -> str:
        return self.raw.get("name") or self.printing.name

    @property
    def set_code(self) -> str:
        return self.raw.get("set") or self.printing.set_code

    @property
    def cn(self) -> str:
        return str(self.raw.get("cn") or self.printing.cn)

    @property
    def quantity(self) -> int:
        return int(self.raw.get("quantity", 1))

    def with_quantity(self, quantity: int) -> "Copies":
        """These copies with another quantity (a new dictionary; this one's
        unchanged) — same class, so a subclass keeps its own fields."""
        return type(self)({**self.raw, "quantity": quantity})

    # -------------------------------------------------------------- finish
    @property
    def finish(self) -> str:
        """NONFOIL / FOIL / ETCHED."""
        return normalize_finish(self.raw.get("isFoil"), self.raw.get("finish"))

    @property
    def is_foil(self) -> bool:
        """Foil or etched — priced at the foil price."""
        return self.finish != NONFOIL

    # ------------------------------------------------------------ language
    @property
    def language(self) -> str:
        """The copies' language code ("en", "ja", …): as the collection
        records it, else the printing's own (Moxfield decks don't say)."""
        language = self.raw.get("language")  # collection: {"code", "name"}; deck cards: a code
        if isinstance(language, dict):
            language = language.get("code")
        if language:
            return str(language).lower()
        return self.printing.lang

    @property
    def languages(self) -> dict[str, int]:
        """{language code: copies}: a collection tile's breakdown, else all
        of them in `language`."""
        breakdown = self.raw.get("languages")
        if breakdown:
            return {str(code).lower(): n for code, n in breakdown.items()}
        return {self.language: self.quantity}

    @property
    def language_names(self) -> list[str]:
        return [language_name(code) for code in self.languages]

    # ---------------------------------------------------------- the copies
    @property
    def condition(self) -> str:
        return self.raw.get("condition", "")

    @property
    def is_proxy(self) -> bool:
        return bool(self.raw.get("isProxy"))

    @property
    def is_altered(self) -> bool:
        """Moxfield's "altered" mark. (Your own marks — "altered" ticked
        under Custom card images — are in models.artist_proofs, and your
        tags in models.card_tags: they're your data about the card, kept
        apart from the card itself.)"""
        return bool(self.raw.get("isAlter"))

    @property
    def printing_key(self) -> tuple:
        """(set, cn, finish, language): one exact owned version — how
        copies are matched up between the collection and decks."""
        return (self.set_code.lower(), self.cn, self.finish, self.language)

    # -------------------------------------------------------------- prices
    def price(self, currency: str = "eur"):
        """One copy's price in `currency`: the foil price for foil / etched
        copies when there is one. A deck card's own "price" (EUR) if the
        printing has none. None if unknown."""
        price = self.printing.price(currency, foil=self.is_foil)
        if price is None and currency == "eur":
            price = self.raw.get("price")
        return price

    @property
    def value(self) -> float:
        """All these copies' EUR value (unknown prices count as 0)."""
        return (self.price() or 0) * self.quantity


def as_copies(raw) -> Copies:
    """`raw` as Copies (as it is if it already is one)."""
    return raw if isinstance(raw, Copies) else Copies(raw)


def copies_of(raws: list) -> list[Copies]:
    """Copies for each dictionary in a list (a collection's entries, a
    deck's cards). Ones that already are Copies are kept as they are."""
    return [as_copies(raw) for raw in raws]


def merge_languages(copies: list) -> list[Copies]:
    """One Copies per printing + finish, copies in different languages
    combined: quantity summed, and the per-language counts kept (see
    Copies.languages) — 1 English + 1 French Surveyor's Scope -> one "2x"
    tile. How the Collection screen (and the pickers and purchases built
    on it) shows cards. New dictionaries: the copies given aren't changed."""
    merged = {}
    for c in copies_of(copies):
        key = c.printing_key[:3]  # set, cn, finish — not language
        if key not in merged:
            merged[key] = {**c.raw, "quantity": 0, "languages": {}}
        tile = merged[key]
        tile["quantity"] += c.quantity
        tile["languages"][c.language] = tile["languages"].get(c.language, 0) + c.quantity
    return copies_of(list(merged.values()))
