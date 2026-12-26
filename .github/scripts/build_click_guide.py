"""The panel beside a menu that says what each click does there (the plugin's ClickGuide): the chest window's own frame,
as tall as its lines.

    python .github/scripts/build_click_guide.py

Writes, replacing what it wrote before:
    assets/minecraft/textures/font/panel/*.png    the frame's top, one line of it and its foot; the mouse and
                                                  shift key icons, copied from the icon font's sheet
    assets/panel/font/default.json                the font: each piece at every height it can be at, and the menu font's
                                                  letters on the lines the gui font has none for
and checks each piece moves the pen as far as ClickGuide says (ADVANCE, ICONS), as build_trade_interface.py does. Commit what it
writes.

In GUI pixels from the window's top left: the frame starts level with the chest's (y 4), the lines at y 20, 8 apart,
where the gui font has the menu font's letters up to y 124. A glyph's top sits at the title's line (6) plus 7, less its
ascent: ascent = 13 - top.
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

WIDTH = 118
TOP, FIRST_LINE, LINE, LINES = 4, 20, 8, 22
FOOT = 4
ADVANCE = WIDTH + 1

# the icon font's sheet, and the icons a line can have, in ClickGuide's order: their place in it
# and how far each moves the pen (a left and a right click, the shift key's halves)
ICON_SHEET = "unicode_page_90_flat.png"
ICON, ICONS = 8, [(57, 8), (58, 9), (62, 9), (63, 9)]

# where each starts: the icons (4 to a line), the frame, and the letters' lines from y 132 (96 to a line)
ICONS_AT, HEAD_AT, LINE_AT, FOOT_AT = 0xEE00, 0xEF40, 0xEF41, 0xEF60
GUI_LINES = 14  # the lines the gui font already has
LETTERS_AT = [0xF650 + 96 * i for i in range(7)] + [0xEFA0]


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


def icons():
    sheet = Image.open(os.path.join(TEX, "font", ICON_SHEET)).convert("RGBA")
    cell = sheet.height  # one row
    out = Image.new("RGBA", (cell * len(ICONS), cell))
    for i, (at, _) in enumerate(ICONS):
        out.paste(sheet.crop((at * cell, 0, (at + 1) * cell, cell)), (i * cell, 0))
    return out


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
        if advance(im, height) != ADVANCE:
            problems.append("%s moves the pen %d, ClickGuide says %d" % (name, advance(im, height), ADVANCE))
    provider("panel/head.png", FIRST_LINE - TOP, TOP, [chr(HEAD_AT)], "the frame's top")
    for i in range(LINES):
        provider("panel/line.png", LINE, FIRST_LINE + LINE * i, [chr(LINE_AT + i)], "the frame, line %d" % i)
    for i in range(LINES + 1):
        provider("panel/foot.png", FOOT, FIRST_LINE + LINE * i, [chr(FOOT_AT + i)], "the frame's foot under %d lines" % i)

    sheet = icons()
    sheet.save(os.path.join(OUT, "clicks.png"), optimize=True)
    for i, (at, moves) in enumerate(ICONS):
        moved = advance(sheet.crop((i * sheet.height, 0, (i + 1) * sheet.height, sheet.height)), ICON)
        if moved != moves:
            problems.append("icon %d moves the pen %d, ClickGuide says %d" % (at, moved, moves))
    for i in range(LINES):
        at = ICONS_AT + len(ICONS) * i
        provider("panel/clicks.png", ICON, FIRST_LINE + LINE * i, ["".join(chr(at + c) for c in range(len(ICONS)))], "the icons, line %d" % i)
    for i, at in enumerate(LETTERS_AT):
        rows = ["".join(chr(at + r * 16 + c) for c in range(16)) for r in range(6)]
        provider("characters.png", 8, FIRST_LINE + LINE * (GUI_LINES + i), rows, "the menu font, line %d" % (GUI_LINES + i))
    chars = [c for p in providers for r in p["chars"] for c in r if c != "\0"]
    if len(chars) != len(set(chars)):
        problems.append("a character is in two places")
    open(FONT, "w", encoding="utf-8", newline="\n").write(json.dumps({"providers": providers}, indent=2) + "\n")

    print("%d lines, %d wide" % (LINES, WIDTH))
    if problems:
        print("\n".join(problems))
        sys.exit(1)


if __name__ == "__main__":
    main()
