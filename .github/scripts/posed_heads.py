"""Posed NPCs' head items (poses.py): a hood, hat or helm that follows a posed NPC's head.

A head item is any item model, not an armour box, so no shader can tell from one of its vertices where the wearer is
or which way it faces. So vanilla draws it posed instead: a second invisible armour stand (a marker, so nothing clicks
it) stands at the posed NPC's location and yaw and wears a copy of the item whose head display puts it where the pose
puts the NPC's head, turned as the head is (show_display()). Where the skin is traced (poses.py: Minecraft's own
shaders, in the world, with quad corners, a pose the tables define) the item shader (build_shaders.py's count patch)
shows that copy and hides the NPC's own; anywhere else it is the other way round, so a shader pack, a device without
quad corners and so on see the NPC's own item where Minecraft puts a rider's head, as they see its skin and armour.

Each item in run/helmet.txt (LEATHER_HORSE_ARMOR, its number) with a model of its own elements gets, by custom model
data (cmd()):

    HEAD_FROM + number * STRIDE              the NPC's own, "hide": the item's model with every face tinted (tint index
                                             0), so the dye reaches each of its vertices; otherwise the item as it is
    HEAD_FROM + number * STRIDE + 1 + pose   the stand's, "show" for that pose: the same faces, each texture a dormant
                                             copy (dormant(): its alpha in 0-3, which every renderer cuts out below its
                                             0.1, and the item shader brings back to 0, 1/3, 2/3 or 1), and its head
                                             display posed

and both are dyed (dye()) with what they are and the pose: (255 - kind) << 16 | (255 - (pose >> 3)) << 8 |
(255 - (pose & 7)), kind 1 the stand's copy, 2 the NPC's own: white but for a few low bits (the NPC's own drawn by a
renderer without this pack's shaders is at most 7/255 darker). No other dye has 0xFD or 0xFE in its red: counts are
layouts 0-2 (to 0xBF), mobs' clips are at most 30 (0xF7).

    python .github/scripts/posed_heads.py            in CI before legacy_models.py and count_icons.py (which lists
                                                     the copies on leather horse armour, no count face): writes them

Written (git-ignored): assets/ms/models/posed_heads/, assets/ms/textures/item/posed_heads/. export() (poses.py's
run/poses.json "heads") gives the plugin each item's numbers.
"""
import json, math, os, shutil, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import poses as P

ROOT = P.ROOT
HEADS = os.path.join(ROOT, "run", "helmet.txt")
MODELS = os.path.join(ROOT, "assets", "ms", "models", "posed_heads")
TEXTURES = os.path.join(ROOT, "assets", "ms", "textures", "item", "posed_heads")
MODEL_REF = "ms:posed_heads/"
TEXTURE_REF = "ms:item/posed_heads/"
ITEM = "LEATHER_HORSE_ARMOR"
HEAD_FROM = 1000000
STRIDE = P.MAX_ID + 2
SHOW, HIDE = 1, 2
DYE_TEXT = "(255 - kind) << 16 | (255 - (pose >> 3)) << 8 | (255 - (pose & 7))"
# a dormant texel's alpha: clear below vanilla's cut (0.1), else 1 to 3 by how opaque (the item shader's 1/3 to 1)
CUT = 26
DORMANT_LEVELS = 3
# Minecraft's item transform limits (ItemTransform's reader): translation within 80/16, scale within 4
MAX_TRANSLATION = 80.0
MAX_SCALE = 4.0
# where the stand's head pivot is: ArmorStandModel's head at (0, 1, 0), its model at 1.501 above its feet, unscaled;
# the player's model is 0.9375 of it. A posed head (poses.py's msp_base) less where the stand puts its own, model px.
STAND_HEAD = 1.0
STAND_ORIGIN = 1.501


def dye(kind, pose):
    """A head item's dye: kind SHOW (the stand's copy) or HIDE (the NPC's own), the pose's id."""
    if kind not in (SHOW, HIDE) or not 0 <= pose <= P.MAX_ID:
        raise ValueError("kind 1 or 2, pose 0 to %d" % P.MAX_ID)
    return (255 - kind) << 16 | (255 - (pose >> 3)) << 8 | (255 - (pose & 7))


def undye(value):
    """(kind, pose) of a head item's dye, as the item shader reads it; None for any other dye."""
    r, g, b = value >> 16 & 255, value >> 8 & 255, value & 255
    kind = 255 - r
    if kind not in (SHOW, HIDE) or g < 248 or b < 248:
        return None
    return kind, (255 - g) << 3 | (255 - b)


def cmd(number, slot):
    """A head item's copy by custom model data: slot 0 the NPC's own (hide), 1 + pose the stand's for that pose."""
    return HEAD_FROM + number * STRIDE + slot


# ------------------------------------------------------------------------------------------------- the maths
def _m4(rot=None, t=(0.0, 0.0, 0.0)):
    r = rot or ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    return [[r[0][0], r[0][1], r[0][2], t[0]], [r[1][0], r[1][1], r[1][2], t[1]], [r[2][0], r[2][1], r[2][2], t[2]],
            [0.0, 0.0, 0.0, 1.0]]


def _mm(*ms):
    out = ms[0]
    for b in ms[1:]:
        out = [[sum(out[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]
    return out


def _diag(x, y, z):
    return _m4(((x, 0.0, 0.0), (0.0, y, 0.0), (0.0, 0.0, z)))


def item_transform(d):
    """ItemTransform: translate (/16), turn (x, then y, then z: Rx * Ry * Rz), scale."""
    t = [v / 16.0 for v in d.get("translation", (0, 0, 0))]
    a = [math.radians(v) for v in d.get("rotation", (0, 0, 0))]
    s = d.get("scale", (1, 1, 1))
    return _mm(_m4(None, t), _m4(P.mul(P.rx(a[0]), P.mul(P.ry(a[1]), P.rz(a[2])))), _diag(*s))


# CustomHeadLayer's turn for an item on the head: down a quarter block, half a turn about y, 0.625 and flipped
HEAD_LAYER = _mm(_m4(None, (0.0, -0.25, 0.0)), _m4(P.ry(math.pi)), _diag(0.625, -0.625, -0.625))
HEAD_LAYER_INV = _mm(_diag(1 / 0.625, -1 / 0.625, -1 / 0.625), _m4(P.ry(-math.pi)), _m4(None, (0.0, 0.25, 0.0)))


def show_matrix(pose, head):
    """The stand's copy's head display as a matrix: what makes the stand (at the NPC's location and yaw) draw the item
    where the posed head has it. In the stand's model space (y down, blocks) the posed head pivot is k from the stand's
    head pivot, the player 0.9375 of the stand, the head turned by the pose's turn R:
        D' = HEAD_LAYER^-1 * T(k) * 0.9375 * R * HEAD_LAYER * D"""
    part = pose["parts"][0]
    R = P.upper_matrix(part)
    off = part["offset"]
    # the posed head's pivot (poses.msp_base: the pose's offset, less the lift, from the rider's model origin, whose
    # feet are the seat's plus the seat height: together the NPC's location) against the stand's head pivot
    k = [P.SCALE / 16.0 * o for o in off]
    k[1] += STAND_ORIGIN * (1.0 - P.SCALE) - STAND_HEAD / 16.0
    return _mm(HEAD_LAYER_INV, _m4(None, k), _m4(tuple(tuple(P.SCALE * x for x in row) for row in R)), HEAD_LAYER,
               item_transform(head))


def euler_xyz(r):
    """Angles (degrees) a, b, c with r = Rx(a) * Ry(b) * Rz(c)."""
    sb = max(-1.0, min(1.0, r[0][2]))
    b = math.asin(sb)
    if abs(sb) < 0.999999:
        a = math.atan2(-r[1][2], r[2][2])
        c = math.atan2(-r[0][1], r[0][0])
    else:
        a = math.atan2(r[2][1], r[1][1])
        c = 0.0
    return [math.degrees(a), math.degrees(b), math.degrees(c)]


def show_display(pose, head):
    """show_matrix() as a head display {"translation", "rotation", "scale"}: its turn is a turn times the item's own
    scale times 0.9375 (a uniform scale and a turn commute), so it splits back into Minecraft's three."""
    m = show_matrix(pose, head)
    s = [P.SCALE * v for v in head.get("scale", (1, 1, 1))]
    r = [[m[i][j] / s[j] for j in range(3)] for i in range(3)]
    return {"rotation": [round(a, 5) for a in euler_xyz(r)], "translation": [round(16.0 * m[i][3], 5) for i in range(3)],
            "scale": [round(v, 6) for v in s]}


# ------------------------------------------------------------------------------------------------- the items
def _count_icons():
    import count_icons
    return count_icons


def head_items():
    """[(name, number)] from run/helmet.txt: the leather horse armour items worn on the head."""
    out = []
    if not os.path.exists(HEADS):
        return out
    for line in open(HEADS, encoding="utf-8"):
        parts = line.strip().split(",")
        if len(parts) >= 3 and parts[1] == ITEM:
            out.append((parts[0], int(float(parts[2]))))
    return out


def _resolve(textures, value, depth=0):
    while value and value.startswith("#") and depth < 16:
        value, depth = textures.get(value[1:]), depth + 1
    return value


def plan(spec=None):
    """Every head item this can pose, by number: {number: {"name", "ref", "elements", "textures": {var: texture},
    "head": its head display, "shows": {pose id: display}}}, and [(name, number, why)] for those it can't."""
    spec = spec or P.load()
    ci = _count_icons()
    numbers = ci.models_by_number(ci.source("leather_horse_armor"))
    out, skipped = {}, []
    for name, number in head_items():
        ref = numbers.get(number)
        if ref is None:
            skipped.append((name, number, "no model by its number"))
            continue
        models, root = ci.chain(ref)
        if not models:
            skipped.append((name, number, "its model %s isn't in the pack" % ref))
            continue
        elements = next((m["elements"] for m in models if "elements" in m), None)
        if not elements:
            skipped.append((name, number, "no elements of its own (%s)" % (root or "none")))
            continue
        textures = {}
        for m in reversed(models):
            textures.update(m.get("textures", {}))
        paths = {}
        missing = None
        for var, value in textures.items():
            value = _resolve(textures, value)
            if value is None:
                continue
            path = ci.texture_path(ci.full(value) if ":" not in value else value)
            if not os.path.exists(path):
                missing = value
                break
            paths[var] = ci.full(value)
        if missing:
            skipped.append((name, number, "its texture %s isn't in the pack" % missing))
            continue
        head = next((m["display"]["head"] for m in models if "head" in m.get("display", {})), {})
        shows, bad = {}, None
        for pose in spec["poses"]:
            d = show_display(pose, head)
            if max(abs(v) for v in d["translation"]) > MAX_TRANSLATION or max(abs(v) for v in d["scale"]) > MAX_SCALE:
                bad = "posed %s its head display reaches %s, past Minecraft's limits" % (pose["name"], d["translation"])
                break
            shows[pose["id"]] = d
        if bad:
            skipped.append((name, number, bad))
            continue
        out[number] = {"name": name, "ref": ref, "elements": elements, "textures": paths, "head": head, "shows": shows}
    return out, skipped


def table(spec=None):
    """{number: [hide, show by pose id (None for an id no pose has)]}: what the plugin sends (export's "heads")."""
    spec = spec or P.load()
    ids = {p["id"] for p in spec["poses"]}
    n = max(ids) + 1
    items, _ = plan(spec)
    return {number: [cmd(number, 0)] + [cmd(number, 1 + i) if i in ids else None for i in range(n)]
            for number in sorted(items)}


def overrides(spec=None):
    """Every copy's model by its custom model data, for count_icons.py."""
    spec = spec or P.load()
    items, _ = plan(spec)
    out = {}
    for number in items:
        out[cmd(number, 0)] = MODEL_REF + str(number)
        for pid in items[number]["shows"]:
            out[cmd(number, 1 + pid)] = MODEL_REF + "%d_%d" % (number, pid)
    return out


def dormant_ref(texture):
    ns, _, path = texture.partition(":")
    return TEXTURE_REF + ns + "/" + path


def dormant(src, dst):
    """A texture's dormant copy: each texel's alpha 0 if a renderer would cut it out anyway, else 1 to 3."""
    from PIL import Image
    image = Image.open(src).convert("RGBA")
    px = image.load()
    for y in range(image.height):
        for x in range(image.width):
            r, g, b, a = px[x, y]
            if a < CUT:
                px[x, y] = (0, 0, 0, 0)
            else:
                px[x, y] = (r, g, b, max(1, min(DORMANT_LEVELS, int(round(a * DORMANT_LEVELS / 255.0)))))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    image.save(dst)
    if os.path.exists(src + ".mcmeta"):
        shutil.copyfile(src + ".mcmeta", dst + ".mcmeta")


def tinted(elements):
    out = json.loads(json.dumps(elements))
    for element in out:
        for face in element.get("faces", {}).values():
            face["tintindex"] = 0
    return out


def build(spec=None):
    spec = spec or P.load()
    ci = _count_icons()
    items, skipped = plan(spec)
    shutil.rmtree(MODELS, ignore_errors=True)
    shutil.rmtree(TEXTURES, ignore_errors=True)
    done = set()
    for number, item in sorted(items.items()):
        ci.write_json(os.path.join(MODELS, "%d.json" % number), {"parent": item["ref"], "elements": tinted(item["elements"])},
                      compact=True)
        textures = {}
        for var, texture in item["textures"].items():
            textures[var] = dormant_ref(texture)
            if texture not in done:
                done.add(texture)
                dormant(ci.texture_path(texture), ci.texture_path(dormant_ref(texture)))
        for pid, display in item["shows"].items():
            ci.write_json(os.path.join(MODELS, "%d_%d.json" % (number, pid)),
                          {"parent": MODEL_REF + str(number), "textures": textures, "display": {"head": display}})
    print("posed heads: %d items, %d copies, %d dormant textures; %d left unposed" % (
        len(items), sum(1 + len(i["shows"]) for i in items.values()), len(done), len(skipped)))
    for name, number, why in skipped:
        print("  %s (%d): %s" % (name, number, why))


if __name__ == "__main__":
    build()
