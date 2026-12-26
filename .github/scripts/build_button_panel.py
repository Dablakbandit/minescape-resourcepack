"""The panel beside a menu that lists its buttons and what they do (the plugin's ButtonPanel): the chest window's own
frame, as tall as its lines, and each button's icon small enough for a line of text beside it.

    python .github/scripts/build_button_panel.py

Writes, replacing what it wrote before:
    assets/minecraft/textures/font/panel/*.png    the frame's top, one line of it and its foot; the icons
    assets/panel/font/default.json                the font: each picture at every height it can be at, and the menu
                                                  font's letters on the lines the gui font has none for
and checks each picture moves the pen as far as ButtonPanel says (ADVANCES), as build_trade_interface.py does. Commit
what it writes. ICONS is in the order of the plugin's PanelIcon: a new one goes at the end of both.

In GUI pixels from the window's top left: the frame starts level with the chest's (y 4), the lines at y 20, 8 apart,
where the gui font has the menu font's letters up to y 124; an icon covers two lines and starts on an even one. A
glyph's top sits at the title's line (6) plus 7, less its ascent: ascent = 13 - top.
"""
import json
import os
import shutil
import sys

from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TEX = os.path.join(ROOT, "assets", "minecraft", "textures")
OUT = os.path.join(TEX, "font", "panel")
FONT = os.path.join(ROOT, "assets", "panel", "font", "default.json")
T = 2  # texels a GUI pixel, as the chest's texture has

WIDTH = 120
TOP, FIRST_LINE, LINE, LINES = 4, 20, 8, 22
FOOT = 4
ICON, ICON_ROWS, ICON_COLUMNS = 16, 10, 16
ADVANCES = {"frame": WIDTH + 1, "icon": ICON + 1}

# where each starts: the icons (32 to a height), the frame, and the letters' lines from y 132 (96 to a line)
ICONS_AT, HEAD_AT, LINE_AT, FOOT_AT = 0xEE00, 0xEF40, 0xEF41, 0xEF60
GUI_LINES = 14  # the lines the gui font already has
LETTERS_AT = [0xF650 + 96 * i for i in range(7)] + [0xEFA0]

CUSTOM = "item/custom/"
STONE = CUSTOM + "stone_hoe/interface/"
GIM = "item/ms/interface/group_ironman/"
ICONS = [
    ("deposit_armour", CUSTOM + "wooden_shovel/person"), ("deposit_backpack", CUSTOM + "wooden_shovel/backpack"),
    ("empty_coal_bag", STONE + "empty_coal_bag"), ("fill_coal_bag", STONE + "fill_coal_bag"),
    ("empty_essence_pouch", STONE + "empty_essence_pouch"), ("fill_essence_pouch", STONE + "fill_essence_pouch"),
    ("empty_herb_sack", STONE + "empty_herb_sack"), ("collection_box", CUSTOM + "stone_hoe/10gp"),
    ("actions", CUSTOM + "wooden_shovel/plus"), ("looting_bag", None),
    ("group_storage", GIM + "group_storage"), ("hardcore_group_storage", GIM + "hardcore_group_storage"),
    ("unranked_group_storage", GIM + "unranked_group_storage"), ("search", STONE + "search"),
    ("merge", STONE + "merge_disabled"), ("lock", STONE + "lock_disabled"), ("note", STONE + "note_disabled"),
    ("scroll", None), ("back", None), ("close", None)]


def texture(path):
    return Image.open(os.path.join(TEX, *(path + ".png").split("/"))).convert("RGBA")


def item(material, number):
    """The flat picture of an item, by its number: a leather horse armour's, or a stone hoe's by its damage."""
    overrides = json.load(open(os.path.join(ROOT, "assets", "minecraft", "models", "item", material + ".json"), encoding="utf-8"))["overrides"]
    for o in overrides:
        p = o["predicate"]
        if p.get("custom_model_data") == number or "damage" in p and round(p["damage"] * 132) == number:
            space, model = o["model"].split(":")
            model = json.load(open(os.path.join(ROOT, "assets", space, "models", model + ".json"), encoding="utf-8"))
            return texture(model["textures"]["layer0"].split(":")[-1])
    raise SystemExit("no %s %d" % (material, number))


def fit(im, w, h):
    im = im.crop(im.getbbox())
    scale = min(w / im.width, h / im.height)
    return im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)


def scroll():
    """Both scroll buttons, side by side."""
    out = Image.new("RGBA", (56, 56))
    for x, name in ((0, "uparrow"), (29, "downarrow")):
        part = fit(texture(CUSTOM + "wooden_shovel/" + name), 27, 56)
        out.alpha_composite(part, (x, (56 - part.height) // 2))
    return out


def icons():
    made = {"looting_bag": item("leather_horse_armor", 2537), "scroll": scroll(), "back": item("stone_hoe", 28), "close": item("stone_hoe", 29)}
    cell = ICON * T
    sheet = Image.new("RGBA", (cell * ICON_COLUMNS, cell * 2))
    for i, (name, path) in enumerate(ICONS):
        im = fit(texture(path) if path else made[name], cell - 4, cell - 4)
        x, y = i % ICON_COLUMNS * cell, i // ICON_COLUMNS * cell
        sheet.alpha_composite(im, (x + (cell - im.width) // 2, y + (cell - im.height) // 2))
        # too clear to be drawn, but it makes every icon as wide as its cell
        sheet.putpixel((x + cell - 1, y), (0, 0, 0, 1))
    return sheet


def frame():
    """The chest window's frame, narrowed: its top with the title's strip, a line of its inside, and its foot."""
    chest = Image.open(os.path.join(TEX, "gui", "container", "generic_54.png")).convert("RGBA")
    chest = chest.crop((3, 0, 349, 264))
    narrow = Image.new("RGBA", (WIDTH * T, chest.height))
    half = WIDTH * T // 2
    narrow.paste(chest.crop((0, 0, half, chest.height)), (0, 0))
    narrow.paste(chest.crop((chest.width - half, 0, chest.width, chest.height)), (half, 0))
    foot = narrow.getbbox()[3]
    return narrow.crop((0, TOP * T, narrow.width, FIRST_LINE * T)), narrow.crop((0, 100, narrow.width, 100 + LINE * T)), narrow.crop((0, foot - FOOT * T, narrow.width, foot))


def advance(im, height):
    alpha = im.getchannel("A")
    width = max(x for x in range(im.width) if alpha.crop((x, 0, x + 1, im.height)).getbbox()) + 1
    return int(0.5 + width * height / im.height) + 1


def main():
    problems = []
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    os.makedirs(os.path.dirname(FONT), exist_ok=True)
    providers = []

    def provider(file, height, top, chars, comment):
        providers.append({"type": "bitmap", "file": "minecraft:font/" + file, "height": height, "ascent": 13 - top, "chars": chars, "comment": comment})

    head, line, foot = frame()
    for name, im, height in (("head", head, FIRST_LINE - TOP), ("line", line, LINE), ("foot", foot, FOOT)):
        im.save(os.path.join(OUT, name + ".png"), optimize=True)
        if advance(im, height) != ADVANCES["frame"]:
            problems.append("%s moves the pen %d, ButtonPanel says %d" % (name, advance(im, height), ADVANCES["frame"]))
    provider("panel/head.png", FIRST_LINE - TOP, TOP, [chr(HEAD_AT)], "the frame's top")
    for i in range(LINES):
        provider("panel/line.png", LINE, FIRST_LINE + LINE * i, [chr(LINE_AT + i)], "the frame, line %d" % i)
    for i in range(LINES + 1):
        provider("panel/foot.png", FOOT, FIRST_LINE + LINE * i, [chr(FOOT_AT + i)], "the frame's foot under %d lines" % i)

    sheet = icons()
    sheet.save(os.path.join(OUT, "icons.png"), optimize=True)
    cell = ICON * T
    for i, (name, _) in enumerate(ICONS):
        x, y = i % ICON_COLUMNS * cell, i // ICON_COLUMNS * cell
        if advance(sheet.crop((x, y, x + cell, y + cell)), ICON) != ADVANCES["icon"]:
            problems.append("the icon %s isn't as wide as its cell" % name)
    for row in range(ICON_ROWS):
        at = ICONS_AT + 32 * row
        rows = ["".join(chr(at + r * ICON_COLUMNS + c) if r * ICON_COLUMNS + c < len(ICONS) else "\0" for c in range(ICON_COLUMNS)) for r in range(2)]
        provider("panel/icons.png", ICON, FIRST_LINE + 2 * LINE * row, rows, "the icons, on lines %d and %d" % (2 * row, 2 * row + 1))
    for i, at in enumerate(LETTERS_AT):
        rows = ["".join(chr(at + r * 16 + c) for c in range(16)) for r in range(6)]
        provider("characters.png", 8, FIRST_LINE + LINE * (GUI_LINES + i), rows, "the menu font, line %d" % (GUI_LINES + i))
    chars = [c for p in providers for r in p["chars"] for c in r if c != "\0"]
    if len(chars) != len(set(chars)):
        problems.append("a character is in two places")
    open(FONT, "w", encoding="utf-8", newline="\n").write(json.dumps({"providers": providers}, indent=2) + "\n")

    print("%d icons, %d lines, %d wide" % (len(ICONS), LINES, WIDTH))
    if problems:
        print("\n".join(problems))
        sys.exit(1)


if __name__ == "__main__":
    main()
