"""Draws the app icon (files/assets/app_icon.png + app_icon.ico): a slim
cream arrow pointing right on a dark rounded tile, with sage slices
trailing behind it so it looks like it's moving. The colors are the
palette's (files/ui/theme.py: DARK, MID, SAGE, LIGHT) — after changing
the palette, run this again.
Run once; the results are committed, so builds don't need to run this:

    python tools/make_icon.py
"""
import re
from pathlib import Path

from PIL import Image, ImageDraw

FILES = Path(__file__).resolve().parent.parent / "files"
ASSETS = FILES / "assets"


def palette_color(name: str) -> tuple:
    """A palette color from ui/theme.py (e.g. DARK = "#222831"), as RGBA —
    read from the file, so this needs nothing of the app installed."""
    match = re.search(rf'^{name}\s*=\s*"#([0-9A-Fa-f]{{6}})"', (FILES / "ui" / "theme.py").read_text("utf-8"), re.M)
    hex_color = match.group(1)
    return tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


ARROW = palette_color("LIGHT")    # cream: the app's main color (PRIMARY)
TRAIL = palette_color("SAGE")     # the muted accent, for the slices behind it
TILE = palette_color("DARK")      # the window background
EDGE = palette_color("MID")       # a thin rim, so the tile shows on a dark taskbar
S = 1024  # drawn large, scaled down smoothly

MID = S // 2
TIP_X, HEAD_X = 900, 640           # the arrow's tip / where the head meets the body
HEAD_HALF, BODY_HALF = 250, 105    # half heights of the head and the body (and slices)
BODY_START = 470                   # the body's left end
SLANT = 60                         # how far the slanted cuts lean (top vs bottom)
GAP = 40                           # space between the body and each slice
SLICES = [110, 80, 50]             # slice widths, nearest the arrow first


def slanted_band(left, right):
    """A band at body height whose left and right ends lean forward."""
    top, bottom, half = MID - BODY_HALF, MID + BODY_HALF, SLANT / 2
    return [(left + half, top), (right + half, top), (right - half, bottom), (left - half, bottom)]


img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((40, 40, S - 40, S - 40), radius=200, fill=TILE, outline=EDGE, width=24)  # the tile

# The arrow: a triangular head and a short body with a slanted back end
top, bottom, half = MID - BODY_HALF, MID + BODY_HALF, SLANT / 2
d.polygon([
    (TIP_X, MID),                      # tip
    (HEAD_X, MID + HEAD_HALF),         # head, bottom corner
    (HEAD_X, bottom),                  # body, bottom-right
    (BODY_START - half, bottom),       # body, bottom-left
    (BODY_START + half, top),          # body, top-left
    (HEAD_X, top),                     # body, top-right
    (HEAD_X, MID - HEAD_HALF),         # head, top corner
], fill=ARROW)

# The trailing slices, getting shorter the further behind they are
right = BODY_START - GAP
for width in SLICES:
    d.polygon(slanted_band(right - width, right), fill=TRAIL)
    right -= width + GAP

ASSETS.mkdir(parents=True, exist_ok=True)
img.resize((256, 256), Image.LANCZOS).save(ASSETS / "app_icon.png")
img.save(ASSETS / "app_icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("wrote", ASSETS / "app_icon.png", "and app_icon.ico")
