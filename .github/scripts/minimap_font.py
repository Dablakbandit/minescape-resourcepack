"""Writes the minimap's font (font/minimap/, assets/minimap/font/default.json): the minimap as text, for a player whose
shader pack replaces the text shader in the world and so the minimap stitch (Iris without the Stitch mod, OptiFine).
A shader pack never replaces the shader a screen's text is drawn with, so the plugin (TextMinimap) sends the map as a
line of these glyphs and that shader (build_shaders.py, TEXT_MAP_VERTEX) puts each in its place.

A glyph is two by two of the map's pixels, in one or two of the PALETTE's colours: 64 of one, then for each colour of
the top left pixel, each other colour, and each way the other three take one or the other, one glyph. They are the
characters from FIRST on, then from SECOND. The alphas of its four pixels, 251 to 254 from the top left across, tell the
shader it is one and which of its corners a vertex is at. SKIP and n is n glyphs' room with nothing drawn, and RING the
ring round the map as the minimap stitch draws it with north up, over the top, its corners marked by a colour.

run/minimap.json tells the plugin the palette. Run from the repo's root, after changing any of it:
    python .github/scripts/minimap_font.py
"""
import json
import math
import os

from PIL import Image

PALETTE = (
    "000000 101010 ffffff ff0000 ffff00 00ff00 ff7f00 3399ff 2a2218 808080 553f23 2d54a2 305d07 274806 999999 faebae "
    "3e6031 797161 1a3a7a 743951 23bd29 50504d dfcf8d 38250c 322e28 8c9738 49433c b7bfc2 486915 8a8adc 3f6edc 8c2930 "
    "7b7136 e3271d 753099 5f584a 216f77 9fb041 383a35 45ed71 ab5c24 6b532c d87f33 20385f bd9a66 4e6866 a47e51 259724 "
    "5f7b22 67625d 4c87a4 998663 8a816e caab1a 6699d8 b1a57c 2f4d77 27323e b40000 b063a1 dcad8d 758d2d 1c3603 ab20a1"
).split()
# MineScape's ground with its shades, clustered, after the colours the map's marks, its frame and nothing are drawn in and with
# six its icons need (999999 8a8adc 3f6edc 6699d8 d87f33 b40000): without, a quest's pale blue star went into its grey disc
FIRST, FIRST_COUNT, SECOND = 0x4E00, 20992, 0xAC00
SKIP, RING = 0xE000, 0xE100
# how many glyphs a row of the map holds, a glyph's width, and how many glyphs across the texture
ACROSS, CELL, COLUMNS = 62, 2, 208
REACH = 66
TEXTURES = "assets/minecraft/textures/font/minimap/"
LETTERS = (18667121, 32010782, 16267326, 18405233)


def character(glyph):
    return chr(FIRST + glyph if glyph < FIRST_COUNT else SECOND + glyph - FIRST_COUNT)


def cells(colours):
    """Every glyph's four colours, in the plugin's order (TextMinimap.glyph)."""
    for one in range(colours):
        yield (one,) * 4
    for one in range(colours):
        for other in range(colours):
            if other != one:
                for ways in range(1, 8):
                    yield (one,) + tuple(other if ways >> i & 1 else one for i in range(3))


def ring():
    """The minimap stitch's ring (minimap.frag.glsl), north up, a pixel to a pixel of the map."""
    image = Image.new("RGBA", (2 * REACH, 2 * REACH))
    for v in range(2 * REACH):
        for u in range(2 * REACH):
            x, y = u + 0.5 - REACH, v + 0.5 - REACH
            radius = math.hypot(x, y)
            if radius < 60 or radius > 65:
                continue
            lit = (x + y) / radius * -0.7071
            value = math.sin(math.floor(x / 2) * 12.9898 + math.floor(y / 2) * 78.233) * 43758.5453
            grain = value - math.floor(value)
            stone = (0.365, 0.329, 0.290) if grain < 0.2 else (0.298, 0.263, 0.220) if grain < 0.8 else (0.243, 0.204, 0.141)
            turn = (math.atan2(y, x) / 6.28318 + 0.5) * 16
            if radius > 64 or radius < 61:
                stone = (0.075, 0.067, 0.055)
            elif turn - math.floor(turn) < 0.03:
                stone = (0.125, 0.129, 0.125)
            elif radius > 63:
                stone = (0.545, 0.506, 0.427) if lit > 0.25 else (0.176, 0.173, 0.161) if lit < -0.25 else stone
            elif radius < 62:
                stone = (0.494, 0.455, 0.380) if lit < -0.25 else (0.176, 0.173, 0.161) if lit > 0.25 else stone
            for letter, (wx, wy) in enumerate(((0, -1), (1, 0), (0, 1), (-1, 0))):
                cu, cv = math.floor(x - wx * 62.5 + 2.5), math.floor(y - wy * 62.5 + 2.5)
                for shade in range(2):
                    qu, qv = cu - shade, cv - shade
                    if 0 <= qu < 5 and 0 <= qv < 5 and LETTERS[letter] >> (24 - qv * 5 - qu) & 1:
                        stone = (0.075, 0.067, 0.055) if shade else (0.906, 0.157, 0.118) if letter == 0 else (0.941, 0.910, 0.784)
                        break
            image.putpixel((u, v), tuple(round(c * 255) for c in stone) + (255,))
    last = 2 * REACH - 1
    for corner, at in enumerate(((0, 0), (last, 0), (0, last), (last, last))):
        image.putpixel(at, (200, 0, corner * 50, 3))
    return image


def main():
    os.makedirs(TEXTURES, exist_ok=True)
    os.makedirs("assets/minimap/font", exist_ok=True)
    palette = [tuple(int(colour[i:i + 2], 16) for i in (0, 2, 4)) for colour in PALETTE]
    glyphs = list(cells(len(palette)))
    assert len(glyphs) % COLUMNS == 0
    image = Image.new("RGBA", (COLUMNS * CELL, len(glyphs) // COLUMNS * CELL))
    for glyph, colours in enumerate(glyphs):
        for i, colour in enumerate(colours):
            image.putpixel((glyph % COLUMNS * CELL + i % 2, glyph // COLUMNS * CELL + i // 2), palette[colour] + (251 + i,))
    image.save(TEXTURES + "cells.png", optimize=True)
    skips = Image.new("RGBA", (ACROSS * (CELL + 1) - 1, ACROSS))
    for n in range(1, ACROSS + 1):
        skips.paste((0, 0, 0, 4), (0, n - 1, n * (CELL + 1) - 1, n))
    skips.save(TEXTURES + "skip.png", optimize=True)
    ring().save(TEXTURES + "ring.png", optimize=True)
    providers = [
        {"type": "bitmap", "file": "minecraft:font/minimap/cells.png", "ascent": 1, "height": CELL,
         "chars": ["".join(character(g) for g in range(at, at + COLUMNS)) for at in range(0, len(glyphs), COLUMNS)]},
        {"type": "bitmap", "file": "minecraft:font/minimap/skip.png", "ascent": 1, "height": 1,
         "chars": [chr(SKIP + n) for n in range(1, ACROSS + 1)]},
        {"type": "bitmap", "file": "minecraft:font/minimap/ring.png", "ascent": 1, "height": 2 * REACH, "chars": [chr(RING)]},
    ]
    with open("assets/minimap/font/default.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"providers": providers}, f, ensure_ascii=False, indent=1)
    with open("run/minimap.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"ground": 2, "text": PALETTE}, f)
        f.write("\n")


if __name__ == "__main__":
    main()
