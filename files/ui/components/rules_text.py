"""RulesText: a label for a card's rules text — the symbols in braces
({T}, {W}, {2/U}, ...) shown as their icons and reminder text (in
parentheses) in italics. Use it wherever rules text is shown:

    label = RulesText(card.face_field("oracle_text"))

The icons are Scryfall's, fetched in the background and cached on disk
like every image; until one is there (or without a connection) the
symbol stays as text. rules_html() is the text part on its own.
"""

import base64
import html
import re

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtWidgets import QLabel

from services import scryfall
from ui.image_loader import ImageLoader

SYMBOL_SIZE = 14  # an icon's height, to go with 13px text

_SYMBOL = re.compile(r"\{([^{}\s]+)\}")
_REMINDER = re.compile(r"\([^()]*\)")
_NO_BREAK = "\u2060"  # word joiner: keeps "{2}{W}" and "{T}:" on one line


def symbols(text: str) -> list[str]:
    """The different symbols in `text` ("T", "2/W", ...), in order."""
    return list(dict.fromkeys(code.upper() for code in _SYMBOL.findall(text)))


def rules_html(text: str, icons: dict[str, str]) -> str:
    """`text` as rich text: each symbol in `icons` (symbol -> its <img>)
    replaced — one that isn't stays as "{T}" — and reminder text italic."""

    def icon(match) -> str:
        img = icons.get(match[1].upper())
        if img is None:
            return match[0]
        # no line break between a symbol and what it's written against
        after = match.string[match.end():match.end() + 1]
        return img + (_NO_BREAK if after and not after.isspace() else "")

    escaped = html.escape(text, quote=False)
    italic = _REMINDER.sub(lambda m: f"<i>{m[0]}</i>", escaped)
    return _SYMBOL.sub(icon, italic).replace("\n", "<br>")


class RulesText(QLabel):
    _icons: dict[tuple, str] = {}  # (symbol, size, pixel ratio) -> its <img>, shared by every label

    def __init__(self, text: str, symbol_size: int = SYMBOL_SIZE, parent=None):
        super().__init__(parent)
        self.setTextFormat(Qt.RichText)
        self.setWordWrap(True)
        self._rules = text
        self._size = symbol_size
        self._ratio = self.devicePixelRatioF()
        self._show()
        pixels = round(symbol_size * self._ratio)  # drawn at the screen's real pixels: sharp when scaled
        for code in symbols(text):
            if self._key(code) not in self._icons:
                # (wider than tall: a few symbols are, e.g. {CHAOS})
                ImageLoader.instance().submit(code, *scryfall.symbol_image(code), pixels * 4, pixels, 0,
                                              self._on_icon)

    def _key(self, code: str) -> tuple:
        return code, self._size, self._ratio

    def _show(self):
        self.setText(rules_html(self._rules, {code: self._icons[self._key(code)] for code in symbols(self._rules)
                                              if self._key(code) in self._icons}))

    def _on_icon(self, code: str, image):
        """A symbol's icon is ready: goes into the text as an inline PNG."""
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        image.save(buffer, "PNG")
        data = base64.b64encode(buffer.data().data()).decode("ascii")
        self._icons[self._key(code)] = (
            f'<img src="data:image/png;base64,{data}" width="{round(image.width() / self._ratio)}" '
            f'height="{round(image.height() / self._ratio)}" style="vertical-align: middle">')
        self._show()
