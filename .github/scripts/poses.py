"""Posed NPCs: a player-model NPC drawn sitting, kneeling and so on, with knees and elbows.

armour/poses.json lists the poses (load()): each has an id (0-63, what the skin's marker carries: append-only, never
renumbered), a name, a description and, for any of the six parts (head, body, right_arm, left_arm, right_leg,
left_leg), a `rotation` in degrees (x, y, z: Minecraft's ModelPart order, z then y then x; model space, y down, the
front -z) and an `offset` in model pixels from where the part stands; arms and legs may also `twist` (degrees about
the limb's own long axis, applied first: it turns the plane the joint bends in) and `bend` (degrees at the limb's
middle, the knee or elbow: positive swings the lower half toward the limb's back, so knees bend positive and elbows
negative; at most 140). A part left out stands as a standing player's.

The NPC is a player riding an invisible armour stand 1.75 blocks below it (the plugin's SittingTrait), its head turned
with its body and level, not crouching. Its skin carries the pose in its unused top-left corner (marker_pixels()):

    (0,0)  80, 79, 83, alpha 255          the tag
    (1,0)  2, kind, pose id, alpha 255    marker version 2; kind 0 wide arms, 1 slim; the pose's id

Any other version, kind or an id poses.json doesn't define draws exactly as vanilla.

The entity shader (build_shaders.py's "pose" target, skin_glsl()) then draws it posed: in the vertex stage every face of
both layers is dropped but one side face per part (the inner box's west face), whose four vertices each work the yaw
out from their own normal (and an arm its idle sway), rebuild where the rider's model origin is, and emit one corner of
a card held up in front of the part's posed bounding sphere; the fragment stage casts the camera's ray through each
fragment of the card against the part's posed inner and outer boxes (a limb as two halves cut by the bisector plane of
its bend, a mitre), lights the hit like vanilla and writes its depth. Each client version's constants (where the rider
sits, its riding pose, whether entities are drawn in view space) are client().

Worn armour on a posed NPC carries the same pose in its leather dye (layout 3, dye(), undye()):
    bits 22-23  3
    bit 21      the pose id's top bit
    bits 13-20  the item's tile, 0 to 255 (its custom model data less 10000)
    bits 8-12   the pose id's low five bits
    bits 0-7    what's carried, by its place in its table (gloves on a chestplate, an amulet on leggings, a cape on
                boots: the order export() writes), 255 for none
The armour_posed stitch draws such armour posed, where the entity shader traces the skin (armour_posed_vertex(),
armour_posed_fragment(), from the same tables); anywhere else the armour stitch draws it as ordinary worn armour.

A posed NPC's head item is drawn posed by Minecraft itself, on a marker stand at the NPC (posed_heads.py), whose copies
of each item export() lists by item number ("heads").

The plugin reads run/poses.json (export(), published with each release beside mobs.json).

    python .github/scripts/poses.py run/poses.json                  the plugin's file
    python .github/scripts/poses.py --skin IN.png OUT.png --pose seated [--kind wide|slim]
                                                                     a 64x64 skin with a pose's marker stamped in
    python .github/scripts/poses.py --glsl FORMAT                    the entity shader's include for a pack format

Pure Python but for --skin (Pillow): CI's shader build imports it.
"""
import json, math, os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SOURCE = os.path.join(ROOT, "armour", "poses.json")
PARTS = ("head", "body", "right_arm", "left_arm", "right_leg", "left_leg")
LIMBS = (2, 3, 4, 5)
MARKER_VERSION = 2
TAG = (80, 79, 83)
KINDS = {"wide": 0, "slim": 1}
MAX_ID = 63
MAX_BEND = 140.0  # degrees: past ~143 the mitre would reach past the limb box's far end
MAX_OFFSET = 32.0
LAYOUT = 3
NONE = 255
MAX_TILE = 255
MAX_INDEX = 254
DYE_TEXT = "3 << 22 | (pose >> 5) << 21 | tile << 13 | (pose & 31) << 8 | index"
# the bare pieces' tiles (armour/chest.json bare_arms, legs.json bare_legs, boots.json bare_feet), which draw
# nothing themselves: a posed NPC carries gloves, an amulet or a cape on these where it wears no such piece
BARE = {"chest": 94, "legs": 115, "boots": 48}
NAME = re.compile(r"^[a-z][a-z0-9_]*$")


# ------------------------------------------------------------------------------------------------- maths
def rx(a):
    c, s = math.cos(a), math.sin(a)
    return ((1.0, 0.0, 0.0), (0.0, c, -s), (0.0, s, c))


def ry(a):
    c, s = math.cos(a), math.sin(a)
    return ((c, 0.0, s), (0.0, 1.0, 0.0), (-s, 0.0, c))


def rz(a):
    c, s = math.cos(a), math.sin(a)
    return ((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0))


def mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def apply(m, v):
    return tuple(sum(m[i][k] * v[k] for k in range(3)) for i in range(3))


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def euler(r):
    """ModelPart's turn: z, then y, then x (radians)."""
    return mul(rz(r[2]), mul(ry(r[1]), rx(r[0])))


FLIP = ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0))  # Minecraft scales a model by -1, -1, 1


# ------------------------------------------------------------------------------------------------- the poses
def load(path=SOURCE):
    """armour/poses.json, checked: {"marker_version", "poses": [{id, name, description, parts: [part] * 6}]}, a part
    {"rotation", "offset", "twist", "bend"} (degrees, pixels), the poses in id order."""
    data = json.load(open(path, encoding="utf-8"))
    if data.get("marker_version") != MARKER_VERSION:
        raise ValueError("poses.json: marker_version %d expected" % MARKER_VERSION)
    unknown = set(data) - {"marker_version", "poses", "comment"}
    if unknown:
        raise ValueError("poses.json: unknown keys %s" % ", ".join(sorted(unknown)))
    poses, ids, names = [], set(), set()
    for entry in data["poses"]:
        name = entry.get("name")
        if not isinstance(name, str) or not NAME.match(name):
            raise ValueError("poses.json: pose name %r is lower case letters, digits and _" % (name,))
        pid = entry.get("id")
        if not isinstance(pid, int) or isinstance(pid, bool) or not 0 <= pid <= MAX_ID:
            raise ValueError("poses.json %s: id is a whole number 0 to %d" % (name, MAX_ID))
        if pid in ids or name in names:
            raise ValueError("poses.json %s: id %d or the name is used twice" % (name, pid))
        ids.add(pid)
        names.add(name)
        unknown = set(entry) - {"id", "name", "description", "parts"}
        if unknown:
            raise ValueError("poses.json %s: unknown keys %s" % (name, ", ".join(sorted(unknown))))
        unknown = set(entry.get("parts", {})) - set(PARTS)
        if unknown:
            raise ValueError("poses.json %s: no such part %s" % (name, ", ".join(sorted(unknown))))
        parts = []
        for p, part in enumerate(PARTS):
            d = entry.get("parts", {}).get(part, {})
            unknown = set(d) - {"rotation", "offset", "twist", "bend"}
            if unknown:
                raise ValueError("poses.json %s %s: unknown keys %s" % (name, part, ", ".join(sorted(unknown))))
            rot = d.get("rotation", (0, 0, 0))
            off = d.get("offset", (0, 0, 0))
            if len(rot) != 3 or len(off) != 3 or not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
                                                        for x in list(rot) + list(off)):
                raise ValueError("poses.json %s %s: a rotation and an offset are three numbers each" % (name, part))
            if max(abs(o) for o in off) > MAX_OFFSET:
                raise ValueError("poses.json %s %s: offsets are within %g pixels" % (name, part, MAX_OFFSET))
            twist, bend = d.get("twist", 0), d.get("bend", 0)
            for x in (twist, bend):
                if not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x):
                    raise ValueError("poses.json %s %s: twist and bend are numbers" % (name, part))
            if (twist or bend) and p not in LIMBS:
                raise ValueError("poses.json %s %s: only arms and legs twist or bend" % (name, part))
            if abs(bend) > MAX_BEND:
                raise ValueError("poses.json %s %s: bend %g is past +-%g" % (name, part, bend, MAX_BEND))
            parts.append({"rotation": tuple(float(a) for a in rot), "offset": tuple(float(o) for o in off),
                          "twist": float(twist), "bend": float(bend)})
        poses.append({"id": pid, "name": name, "description": entry.get("description", ""), "parts": parts})
    if not poses:
        raise ValueError("poses.json: no poses")
    poses.sort(key=lambda p: p["id"])
    return {"marker_version": MARKER_VERSION, "poses": poses}


def by_name(spec, name):
    for p in spec["poses"]:
        if p["name"] == name:
            return p
    raise ValueError("no pose %s (%s)" % (name, ", ".join(p["name"] for p in spec["poses"])))


def upper_matrix(part):
    """A part's (or a limb's upper half's) turn: its rotation after its twist about its own long axis (y)."""
    return mul(euler([math.radians(a) for a in part["rotation"]]), ry(math.radians(part["twist"])))


# ------------------------------------------------------------------------------------------------- the model
def box(part, uv, mn, size, grow=0.0, overlay=False):
    return dict(part=part, uv=uv, min=mn, size=size, grow=grow, overlay=overlay)


def boxes(kind):
    """The player model's 12 boxes as ModelPart builds them (texture offset, min corner, size, inflation): 0 head,
    1 hat, 2 body, 3-6 arms and legs, 7 jacket, 8-11 sleeves and trousers. kind 0 wide arms, 1 slim (3 px)."""
    aw = 3 if kind == 1 else 4
    ax = -3 if aw == 4 else -2
    return [box(0, (0, 0), (-4, -8, -4), (8, 8, 8)),
            box(0, (32, 0), (-4, -8, -4), (8, 8, 8), 0.5, True),
            box(1, (16, 16), (-4, 0, -2), (8, 12, 4)),
            box(2, (40, 16), (ax, -2, -2), (aw, 12, 4)),
            box(3, (32, 48), (-1, -2, -2), (aw, 12, 4)),
            box(4, (0, 16), (-2, 0, -2), (4, 12, 4)),
            box(5, (16, 48), (-2, 0, -2), (4, 12, 4)),
            box(1, (16, 32), (-4, 0, -2), (8, 12, 4), 0.25, True),
            box(2, (40, 32), (ax, -2, -2), (aw, 12, 4), 0.25, True),
            box(3, (48, 48), (-1, -2, -2), (aw, 12, 4), 0.25, True),
            box(4, (0, 32), (-2, 0, -2), (4, 12, 4), 0.25, True),
            box(5, (0, 48), (-2, 0, -2), (4, 12, 4), 0.25, True)]


def inner_outer():
    bx = boxes(0)
    inner = [next(i for i, b in enumerate(bx) if b["part"] == p and not b["overlay"]) for p in range(6)]
    outer = [next(i for i, b in enumerate(bx) if b["part"] == p and b["overlay"]) for p in range(6)]
    return inner, outer


def box_bounds(b):
    lo = tuple(b["min"][i] - b["grow"] for i in range(3))
    hi = tuple(b["min"][i] + b["size"][i] + b["grow"] for i in range(3))
    return lo, hi


# where a pose puts each part (its offsets are from here): the standing player model's pivots
POSE_PIVOT = ((0, 0, 0), (0, 0, 0), (-5, 2, 0), (5, 2, 0), (-1.9, 12, 0), (1.9, 12, 0))
# a limb's hinge (knee, elbow): its middle, y = 6 of its 12 texels (arms span y -2 to 10, legs 0 to 12), on the line
# along the limb's own x through z = 0
HINGE_Y = {2: 4.0, 3: 4.0, 4: 6.0, 5: 6.0}
# the model's origin above the entity's feet, in model pixels (1.501 blocks, LivingEntityRenderer's translate)
ORIGIN_Y = 24.016


def segments(pose, p, base):
    """The drawn pieces of part p: (turn, where its pivot sits, side, bend radians); side -1 a whole part, 0 a limb's
    upper half (keeps y - hinge <= -z tan(bend / 2)), 1 its lower half (keeps y - hinge >= z tan(bend / 2))."""
    part = pose["parts"][p]
    R = upper_matrix(part)
    if p not in LIMBS:
        return [(R, base, -1, 0.0)]
    bend = math.radians(part["bend"])
    B = rx(bend)
    H = (0.0, HINGE_Y[p], 0.0)
    return [(R, base, 0, bend), (mul(R, B), add(base, apply(R, sub(H, apply(B, H)))), 1, bend)]


def clipped_corners(p, side, bend, b):
    """Box b's corners cut by a limb half's mitre (its own space): the corners kept and the edges' crossings."""
    lo, hi = box_bounds(b)
    cs = [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    if side < 0:
        return cs
    t, hy = math.tan(bend / 2.0), HINGE_Y[p]
    f = [(c[1] - hy) + (c[2] * t if side == 0 else -c[2] * t) for c in cs]
    pts = [c for c, fi in zip(cs, f) if (fi <= 1e-9 if side == 0 else fi >= -1e-9)]
    for i in range(8):
        for j in range(i + 1, 8):
            if bin(i ^ j).count("1") == 1 and (f[i] < 0) != (f[j] < 0):
                a = f[i] / (f[i] - f[j])
                pts.append(tuple(cs[i][k] + a * (cs[j][k] - cs[i][k]) for k in range(3)))
    return pts


def part_points(kind, pose, p):
    """Every corner of part p's posed, mitred boxes (inner and outer), in pose space (model px from the standing
    model's origin)."""
    base = add(POSE_PIVOT[p], pose["parts"][p]["offset"])
    pts = []
    for M, b, side, bend in segments(pose, p, base):
        for bx in boxes(kind):
            if bx["part"] == p:
                pts += [add(b, apply(M, c)) for c in clipped_corners(p, side, bend, bx)]
    return pts


def bound_sphere(kind, pose, p):
    """The centre (pose space) and radius of a sphere holding every corner of part p's posed boxes."""
    pts = part_points(kind, pose, p)
    c = tuple((min(q[k] for q in pts) + max(q[k] for q in pts)) / 2 for k in range(3))
    return c, max(math.sqrt(sum((q[k] - c[k]) ** 2 for k in range(3))) for q in pts)


# ------------------------------------------------------------------------------------------------- each client
# The rider's riding pose (HumanoidModel.setupAnim with the entity a passenger): arms down 36 degrees, legs forward
# and apart; the same from 1.18.2 to 26.3. Arms also sway idly (AnimationUtils.bobModelPart): x += +-0.05 sin(0.067 t),
# z += +-(0.05 cos(0.09 t) + 0.05); the shader takes each arm's roll from its own face, so only z's middle matters.
RIDING_ARM_X = -math.pi / 5
RIDING_LEG = (-1.4137167, math.pi / 10, 0.07853982)
BOB_Z = {2: 0.05, 3: -0.05}
SCALE = 0.9375  # the player renderer's scale
SEAT_DROP = 1.75  # the stand below the NPC's location (SittingTrait)
# Where a passenger sits on an armour stand (1.975 high): to 1.20.1 the vehicle's height * 0.75 plus the player's own
# riding offset, -0.35 (1.13125); from 1.20.2 (pack format 18, its reworked passenger positions) 1.975 - 0.6 (1.375).
# Measured in game: 1.20.1 and 1.18.2 sit at the first, 1.20.2, 1.20.4, 1.20.5 and 26.3 at the second. The NPC's model
# is then `lift` blocks below where it would stand.
SEAT_ATTACHMENTS_FROM = 18
# Before 1.20.5 entities are drawn in view space (IViewRotMat turns the world's axes into it); from it in the world's.
MODEL_SPACE_FROM = 32
# From 26.2 an entity's draw starts at a base vertex part way into a shared buffer, so a quad's corner is counted from
# the draw's start (gl_BaseVertexARB); from 26.3 shaders are Vulkan GLSL (gl_VertexIndex, the base where renderpearl
# says the device has draw parameters, else no corners at all: the posed NPC then draws as vanilla).
BASE_VERTEX_FROM = 88
VULKAN_GLSL_FROM = 97


def client(form):
    """A client's constants by its pack format: model scale, lift (blocks), the riding parts' pivots and turns, the
    arm sway's middle, whether positions are in the world's axes, how a quad's corner is counted."""
    seat = 1.975 - 0.6 if form >= SEAT_ATTACHMENTS_FROM else 1.975 * 0.75 - 0.35
    # HumanoidModel sets the legs' pivots 0.1 forward to 1.20.4 (measured only on 1.18.2 and 26.3: 0.1 px either way)
    lz = 0.0 if form >= MODEL_SPACE_FROM else 0.1
    pivot = ((0, 0, 0), (0, 0, 0), (-5, 2, 0), (5, 2, 0), (-1.9, 12, lz), (1.9, 12, lz))
    rot = ((0, 0, 0), (0, 0, 0), (RIDING_ARM_X, 0, 0), (RIDING_ARM_X, 0, 0),
           RIDING_LEG, (RIDING_LEG[0], -RIDING_LEG[1], -RIDING_LEG[2]))
    if form >= VULKAN_GLSL_FROM:
        corner = "vulkan"
    elif form >= BASE_VERTEX_FROM:
        corner = "base_vertex"
    else:
        corner = "vertex_id"
    return {"form": form, "scale": SCALE, "seat": seat, "lift": SEAT_DROP - seat, "pivot": pivot, "rot": rot,
            "model_space": form >= MODEL_SPACE_FROM, "corner": corner}


def expected_up(c, p):
    """The up component (world) of part p's inner west face's normal as the rider has it, its sway at the middle."""
    r = list(c["rot"][p])
    r[2] += BOB_Z.get(p, 0.0)
    return apply(FLIP, apply(euler(r), (-1.0, 0.0, 0.0)))[1]


# ------------------------------------------------------------------------------------------------- the skin's marker
def marker_pixels(pose_id, kind=0):
    """{(x, y): (r, g, b, a)}: the marker for pose_id on a skin of this kind (0 wide, 1 slim)."""
    if not 0 <= pose_id <= MAX_ID or kind not in (0, 1):
        raise ValueError("pose id 0 to %d, kind 0 or 1" % MAX_ID)
    return {(0, 0): TAG + (255,), (1, 0): (MARKER_VERSION, kind, pose_id, 255)}


def stamp(image, pose_id, kind=0):
    """The skin (a 64x64 PIL image) with the pose's marker in its top-left corner, which no model draws."""
    image = image.convert("RGBA")
    if image.size != (64, 64):
        raise ValueError("a posed skin is 64x64, not %dx%d" % image.size)
    image = image.copy()
    for xy, c in marker_pixels(pose_id, kind).items():
        image.putpixel(xy, c)
    return image


def parse(pixel00, pixel10, defined):
    """The shader's reading of a skin's marker (msp_marker): (pose id, kind) or None. pixel00 / pixel10: RGBA."""
    if tuple(pixel00) != TAG + (255,):
        return None
    v, kind, pid, a = pixel10
    if v != MARKER_VERSION or kind > 1 or a != 255 or pid not in defined:
        return None
    return pid, kind


# ------------------------------------------------------------------------------------------------- the dye
def dye(tile, pose_id, index=NONE):
    """A posed wearer's leather dye (layout 3)."""
    if not 0 <= tile <= MAX_TILE:
        raise ValueError("tile %d: a posed piece's tile is 0 to %d" % (tile, MAX_TILE))
    if not 0 <= pose_id <= MAX_ID:
        raise ValueError("pose %d is 0 to %d" % (pose_id, MAX_ID))
    if not 0 <= index <= NONE:
        raise ValueError("index %d is 0 to 255" % index)
    return LAYOUT << 22 | (pose_id >> 5) << 21 | tile << 13 | (pose_id & 31) << 8 | index


def undye(value):
    """(layout, tile, pose id, index) of a layout 3 dye; None for any other layout."""
    if value >> 22 != LAYOUT:
        return None
    return LAYOUT, (value >> 13) & 255, ((value >> 21) & 1) << 5 | ((value >> 8) & 31), value & 255


# ------------------------------------------------------------------------------------------------- GLSL
def _f(v):
    return "%.6f" % v


def _v3(t):
    return "vec3(%s, %s, %s)" % tuple(_f(x) for x in t)


def _m3(R):
    # GLSL's mat3 is by columns
    return "mat3(%s)" % ", ".join(_f(R[r][c]) for c in range(3) for r in range(3))


def _array(kind, name, values, sep=", "):
    return "const %s %s[%d] = %s[%d](%s);\n" % (kind, name, len(values), kind, len(values), sep.join(values))


def tables_glsl(form, spec=None):
    """The tables for one client (pack format): the model's boxes (wide then slim), the rider's pose, and every
    pose's turns, offsets, bends and bounding spheres. All MSP_-prefixed."""
    spec = spec or load()
    c = client(form)
    bx = boxes(0) + boxes(1)
    inner, outer = inner_outer()
    by_id = {p["id"]: p for p in spec["poses"]}
    n = max(by_id) + 1
    rot, off, bend, sph = [], [], [], []
    for pid in range(n):
        pose = by_id.get(pid)
        for p in range(6):
            rot.append(_m3(upper_matrix(pose["parts"][p])) if pose else _m3(rx(0.0)))
            off.append(_v3(pose["parts"][p]["offset"]) if pose else _v3((0, 0, 0)))
        for p in LIMBS:
            b = math.radians(pose["parts"][p]["bend"]) if pose else 0.0
            bend.append(_v3((math.cos(b), math.sin(b), math.tan(b / 2))))
    for kind in (0, 1):
        for pid in range(n):
            pose = by_id.get(pid)
            for p in range(6):
                ctr, r = bound_sphere(kind, pose, p) if pose else ((0, 0, 0), 0.0)
                sph.append("vec4(%s, %s, %s, %s)" % (_f(ctr[0]), _f(ctr[1]), _f(ctr[2]), _f(r)))
    return ("// MineScape posed NPCs (.github/scripts/poses.py, armour/poses.json), pack format %d: seat %.5f, lift %.5f\n" % (form, c["seat"], c["lift"])
            + "#define MSP_PI 3.14159265\n"
            + "#define MSP_SCALE %s\n#define MSP_LIFT %s\n#define MSP_ORIGIN_Y %s\n" % (_f(c["scale"]), _f(c["lift"]), _f(ORIGIN_Y))
            + "#define MSP_NPOSE %d\n" % n
            + _array("int", "MSP_DEFINED", ["1" if i in by_id else "0" for i in range(n)])
            + "// the boxes: 0-11 wide, 12-23 slim (poses.boxes())\n"
            + _array("ivec2", "MSP_UV", ["ivec2(%d, %d)" % b["uv"] for b in bx])
            + _array("ivec3", "MSP_SIZE", ["ivec3(%d, %d, %d)" % b["size"] for b in bx])
            + _array("vec3", "MSP_MIN", [_v3(b["min"]) for b in bx])
            + _array("float", "MSP_GROW", [_f(b["grow"]) for b in bx[:12]])
            + _array("int", "MSP_INNER", [str(i) for i in inner])
            + _array("int", "MSP_OUTER", [str(i) for i in outer])
            + "// the rider as Minecraft draws it: pivots, turns (arms at the middle of their sway), its west faces' up\n"
            + _array("vec3", "MSP_PIVOT", [_v3(p) for p in c["pivot"]])
            + _array("vec3", "MSP_BASE_ROT", [_v3(r) for r in c["rot"]])
            + _array("float", "MSP_UP", [_f(expected_up(c, p)) for p in range(6)])
            + "// a pose's parts: from these standing pivots, by pose * 6 + part\n"
            + _array("vec3", "MSP_PPIVOT", [_v3(p) for p in POSE_PIVOT])
            + _array("mat3", "MSP_ROT", rot, ",\n    ")
            + _array("vec3", "MSP_OFF", off)
            + "// a limb's bend, by pose * 4 + part - 2: cos, sin, tan of half\n"
            + _array("vec3", "MSP_BEND", bend)
            + "// the bounding spheres, by (kind * MSP_NPOSE + pose) * 6 + part: centre (pose space), radius (model px)\n"
            + _array("vec4", "MSP_SPHERE", sph, ",\n    "))


# The pose maths both the skin's tracer and an armour stitch would share.
COMMON_GLSL = """
mat3 msp_rx(float a) { float c = cos(a), s = sin(a); return mat3(1.0, 0.0, 0.0, 0.0, c, s, 0.0, -s, c); }
mat3 msp_ry(float a) { float c = cos(a), s = sin(a); return mat3(c, 0.0, -s, 0.0, 1.0, 0.0, s, 0.0, c); }
mat3 msp_rz(float a) { float c = cos(a), s = sin(a); return mat3(c, s, 0.0, -s, c, 0.0, 0.0, 0.0, 1.0); }
// ModelPart's order: z, then y, then x
mat3 msp_euler(vec3 r) { return msp_rz(r.z) * msp_ry(r.y) * msp_rx(r.x); }

// the point every view ray passes through, in the space pm maps from (pm = ProjMat * ModelViewMat)
vec3 msp_eye(mat4 m) {
    vec4 r0 = vec4(m[0][0], m[1][0], m[2][0], m[3][0]);
    vec4 r1 = vec4(m[0][1], m[1][1], m[2][1], m[3][1]);
    vec4 r3 = vec4(m[0][3], m[1][3], m[2][3], m[3][3]);
    vec4 e = vec4(dot(r0.yzw, cross(r1.yzw, r3.yzw)), -dot(r0.xzw, cross(r1.xzw, r3.xzw)),
                  dot(r0.xyw, cross(r1.xyw, r3.xyw)), -dot(r0.xyz, cross(r1.xyz, r3.xyz)));
    return abs(e.w) > 1e-20 ? e.xyz / e.w : vec3(0.0);
}

// model space to the vertex's: w2s * Ry(a) * diag(-1, -1, 1), cs = (cos a, sin a), a = 180 degrees less the yaw
mat3 msp_q(mat3 w2s, vec2 cs) {
    return w2s * mat3(cs.x, 0.0, -cs.y, 0.0, 1.0, 0.0, cs.y, 0.0, cs.x) * mat3(-1.0, 0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0, 1.0);
}

// where the pose puts part's pivot, from the rider's model origin (model px): the standing pivot, the pose's offset,
// less the model origin's height and the lift
vec3 msp_base(int pose, int part) {
    return MSP_PPIVOT[part] + MSP_OFF[pose * 6 + part] - vec3(0.0, MSP_ORIGIN_Y + MSP_LIFT * 16.0 / MSP_SCALE, 0.0);
}
"""

SKIN_GLSL = """
ivec4 msp_px(sampler2D skin, int x, int y) {
    return ivec4(floor(texelFetch(skin, ivec2(x, y), 0) * 255.0 + 0.5));
}

// Marker v2: (0,0) = 80, 79, 83, 255; (1,0) = 2 (version), kind (0 wide, 1 slim), pose id, 255, the id one the tables
// define. The pose id (kind in kind), or -1: draw as vanilla.
int msp_marker(sampler2D skin, out int kind) {
    kind = 0;
    if (textureSize(skin, 0) != ivec2(64, 64)) return -1;
    if (msp_px(skin, 0, 0) != ivec4(80, 79, 83, 255)) return -1;
    ivec4 m = msp_px(skin, 1, 0);
    if (m.r != 2 || m.g > 1 || m.a != 255 || m.b >= MSP_NPOSE) return -1;
    if (MSP_DEFINED[m.b] == 0) return -1;
    kind = m.g;
    return m.b;
}

// Vertex stage. 0: not a marked skin, or one this draw can't pose (a screen's preview, no quad corners): draw it as
// vanilla; 1: marked, drop this vertex; 2: a card's corner (clip, and ray, origin, info for the fragment stage).
// corner: the vertex's place in its quad (-1 unknown). w2s: the world's axes into the vertex's space.
// pm = ProjMat * ModelViewMat; persp = ProjMat[2][3] (0 for a flat projection).
int msp_vertex(sampler2D skin, vec2 uv, vec3 pos, vec3 nrm, int corner, mat3 w2s, mat4 pm, float persp,
               out vec4 clip, out vec4 ray, out vec3 origin, out vec4 info) {
    clip = vec4(0.0);
    ray = vec4(0.0);
    origin = vec3(0.0);
    info = vec4(-1.0, 1.0, 0.0, 0.0);
    int kind;
    int pose = msp_marker(skin, kind);
    if (pose < 0) return 0;
    if (persp == 0.0 || corner < 0 || corner > 3) return 0;
    vec3 nw = transpose(w2s) * normalize(nrm);
    ivec2 p = ivec2(floor(uv * 64.0 + 0.5));
    // ModelPart.Polygon: corner 0 at (u1, v0) of the face's rectangle, 1 (u0, v0), 2 (u0, v1), 3 (u1, v1)
    bool ua = corner == 1 || corner == 2;
    bool va = corner <= 1;
    int part = -1;
    for (int i = 0; i < 6; i++) {
        int b = kind * 12 + MSP_INNER[i];
        ivec2 o = MSP_UV[b];
        ivec3 s = MSP_SIZE[b];
        // the west face: u from o.x to o.x + d, v from o.y + d to o.y + d + h
        ivec2 want = ivec2(ua ? o.x : o.x + s.z, va ? o.y + s.z : o.y + s.z + s.y);
        if (p != want) continue;
        if (abs(nw.y - MSP_UP[i]) > 0.12) continue;
        part = i;
    }
    if (part < 0) return 1;
    int b = kind * 12 + MSP_INNER[part];
    vec3 r = MSP_BASE_ROT[part];
    if (part == 2 || part == 3) r.z = asin(clamp(nw.y, -1.0, 1.0));  // the arm's sway roll
    mat3 Rb = msp_euler(r);
    vec3 u = Rb * vec3(-1.0, 0.0, 0.0);
    u = vec3(-u.x, -u.y, u.z);
    float yaw = MSP_PI - (atan(nw.x, nw.z) - atan(u.x, u.z));
    vec2 cs = vec2(cos(MSP_PI - yaw), sin(MSP_PI - yaw));
    mat3 Q = msp_q(w2s, cs);
    vec3 lo = MSP_MIN[b];
    vec3 hi = MSP_MIN[b] + vec3(MSP_SIZE[b]);
    // the west face's corner: x = min x; u runs along z from max z (u0); v along y from min y (v0)
    vec3 c = vec3(lo.x, va ? lo.y : hi.y, ua ? hi.z : lo.z);
    float sc = MSP_SCALE / 16.0;
    origin = pos - sc * (Q * (MSP_PIVOT[part] + Rb * c - vec3(0.0, MSP_ORIGIN_Y, 0.0)));

    // the card: in front of the posed part's bounding sphere (both halves, both layers), square to the ray to it
    vec4 sp = MSP_SPHERE[(kind * MSP_NPOSE + pose) * 6 + part];
    vec3 C = origin + sc * (Q * (sp.xyz - vec3(0.0, MSP_ORIGIN_Y + MSP_LIFT * 16.0 / MSP_SCALE, 0.0)));
    float rp = sc * (sp.w + 0.5);
    vec3 eye = msp_eye(pm);
    vec3 v = C - eye;
    float d = length(v);
    vec2 sg = vec2(ua ? -1.0 : 1.0, va ? -1.0 : 1.0);
    if (d - rp > 0.1) {
        vec3 fwd = v / d;
        vec3 cr = normalize(vec3(pm[0][0], pm[1][0], pm[2][0]));  // the screen's x axis, the same for every vertex
        vec3 right = normalize(cr - fwd * dot(cr, fwd));
        vec3 up = cross(right, fwd);
        vec3 P = C - fwd * rp + (sg.x * right + sg.y * up) * rp;
        clip = pm * vec4(P, 1.0);
        ray = vec4(P, 1.0);
    } else {
        // the eye is in (or next to) the part's sphere: the whole screen
        clip = vec4(sg, 0.0, 1.0);
        ray = inverse(pm) * clip;
    }
    info = vec4(float(part + 8 * kind + 16 * pose), cs, 0.0);
    return 2;
}

// slab test of a ray (part space) against a box: entry and exit distance and the axis of each
bool msp_slab(vec3 o, vec3 d, vec3 lo, vec3 hi, out float t0, out float t1, out int a0, out int a1) {
    vec3 inv = 1.0 / d;
    vec3 ta = (lo - o) * inv;
    vec3 tb = (hi - o) * inv;
    vec3 tn = min(ta, tb);
    vec3 tf = max(ta, tb);
    t0 = max(max(tn.x, tn.y), tn.z);
    t1 = min(min(tf.x, tf.y), tf.z);
    a0 = tn.x >= tn.y && tn.x >= tn.z ? 0 : (tn.y >= tn.z ? 1 : 2);
    a1 = tf.x <= tf.y && tf.x <= tf.z ? 0 : (tf.y <= tf.z ? 1 : 2);
    return t0 < t1 && t1 > 0.0;
}

// the face (down, up, west, north, east, south) on axis a at the box's low or high side
int msp_face(int a, bool high) {
    if (a == 0) return high ? 4 : 2;
    if (a == 1) return high ? 1 : 0;
    return high ? 5 : 3;
}

vec3 msp_face_normal(int f) {
    if (f == 0) return vec3(0.0, -1.0, 0.0);
    if (f == 1) return vec3(0.0, 1.0, 0.0);
    if (f == 2) return vec3(-1.0, 0.0, 0.0);
    if (f == 3) return vec3(0.0, 0.0, -1.0);
    if (f == 4) return vec3(1.0, 0.0, 0.0);
    return vec3(0.0, 0.0, 1.0);
}

// the texel of box b's face f under the part-space point h
ivec2 msp_texel(int b, int f, vec3 h, vec3 lo, vec3 hi) {
    ivec2 o = MSP_UV[b];
    ivec3 s = MSP_SIZE[b];
    int w = s.x, ht = s.y, dp = s.z;
    ivec4 r;
    float fu, fv;
    if (f == 0) { r = ivec4(o.x + dp, o.y, o.x + dp + w, o.y + dp); fu = (h.x - lo.x) / (hi.x - lo.x); fv = (hi.z - h.z) / (hi.z - lo.z); }
    else if (f == 1) { r = ivec4(o.x + dp + w, o.y, o.x + dp + 2 * w, o.y + dp); fu = (h.x - lo.x) / (hi.x - lo.x); fv = (hi.z - h.z) / (hi.z - lo.z); }
    else if (f == 2) { r = ivec4(o.x, o.y + dp, o.x + dp, o.y + dp + ht); fu = (hi.z - h.z) / (hi.z - lo.z); fv = (h.y - lo.y) / (hi.y - lo.y); }
    else if (f == 3) { r = ivec4(o.x + dp, o.y + dp, o.x + dp + w, o.y + dp + ht); fu = (h.x - lo.x) / (hi.x - lo.x); fv = (h.y - lo.y) / (hi.y - lo.y); }
    else if (f == 4) { r = ivec4(o.x + dp + w, o.y + dp, o.x + 2 * dp + w, o.y + dp + ht); fu = (h.z - lo.z) / (hi.z - lo.z); fv = (h.y - lo.y) / (hi.y - lo.y); }
    else { r = ivec4(o.x + 2 * dp + w, o.y + dp, o.x + 2 * dp + 2 * w, o.y + dp + ht); fu = (hi.x - h.x) / (hi.x - lo.x); fv = (h.y - lo.y) / (hi.y - lo.y); }
    ivec2 t = ivec2(floor(vec2(r.xy) + vec2(fu, fv) * vec2(r.zw - r.xy)));
    return clamp(t, r.xy, r.zw - 1);
}

// Fragment stage: the nearest texel at least cutout opaque along the eye's ray through rayPt (the card's point).
// hit: where (vertex space); n: the face's normal (vertex space); tex: the texel; back: seen from inside its box.
bool msp_trace(sampler2D skin, vec4 rayPt, vec3 origin, mat3 Q, vec4 info, vec3 eye, float cutout,
               out vec3 hit, out vec3 n, out vec4 tex, out bool back) {
    hit = vec3(0.0);
    n = vec3(0.0, 1.0, 0.0);
    tex = vec4(0.0);
    back = false;
    int code = int(info.x + 0.5);
    int part = code & 7;
    int kind = (code >> 3) & 1;
    int pose = code >> 4;
    vec3 p = rayPt.xyz / rayPt.w;
    float sc = MSP_SCALE / 16.0;
    mat3 Ru = MSP_ROT[pose * 6 + part];
    vec3 base = msp_base(pose, part);
    mat3 Mi = transpose(Ru) * transpose(Q) / sc;
    vec3 o0 = Mi * (eye - origin) - transpose(Ru) * base;
    vec3 d0 = Mi * (p - eye);
    bool limb = part >= 2;
    // the bend: cos, sin, tan of half (the mitre plane's slope)
    vec3 bd = limb ? MSP_BEND[pose * 4 + part - 2] : vec3(1.0, 0.0, 0.0);
    mat3 B = mat3(1.0, 0.0, 0.0, 0.0, bd.x, bd.y, 0.0, -bd.y, bd.x);
    float hy = part >= 4 ? 6.0 : 4.0;
    vec3 H = vec3(0.0, hy, 0.0);
    float best = 1e30;
    bool found = false;
    for (int s = 0; s < 2; s++) {
        if (s == 1 && !limb) break;
        vec3 o = s == 0 ? o0 : H + transpose(B) * (o0 - H);
        vec3 d = s == 0 ? d0 : transpose(B) * d0;
        for (int k = 0; k < 2; k++) {
            int bi = k == 0 ? MSP_OUTER[part] : MSP_INNER[part];
            int b = kind * 12 + bi;
            vec3 lo = MSP_MIN[b] - vec3(MSP_GROW[bi]);
            vec3 hi = MSP_MIN[b] + vec3(MSP_SIZE[b]) + vec3(MSP_GROW[bi]);
            float t0, t1;
            int a0, a1;
            if (!msp_slab(o, d, lo, hi, t0, t1, a0, a1)) continue;
            for (int e = 0; e < 2; e++) {
                float t = e == 0 ? t0 : t1;
                if (t <= 0.0 || t >= best) continue;
                int a = e == 0 ? a0 : a1;
                // the entry is on the side the ray comes from, the exit on the side it goes to
                bool high = e == 1 ? d[a] > 0.0 : d[a] < 0.0;
                int f = msp_face(a, high);
                vec3 h = o + d * t;
                vec3 q = h;
                if (limb) {
                    float yy = h.y - hy;
                    float zt = h.z * bd.z;
                    if (s == 0 ? yy > 1e-4 - zt : yy < zt - 1e-4) continue;  // the other half's side of the mitre
                    if (f == 3 || f == 5) {
                        // front and back faces: this half's rows stretched so the hinge row ends on the mitre line
                        if (s == 0) q.y = lo.y + (h.y - lo.y) * (hy - lo.y) / max(hy - zt - lo.y, 1e-4);
                        else q.y = hi.y - (hi.y - h.y) * (hi.y - hy) / max(hi.y - hy - zt, 1e-4);
                    }
                }
                vec4 c = texelFetch(skin, msp_texel(b, f, q, lo, hi), 0);
                if (c.a < cutout) continue;
                best = t;
                found = true;
                tex = c;
                back = e == 1;
                mat3 Rs = s == 0 ? Ru : Ru * B;
                n = Q * (Rs * msp_face_normal(f));
                vec3 hm = s == 0 ? h : H + B * (h - H);
                hit = origin + sc * (Q * (base + Ru * hm));
            }
        }
    }
    return found;
}

#ifdef MSP_FRAGMENT
// the window depth of a vertex-space point, mapped the way this fragment's own was (OpenGL takes -1 to 1 onto 0 to 1,
// a Vulkan-style renderer 0 to 1 as it is; the fragment's own point on the card tells which)
float msp_depth(mat4 pm, vec3 p, vec4 own) {
    vec4 c = pm * vec4(p, 1.0);
    vec4 h = pm * own;
    float zh = h.z / h.w;
    float z = c.z / c.w;
    return abs(gl_FragCoord.z - (zh * 0.5 + 0.5)) < abs(gl_FragCoord.z - zh) ? z * 0.5 + 0.5 : z;
}
#endif
"""


def skin_glsl(form, spec=None):
    """The entity shader's include for one client (pack format): the tables, the maths, the marker, msp_vertex,
    msp_trace, and (with MSP_FRAGMENT defined) msp_depth."""
    return tables_glsl(form, spec) + COMMON_GLSL + SKIN_GLSL


# ------------------------------------------------------------------------------------------------- the armour
# A posed wearer's armour (layout 3) is drawn by its own stitch, armour_posed (armour_stitch.py writes it from
# armour_posed_vertex() and armour_posed_fragment()), the way skin_glsl() draws the skin: one side face of each piece's
# part is kept as a card, its corners and normal saying where the rider is exactly as the skin's kept faces do, and
# the fragment stage traces that part's armour (its flat look on the narrowed box, or its model's cubes, and what's
# worn with it) through both halves of a bent limb, cut by the same mitre. It draws only where the entity shader
# traces the skin: in Minecraft's own shaders, which build_shaders.py marks for it (MSP_POSE_FORM, the pack format, and
# MSP_W2S, the world's axes into the vertex's space, defined ahead of the stitches), in the world and with quad
# corners; anywhere else (a shader pack under the Stitch mod, a screen's preview, a device that can't number corners,
# an undefined pose) apo_posed() says no and the armour stitch draws the piece as ordinary worn armour.
#
# Minecraft's armour boxes (HumanoidModel's, texture 64x32), by part: min corner, size, texture offset. The left limbs
# are the right ones mirrored (ModelPart.Cube: x swapped and each face's corners listed the other way round).
ARMOUR_BOX = {1: ((-4, 0, -2), (8, 12, 4), (16, 16)), 2: ((-3, -2, -2), (4, 12, 4), (40, 16)),
              3: ((-1, -2, -2), (4, 12, 4), (40, 16)), 4: ((-2, 0, -2), (4, 12, 4), (0, 16)),
              5: ((-2, 0, -2), (4, 12, 4), (0, 16))}
MIRRORED = (3, 5)
# vanilla's inflation, by layer (1 the chestplate and boots, 2 the leggings) and part: the legs' 0.1 less, as 26.3's
# armour meshes have them and armour_stitch's trace_card takes on every release (older releases may inflate legs 0.1
# more: their kept faces then put the rider 0.1 pixel out, not measurable in game)
VANILLA_GROW = {1: {1: 1.0, 2: 1.0, 3: 1.0, 4: 0.9, 5: 0.9}, 2: {1: 0.5, 4: 0.4, 5: 0.4}}
# a flat look's sides come in as armour_stitch's narrow() draws them (its VANILLA - NARROW pull: 0.5 on layer 1, 0.15
# on layer 2), but never closer than FLAT_CLEAR to the skin's outer layer (0.25 out), where the two tracers' depths
# would fight
NARROW_PULL = {1: 0.5, 2: 0.15}
FLAT_CLEAR = 0.3
PIECES = ("chest", "legs", "boots")
PIECE_LAYER = (1, 2, 1)
PIECE_PARTS = ((1, 2, 3), (1, 4, 5), (4, 5))
# a chestplate's body is cut off at its box's foot (model px below the body's pivot) on a posed wearer: a fauld or
# tunic modelled longer would cut into seated thighs; flat looks' torso lengthening and skirt flares are left out
WAIST = 13.0
# the ground under a posed NPC in pose space (a standing player's feet): a cape stops there
GROUND = 24.0
# a cape's model space in the body's: from the standing right leg's pivot (armour_stitch's STANDING_LEG)
CAPE_ORIGIN = (-1.9, 12.0, 0.0)
# the faces a posed piece is drawn from, one card each, every other face of the piece hidden: (piece, the part whose
# box it's on, which of its side faces as ModelPart.Cube names its polygons (0 west, 1 east, 2 north, 3 south; a
# mirrored box's west polygon lies on its east side), the card's part: 0 the cape, traced in the body's frame). Each is
# level while riding, so its normal gives the yaw well. The chestplate's arms are carded from its body's faces, not
# their own: a riding arm's idle sway also turns it about its own x (up to 0.05 radians), which its side faces can't
# see, so the four corners of an arm's face would put the rider up to half a pixel apart; the body doesn't sway.
ARMOUR_FACES = ((0, 1, 0, 1), (0, 1, 1, 2), (0, 1, 2, 3), (1, 1, 0, 1), (1, 4, 0, 4), (1, 5, 0, 5),
                (2, 4, 0, 4), (2, 5, 0, 5), (2, 4, 1, 0))
POLYGONS = ("west", "east", "north", "south")
# world light directions (Lighting's DIFFUSE_LIGHT_0 and _1), as Minecraft lights an entity in the world
LIGHT_0 = (0.2, 1.0, -0.7)
LIGHT_1 = (-0.2, 1.0, 0.7)


def face_normal(part, polygon):
    """A kept face's normal in its part's space: a mirrored box's x the other way."""
    n = ((-1, 0, 0), (1, 0, 0), (0, 0, -1), (0, 0, 1))[polygon]
    return (-n[0] if part in MIRRORED else n[0], n[1], n[2])


def face_rect(part, polygon):
    """(u0, v0, u1, v1) of a side polygon of the part's armour box, in texture pixels (ModelPart.Cube's)."""
    (_, size, uv) = ARMOUR_BOX[part]
    w, h, d = size
    u = (uv[0], uv[0] + d + w, uv[0] + d, uv[0] + 2 * d + w)[polygon]
    return (u, uv[1] + d, u + (w if polygon >= 2 else d), uv[1] + d + h)


def vanilla_box(layer, part):
    mn, size, _ = ARMOUR_BOX[part]
    g = VANILLA_GROW[layer][part]
    return tuple(mn[i] - g for i in range(3)), tuple(mn[i] + size[i] + g for i in range(3))


def flat_box(piece, part):
    """The box a flat look is traced on: vanilla's, its sides in as the armour stitch narrows them."""
    layer = PIECE_LAYER[piece]
    mn, size, _ = ARMOUR_BOX[part]
    g = VANILLA_GROW[layer][part]
    side = max(g - NARROW_PULL[layer], FLAT_CLEAR)
    grow = (side, g, side)
    return tuple(mn[i] - grow[i] for i in range(3)), tuple(mn[i] + size[i] + grow[i] for i in range(3))


def armour_face_up(c, part, polygon):
    """The up component (world) of a kept face's normal as the rider has it, an arm's sway at its middle."""
    r = list(c["rot"][part])
    r[2] += BOB_Z.get(part, 0.0)
    return apply(FLIP, apply(euler(r), tuple(float(x) for x in face_normal(part, polygon))))[1]


def flat_points(pose, piece, part, amulet_out):
    """Every corner of a piece's flat box on part, posed and cut by its limb's mitre (pose space); the leggings' body
    with the plane an amulet's flat look lies on."""
    lo, hi = flat_box(piece, part)
    if piece == 1 and part == 1:
        lo = (lo[0], lo[1], lo[2] - amulet_out)
    b = dict(min=lo, size=tuple(hi[i] - lo[i] for i in range(3)), grow=0.0)
    base = add(POSE_PIVOT[part], pose["parts"][part]["offset"])
    pts = []
    for M, at, side, bend in segments(pose, part, base):
        pts += [add(at, apply(M, q)) for q in clipped_corners(part, side, bend, b)]
    return pts


def flat_sphere(pose, piece, part, amulet_out):
    if part not in PIECE_PARTS[piece]:
        return (0.0, 0.0, 0.0), 0.0
    pts = flat_points(pose, piece, part, amulet_out)
    c = tuple((min(q[k] for q in pts) + max(q[k] for q in pts)) / 2 for k in range(3))
    return c, max(math.sqrt(sum((q[k] - c[k]) ** 2 for k in range(3))) for q in pts)


ARMOUR_RIDER_FORMS = (MODEL_SPACE_FROM, SEAT_ATTACHMENTS_FROM, 8)


def armour_tables_glsl(spec=None, amulet_out=1.0):
    """The posed armour stitch's tables (both stages, APO_-prefixed): the poses (as tables_glsl()'s, from the same
    poses), each client's rider by MSP_POSE_FORM (client()), the kept faces, the flat boxes and their posed spheres."""
    spec = spec or load()
    by_id = {p["id"]: p for p in spec["poses"]}
    n = max(by_id) + 1
    rot, off, bend, flat = [], [], [], []
    for pid in range(n):
        pose = by_id.get(pid)
        for p in range(6):
            rot.append(_m3(upper_matrix(pose["parts"][p])) if pose else _m3(rx(0.0)))
            off.append(_v3(pose["parts"][p]["offset"]) if pose else _v3((0, 0, 0)))
        for p in LIMBS:
            b = math.radians(pose["parts"][p]["bend"]) if pose else 0.0
            bend.append(_v3((math.cos(b), math.sin(b), math.tan(b / 2))))
        for piece in range(3):
            for p in range(6):
                ctr, r = flat_sphere(pose, piece, p, amulet_out) if pose else ((0, 0, 0), 0.0)
                flat.append("vec4(%s, %s, %s, %s)" % (_f(ctr[0]), _f(ctr[1]), _f(ctr[2]), _f(r)))
    # each client's rider: where it sits and its parts' pivots, by the first pack format of each (client())
    rider = ""
    for i, form in enumerate(ARMOUR_RIDER_FORMS):
        c = client(form)
        head = "#if MSP_POSE_FORM >= %d\n" % form if i == 0 else ("#elif MSP_POSE_FORM >= %d\n" % form if i < len(ARMOUR_RIDER_FORMS) - 1 else "#else\n")
        rider += head + "const float APO_LIFT = %s;\n" % _f(c["lift"]) + _array("vec3", "APO_PIVOT", [_v3(p) for p in c["pivot"]])
    rider += "#endif\n"
    c0 = client(SEAT_ATTACHMENTS_FROM)
    rect, kept, normal, up, vlo, vhi = [], [], [], [], [], []
    for piece, part, polygon, card in ARMOUR_FACES:
        rect.append("ivec4(%d, %d, %d, %d)" % face_rect(part, polygon))
        kept.append("ivec4(%d, %d, %d, %d)" % (part, card, polygon, 1 if part in MIRRORED else 0))
        normal.append(_v3(face_normal(part, polygon)))
        up.append(_f(armour_face_up(c0, part, polygon)))
        lo, hi = vanilla_box(PIECE_LAYER[piece], part)
        vlo.append(_v3(lo))
        vhi.append(_v3(hi))
    flo, fhi = [], []
    for piece in range(3):
        for p in range(6):
            lo, hi = flat_box(piece, p) if p in PIECE_PARTS[piece] else ((0, 0, 0), (0, 0, 0))
            flo.append(_v3(lo))
            fhi.append(_v3(hi))
    l0 = tuple(x / math.sqrt(sum(y * y for y in LIGHT_0)) for x in LIGHT_0)
    l1 = tuple(x / math.sqrt(sum(y * y for y in LIGHT_1)) for x in LIGHT_1)
    return ("// posed wearers' armour (poses.py, armour/poses.json)\n"
            + "const float APO_SCALE = %s;\nconst float APO_ORIGIN_Y = %s;\n" % (_f(SCALE), _f(ORIGIN_Y))
            + "const int APO_NPOSE = %d;\n" % n
            + _array("int", "APO_DEFINED", ["1" if i in by_id else "0" for i in range(n)])
            + rider
            + _array("vec3", "APO_BASE_ROT", [_v3(r) for r in c0["rot"]])
            + _array("vec3", "APO_PPIVOT", [_v3(p) for p in POSE_PIVOT])
            + _array("mat3", "APO_ROT", rot, ",\n    ")
            + _array("vec3", "APO_OFF", off)
            + _array("vec3", "APO_BEND", bend)
            + "// the kept faces (ARMOUR_FACES): its texture rectangle; its part, card, polygon (west, east, north, south), "
              "mirrored; its normal (part space); its normal's up as the rider has it; vanilla's box of its part\n"
            + _array("ivec4", "APO_RECT", rect)
            + _array("ivec4", "APO_KEPT", kept)
            + _array("vec3", "APO_N0", normal)
            + _array("float", "APO_UP", up)
            + _array("vec3", "APO_VLO", vlo)
            + _array("vec3", "APO_VHI", vhi)
            + "// a flat look's box by piece * 6 + part, and its posed sphere by (pose * 3 + piece) * 6 + part (pose space, px)\n"
            + _array("vec3", "APO_FLO", flo)
            + _array("vec3", "APO_FHI", fhi)
            + _array("vec4", "APO_FLAT", flat, ",\n    ")
            + _array("int", "APO_BARE", [str(BARE[p]) for p in PIECES])
            + _array("ivec2", "APO_UVO", ["ivec2(%d, %d)" % (ARMOUR_BOX[p][2] if p else (0, 0)) for p in range(6)])
            + _array("ivec3", "APO_SIZE", ["ivec3(%d, %d, %d)" % (ARMOUR_BOX[p][1] if p else (8, 8, 8)) for p in range(6)])
            + "const vec3 APO_CAPE_ORIGIN = %s;\nconst float APO_WAIST = %s;\nconst float APO_GROUND = %s;\n" % (_v3(CAPE_ORIGIN), _f(WAIST), _f(GROUND))
            + "const vec3 APO_L0 = %s;\nconst vec3 APO_L1 = %s;\n" % (_v3(l0), _v3(l1)))


ARMOUR_POSED_TEST_FILE = "armour_posed_test.glsl"
ARMOUR_POSED_VERTEX_FILE = "armour_posed_vertex.glsl"
ARMOUR_POSED_FRAGMENT_FILE = "armour_posed_fragment.glsl"
ARMOUR_POSED_COMMON_FILE = "armour_posed_common.glsl"


def _glsl_file(name):
    """One of the posed armour stitch's GLSL sources, beside this script (.github/scripts/glsl/)."""
    return open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "glsl", name), encoding="utf-8").read()


def armour_glsl(spec=None):
    """The armour stitch's part: which pieces it leaves to armour_posed (apo_posed)."""
    spec = spec or load()
    by_id = {p["id"]: p for p in spec["poses"]}
    n = max(by_id) + 1
    return ("const int APO_NPOSE = %d;\n" % n + _array("int", "APO_DEFINED", ["1" if i in by_id else "0" for i in range(n)])
            + _glsl_file(ARMOUR_POSED_TEST_FILE))


def armour_posed_looks():
    """What armour_posed's fragment stage needs of armour_looks' tables: the item tiles' sheet tiles (to 255, the most
    a posed piece's dye carries), the gloves' and amulets' tiles, the tables' sizes."""
    import armour_looks
    out = []
    for line in armour_looks.glsl().split("\n"):
        m = re.match(r"const int (MS_TILE_1|MS_TILE_2)\[\d+\] = int\[\]\((.*)\);$", line)
        if m:
            out.append(_array("int", m.group(1), m.group(2).split(", ")[:MAX_TILE + 1]).rstrip("\n"))
        elif re.match(r"const int (MS_GLOVES_TILE|MS_AMULET_TILE)\[", line):
            out.append(line)
    return "\n".join(out) + "\n"


def armour_posed_counts():
    """The tables' sizes both stages read (MS_*_COUNT, MS_CAPE_COLUMN)."""
    import armour_looks
    return "\n".join(l for l in armour_looks.glsl().split("\n") if re.match(r"const int MS_(GLOVES|AMULET|CAPE)_(COUNT|COLUMN) =", l)) + "\n"


def armour_posed_vertex(spec=None, amulet_out=1.0):
    """armour_posed.vert.glsl (its %(...)s left for armour_stitch.fill())."""
    tables = armour_tables_glsl(spec, amulet_out) + armour_posed_counts() + _glsl_file(ARMOUR_POSED_TEST_FILE)
    return _glsl_file(ARMOUR_POSED_VERTEX_FILE).replace("%(tables)s", tables).replace("%(common)s", _glsl_file(ARMOUR_POSED_COMMON_FILE))


def armour_posed_fragment(trace, spec=None, amulet_out=1.0):
    """armour_posed.frag.glsl, with the armour stitch's model tracer (armour_stitch.TRACE) in it."""
    return (_glsl_file(ARMOUR_POSED_FRAGMENT_FILE).replace("%(tables)s", armour_tables_glsl(spec, amulet_out) + armour_posed_counts())
            .replace("%(looks)s", armour_posed_looks()).replace("%(trace)s", trace).replace("%(common)s", _glsl_file(ARMOUR_POSED_COMMON_FILE)))


# ------------------------------------------------------------------------------------------------- the plugin's file
def worn_numbers(kind):
    """The numbers a worn table (gloves, amulets, capes) carries, in the shader's order (its index): each item's
    "worn" number, else its custom model data, ascending (armour_looks.worn_items, glsl())."""
    path = os.path.join(ROOT, "armour", kind + ".json")
    if not os.path.exists(path):
        return []
    entries = json.load(open(path, encoding="utf-8"))["items"]
    return sorted(e.get("worn", e["custom_model_data"]) for e in entries)


def export(path, spec=None):
    """run/poses.json for the plugin (format 2)."""
    spec = spec or load()
    tables = {}
    for kind in ("gloves", "amulets", "capes"):
        numbers = worn_numbers(kind)
        if len(numbers) > MAX_INDEX + 1:
            raise ValueError("%s: %d items, past the %d a posed piece's dye can index" % (kind, len(numbers), MAX_INDEX + 1))
        tables[kind] = numbers
    import posed_heads
    out = {
        "format": 2,
        "marker": {"version": MARKER_VERSION, "tag": list(TAG), "kinds": dict(KINDS)},
        "dye": DYE_TEXT,
        "bare_tiles": BARE,
        "poses": [{"id": p["id"], "name": p["name"], "description": p["description"]} for p in spec["poses"]],
        # index -> worn number (the item's number, or its "worn" number past 4095: WornNumbers)
        "gloves": tables["gloves"],
        "amulets": tables["amulets"],
        "capes": tables["capes"],
        # head items (posed_heads.py), by item number: the custom model data of the NPC's own copy (kind 2, "hide"),
        # then of the marker stand's posed copy (kind 1, "show") by pose id, null for an id no pose has; each dyed
        # by "dye" with its kind and the pose
        "heads": {"dye": posed_heads.DYE_TEXT, "kinds": {"show": posed_heads.SHOW, "hide": posed_heads.HIDE},
                  "items": {str(n): models for n, models in posed_heads.table(spec).items()}},
    }
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1)
        f.write("\n")
    return out


def main(args):
    if args and args[0] == "--skin":
        from PIL import Image
        if len(args) < 5:
            raise SystemExit("--skin IN.png OUT.png --pose NAME [--kind wide|slim]")
        src, dst = args[1], args[2]
        opts = dict(zip(args[3::2], args[4::2]))
        kind = opts.get("--kind", "wide")
        if kind not in KINDS:
            raise SystemExit("--kind is wide or slim")
        pose = by_name(load(), opts["--pose"])
        stamp(Image.open(src), pose["id"], KINDS[kind]).save(dst)
        print("%s: %s (id %d), %s" % (dst, pose["name"], pose["id"], kind))
        return
    if args and args[0] == "--glsl":
        sys.stdout.write(skin_glsl(int(args[1])))
        return
    path = args[0] if args else os.path.join(ROOT, "run", "poses.json")
    out = export(path)
    print("%s: %d poses (%s), %d gloves, %d amulets, %d capes, %d head items" % (path, len(out["poses"]), ", ".join(
        "%d %s" % (p["id"], p["name"]) for p in out["poses"]), len(out["gloves"]), len(out["amulets"]), len(out["capes"]),
        len(out["heads"]["items"])))


if __name__ == "__main__":
    main(sys.argv[1:])
