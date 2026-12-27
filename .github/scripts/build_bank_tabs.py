"""The outlines of the bank's nine tabs, for its title to draw (the plugin's BankInventory).

    python .github/scripts/build_bank_tabs.py

They were part of the picture of the Info item in the bank's bottom row (wooden_shovel/toplist), which an action button
has the place of now; other menus still use the item. This takes them from its texture, without the "?", to where its
model drew them from slot 49. The model squeezes them by other amounts across than down, so they are drawn here at
DETAIL texels a GUI pixel, an odd number so that a screen pixel's middle never falls between two at GUI scale 3 or 1.

Writes assets/minecraft/textures/font/bank/tabs.png and assets/bank/font/default.json: PIECES characters from FIRST,
each a slot wide. Commit both.
"""
import json
import os

from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TEX = os.path.join(ROOT, "assets", "minecraft", "textures")
MODEL = os.path.join(ROOT, "assets", "ms", "models", "wooden_shovel", "toplist.json")
OUT = os.path.join(TEX, "font", "bank", "tabs.png")
FONT = os.path.join(ROOT, "assets", "bank", "font", "default.json")

DETAIL, SLOT, PIECES, FIRST = 9, 18, 10, 0xEAE0
# in GUI pixels from the window's top left; the plugin has LEFT too. The game drew nothing of the item above TOP
LEFT, TOP = 6, 18
SLOT_MIDDLE = (8 + 4 * SLOT + 8, 18 + 5 * SLOT + 8)  # slot 49's
ROWS = 45  # the texture's rows that are the tabs': the "?" is further down
# the texture's two colours as an item in a menu is lit, which text is not
LIT = {(112, 99, 81): (57, 51, 42), (45, 42, 34): (23, 22, 17)}


def main():
    model = json.load(open(MODEL, encoding="utf-8"))
    element, gui = model["elements"][0], model["display"]["gui"]
    art = Image.open(os.path.join(TEX, *(model["textures"]["texture"] + ".png").split("/"))).convert("RGBA")
    u1, v1, u2, v2 = (round(part * size / 16) * 16 / size for part, size in zip(element["faces"]["south"]["uv"], art.size * 2))
    left, right = (SLOT_MIDDLE[0] + gui["translation"][0] + (element[k][0] - 8) * gui["scale"][0] for k in ("from", "to"))
    top, foot = (SLOT_MIDDLE[1] - gui["translation"][1] - (element[k][1] - 8) * gui["scale"][1] for k in ("to", "from"))
    middle = (u1 + u2) / 2 * art.width / 16
    size = SLOT * DETAIL
    out = Image.new("RGBA", (size * PIECES, size))
    for y in range(size):
        v = (v1 + (TOP + (y + 0.5) / DETAIL - top) / (foot - top) * (v2 - v1)) * art.height / 16
        for x in range(out.width):
            u = (u1 + (LEFT + (x + 0.5) / DETAIL - left) / (right - left) * (u2 - u1)) * art.width / 16
            # a pixel on the border of two texels had the one further from the middle of the picture
            u += (u - middle) * 1e-6
            if 0 <= u < art.width and 0 <= v < ROWS:
                r, g, b, a = art.getpixel((int(u), int(v)))
                if a:
                    out.putpixel((x, y), LIT[r, g, b] + (255,))
    for i in range(PIECES):
        # too clear to be drawn, but it makes every piece as wide as its slot
        corner = ((i + 1) * size - 1, size - 1)
        if not out.getpixel(corner)[3]:
            out.putpixel(corner, (0, 0, 0, 1))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    os.makedirs(os.path.dirname(FONT), exist_ok=True)
    out.save(OUT, optimize=True)
    provider = {"type": "bitmap", "file": "minecraft:font/bank/tabs.png", "height": SLOT, "ascent": 13 - TOP, "chars": ["".join(chr(FIRST + i) for i in range(PIECES))],
                "comment": "the outlines of the bank's tabs, a slot's width each"}
    open(FONT, "w", encoding="utf-8", newline="\n").write(json.dumps({"providers": [provider]}, indent=2) + "\n")
    print("the picture's corner at %.3f, %.3f; %dx%d" % (left, top, out.width, out.height))


if __name__ == "__main__":
    main()
