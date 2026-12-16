"""Shared test setup: makes the app's modules (in files/) importable, and
offers small builders for card data in the shapes the app uses.

Tests never touch the network or your data — anything that saves goes to
pytest's temporary folders.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "files"))


def make_entry(name: str, *, set_code: str = "tst", cn: str = "1", type_line: str = "Creature — Elf",
               colors=("G",), identity=None, cmc: float = 1.0, mana_cost: str = "{G}",
               rarity: str = "common", oracle: str = "", eur=None, eur_foil=None, quantity: int = 1,
               foil: bool = False, language: str = "en", legal=("commander",), released: str = "2020-01-01",
               card_faces=None, layout: str = "normal") -> dict:
    """A collection entry ({"quantity", "isFoil", "card": {...}}) like Moxfield's."""
    colors = list(colors)
    return {
        "quantity": quantity,
        "isFoil": foil,
        "finish": "foil" if foil else "nonFoil",
        "language": {"code": language},
        "card": {
            "name": name, "set": set_code, "cn": cn, "type_line": type_line,
            "colors": colors, "color_identity": list(identity if identity is not None else colors),
            "cmc": cmc, "mana_cost": mana_cost, "rarity": rarity, "oracle_text": oracle,
            "prices": {"eur": eur, "eur_foil": eur_foil}, "legalities": {f: "legal" for f in legal},
            "released_at": released, "card_faces": card_faces or [], "layout": layout, "lang": language,
        },
    }


@pytest.fixture
def entry():
    return make_entry


class FakeKeychain:
    """Stands in for the keyring package (the macOS Keychain) in tests."""

    def __init__(self):
        self.items = {}

    def set_password(self, service, account, text):
        self.items[(service, account)] = text

    def get_password(self, service, account):
        return self.items.get((service, account))

    def delete_password(self, service, account):
        del self.items[(service, account)]


@pytest.fixture(autouse=True)
def _no_real_keychain(monkeypatch):
    """On macOS, secrets go to the Keychain: tests get an in-memory one,
    never your real Keychain (elsewhere nothing changes)."""
    if sys.platform == "darwin":
        from services import secret_store
        keychain = FakeKeychain()
        monkeypatch.setattr(secret_store, "_keyring", lambda: keychain)
