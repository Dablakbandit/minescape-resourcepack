"""Draws the XP tracker's pictures (the plugin's HudOrbs.tracker and XpTrackerSettingsInventory) in the pack's own
style, from pictures the pack already has: the hud's digits and orb tab, and the settings icons' frames.

font/hud/tracker/   the panel, its progress bar at 64 fills, the digits in every drop colour, its words
item/ms/interface/tracker/   the settings menu's icons, 40 by 40 as the others are

Run from the repo's root: python .github/scripts/xp_tracker_art.py
"""
import os
import sys

from PIL import Image, ImageDraw

TEXTURES = "assets/minecraft/textures/"
HUD = TEXTURES + "font/hud/"
SETTINGS = TEXTURES + "item/ms/interface/settings/"
OUT = sys.argv[1] if len(sys.argv) > 1 else "."

# The colours a drop's amount can be, in XpDropColour's order.
COLOURS = [(255, 255, 255), (255, 255, 0), (255, 152, 31), (255, 64, 64), (255, 128, 255), (64, 255, 64), (0, 255, 255)]
DARK, EDGE, FACE, INNER = (50, 43, 25, 255), (93, 84, 74, 255), (104, 90, 75, 255), (76, 67, 56, 255)
BAR_STEPS = 64

LETTERS = {
    "a": ["", "", ".###.", "....#", ".####", "#...#", ".####"], "c": ["", "", ".###.", "#....", "#....", "#....", ".###."],
    "d": ["....#", "....#", ".####", "#...#", "#...#", "#...#", ".####"], "e": ["", "", ".###.", "#...#", "#####", "#....", ".####"],
    "f": ["..##", ".#..", "####", ".#..", ".#..", ".#..", ".#.."], "g": ["", "", ".####", "#...#", "#...#", ".####", "....#", ".###."],
    "h": ["#....", "#....", "####.", "#...#", "#...#", "#...#", "#...#"], "l": ["#.", "#.", "#.", "#.", "#.", "#.", ".#"],
    "o": ["", "", ".###.", "#...#", "#...#", "#...#", ".###."], "r": ["", "", "#.##.", "##..#", "#....", "#....", "#...."],
    "t": [".#.", ".#.", "###", ".#.", ".#.", ".#.", "..#"], " ": ["..."],
}


def save(image, path):
    path = os.path.join(OUT, TEXTURES + path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image.save(path)


def load(path):
    return Image.open(path).convert("RGBA")


def word(text, colour):
    """The word in a line 10 high, as the digits are."""
    width = sum(len(LETTERS[c][-1]) + 1 for c in text)
    image, x = Image.new("RGBA", (width, 10)), 0
    for c in text:
        for y, row in enumerate(LETTERS[c]):
            for i, dot in enumerate(row):
                if dot == "#":
                    image.putpixel((x + i, y + 2), colour + (255,))
        x += len(LETTERS[c][-1]) + 1
    return image


def digits():
    """A row for each colour: 0 to 9, a comma and a plus, in sixteen cells."""
    sheet = Image.new("RGBA", (16 * 7, 10 * len(COLOURS)))
    comma = load(HUD + "numbers/comma.png")
    for row, colour in enumerate(COLOURS):
        for i in range(12):
            glyph = Image.new("RGBA", (7, 10))
            if i < 10:
                glyph.alpha_composite(load(HUD + "numbers/%d.png" % i))
            elif i == 10:
                glyph.alpha_composite(comma, (0, 6))
            else:
                ImageDraw.Draw(glyph).rectangle((2, 3, 3, 8), (255, 255, 255, 255))
                ImageDraw.Draw(glyph).rectangle((0, 5, 5, 6), (255, 255, 255, 255))
            tint = Image.new("RGBA", glyph.size, colour + (255,))
            sheet.paste(tint, (i * 7, row * 10), glyph.getchannel("A").point(lambda a: 255 if a > 127 else 0))
    save(sheet, "font/hud/tracker/digits.png")


def panel(height, name):
    """78 GUI pixels wide, two of its pixels to one, framed as the orbs' number tabs are."""
    image = Image.new("RGBA", (156, height * 2), DARK)
    draw = ImageDraw.Draw(image)
    draw.rectangle((2, 2, 153, height * 2 - 3), EDGE)
    draw.rectangle((4, 4, 153, height * 2 - 3), INNER)
    draw.rectangle((4, 4, 151, height * 2 - 5), FACE)
    save(image, "font/hud/tracker/%s.png" % name)


def fill_colour(part):
    """Red at none, yellow by half, green near all, as OSRS's bar."""
    red = 220 if part < 0.5 else 220 * (1 - part) * 2
    green = 200 * min(1, part * 2)
    return int(red), int(green), 20


def bars():
    """Eight by eight fills, 74 by 5 GUI pixels each, from empty to full."""
    sheet = Image.new("RGBA", (8 * 148, 8 * 10))
    draw = ImageDraw.Draw(sheet)
    for i in range(BAR_STEPS):
        x, y = i % 8 * 148, i // 8 * 10
        draw.rectangle((x, y, x + 147, y + 9), DARK)
        draw.rectangle((x + 2, y + 2, x + 145, y + 7), (36, 32, 26, 255))
        wide = round(144 * i / (BAR_STEPS - 1))
        if wide:
            colour = fill_colour(i / (BAR_STEPS - 1))
            draw.rectangle((x + 2, y + 2, x + 1 + wide, y + 7), colour + (255,))
            draw.rectangle((x + 2, y + 2, x + 1 + wide, y + 3), tuple(min(255, c + 60) for c in colour) + (255,))
            draw.rectangle((x + 2, y + 6, x + 1 + wide, y + 7), tuple(int(c * .7) for c in colour) + (255,))
    save(sheet, "font/hud/tracker/bar.png")


def total():
    """The total XP's icon, three bars as the settings' XP icon has them, at a skill icon's size."""
    image = Image.new("RGBA", (16, 16))
    draw = ImageDraw.Draw(image)
    for x, top, colour in ((1, 8, (200, 40, 40)), (6, 4, (40, 170, 40)), (11, 1, (50, 90, 220))):
        draw.rectangle((x - 1, top - 1, x + 4, 15), (0, 0, 0, 255))
        draw.rectangle((x, top, x + 3, 14), colour + (255,))
        draw.line((x, top, x, 14), tuple(min(255, c + 60) for c in colour) + (255,))
    save(image, "font/hud/tracker/total.png")


# The settings icons

def frame(kind):
    """An empty icon: the settings' stone frame, their red one round a chosen setting, or the grey of one that's off."""
    source = {"plain": "minimap_small", "chosen": "minimap_small_chosen", "on": "orbs_on", "off": "orbs_off"}[kind]
    image = load(SETTINGS + source + ".png")
    ground = {"plain": (62, 58, 46), "chosen": (62, 58, 46), "on": (150, 132, 108), "off": (135, 135, 135)}[kind]
    edge = 5 if kind in ("plain", "chosen") else 4
    ImageDraw.Draw(image).rectangle((edge, edge, 39 - edge, 39 - edge), ground + (255,))
    return image


def cross(image):
    draw = ImageDraw.Draw(image)
    for i in range(12):
        for x in (21 + i, 32 - i):
            draw.rectangle((x, 21 + i, x + 2, 21 + i), (220, 30, 30, 255))


def small_panel(draw, x, y, wide, part=.6):
    """The tracker, as small as an icon shows it."""
    draw.rectangle((x, y, x + wide, y + 9), DARK)
    draw.rectangle((x + 1, y + 1, x + wide - 1, y + 8), FACE)
    draw.rectangle((x + 2, y + 2, x + 4, y + 4), (255, 152, 31, 255))
    draw.rectangle((x + wide - 6, y + 2, x + wide - 2, y + 3), (255, 255, 255, 255))
    draw.rectangle((x + 2, y + 6, x + wide - 2, y + 7), (36, 32, 26, 255))
    draw.rectangle((x + 2, y + 6, x + 2 + int((wide - 4) * part), y + 7), (60, 200, 30, 255))


def put_text(image, text, middle, y, colour):
    """Digits and an s, three wide and five high, twice as big."""
    shapes = {"3": "###..#.##..####", "6": "####..####.####", "1": ".#.##..#..#.###", "0": "####.##.##.####", "s": "####..###..####"}
    x = middle - len(text) * 4 + 1
    draw = ImageDraw.Draw(image)
    for c in text:
        for i, dot in enumerate(shapes[c]):
            if dot == "#":
                left, top = x + i % 3 * 2, y + i // 3 * 2
                draw.rectangle((left, top, left + 1, top + 1), colour)
        x += 8


def draw_icon(name, kind):
    image = frame(kind)
    draw = ImageDraw.Draw(image)
    if name.startswith("position_"):
        where = name[9:]
        draw.rectangle((5, 5, 34, 21), (40, 52, 70, 255))
        if where == "minimap":
            draw.ellipse((6, 6, 16, 16), (60, 130, 60, 255), DARK)
            small_panel(draw, 18, 7, 15)
        elif where == "boss_bar":
            draw.rectangle((8, 9, 31, 13), (10, 60, 10, 255))
            draw.rectangle((8, 9, 22, 13), (30, 190, 20, 255))
        else:
            small_panel(draw, {"left": 6, "centre": 12, "right": 18}[where[4:]], 7, 15)
        draw.rectangle((14, 31, 25, 33), DARK)
    elif name.startswith("size_"):
        wide = {"small": 13, "medium": 19, "large": 27}[name[5:]]
        high = {"small": 7, "medium": 11, "large": 15}[name[5:]]
        x, y = 20 - wide // 2, 20 - high // 2
        draw.rectangle((x, y, x + wide, y + high), DARK)
        draw.rectangle((x + 1, y + 1, x + wide - 1, y + high - 1), FACE)
        bar = max(2, high // 4)
        draw.rectangle((x + 2, y + high - 1 - bar, x + wide - 2, y + high - 2), (36, 32, 26, 255))
        draw.rectangle((x + 2, y + high - 1 - bar, x + 2 + wide // 2, y + high - 2), (60, 200, 30, 255))
        draw.rectangle((x + 2, y + 2, x + 1 + bar, y + 1 + bar), (255, 152, 31, 255))
    elif name.startswith("duration_"):
        draw.ellipse((10, 6, 29, 21), (225, 215, 190, 255), DARK)
        draw.line((19, 13, 19, 8), DARK, 2)
        draw.line((19, 13, 25, 13), DARK, 2)
        length = name[9:]
        if length == "permanent":
            for x in (11, 21):
                draw.ellipse((x, 24, x + 8, 31), None, (255, 255, 0, 255), 2)
        else:
            put_text(image, {"short": "3s", "medium": "6s", "long": "10s"}[length], 20, 23, (255, 255, 0, 255))
    elif name.startswith("speed_"):
        count = {"slower": 1, "normal": 2, "faster": 3}[name[6:]]
        for i in range(count):
            y = 20 - count * 4 + i * 9
            for j in range(6):
                draw.rectangle((19 - j, y + j, 20 + j, y + j + 1), (255, 255, 255, 255))
    elif name.startswith("colour_"):
        colour = COLOURS[["white", "yellow", "orange", "red", "pink", "green", "cyan"].index(name[7:])]
        for i, (x, tall) in enumerate(((10, 0), (18, 1), (25, 1))):
            if tall:
                draw.rectangle((x, 13, x + 4, 26), DARK)
                draw.rectangle((x + 1, 14, x + 3, 25), colour + (255,))
        draw.rectangle((9, 18, 15, 20), colour + (255,))
        draw.rectangle((11, 16, 13, 22), colour + (255,))
    else:
        on = kind == "on"
        grey = lambda c: c if on else (sum(c[:3]) // 3,) * 3 + (255,)
        if name.startswith("tracker"):
            small_panel(draw, 8, 9, 23)
            for i in range(5):
                draw.rectangle((19 - i, 23 + i, 20 + i, 24 + i), grey((255, 255, 255, 255)))
        elif name.startswith("group"):
            for i, colour in enumerate(((210, 40, 40), (40, 160, 40), (50, 90, 220))):
                draw.rectangle((7 + i * 9, 10, 13 + i * 9, 16), DARK)
                draw.rectangle((8 + i * 9, 11, 12 + i * 9, 15), grey(colour + (255,)))
            draw.line((7, 19, 32, 19), DARK, 1)
            draw.rectangle((13, 22, 27, 25), grey((255, 255, 255, 255)))
        else:
            draw.rectangle((7, 11, 32, 17), DARK)
            draw.rectangle((8, 12, 22, 16), grey((60, 200, 30, 255)))
            draw.rectangle((23, 20, 32, 22), grey((255, 255, 0, 255)))
            draw.rectangle((23, 24, 29, 25), grey((255, 255, 0, 255)))
        if not on:
            cross(image)
    return image


# In SettingsIcon's order, from custom model data 5150 up.
ICONS = [(name + "_" + state, state) for name in ("tracker", "group", "left") for state in ("on", "off")]
for choices in (["position_minimap", "position_top_left", "position_top_centre", "position_top_right", "position_boss_bar"],
                ["size_small", "size_medium", "size_large"],
                ["duration_short", "duration_medium", "duration_long", "duration_permanent"],
                ["speed_slower", "speed_normal", "speed_faster"],
                ["colour_white", "colour_yellow", "colour_orange", "colour_red", "colour_pink", "colour_green", "colour_cyan"]):
    ICONS += [(name, "plain") for name in choices] + [(name + "_chosen", "chosen") for name in choices]


def main():
    digits()
    panel(26, "panel")
    panel(18, "panel_small")
    bars()
    total()
    save(word("left", (255, 255, 0)), "font/hud/tracker/left.png")
    save(word("goal reached", (64, 255, 64)), "font/hud/tracker/goal_reached.png")
    for name, kind in ICONS:
        save(draw_icon(name.replace("_chosen", ""), kind), "item/ms/interface/tracker/%s.png" % name)


if __name__ == "__main__":
    main()
