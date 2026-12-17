"""
noted_icons.py

A noted icon for every item the plugin lets be noted, made from the item's own inventory art, and
run/noted.txt (the plugin's noted_icons.json) with every one of them.

The plugin notes every item that isn't stackable, unique or untradeable (Items.setupNoted). A noted
item is leather horse armour whose custom model data is minus its icon's number, the number
run/noted.txt gives its field name (lowercase); an item with no number there draws the plain note
(ms:wooden_shovel/note, number 1). Each icon is a model of its own, ms:noted/<key>, on feather.json
by its number, its texture item/custom/noted/icons/<key> (32x32).

An item without a number gets one here, the next after the highest in feather.json or run/noted.txt,
with an icon drawn the way the others are drawn: the note's paper with the item's inventory sprite
on it at five eighths its size, outlined in black. The paper isn't a file of its own: it is what every icon already in
item/custom/noted/icons has where its item isn't, taken from them as this runs (each pixel's most
common colour, followed in from the edge through the colours close to its neighbours'). Existing
keys keep their numbers and existing icons are never redrawn.

The item's art is what its inventory shows: its model by its material and custom model data (leather
horse armour, or the legacy materials some items are still on), or for leather armour its icon in its
colour (armour/<piece>.json, as count_icons.py bakes it). A flat model (item/generated, item/handheld)
gives its layers; a model of elements gives its inventory view, drawn here as the game draws it (its
elements turned by its gui display, its faces shaded by side: build_bedrock.py's render_icon, at its
full 64 pixels, taken down to the paper's 20 in one step). Items with no model, or a 3D model with a
texture the pack hasn't got, are listed and left on the plain note.

Which items the plugin notes is read from its source (a checkout of the plugin given as --plugin):
the fields of Items.java and MembersItems.java, their classes' parents across the plugin's source,
and their tradeability in ItemInfo.java.

Usage (from the resourcepack root):
    python .github/scripts/noted_icons.py --plugin <plugin checkout>               report only
    python .github/scripts/noted_icons.py --plugin <plugin checkout> --write       icons, models,
                                                                                  feather.json, run/noted.txt
    ... --json <file>      also write the complete list there (the plugin's noted_icons.json)
    ... --sheet <png>      a contact sheet of the icons made (--sheet-new, 40), and ten old ones below
"""

import argparse
import collections
import glob
import json
import os
import re
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import armour_looks  # noqa: E402
import build_bedrock  # noqa: E402
import count_icons  # noqa: E402

ROOT = count_icons.ROOT
MODELS = count_icons.MODELS
NOTED_LIST = os.path.join(ROOT, "run", "noted.txt")
FEATHER = os.path.join(MODELS, "feather.json")
ICONS = "item/custom/noted/icons"
ICON_DIR = os.path.join(ROOT, "assets", "minecraft", "textures", *ICONS.split("/"))
NOTED_MODELS = os.path.join(ROOT, "assets", "ms", "models", "noted")
SIZE = 32
# where the item goes on the paper: the sprite (its 32x32 canvas) scaled to ITEM_SIZE and put at ITEM_AT,
# as the icons already drawn have it (a sprite filling its 32 columns spans the paper's columns 6 to 25)
ITEM_SIZE = 20
ITEM_AT = (6, 6)
OPAQUE = 192  # a scaled pixel at least this opaque is drawn, whole; anything less shows the paper
OUTLINE = (0, 0, 0)
FLAT_ROOTS = ("item/generated", "item/handheld", "builtin/generated", "item/handheld_rod")
ARMOUR_MATERIALS = {"LEATHER_CHESTPLATE": "chest", "LEATHER_LEGGINGS": "legs", "LEATHER_BOOTS": "boots"}
# classes whose items stack: never noted (Items.setupNoted: not StackableItems, a stack of one)
STACKING = {"StackableItems", "TexturedItems", "EdibleStackableItems", "BankItems"}
UNIQUE = ("SingleItems", "IUniqueItems")


# -- the plugin's noteable items ------------------------------------------------------------------

def plugin_classes(plugin):
    """class -> (parent, implemented interfaces text) across the plugin's Java source."""
    parents = {}
    pattern = re.compile(r"\b(?:class|interface)\s+(\w+)(?:<[^{]*?>)?(?:\s+extends\s+(\w+))?(?:<[^{]*?>)?"
                         r"(?:\s+implements\s+([^{]*))?\s*\{")
    for path in glob.glob(os.path.join(plugin, "**", "src", "main", "java", "**", "*.java"), recursive=True):
        with open(path, encoding="utf-8", errors="replace") as f:
            for m in pattern.finditer(f.read()):
                parents.setdefault(m.group(1), (m.group(2), m.group(3) or ""))
    return parents


def noteable(plugin):
    """[(field, class, material, custom model data)] the plugin notes, in declaration order."""
    items = os.path.join(plugin, "modules", "minescape-items", "src", "main", "java", "me", "minescape", "gameplay", "items")
    info = os.path.join(plugin, "modules", "minescape-items", "minescape-items-info", "src", "main", "java", "me",
                        "minescape", "gameplay", "items", "ItemInfo.java")
    parents = plugin_classes(plugin)

    def lineage(cls):
        out = []
        while cls and cls not in out:
            out.append(cls)
            cls = parents.get(cls, (None, ""))[0]
        return out

    tradeable = {}
    with open(info, encoding="utf-8", errors="replace") as f:
        for m in re.finditer(r'add\("(\w+)",\s*(true|false)', f.read()):
            tradeable[m.group(1)] = m.group(2) == "true"
    found = []
    for name in ("Items.java", "MembersItems.java"):
        with open(os.path.join(items, name), encoding="utf-8", errors="replace") as f:
            source = re.sub(r"//[^\n]*", "", f.read())
        for m in re.finditer(r"public\s+static\s+(?:final\s+)?(\w+)(?:<[^>]*>)?\s+(\w+)\s*=\s*([^;]*);", source):
            kind, field, expr = m.groups()
            made = re.match(r"\s*new\s+(\w+)", expr) or re.match(r"\s*(\w+)\.", expr)
            cls = made.group(1) if made else kind
            line = lineage(cls)
            if STACKING & set(line) or "SingleItems" in line or any("IUniqueItems" in parents.get(c, (None, ""))[1] for c in line):
                continue
            if not tradeable.get(field, False):
                continue
            look = re.search(r"Material\.(\w+)\s*,\s*(\d+)", expr)
            found.append((field, cls, look.group(1) if look else None, int(look.group(2)) if look else None))
    return found


# -- the item's inventory art ---------------------------------------------------------------------

def exact_model(material, cmd):
    """The model the material's overrides give exactly this custom model data, or None."""
    path = os.path.join(MODELS, material.lower() + ".json")
    if not os.path.exists(path):
        return None
    picked = None
    for override in count_icons.read_json(path).get("overrides", []):
        if override.get("predicate", {}) == {"custom_model_data": cmd}:
            picked = override["model"]
    return count_icons.full(picked) if picked else None


def texture(ref):
    path = count_icons.texture_path(ref)
    return Image.open(path).convert("RGBA") if os.path.exists(path) else None


def flat_layers(ref):
    """(layers [(name, texture reference)], why not) for a flat model: its layer textures in order."""
    models, root = count_icons.chain(ref)
    if not models:
        return None, "no model %s" % ref
    if any("elements" in m for m in models):
        return None, "3D model %s" % ref
    if root not in FLAT_ROOTS:
        return None, "model %s ends on %s" % (ref, root)
    textures = {}
    for model in reversed(models):
        textures.update(model.get("textures", {}))
    layers = []
    for i in range(16):
        value = textures.get("layer%d" % i)
        while value and value.startswith("#"):
            value = textures.get(value[1:])
        if value is None:
            break
        layers.append(("layer%d" % i, value))
    return (layers, None) if layers else (None, "model %s has no layers" % ref)


def compose(layers, tint=None):
    """The layers drawn over one another at the largest's size; tint (r, g, b) colours layer0."""
    images = []
    for name, ref in layers:
        image = texture(ref)
        if image is None:
            return None, "no texture %s" % ref
        if tint and name == "layer0":
            r, g, b = tint
            image.putdata([(round(pr * r / 255), round(pg * g / 255), round(pb * b / 255), pa) for pr, pg, pb, pa in image.getdata()])
        images.append(image.crop((0, 0, image.width, image.width)))  # an animated strip's first frame
    size = max(i.width for i in images)
    out = Image.new("RGBA", (size, size))
    for image in images:
        out.alpha_composite(image.resize((size, size), Image.NEAREST))
    return out, None


def gui_view(ref):
    """(the 3D model's inventory view, RENDER x RENDER, None) or (None, why not). Its textures must all be
    the pack's own: build_bedrock would fetch the client jar for one it hasn't got."""
    import io
    model = build_bedrock.load_model(ref)
    if model is None or model.kind != "3d":
        return None, "no 3D model %s" % ref
    for element in model.elements:
        for face in (element.get("faces") or {}).values():
            texture_ref = model.face_texture(face) if isinstance(face, dict) else None
            if texture_ref and not os.path.exists(count_icons.texture_path(texture_ref)):
                return None, "3D model %s: no texture %s" % (ref, texture_ref)
    if "gui" not in model.display and model.root and model.root.startswith("block/"):
        model.display["gui"] = count_icons.BLOCK_DISPLAY["gui"]
    kind, _, job = build_bedrock.icon_task(model)
    if kind != "3d":
        return None, "3D model %s draws nothing" % ref
    view = Image.open(io.BytesIO(build_bedrock.render_icon(job, build_bedrock.RENDER))).convert("RGBA")
    if not np.array(view)[..., 3].any():
        return None, "3D model %s draws nothing in the inventory" % ref
    return view, None


def art(ref, tint=None):
    """The inventory art of a model: its layers, or its 3D view."""
    layers, why = flat_layers(ref)
    if layers:
        return compose(layers, tint)
    if why.startswith("3D model"):
        return gui_view(ref)
    return None, why


def sprite(material, cmd):
    """(the item's inventory sprite, None) or (None, why there is none)."""
    if material is None:
        return None, "no material and number in its declaration"
    piece = ARMOUR_MATERIALS.get(material)
    if piece and cmd > armour_looks.CUSTOM_MODEL_DATA:
        item = armour_looks.items(piece).get(cmd - armour_looks.CUSTOM_MODEL_DATA)
        if item is None:
            return None, "no armour/%s.json item %d" % (piece, cmd)
        return art(count_icons.full(item["icon"]), item["icon_colour"])
    ref = exact_model(material, cmd)
    if ref is None:
        return None, "no %s model for %d" % (material.lower(), cmd)
    return art(ref)


# -- the icon -------------------------------------------------------------------------------------

def paper():
    """The note's paper, as every icon drawn has it where its item isn't (see the top)."""
    files = sorted(glob.glob(os.path.join(ICON_DIR, "*.png")))
    stack = np.stack([np.array(Image.open(f).convert("RGBA").resize((SIZE, SIZE), Image.NEAREST)) for f in files]).astype(np.int32)
    ranked = {}
    for y in range(SIZE):
        for x in range(SIZE):
            colours, counts = np.unique(stack[:, y, x], axis=0, return_counts=True)
            ranked[y, x] = [tuple(int(v) for v in colours[i]) for i in np.argsort(-counts, kind="stable")[:64]]
            if counts.max() > len(files) / 2:
                ranked[y, x] = ranked[y, x][:1] + [None]  # settled: the paper shows here in most icons
    colour = {p: r[0] for p, r in ranked.items() if r[-1] is None}
    changed = True
    while changed:
        changed = False
        for y in range(SIZE):
            for x in range(SIZE):
                if (y, x) in colour:
                    continue
                near = [colour[p] for p in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)) if p in colour and colour[p][3] == 255]
                if len(near) < 2:
                    continue
                mean = np.mean([n[:3] for n in near], 0)
                for c in ranked[y, x]:
                    if c and c[3] == 255 and np.abs(np.array(c[:3]) - mean).sum() <= 24:
                        colour[y, x] = c
                        changed = True
                        break
    if len(colour) != SIZE * SIZE:
        raise SystemExit("the paper can't be found under %d pixels" % (SIZE * SIZE - len(colour)))
    out = np.zeros((SIZE, SIZE, 4), np.uint8)
    for (y, x), c in colour.items():
        out[y, x] = c
    return Image.fromarray(out)


def icon(note, item):
    """The item on the paper: scaled smoothly (colour weighted by its alpha, so no dark fringe), its
    edge kept hard where it is mostly opaque, and a black outline around it as the icons drawn have.
    A sprite bigger than the icon (a 3D model's view) is averaged straight down to the paper's size."""
    big = item.width > SIZE
    pixels = np.array(item.convert("RGBA") if big else item.convert("RGBA").resize((SIZE, SIZE), Image.NEAREST)).astype(np.float64)
    alpha = pixels[..., 3:] / 255
    weighted = np.concatenate([pixels[..., :3] * alpha, pixels[..., 3:]], -1)
    scaled = np.stack([np.array(Image.fromarray(weighted[..., i].astype(np.float32)).resize((ITEM_SIZE, ITEM_SIZE), Image.BOX if big else Image.BILINEAR))
                       for i in range(4)], -1)
    shown = scaled[..., 3] >= OPAQUE
    colour = np.clip(scaled[..., :3] / np.maximum(scaled[..., 3:] / 255, 1e-6), 0, 255)
    out = np.array(note.convert("RGBA"))
    x, y = ITEM_AT
    grown = np.zeros((ITEM_SIZE + 2, ITEM_SIZE + 2), bool)
    grown[1:-1, 1:-1] = shown
    ring = (np.roll(grown, 1, 0) | np.roll(grown, -1, 0) | np.roll(grown, 1, 1) | np.roll(grown, -1, 1)) & ~grown
    for ry, rx in zip(*np.nonzero(ring)):
        out[y + ry - 1, x + rx - 1, :3] = OUTLINE
    area = out[y:y + ITEM_SIZE, x:x + ITEM_SIZE]
    area[shown, :3] = np.round(colour[shown]).astype(np.uint8)
    return Image.fromarray(out)


# -- files ----------------------------------------------------------------------------------------

def write_json(path, data):
    """As the pack's own files are: four spaces, CRLF."""
    with open(path, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(json.dumps(data, indent=4, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plugin", required=True, help="a checkout of the plugin")
    parser.add_argument("--write", action="store_true", help="write the icons, models, feather.json and run/noted.txt")
    parser.add_argument("--json", help="also write the complete list here")
    parser.add_argument("--sheet", help="a contact sheet of the new icons and some old ones")
    parser.add_argument("--sheet-new", type=int, default=40, help="how many new icons the sheet shows (40)")
    args = parser.parse_args()

    listed = count_icons.read_json(NOTED_LIST)
    feather = count_icons.read_json(FEATHER)
    numbers = {o["predicate"]["custom_model_data"] for o in feather["overrides"]}
    nxt = max(numbers | set(listed.values())) + 1

    made, unmade = [], []
    for field, cls, material, cmd in noteable(args.plugin):
        key = field.lower()
        if key in listed:
            continue
        image, why = sprite(material, cmd)
        if image is None:
            unmade.append((key, why))
        else:
            made.append((key, image))
    print("noteable items without a noted icon: %d; drawn here: %d; left on the plain note: %d"
          % (len(made) + len(unmade), len(made), len(unmade)))
    for key, why in unmade:
        print("  plain note: %s (%s)" % (key, why))

    note = paper()
    out = dict(listed)
    icons = []
    for key, image in made:
        if key in out:
            continue
        out[key] = nxt
        icons.append((key, nxt, icon(note, image)))
        nxt += 1

    if args.write:
        for key, number, image in icons:
            image.save(os.path.join(ICON_DIR, key + ".png"))
            write_json(os.path.join(NOTED_MODELS, key + ".json"),
                       {"parent": "item/generated", "textures": {"layer0": "%s/%s" % (ICONS, key)}})
            feather["overrides"].append({"model": "ms:noted/" + key, "predicate": {"custom_model_data": number}})
        write_json(FEATHER, feather)
        write_json(NOTED_LIST, out)
        print("wrote %d icons; run/noted.txt has %d keys" % (len(icons), len(out)))
    if args.json:
        write_json(args.json, out)
    if args.sheet:
        old = sorted(k for k in listed if os.path.exists(os.path.join(ICON_DIR, k + ".png")))
        old = [(k, Image.open(os.path.join(ICON_DIR, k + ".png")).convert("RGBA")) for k in old[::max(1, len(old) // 10)][:10]]
        contact_sheet(args.sheet, [(k, i) for k, _, i in icons][:args.sheet_new], old)


def contact_sheet(path, new, old, scale=3, columns=10):
    """The new icons, then a row of old ones, each over the inventory's slot colour."""
    cell = SIZE * scale + 8
    rows = (len(new) + columns - 1) // columns + 1
    sheet = Image.new("RGBA", (columns * cell, rows * cell + 12), (139, 139, 139, 255))
    for i, (key, image) in enumerate(new + [(None, None)] * ((-len(new)) % columns) + old):
        if image is None:
            continue
        x, y = (i % columns) * cell + 4, (i // columns) * cell + 4 + (12 if i >= len(new) + (-len(new)) % columns else 0)
        sheet.alpha_composite(image.resize((SIZE * scale, SIZE * scale), Image.NEAREST), (x, y))
    sheet.save(path)


if __name__ == "__main__":
    main()
