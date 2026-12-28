"""Writes the moving speech's font (font/speech/, assets/speech/font/default.json): overhead chat's effects
("red:wave:hello") as text, so they move the same for everyone. A shader pack replaces the text shader for everything in
the world (Iris, OptiFine), so nothing the shader would do reaches those players; a font does.

The plugin (OverheadSpeechBubble) sends the speech each tick with every letter where it is then. The letters are
ascii.png's from "!" to "~", LETTERS of them, one after another in each way of drawing them, from FIRST on:
    RISES    that far down its line in pixels, up when negative (wave, wave2, shake)
    SLIDES   the same, but cut to the line (slide)
    CUTS     cut by that many pixels off its left, or off its right when negative (scroll)
A letter is as wide in all of them: where a cut takes its last column, a pixel too clear to be drawn keeps the width.
From SPACE on is room with nothing drawn, SPACES pixels each.

Run from the repo's root, after changing it or ascii.png, and commit what it writes:
    python .github/scripts/speech_font.py
"""
import json
import os

from PIL import Image

FIRST, SPACE = 0xE000, 0xF000
LETTERS = [chr(c) for c in range(0x21, 0x7F)]
RISES = range(-5, 6)
SLIDES = CUTS = [n for n in range(-7, 8) if n]
SPACES = [*range(-8, 0), *range(2, 9), 16, 32, 64]
# a letter's cell in the texture and on screen, the default font's ascent and how many letters a row holds
CELL, PIXELS, ASCENT, COLUMNS = 16, 8, 7, 16
TEXEL = CELL // PIXELS
TEXTURES = "assets/minecraft/textures/font/"
CLEAR = (255, 255, 255, 1)


def letters():
    sheet = Image.open(TEXTURES + "ascii.png").convert("RGBA")
    return [sheet.crop((ord(c) % 16 * CELL, ord(c) // 16 * CELL, ord(c) % 16 * CELL + CELL, ord(c) // 16 * CELL + CELL)) for c in LETTERS]


def width(letter):
    """The columns it takes, as Minecraft counts them: to the last with anything in it."""
    return letter.getchannel("A").point(lambda a: 255 if a else 0).getbbox()[2]


def kept(letter, drawn):
    """What is drawn of it, as wide as all of it."""
    drawn.putpixel((width(letter) - 1, 0), drawn.getpixel((width(letter) - 1, 0)) if drawn.getpixel((width(letter) - 1, 0))[3] else CLEAR)
    return drawn


def slid(letter, down):
    drawn = Image.new("RGBA", letter.size)
    drawn.paste(letter, (0, down * TEXEL))
    return kept(letter, drawn)


def cut(letter, by):
    drawn = letter.copy()
    drawn.paste((0, 0, 0, 0), (0, 0, by * TEXEL, CELL) if by > 0 else (CELL + by * TEXEL, 0, CELL, CELL))
    return kept(letter, drawn)


def sheet(drawn, tall):
    """The letters in rows of COLUMNS, each at the top of a cell that tall."""
    image = Image.new("RGBA", (COLUMNS * CELL, -(-len(drawn) // COLUMNS) * tall))
    for i, letter in enumerate(drawn):
        image.paste(letter, (i % COLUMNS * CELL, i // COLUMNS * tall))
    return image


def rows(first, count):
    chars = [chr(first + i) for i in range(count)] + ["\0"] * (-count % COLUMNS)
    return ["".join(chars[at:at + COLUMNS]) for at in range(0, len(chars), COLUMNS)]


def main():
    os.makedirs(TEXTURES + "speech", exist_ok=True)
    os.makedirs("assets/speech/font", exist_ok=True)
    ascii_letters, count = letters(), len(LETTERS)
    # a glyph can stand no higher than its cell is tall, so the letters that move have as much room again below them
    sheet(ascii_letters, 2 * CELL).save(TEXTURES + "speech/letters.png", optimize=True)
    drawn = [slid(letter, down) for down in SLIDES for letter in ascii_letters] + [cut(letter, by) for by in CUTS for letter in ascii_letters]
    sheet(drawn, CELL).save(TEXTURES + "speech/cut.png", optimize=True)
    providers = [{"type": "bitmap", "file": "minecraft:font/speech/letters.png", "ascent": ASCENT - down, "height": 2 * PIXELS,
                  "chars": rows(FIRST + i * count, count)} for i, down in enumerate(RISES)]
    providers.append({"type": "bitmap", "file": "minecraft:font/speech/cut.png", "ascent": ASCENT, "height": PIXELS,
                      "chars": rows(FIRST + len(RISES) * count, len(drawn))})
    # as the offset font: a texture as wide as it is tall with one pixel in its last column, far out of sight
    providers += [{"type": "bitmap", "file": "minecraft:font/hud/text/bump.png", "ascent": -32768, "height": n - 1 if n > 0 else n - 2,
                   "chars": [chr(SPACE + i)]} for i, n in enumerate(SPACES)]
    with open("assets/speech/font/default.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"providers": providers}, f, ensure_ascii=True, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main()
