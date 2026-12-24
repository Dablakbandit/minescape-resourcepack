"""The Grand Exchange collection box's pictures (the plugin's GrandExchangeCollectInventory), put together from the Grand
Exchange window's own: its Buy, Sell and Empty boxes (stone_hoe *exchange) with a slot at each bottom corner for what
waits on the offer, the box the collect-all buttons sit in, and its progress bars, smaller, to fit under a box's title.

    python .github/scripts/build_collection_box.py

Writes, replacing what it wrote before:
    assets/minecraft/textures/item/ms/interface/collection_box/  the boxes
    assets/ms/models/interface/collection_box/                   their models, and the bars' (the Exchange's textures)
    assets/minecraft/models/item/bone.json                       their overrides, from BONE_START
Commit what it writes.

A box covers three slots by two. Its picture is held by the middle slot of its top row, and its bar by the right one.
"""
import json
import os
import sys

from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
EXCHANGE = os.path.join(ROOT, "assets", "minecraft", "textures", "item", "custom", "stone_hoe")
ITEM_OUT = os.path.join(ROOT, "assets", "minecraft", "textures", "item", "ms", "interface", "collection_box")
MODEL_OUT = os.path.join(ROOT, "assets", "ms", "models", "interface", "collection_box")
EXCHANGE_MODELS = os.path.join(ROOT, "assets", "ms", "models", "stone_hoe")
BONE = os.path.join(ROOT, "assets", "minecraft", "models", "item", "bone.json")
BONE_START = 1613
ID = '"ms:interface/collection_box/'

GOLD, SHADOW, SLOT = (204, 153, 0, 255), (0, 0, 0, 255), (71, 62, 51, 255)
# the Empty box: its two corner slots (left, top, right, bottom), and the inside of each, where its bag buttons are
CORNERS = (((17, 46, 47, 77), (19, 48, 45, 77)), ((81, 46, 109, 77), (83, 48, 109, 77)))
TITLE = (19, 19, 109, 33)  # inside its title bar
# "Collect" in the letters of Buy, Sell and Empty
LETTERS = {
    "C": [".####.", "##..##", "##....", "##....", "##....", "##....", "##....", "##....", "##..##", ".####."],
    "o": ["", "", "", "", ".####.", "##..##", "##..##", "##..##", "##..##", ".####."],
    "l": ["##"] * 10,
    "e": ["", "", "", "", ".####.", "##..##", "##..##", "######", "##....", ".#####"],
    "c": ["", "", "", "", ".####.", "##..##", "##....", "##....", "##..##", ".####."],
    "t": ["", ".##.", ".##.", ".##.", "####", ".##.", ".##.", ".##.", ".##.", ".###"],
}


def picture(name):
    return Image.open(os.path.join(EXCHANGE, name + ".png")).convert("RGBA")


def fill(im, box, colour):
    im.paste(colour, box)


def slots(im, empty):
    for edge, inside in CORNERS:
        im.paste(empty.crop(edge), edge[:2])
        fill(im, inside, SLOT)
    return im


def write(im, word):
    width = sum(max(map(len, LETTERS[c])) + 1 for c in word) - 1
    left = (TITLE[0] + TITLE[2] - width) // 2
    at = []
    for c in word:
        at += [(left + x, 20 + y) for y, row in enumerate(LETTERS[c]) for x, p in enumerate(row) if p == "#"]
        left += max(map(len, LETTERS[c])) + 1
    for x, y in at:
        im.putpixel((x + 1, y + 1), SHADOW)
    for x, y in at:
        im.putpixel((x, y), GOLD)
    return im


def boxes():
    empty = picture("emptyexchange")
    bare = empty.copy()  # nothing to buy or sell here: no bag buttons
    fill(bare, (18, 46, 109, 77), (0, 0, 0, 0))
    for y in range(46, 77):  # the frame's inner edge, where a slot covered it
        for x in (17, 18, 109):
            bare.putpixel((x, y), empty.getpixel((x, 42)))
    title = slots(empty.copy(), empty)
    fill(title, TITLE, empty.getpixel((22, 25)))
    return [("buy", slots(picture("buyexchange"), empty), "a buy offer"),
            ("sell", slots(picture("sellexchange"), empty), "a sell offer"),
            ("empty", bare, "no offer"),
            ("collect", write(title, "Collect"), "round the collect-all buttons")]


def model(source, texture, translation, scale):
    with open(os.path.join(EXCHANGE_MODELS, source + ".json"), encoding="utf-8") as f:
        m = json.load(f)
    if texture:
        m["textures"] = {k: texture for k in m["textures"]}
    m["display"] = {"gui": {"translation": translation, "scale": scale}}
    return m


def save(name, m):
    with open(os.path.join(MODEL_OUT, name + ".json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(m, f, indent="\t")
        f.write("\n")


def main():
    os.makedirs(ITEM_OUT, exist_ok=True)
    os.makedirs(MODEL_OUT, exist_ok=True)
    names = []
    for name, im, what in boxes():
        im.save(os.path.join(ITEM_OUT, name + ".png"), optimize=True)
        save(name, model("buyexchange", "item/ms/interface/collection_box/" + name, [0, 0, -8], [1.1, 1.1, 0.0001]))
        names.append((name, what))
    for tenth in range(11):
        name = "bar_%d" % (tenth * 10)
        save(name, model("%dexchange" % (tenth * 10), None, [-9.1, -6.6, 0], [1.36, 1.75, 1.75]))
        names.append((name, "a bar %d%% full" % (tenth * 10)))

    bone = open(BONE, "rb").read().decode("utf-8")
    nl = "\r\n" if "\r\n" in bone else "\n"
    lines = [l for l in bone.split(nl) if ID not in l]
    close = max(i for i, l in enumerate(lines) if l.strip() == "]")
    lines[close - 1] = lines[close - 1].rstrip(",") + ","
    used = {json.loads(l.rstrip(","))["predicate"].get("custom_model_data") for l in lines[:close] if l.startswith('{"predicate"')}
    added = []
    for i, (name, what) in enumerate(names):
        if BONE_START + i in used:
            sys.exit("bone %d is taken" % (BONE_START + i))
        added.append('{"predicate": {"custom_model_data":%d},"model":%s%s"}' % (BONE_START + i, ID, name))
        print("bone %d  %-8s %s" % (BONE_START + i, name, what))
    lines[close:close] = [l + ("," if i < len(added) - 1 else "") for i, l in enumerate(added)]
    out = nl.join(lines)
    json.loads(out)
    with open(BONE, "wb") as f:
        f.write(out.encode("utf-8"))


if __name__ == "__main__":
    main()
