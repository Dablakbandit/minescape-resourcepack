"""How each leather armour item looks worn, for the armour shader (see build_shaders.py).

armour/chest.json, armour/legs.json and armour/boots.json at the pack's root define every armour item
of that piece: its custom model data (10000 + its tile, 1 to 255), the look it wears (a Blockbench model
armour/models/<piece>/<name>.bbmodel, whose texture <name>.png is the flat look, or plain), any of that
model's textures it swaps for an image of its own ("textures", replaced()), the colour that look is dyed
where it is grey, its inventory icon (count_icons.py colours it the same) and its
shape. build_armour.py bakes each item's look in its colour into a tile of the armour sheets, and the
tables here tell the shader which sheet tile each item's tile is, and its shape; items that look the
same share a sheet tile.

The plugin puts an item's tile in its dye, (dye >> 13) & 255 (ItemCount; bit 21 above it is the low-detail switch); the shader draws that tile
as it is, coloured already, and for skirts and robes hangs the leggings from the waist. Tile 0 is the
plain look dyed by the dye itself: leather the plugin doesn't define.

Layer 1 draws chestplates and boots: its tile n holds chest item n's look on the body and arms and
boots item n's on the legs, each piece showing only its own boxes. Layer 2 draws leggings.

Pure Python: CI's shader build imports it.
"""
import base64, hashlib, json, os, re

# The shapes a piece has unless its item says otherwise: leggings' own legs, a body with nothing below
# the waist.
LEGS = 0
TORSO_NONE = 0

# An item's tile, 0 to 511 (the dye's nine bits); its custom model data is 10000 + it.
TILES = 512
# The tiles an armour item may have: the dye's bit 21, the ninth tile bit, is the low-detail switch
# (armour_stitch.py's low_detail()), so a worn piece's tile is 1 to 255, as a posed piece's already is.
WORN_TILES = 256
CUSTOM_MODEL_DATA = 10000
# A look: one armour texture at the pack's 256x128 (Minecraft's 64x32 layout, four texels a pixel).
TILE = (256, 128)
# On a sheet a look keeps only its body half, the rows from SHEET_TOP: the top half is the head's and hat's,
# which no armour piece here draws (chest, legs and boots, gloves and amulets all sit below it). Tiles across
# a sheet: a 4096-wide sheet, whose texture positions (12 bits each way) still reach every texel.
SHEET_TOP = 64
SHEET_TILE = (256, 64)
COLUMNS = 16
PIECES = ("chest", "legs", "boots")
SHAPES = {"chest": ("none", "fauld", "jerkin", "tunic"), "legs": ("legs", "skirt", "robe", "skirt_over_legs"),
          "boots": ("none",)}


# The looks' sources, at the pack's root: the models, and the plain looks (which have none).
SOURCE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "armour"))
MODELS = os.path.join(SOURCE, "models")
# where each model's flat look is written out for the build to read (gitignored)
EXTRACTED = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "cache", "armour_looks"))
LAYER_PARTS = {1: ("chest", "boots"), 2: ("legs",)}


def plain_file(part):
    return os.path.join(SOURCE, "plain", part + ".png")


def replaced(part, entry, where):
    """The textures an item swaps in its look's model for images of its own: {a texture's name in the
    model: the image's path}, from its "textures" ({"<look>_details.png": "<folder>/<image>.png"}, the
    images' paths from armour/models/<part>/), checked. The images keep the model's layout (its faces'
    places on the texture), each as big as the texture it takes the place of."""
    found = {}
    for name, image in sorted((entry.get("textures") or {}).items()):
        path = os.path.join(MODELS, part, *image.split("/"))
        if not image.endswith(".png") or not os.path.isfile(path):
            raise ValueError("%s: no image armour/models/%s/%s for its %s" % (where, part, image, name))
        found[name] = path
    return found


def swapped_look(look, textures):
    """The name of a look with textures swapped (replaced()): <look>@<its images' names>."""
    if not textures:
        return look
    return look + "@" + "+".join(sorted({os.path.splitext(os.path.basename(p))[0] for p in textures.values()}))


def swapped(part):
    """{name: (its model's path, its textures)} for every look with textures swapped that
    armour/<part>.json's items wear (swapped_look)."""
    path = os.path.join(SOURCE, part + ".json")
    found = {}
    for entry in json.load(open(path, encoding="utf-8"))["items"] if os.path.exists(path) else []:
        if entry.get("textures"):
            where = "%s.json %s" % (part, entry.get("name", entry.get("custom_model_data")))
            textures = replaced(part, entry, where)
            found[swapped_look(entry["look"], textures)] = (os.path.join(MODELS, part, entry["look"] + ".bbmodel"), textures)
    return found


def look_file(part, name, textures=None):
    """The flat look <name>.png embedded in armour/models/<part>/<name>.bbmodel, or its image if textures
    (replaced()) swaps it, written out to a file named for the look (swapped_look; rewritten only when
    it changed); None if there is no such model."""
    model = os.path.join(MODELS, part, name + ".bbmodel")
    if not os.path.exists(model):
        return None
    textures = textures or {}
    model_textures = json.load(open(model, encoding="utf-8")).get("textures", [])
    for swap in textures:
        if not any(t.get("name") == swap for t in model_textures):
            raise ValueError("armour/models/%s/%s.bbmodel has no texture %s to swap" % (part, name, swap))
    if name + ".png" in textures:
        data = open(textures[name + ".png"], "rb").read()
    else:
        texture = next((t for t in model_textures if t.get("name") == name + ".png"), None)
        source = (texture or {}).get("source", "")
        if not source.startswith("data:image/png;base64,"):
            raise ValueError("armour/models/%s/%s.bbmodel has no embedded texture %s.png, its flat look" % (part, name, name))
        data = base64.b64decode(source.split(",", 1)[1])
    path = os.path.join(EXTRACTED, part, swapped_look(name, textures) + ".png")
    if not os.path.exists(path) or open(path, "rb").read() != data:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
    return path


def items(piece):
    """tile -> the piece's item: {look (its file's path), colour (r, g, b), shape (a number), icon, name},
    from armour/<piece>.json, checked."""
    path = os.path.join(SOURCE, piece + ".json")
    found = {}
    for entry in json.load(open(path, encoding="utf-8"))["items"]:
        where = "%s.json %s" % (piece, entry.get("name", entry.get("custom_model_data")))
        tile = entry["custom_model_data"] - CUSTOM_MODEL_DATA
        if not 1 <= tile < WORN_TILES:
            raise ValueError("%s: custom model data is %d to %d (the dye's bit 21 is the low-detail switch)"
                             % (where, CUSTOM_MODEL_DATA + 1, CUSTOM_MODEL_DATA + WORN_TILES - 1))
        if tile in found:
            raise ValueError("%s: custom model data %d is %s's already" % (where, entry["custom_model_data"], found[tile]["name"]))
        look = plain_file(piece) if entry["look"] == "plain" else look_file(piece, entry["look"], replaced(piece, entry, where))
        if look is None:
            raise ValueError("%s: no look armour/models/%s/%s.bbmodel" % (where, piece, entry["look"]))
        colour = entry["colour"].lstrip("#")
        if not re.fullmatch(r"[0-9a-fA-F]{6}", colour):
            raise ValueError("%s: colour %r is not #rrggbb" % (where, entry["colour"]))
        shape = entry.get("shape", SHAPES[piece][0])
        if shape not in SHAPES[piece]:
            raise ValueError("%s: shape %r is none of %s" % (where, shape, ", ".join(SHAPES[piece])))
        icon_colour = entry.get("icon_colour", entry["colour"]).lstrip("#")
        if not re.fullmatch(r"[0-9a-fA-F]{6}", icon_colour):
            raise ValueError("%s: icon_colour %r is not #rrggbb" % (where, entry["icon_colour"]))
        found[tile] = {"look": look, "colour": tuple(int(colour[i:i + 2], 16) for i in (0, 2, 4)),
                       "icon_colour": tuple(int(icon_colour[i:i + 2], 16) for i in (0, 2, 4)),
                       "shape": SHAPES[piece].index(shape), "icon": entry["icon"], "name": entry.get("name", str(tile)),
                       "custom_model_data": entry["custom_model_data"]}
    return found


def tiles(layer):
    """(the layer's distinct sheet tiles in order, each a (look file, colour) per part of the layer, the
    colour None for the plain tile dyed by the shader; each item tile's sheet tile). Tile 0 is plain."""
    parts = LAYER_PARTS[layer]
    defined = [items(part) for part in parts]
    digests = {}

    def digest(path):
        if path not in digests:
            digests[path] = hashlib.sha1(open(path, "rb").read()).hexdigest()
        return digests[path]

    plain = tuple((plain_file(part), None) for part in parts)
    keys = [tuple((digest(f), c) for f, c in plain)]
    order, index = [plain], [0]
    for tile in range(1, TILES):
        spec = tuple((d[tile]["look"], d[tile]["colour"]) if tile in d else (plain_file(part), None)
                     for d, part in zip(defined, parts))
        if all(c is None for _, c in spec):
            index.append(0)
            continue
        key = tuple((digest(f), c) for f, c in spec)
        if key not in keys:
            keys.append(key)
            order.append(spec)
        index.append(keys.index(key))
    return order, index


# OptiFine's armour rules (build_armour.py), matching an item's custom model data: by NBT before 1.20.5
# (the base folder's, for every client reading no overlays), its component from 1.20.5 (pack format
# 32), as floats from 1.21.4 (46). From 1.21.2 (42) OptiFine gives an item's tile to every leather layer,
# the models' too, so there it is the tile without the models.
# (overlay directory, first format, last format or None, rule)
CIT_MATCH = [(None, None, None, "nbt.CustomModelData=%d"),
             ("cit_1_20_5", 32, 41, "components.custom_model_data=%d"),
             ("cit_1_21_2", 42, 45, "components.custom_model_data=%d"),
             ("cit_1_21_4", 46, None, "components.custom_model_data.floats.0=regex:%d([.]0+)?[fF]?")]
CIT_FLAT_FROM = 42

# The armour models' overlays (armour_models.py), leather's equipment asset as each range of releases
# has it: (overlay directory, first format, last format or None)
MODEL_OVERLAYS = [("armour_models_1_21_2", 42, 45), ("armour_models_1_21_4", 46, 74),
                  ("armour_models_1_21_11", 75, 83), ("armour_models_26_1", 84, None)]


# Gloves (armour/gloves.json) are ordinary items, not leather armour: each is keyed by the number it's worn
# as, which the plugin puts in a worn chestplate's dye beside the chestplate's tile, and drawn on the
# chestplate's arms. The dye has twelve bits for it: an item numbered up to 4095 is worn as its own number
# (its custom model data); one above is given a number its table doesn't use to be worn as ("worn"), the same
# in the plugin's WornNumbers, and it stays. Amulets and capes alike.
# Their looks are tiles of the layer 1 sheet after the armour's, only the arms read.
GLOVES_NUMBERS = 4096
GLOVES_AREA = [(40, 16, 56, 32)]


def worn_items(kind):
    """worn number -> the item worn with armour (gloves, amulets, capes): {look (its file's path), colour
    (r, g, b), or None to keep the look's own, name}, from armour/<kind>.json, checked."""
    path = os.path.join(SOURCE, kind + ".json")
    if not os.path.exists(path):
        return {}
    found = {}
    for entry in json.load(open(path, encoding="utf-8"))["items"]:
        where = "%s.json %s" % (kind, entry.get("name", entry["custom_model_data"]))
        if entry["custom_model_data"] >= GLOVES_NUMBERS and "worn" not in entry:
            raise ValueError("%s: custom model data %d is past the dye's twelve bits: give it a \"worn\" number its table doesn't use, and the same in the plugin's WornNumbers"
                             % (where, entry["custom_model_data"]))
        number = entry.get("worn", entry["custom_model_data"])
        if not 1 <= number < GLOVES_NUMBERS:
            raise ValueError("%s: worn as %d, but that is 1 to %d (the dye's twelve bits)" % (where, number, GLOVES_NUMBERS - 1))
        if number in found:
            raise ValueError("%s: worn as %d, which is %s's already" % (where, number, found[number]["name"]))
        look = look_file(kind, entry["look"], replaced(kind, entry, where))
        if look is None:
            raise ValueError("%s: no look armour/models/%s/%s.bbmodel" % (where, kind, entry["look"]))
        colour = None
        if "colour" in entry:
            colour = entry["colour"].lstrip("#")
            if not re.fullmatch(r"[0-9a-fA-F]{6}", colour):
                raise ValueError("%s: colour %r is not #rrggbb" % (where, entry["colour"]))
            colour = tuple(int(colour[i:i + 2], 16) for i in (0, 2, 4))
        found[number] = {"look": look, "colour": colour, "name": entry.get("name", str(number))}
    return found


def gloves():
    """number -> the gloves item (worn_items), from armour/gloves.json."""
    return worn_items("gloves")


def gloves_tiles():
    """(the gloves' distinct (look file, colour) in order, each gloves number's sheet tile on layer 1):
    their tiles follow the armour's."""
    first = len(tiles(1)[0])
    order, sheet = [], {}
    for number, item in sorted(gloves().items()):
        spec = (item["look"], item["colour"])
        if spec not in order:
            order.append(spec)
        sheet[number] = first + order.index(spec)
    return order, sheet


# Amulets (the NECK slot, armour/amulets.json) likewise: each keyed by its item's number, carried in a
# worn pair of leggings' dye and drawn on the front of the leggings' body box, which is all their looks'
# files are read for (AMULET_AREA). Their tiles follow the leggings' on layer 2.
AMULET_AREA = [(20, 20, 28, 32)]


def amulets():
    """number -> the amulet: {look (its file's path), colour (r, g, b) or None, name}, from
    armour/amulets.json, checked."""
    return worn_items("amulets")


def amulet_tiles():
    """(the amulets' distinct (look file, colour) in order, each amulet number's sheet tile on layer 2):
    their tiles follow the leggings'."""
    first = len(tiles(2)[0])
    order, sheet = [], {}
    for number, item in sorted(amulets().items()):
        spec = (item["look"], item["colour"])
        if spec not in order:
            order.append(spec)
        sheet[number] = first + order.index(spec)
    return order, sheet


# Capes (the CAPE slot, armour/capes.json) likewise, carried in worn boots' dye: models only (no flat look),
# traced from the right leg, whose swing turns the cape's swinging part back (armour_models, armour_stitch).
def capes():
    """number -> the cape: {look (its file's path), colour (r, g, b) or None, name}, from armour/capes.json,
    checked."""
    return worn_items("capes")


def glsl():
    """The tables as GLSL: each item tile's sheet tile, and its shape; each gloves and amulet number's
    sheet tile; the capes' numbers, by their place in the boots' table."""
    def array(name, values, size=TILES):
        return "const int %s[%d] = int[](%s);\n" % (name, size, ", ".join(str(v) for v in values))
    chest, legs = items("chest"), items("legs")
    gloves_order, gloves_sheet = gloves_tiles()
    numbers = sorted(gloves_sheet) or [0]
    amulet_order, amulet_sheet = amulet_tiles()
    amulet_numbers = sorted(amulet_sheet) or [0]
    return (array("MS_TILE_1", tiles(1)[1])
            + array("MS_TILE_2", tiles(2)[1])
            + array("MS_SHAPE_1", [chest[t]["shape"] if t in chest else TORSO_NONE for t in range(TILES)])
            + array("MS_SHAPE_2", [legs[t]["shape"] if t in legs else LEGS for t in range(TILES)])
            # the gloves, by number (0 none), and their sheet tiles
            + "const int MS_GLOVES_COUNT = %d;\n" % len(gloves_sheet)
            + array("MS_GLOVES_NUMBER", numbers, len(numbers))
            + array("MS_GLOVES_TILE", [gloves_sheet.get(n, 0) for n in numbers], len(numbers))
            + "const int MS_AMULET_COUNT = %d;\n" % len(amulet_sheet)
            + array("MS_AMULET_NUMBER", amulet_numbers, len(amulet_numbers))
            + array("MS_AMULET_TILE", [amulet_sheet.get(n, 0) for n in amulet_numbers], len(amulet_numbers))
            # the capes, by number, in the boots' table from its column TILES (armour_models.CAPE_COLUMN)
            + "const int MS_CAPE_COLUMN = %d;\nconst int MS_CAPE_COUNT = %d;\n" % (TILES, len(capes()))
            + array("MS_CAPE_NUMBER", sorted(capes()) or [0], max(1, len(capes())))
            # the sheets' rows of looks (the traced models' data comes below them)
            + "const int MS_SHEET_ROWS_1 = %d;\nconst int MS_SHEET_ROWS_2 = %d;\n"
            % (-(-(len(tiles(1)[0]) + len(gloves_order)) // COLUMNS), -(-(len(tiles(2)[0]) + len(amulet_order)) // COLUMNS)))
