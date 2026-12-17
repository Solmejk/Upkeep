"""Rules text for display: symbols become icons, reminder text italic."""

from services.scryfall import symbol_image
from ui.components.rules_text import rules_html, symbols

JOIN = "\u2060"  # keeps a symbol and what follows it on one line


def test_symbols_become_icons():
    icons = {"2": "<2>", "W": "<W>", "T": "<T>"}
    assert rules_html("{2}{W}, {t}: Draw a card.", icons) == f"<2>{JOIN}<W>{JOIN}, <T>{JOIN}: Draw a card."


def test_a_symbol_without_its_icon_stays_text():
    assert rules_html("{T}: Add {G}.", {"T": "<T>"}) == f"<T>{JOIN}: Add {{G}}."


def test_reminder_text_is_italic_with_its_symbols():
    text = "Flying\nEscape (Cast it for {B} & more.)"
    assert rules_html(text, {"B": "<B>"}) == "Flying<br>Escape <i>(Cast it for <B> &amp; more.)</i>"


def test_symbols_lists_each_once():
    assert symbols("{T}, {2/W}{2/W}: {t}") == ["T", "2/W"]


def test_symbol_image_names():
    assert symbol_image("2/W") == ("https://svgs.scryfall.io/card-symbols/2W.svg", "symbol_2W")
    assert symbol_image("½")[1] == "symbol_HALF"
