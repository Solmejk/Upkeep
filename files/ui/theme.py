"""The app's colors — the one place they're defined. Python-drawn UI
(charts, painted widgets, inline rich text) uses these names directly;
style.qss names them as @NAME (e.g. @PRIMARY), filled in by stylesheet().
Change a color here and it changes everywhere.
"""

import re

from core import paths
from models.game_tracker import ELO_START  # the Elo every player / deck starts at


def _mix(color: str, other: str, amount: float) -> str:
    """`color` moved `amount` (0–1) of the way toward `other` (#rrggbb)."""
    a = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(a, b))


def _rgba(color: str, alpha: int) -> str:
    """`color` (#rrggbb) as a QSS rgba() with `alpha` (0–255)."""
    return f"rgba({int(color[1:3], 16)}, {int(color[3:5], 16)}, {int(color[5:7], 16)}, {alpha})"


# ----------------------------------------------------------------- palette
# The four colors everything below is built from. Swap these to re-theme.
DARK = "#222831"        # darkest: the window background
MID = "#393E46"         # dark grey: panels and borders are blends of DARK → MID
SAGE = "#948979"        # muted accent
LIGHT = "#DFD0B8"       # cream: text and the main color

# ------------------------------------------------------------------- brand
PRIMARY = LIGHT         # main color: titles, buttons, selection, highlights, chart lines
SECONDARY = SAGE        # second color — ready to use, nothing uses it yet
ON_PRIMARY = DARK       # text / icons drawn on a PRIMARY fill (buttons, checked boxes)

# ------------------------------------------------------------------- text
TEXT = LIGHT                        # main text
SUBTLE = _mix(LIGHT, DARK, 0.30)    # quieter text: card meta, sync status
MUTED = _mix(LIGHT, DARK, 0.45)     # secondary text, captions, axis labels
DIMMED = _mix(LIGHT, DARK, 0.60)    # inactive / switched-off text
FAINT = _mix(LIGHT, DARK, 0.70)     # very quiet lines / placeholders (crosshair, missing images)

# ------------------------------------------------------------- surfaces
PAGE_BG = DARK                      # window background
HEADER_BG = _mix(DARK, MID, 0.15)   # table headers
SURFACE = _mix(DARK, MID, 0.30)     # cards, panels, sidebar, tooltips
ROW_ALT = _mix(DARK, MID, 0.40)     # alternating table rows
CONTROL_BG = _mix(DARK, MID, 0.50)  # inputs, placeholders
BORDER = _mix(DARK, MID, 0.65)      # borders, grid lines, hover fills
OUTLINE = MID                       # slightly stronger borders (progress bars, chips)
INACTIVE = _mix(MID, SAGE, 0.40)    # switched-off controls (toggle track)
OVERLAY = _rgba(DARK, 190)          # dims the window behind a popout (DARK, see-through)
SCROLLBAR = _rgba(PRIMARY, 45)      # a scrollbar's handle at rest: barely there
SCROLLBAR_HOVER = PRIMARY           # … and under the mouse / dragged

# --------------------------------------------------------------- status
WIN = "#A8D5BA"         # good / free / received / rising / won
NEUTRAL = "#FFE156"     # neutral / unchanged / available / drawn
LOSS = "#FF6F61"        # bad / missing / falling / lost
WARN = "#F8C32C"        # used elsewhere (availability)
ERROR = "#e06c6c"

# ---------------------------------------------------------- card finishes
FOIL = "#9b59b6"        # a foil card's tint: purple (gradient start) ...
FOIL_END = "#f1c40f"    # ... to yellow (gradient end)
FOIL_MARK = "#ffd700"   # the gold star before a foil card's caption
MOXFIELD_BADGE = FOIL   # the "M" before a Moxfield deck's name (Decks screen)

# ------------------------------------------------------------ print
# The Token Printer's page preview: what the printed sheet looks like, so
# light whatever the theme
PRINT_PAPER = "#f4f4f4"        # the page
PRINT_PLACEHOLDER = "#d0d0d0"  # a token whose image isn't loaded yet

# ---------------------------------------------------------- mana colors
# Magic's colors as charts show them (the color pies and their legends)
MANA_COLORS = {
    "W": "#f8e7b1",   # White
    "U": "#5b9ad5",   # Blue
    "B": "#2d2d2d",   # Black — outlined in charts (CHART_OUTLINE), so it shows on a dark page
    "R": "#d96a5a",   # Red
    "G": "#5a9e6e",   # Green
    "C": "#a8a8a8",   # Colorless
}
CHART_OUTLINE = FAINT  # the thin line around pie slices and legend dots

# ----------------------------------------------- set completion tiers
# A set's card in Set completion takes its tier's color once you own that
# share of it (see ui.components.set_grid_view.TIERS)
TIER_BRONZE = "#B8733D"
TIER_SILVER = "#B9C1CC"
TIER_GOLD = "#E3B341"
TIER_DIAMOND = "#7FD6F2"

# --------------------------------------------- life boxes on the phone
# The colours of the phone's life boxes, by the name that is saved (your
# account's colour). The same list as seatColors in the phone app's
# src/theme.ts — change it in both places.
SEAT_COLORS = {
    "blue": "#34507A",
    "red": "#7A3838",
    "green": "#3B6542",
    "purple": "#5A4380",
    "orange": "#80532E",
    "teal": "#2C6266",
    "pink": "#783F63",
    "yellow": "#6F6430",
}

# ----------------------------------------------------- derived (don't edit)
PRIMARY_HOVER = _mix(PRIMARY, PAGE_BG, 0.15)    # a PRIMARY button / bar under the mouse
PRIMARY_PRESSED = _mix(PRIMARY, PAGE_BG, 0.30)  # a PRIMARY button held down


def change_color(change: float, threshold: float = 0.0) -> str:
    """A change's color: WIN when up, LOSS when down, NEUTRAL when
    it's within `threshold` of zero — price moves, Elo, ..."""
    if change > threshold:
        return WIN
    if change < -threshold:
        return LOSS
    return NEUTRAL


def elo_color(elo: float) -> str:
    """An Elo rating's color: green above the 1500 start, red below
    (neutral when it rounds to 1500)."""
    return change_color(elo - ELO_START, threshold=0.4999)


def stylesheet(extra: str = "") -> str:
    """style.qss (plus `extra` QSS, if given) with every @NAME replaced by
    the color of that name above. An unknown @NAME is an error, so a typo
    can't silently leave a widget unstyled."""
    def color(match):
        name = match.group(1)
        value = globals().get(name)
        if not isinstance(value, str):
            raise KeyError(f"style.qss: unknown color @{name}")
        return value
    return re.sub(r"@([A-Z][A-Z0-9_]*)", color, paths.STYLE_PATH.read_text(encoding="utf-8") + extra)
