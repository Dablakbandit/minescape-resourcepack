"""Animated mobs: mobs/animated.json's Blockbench models baked into item models whose texture carries their
animations, for the mobs stitch (assets/minescape/stitches/mobs.*) to play.

    python .github/scripts/build_mobs.py     in CI, before count_icons.py, which adds each to leather horse
                                             armour's overrides by its custom model data

A mob is an item on an armour stand's head. Its model's cubes become one item model (Java has no bones), shrunk
into -16 to 32 and grown back by its head display; every face gets its own copy of its texels, from whichever of the
model's textures it reads, in one S x S sprite (S a multiple of 64 up to 1024; the atlas may put it anywhere):

  from the top          packed edge to edge (skyline): each face's 4 x 4 id block, which its model uv covers, and the
                        texels the faces draw, each set once however many faces draw it (flipped or turned a quarter
                        or not) and at its smallest (a face of one colour is one texel, a face drawn at twice its
                        texture's detail half its size). The 2 x 2 block in from each of an id block's corners
                        carries in the low 3 bits of its red, green and blue (9 bits a texel: the corner texel's
                        lowest, then the one beside it, the one under or over it, the one across) the face's number
                        (12 bits), the sprite's size (4: S / 64 - 1) and that corner texel's own place in the sprite
                        (10 bits across, 10 down), so one vertex finds the sprite from its own uv; the stitch then
                        points the vertex's uv at the face's texels (where its record says). Above those bits an id
                        block is its face's texels at 4 x 4: what a client without the stitch draws, its clear
                        texels in the face's mean colour. It is opaque, unless the face has part-clear texels (alpha
                        1 to 254): then its alpha is theirs, 1 to 254 (never 0, which some clients clear the colour
                        of), since from 26.1 Minecraft picks a quad's render type by the texels its uv covers
                        (SpriteContents.computeTransparency), and an opaque id block had every face of a see-through
                        mob drawn solid; or the face is all clear: then alpha 1, which no client draws
  the bottom row        header: magic at x 0 and x S - 1, then where the clips and keyframes start, the bone count, the
                        head display's scale (in 4096ths)
  up from the header    records, row-major from the row above it: faces (20 texels), clips (2), keyframes (5 a bone
                        a frame), alpha 254

A face record: bone, whether its corners wind against its outward normal and which side of its cube it is (SIDES); its uv rect in the sprite (u0 v0 u1 v1);
where the model rests at each rect corner (min-min, max-min, max-max, min-max); where 26.3's tilted model draws each;
where the face's texels are at each of those corners (u, v in the sprite, in 16384ths of a texel). A keyframe: the bone's model-space transform there, a rotation (quaternion, its largest
component left out: 2 bits say which, 11 each the other three), an offset (16 bits an axis) and a scale along each of the
bone's own axes (12 bits each, in 1024ths, up to 4): posed = rotate(q, scale * rest) + offset (split()). A clip: its first frame, its frames, how it ends
(0 hold the last frame, 1 loop, 2 once: drawn as 0, its last frame until the next clip) and how many ticks the clip before it fades into it over. A looping
clip plays on the game's clock (its phase the game time mod its length), any other from the tick the dye says.

Each animation is sampled once a game tick as Blockbench poses it: a bone turns about its pivot by its rest rotation
plus the keyframe's (Z then Y then X, right-handed), moves by the keyframe's position and scales by its scale,
inside its parent; Blockbench 5.2.2's own poses of the mithril dragon match these to 0.001 units. A face hidden
inside another cube of its own bone is left out, with its texels (the two never move apart), unless that cube is
see-through: texels not opaque (a translucent robe shows the bones inside it, a cut-out cloth the cubes inside
its box).

Every face's uv is inset an eighth of a texel from its edges (INSET), which nothing else in the atlas has: the side of
its texel a vertex's uv sits says which corner of its face it is, and that it is a mob's.

How a model is turned where it is drawn: where the stitch can share a quad's corners (subgroup shuffles), from two of
its face's edges. 26.3 can't (its OpenGL backend turns shaders back into GLSL 330, which takes no shuffles), so from
26.3 on (TILTED_OVERLAY) every model is drawn with each cube tilted by TILT, and a vertex takes the turn from its face's
normal, which Minecraft snaps to the nearest axis and the tilt keeps level (Sodium doesn't snap it, so there it leans,
by which the stitch tells the two apart), and the world's up, at the head display's scale; the stitch then puts it where
the untilted model, posed, has it. That holds for a mob as MineScape stands one: an upright, full-size armour stand
turned only about the vertical.

Each model is checked first (check()) against what the conversion and old Minecraft versions can take, every
problem listed by cube, bone and animation name, and the build stops on any.

A prop ("origin": true, such as a skillcape emote's) keeps its model's origin over the stand instead of its middle, and
is drawn a block a 16 of its units (it takes no scale): it reaches at most 60 units from its origin and stands at most
117 tall.

The hitbox: a cube named "hitbox" (any case, anywhere in the outliner), or the cubes in a bone named "hitbox" (as
ModelEngine models mark theirs), is where the mob is clicked and hit. Move and resize it in Blockbench as the mob
should be clicked, standing as the mob stands at rest: run/mobs.json gets the box around it in blocks about the
stand's feet, at the mob's scale and lowered by its "drop" as the model is, with "hitbox_modelled": true. It is never drawn,
fitted, centred, animated or packed, on Java or Bedrock (bedrock_entities.py takes it out the same way), and a cube's
own rotation is ignored. Without one the hitbox is fitted to the model: its height, and 0.8 of its width and length
at rest, about its middle. add_hitboxes.py gives a model that has none a cube that hits as before. A mob with a "centre"
has its box moved over the stand, unless it has "hitbox_on_model": true (about_stand()).
Every mob stands on the middle of its body (nose to tail; a held weapon does not count), and its hitbox covers what is
drawn of it at rest, but for held weapons and the tips of very wide wings.
run/mobs.json also gets a mob's "walk_side" and "front", where it has them (mobs/animated.json's "_sizes").

Texture variants, as armour has looks: a mob may take its model's textures from other PNGs ("textures": {"<texture
name in the model>": "<png, a path from mobs/models/ as "model" is>"}), so one model and its animations are several
mobs in different colours. A variant is an entry of its own name and custom model data with "base": "<another mob>"
and its "textures": it takes everything else (model, clips, scale, drop, hitbox) from the base, and may set any of
those but the model and clips itself. A swapped texture has the model's texture's size and layout (the build stops
if not; a different clear area only warns). On Java a variant is a sprite of its own (the shader can't be told which
colours to read: the item's dye is all the clip's, and the atlas puts each sprite anywhere), so it costs what its base's
sprite does; on Bedrock it is its own texture on its base's geometry and animations (bedrock_entities.py).

Written (git-ignored): assets/ms/textures/item/mobs/<name>.png, assets/ms/models/mobs/animated/<name>.json and the
tilted copy in mobs_26_3/ (an overlay build_shaders.py lists in pack.mcmeta); a mob's model for a screen,
assets/ms/models/mobs/animated_gui/<name>.json, and the texture that keeps a screen redrawing it (SCREEN_MODELS); and
run/mobs.json, which the release publishes for the plugin: each mob's custom model data, its clips (id and ticks
played), the clips it has a sound of its own for ("sounds") and its hitbox, in blocks about the stand's feet.
"""
import base64
import contextlib
import io
import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFINITIONS = os.path.join(ROOT, "mobs", "animated.json")
SOURCES = os.path.join(ROOT, "mobs", "models")
PUBLISHED = os.path.join(ROOT, "run", "mobs.json")
TEXTURES = os.path.join(ROOT, "assets", "ms", "textures", "item", "mobs")
MODELS = os.path.join(ROOT, "assets", "ms", "models", "mobs", "animated")
FIRST_NUMBER = 100001

MARK = 254
MAGIC = (0x4D, 0x42, 0x34)
FACE_TEXELS = 28
# a face record's texel uvs are in this many parts of a texel
CONTENT_UNIT = 16384
KEY_TEXELS = 5
# a keyframe's rotation leaves out its largest component: the other three are within this of 0
ROOT_HALF = math.sqrt(0.5)
HOLD, LOOP, ONCE = 0, 1, 2
SIZES = tuple(range(64, 1025, 64))
END = {"loop": LOOP, "hold": HOLD, "once": ONCE}
BLEND = 4
# where a mob's feet are under an armour stand's head: a model point at y g shows at the head's
# translation + scale * (g - 8) units, which is this for the ground. The stand's head turns 1.4385 blocks above its
# feet (the body is drawn from 1.501 up, its head part 1/16 below that), and a head item is drawn from 0.25 above
# that, 0.625 of a block per 16 units: -(1.501 - 1/16 + 0.25) * 16 / 0.625. (It was -38.8, which stood every mob
# 0.173 of a block up; the drops measured then made up for it, and a mob given none floated.)
GROUND = -(1.501 - 1 / 16 + 0.25) * 16 / 0.625
# an armour stand draws its head item at 0.625 of a block per 16 units, times the head display's scale
HEAD_ITEM = 0.625 / 16
# how far in from a face's edges its uv sits, in texels: a mob's mark (see the top)
INSET = 0.125
# a tilted model's faces (TILTED_OVERLAY) sit further in, which tells the stitch the face it has is tilted: a shader
# pack's program on 26.3 still shares a quad's corners, and measures the turn from them, against the tilted rest
TILTED_INSET = 0.3125
# a uv this little short of a texel's edge (a rounded number) is on it, in texels
UV_NOISE = 1e-3
# the cube angles every Minecraft version takes (from 1.21.6 any angle, but not before)
CUBE_ANGLES = (-45.0, -22.5, 0.0, 22.5, 45.0)
MAX_FRAMES = 255
# a face's texels are at least this many across and down, so the 2 x 2 blocks at its four corners never overlap
MIN_FACE = 4
# 26.3 draws a mob's model with every cube turned by this (x y z degrees, as Minecraft applies them: z, then y, then
# x): each of its axes 54.7 degrees from upright and 15 degrees round from the diagonals, so every face's normal, which
# Minecraft snaps to the nearest axis, snaps to a level one (by 0.13 at least) and a vertex's normal tells how the
# model is turned; the mobs stitch puts every vertex back where the untilted model has it
TILT = (-26.5650, 24.0956, 39.2316)
TILTED_OVERLAY = "mobs_26_3"
TILTED = os.path.join(ROOT, TILTED_OVERLAY, "assets", "ms", "models", "mobs", "animated")
# A screen draws a mob by this model instead (count_icons.py's 1.21.4+ item definition, by display context): its own
# model, untilted on 26.3 too (no overlay replaces it), and one face more, of SCREEN_CLOCK. From 1.21.6 a screen draws
# an item into its atlas of items once and shows that copy from then on, unless one of its textures is animated: this
# one is, two clear frames, so the screen draws the mob again every frame and its clip plays. On 26.3 the mobs stitch
# poses a screen's draw of it from the screen's known turn (mobs.vert.glsl's slotDraw).
SCREEN_MODELS = os.path.join(ROOT, "assets", "ms", "models", "mobs", "animated_gui")
SCREEN_CLOCK = "screen_clock"
# a screen turns a mob's icon by this (the gui display's rotation, x y z degrees); mobs.vert.glsl's GUI_TURN is the same
GUI_TURN = [30, 45, 0]
# the overlays this writes, for build_shaders.py to list: directory, first pack format, last (None: the newest)
OVERLAYS = [(TILTED_OVERLAY, 97, None)]
MAX_CLIPS = 30
# a cube, or bone of cubes, of this name (any case) is the mob's hitbox, never drawn (see the top); load_model puts
# its cubes under this key
HITBOX = "hitbox"
HITBOX_KEY = "_hitbox_cubes"


class ModelError(Exception):
    """A model the conversion can't take: every problem found, one a line."""


def definitions():
    """Every mob in mobs/animated.json, a texture variant ("base") made whole: its base's model, clips, scale, drop and
    the rest, under its own name and custom model data, with its own "textures" (and anything else it sets itself)."""
    with open(DEFINITIONS, encoding="utf-8") as f:
        mobs = json.load(f)["mobs"]
    by_name = {m["name"]: m for m in mobs}
    assert len(by_name) == len(mobs), "two mobs with one name"
    whole = []
    for m in mobs:
        if "base" in m:
            base = by_name.get(m["base"])
            assert base is not None, "%s: its base %s isn't in mobs/animated.json" % (m["name"], m["base"])
            assert "base" not in base, "%s: its base %s is a variant itself; name the mob it varies" % (m["name"], m["base"])
            assert "model" not in m and "clips" not in m, "%s: a variant takes its base's model and clips" % m["name"]
            assert m.get("textures"), "%s: a variant swaps at least one texture (\"textures\")" % m["name"]
            m = dict({k: v for k, v in base.items() if k != "textures"}, **m)
        whole.append(m)
    mobs = whole
    static = static_mobs()
    assert not {m["name"] for m in static} & set(by_name), "a mob is both animated and static"
    numbers = [m["custom_model_data"] for m in mobs + static]
    assert len(set(numbers)) == len(numbers), "two mobs with one custom model data"
    assert all(n >= FIRST_NUMBER for n in numbers), "a mob's custom model data is from %d, above the items'" % FIRST_NUMBER
    return mobs


def static_mobs():
    """The mobs drawn as a static model for now (mobs/animated.json's "static"), each holding its name and number."""
    with open(DEFINITIONS, encoding="utf-8") as f:
        return json.load(f).get("static", [])


def overrides():
    """Each mob's model by its custom model data, for count_icons.py: a static one's its static model."""
    models = {m["custom_model_data"]: "ms:mobs/animated/" + m["name"] for m in definitions()}
    models.update({m["custom_model_data"]: m["model"] for m in static_mobs()})
    return models


# ---- the sprite ----------------------------------------------------------------------------------------------

def quaternion(m):
    tr = m[0, 0] + m[1, 1] + m[2, 2]
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        q = ((m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s)
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = (0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s)
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = ((m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s)
    else:
        s = math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = ((m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s, (m[1, 0] - m[0, 1]) / s)
    q = np.array(q)
    return q / np.linalg.norm(q) * (1 if q[3] >= 0 else -1)


def split(m):
    """A bone's 3x3 as a rotation times a scale along each of its axes, (rotation, [x, y, z] scales): the scales are its
    columns' lengths (each axis of the bone keeps its length) and the rotation the nearest to its columns made unit
    (the polar factor). That is exact (m = rotation @ diag(scales)) unless the bone's axes aren't square, which a bone
    turned inside a parent scaled unevenly makes (shear): then their directions are the nearest square ones."""
    s = np.linalg.norm(m, axis=0)
    kept = s > 1e-6
    # an axis scaled to nothing (a bone a clip makes vanish, or flattens) has no direction: it takes its rest one
    n = np.where(kept, m / np.where(kept, s, 1.0), np.eye(3))
    u, _, vt = np.linalg.svd(n)
    if np.linalg.det(u @ vt) < 0:
        u[:, -1] = -u[:, -1]
    return u @ vt, np.where(kept, s, 0.0)


class Sprite:
    def __init__(self, size, bones):
        self.size = size
        self.img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        self.faces = []    # (bone, (u0, v0, u1, v1), corners at min-min, max-min, max-max, min-max)
        self.clips = []    # (first, frames, end, blend)
        self.keys = []     # per frame: per bone (3x3 rotation*scale, offset)
        self.bones = bones
        self.bottom = 0    # the lowest row a face uses, which the records must stay under
        self.display_scale = 1.0
        self.gui_display = None  # a screen's display of it (scale, translation x and y in pixels), for the stitch

    def visible(self, x, y, rgba):
        self.img.putpixel((x, y), rgba)
        self.bottom = max(self.bottom, y + 1)

    def face(self, bone, rect, corners, tilted, flip, side, content):
        """A face whose texels are already in place. The 2 x 2 block of texels in from each of its corners carries, in
        the low 3 bits of red, green and blue (9 bits a texel: the corner's own lowest, then the one beside it, the one
        under or over it, the one across), its number (12 bits), the sprite's size (2) and that corner texel's own
        place in the sprite (10 across, 10 down): one vertex finds the sprite from its own uv, wherever the atlas put
        it. tilted: its corners as 26.3's tilted model has them; flip: its corners wind against its outward normal;
        side: which of its cube's it is drawn as (SIDES); content: where its texels are (u, v in the sprite, in texels) at each corner of rect (min-min, max-min,
        max-max, min-max)."""
        index = len(self.faces)
        assert index < 4096, "a sprite's faces are numbered in 12 bits"
        u0, v0, u1, v1 = rect
        assert u1 - u0 >= MIN_FACE and v1 - v0 >= MIN_FACE, "a face's corner blocks would overlap"
        code = SIZES.index(self.size)
        assert code < 16, "a sprite's size is numbered in 4 bits"
        for (x, y), (dx, dy) in (((u0, v0), (1, 1)), ((u1 - 1, v0), (-1, 1)), ((u1 - 1, v1 - 1), (-1, -1)), ((u0, v1 - 1), (1, -1))):
            word = index | code << 12 | x << 16 | y << 26
            for k, (ox, oy) in enumerate(((0, 0), (dx, 0), (0, dy), (dx, dy))):
                r, g, b, a = self.img.getpixel((x + ox, y + oy))
                bits = (word >> (9 * k)) & 511
                # never clear, to carry the number (some clients clear a clear texel's colour): opaque, or part-clear
                # as the id block of a part-clear face is (see the top)
                self.img.putpixel((x + ox, y + oy), ((r & ~7) | (bits & 7), (g & ~7) | ((bits >> 3) & 7), (b & ~7) | (bits >> 6),
                                                     a if 0 < a < 255 else 255))
        self.faces.append((bone, rect, corners, tilted, flip, side, content))
        return index

    def clip(self, frames, end, blend=BLEND):
        """A clip of frames (each a list of per-bone (matrix, offset)), ending as end says, faded into from the
        clip before it over blend ticks; its id, from 1 (30 at most: the dye has 5 bits, and 31 is no clip)."""
        first = len(self.keys)
        self.keys.extend(frames)
        self.clips.append((first, len(frames), end, blend))
        assert len(self.clips) <= 30
        return len(self.clips)

    def _put(self, i, rgb):
        y = self.size - 2 - i // self.size
        assert y >= self.bottom, "the records reach the faces"
        self.img.putpixel((i % self.size, y), (*rgb, MARK))

    @staticmethod
    def _position(v):
        e = int(round((v + 32) * 512))
        assert 0 <= e < 65536, v
        return e

    def write(self):
        put = self._put
        k = 0
        for bone, (u0, v0, u1, v1), corners, tilted, flip, side, content in self.faces:
            put(k, (bone, 1 if flip else 0, SIDES.index(side)))
            put(k + 1, (u0 >> 8, u0 & 255, v0 >> 8))
            put(k + 2, (v0 & 255, u1 >> 8, u1 & 255))
            put(k + 3, (v1 >> 8, v1 & 255, 0))
            for i, c in enumerate(corners):
                x, y, z = (self._position(a) for a in c)
                put(k + 4 + 2 * i, (x >> 8, x & 255, y >> 8))
                put(k + 5 + 2 * i, (y & 255, z >> 8, z & 255))
            for i, c in enumerate(tilted):
                x, y, z = (self._position(a) for a in c)
                put(k + 12 + 2 * i, (x >> 8, x & 255, y >> 8))
                put(k + 13 + 2 * i, (y & 255, z >> 8, z & 255))
            for i, c in enumerate(content):
                for j, a in enumerate(c):
                    e = int(round(a * CONTENT_UNIT))
                    assert 0 <= e < 1 << 24, a
                    put(k + 20 + 2 * i + j, (e >> 16, (e >> 8) & 255, e & 255))
            k += FACE_TEXELS
        clips_at = k
        for c, (first, frames, end, blend) in enumerate(self.clips):
            assert frames < 256 and first < 65536
            put(clips_at + 2 * (c + 1), (first >> 8, first & 255, frames))
            put(clips_at + 2 * (c + 1) + 1, (end, blend, 0))
        keys_at = clips_at + 2 * (len(self.clips) + 1)
        # each bone's middle (of its faces' corners at rest), where a sheared bone (split()) is placed exactly
        middles = {}
        for bone, _, corners, _, _, _, _ in self.faces:
            middles.setdefault(bone, []).extend(corners)
        middles = {bone: np.mean(np.array(c, float), axis=0) for bone, c in middles.items()}
        for fi, frame in enumerate(self.keys):
            for bi, (m, t) in enumerate(frame):
                r, s = split(m)
                if bi in middles:
                    t = t + (m - r @ np.diag(s)) @ middles[bi]
                q = quaternion(r)
                # the rotation's largest component left out, made positive (the other three are then within 1/sqrt 2
                # of 0, and it is the square root of what they leave of 1)
                left = int(np.argmax(np.abs(q)))
                q = q if q[left] >= 0 else -q
                qe = [int(round((c / ROOT_HALF + 1) / 2 * 2047)) for i, c in enumerate(q) if i != left]
                te = [int(round((c + 64) * 512)) for c in t]
                assert all(0 <= v < 65536 for v in te), t
                se = [int(round(c * 1024)) for c in s]
                assert all(0 <= v < 4096 for v in se), s
                at = keys_at + (fi * self.bones + bi) * KEY_TEXELS
                for i, e in ((0, left << 22 | qe[0] << 11 | qe[1]), (1, qe[2] << 13 | se[0] << 1), (4, se[1] << 12 | se[2])):
                    put(at + i, (e >> 16, (e >> 8) & 255, e & 255))
                put(at + 2, (te[0] >> 8, te[0] & 255, te[1] >> 8))
                put(at + 3, (te[1] & 255, te[2] >> 8, te[2] & 255))
        h = self.size - 1
        self.img.putpixel((0, h), (*MAGIC, MARK))
        self.img.putpixel((1, h), (clips_at >> 16, (clips_at >> 8) & 255, clips_at & 255, MARK))
        self.img.putpixel((2, h), (keys_at >> 16, (keys_at >> 8) & 255, keys_at & 255, MARK))
        self.img.putpixel((3, h), (self.bones, 0, 0, MARK))
        # the head display's scale (in 4096ths), for a vertex that can't measure its face as drawn
        se = int(round(self.display_scale * 4096))
        self.img.putpixel((4, h), (se >> 16, (se >> 8) & 255, se & 255, MARK))
        # a screen's display (on 26.3 the stitch poses a menu slot's draw from it): its scale in 4096ths, its translation
        # across and up in 65536ths of a pixel from -128
        if self.gui_display is not None:
            g, tx, ty = self.gui_display
            for x, e in ((5, int(round(g * 4096))), (6, int(round((tx + 128) * 65536))), (7, int(round((ty + 128) * 65536)))):
                assert 0 <= e < 1 << 24, (x, e)
                self.img.putpixel((x, h), (e >> 16, (e >> 8) & 255, e & 255, MARK))
        self.img.putpixel((self.size - 1, h), (*MAGIC, MARK))
        return self.img

    @staticmethod
    def records_needed(faces, frames, bones, clips):
        return faces * FACE_TEXELS + 2 * (clips + 1) + frames * bones * KEY_TEXELS


def face_corners(face, f, t):
    """Minecraft's face corners in FaceInfo's vertex order (top left, bottom left, bottom right, top right, as
    seen from outside the face), which uv corners 0 (u0 v0), 1 (u0 v1), 2 (u1 v1), 3 (u1 v0) land on, turned by
    the face's rotation."""
    x0, y0, z0 = f
    x1, y1, z1 = t
    tl, tr, br, bl = {
        "north": [(x1, y1, z0), (x0, y1, z0), (x0, y0, z0), (x1, y0, z0)],
        "south": [(x0, y1, z1), (x1, y1, z1), (x1, y0, z1), (x0, y0, z1)],
        "east": [(x1, y1, z1), (x1, y1, z0), (x1, y0, z0), (x1, y0, z1)],
        "west": [(x0, y1, z0), (x0, y1, z1), (x0, y0, z1), (x0, y0, z0)],
        "up": [(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)],
        "down": [(x0, y0, z1), (x1, y0, z1), (x1, y0, z0), (x0, y0, z0)],
    }[face]
    return [tl, bl, br, tr]


def rect_corners(face, f, t, uv, rotation, transform=None):
    """Where the model rests at the face's uv rect corners (min-min, max-min, max-max, min-max), as Minecraft maps
    a face's uv (possibly flipped) and rotation onto its vertices; transform turns the cube's corners first."""
    verts = face_corners(face, f, t)
    if transform is not None:
        verts = [transform(np.array(v, float)) for v in verts]
    u0, v0, u1, v1 = uv
    uv_of = {0: (u0, v0), 1: (u0, v1), 2: (u1, v1), 3: (u1, v0)}
    at = {}
    for k in range(4):  # vertex k takes uv corner (k + rotation / 90) % 4
        at[uv_of[(k + rotation // 90) % 4]] = verts[k]
    lo_u, hi_u, lo_v, hi_v = min(u0, u1), max(u0, u1), min(v0, v1), max(v0, v1)
    return [tuple(at[(lo_u, lo_v)]), tuple(at[(hi_u, lo_v)]), tuple(at[(hi_u, hi_v)]), tuple(at[(lo_u, hi_v)])]


# a face record's number for its side: twice its axis (x, y, z), one more where it faces down it
SIDES = ("east", "west", "up", "down", "south", "north")
OPPOSITE = {"north": "south", "south": "north", "east": "west", "west": "east", "up": "down", "down": "up"}


# ---- how the model shows as an item -----------------------------------------------------------------------------

# Each place an item is drawn, but on the stand's head: its turn (degrees, x y z as Minecraft applies them), how many
# pixels its whole model fits in, and where its middle goes (pixels). A screen's icon three-quarters on, as the old
# models' were; side on in an item frame.
DISPLAYS = {
    "gui": (GUI_TURN, 15.0, [0, 0, 0]),
    "fixed": ([0, 90, 0], 14.0, [0, 0, 0]),
    "ground": ([0, 0, 0], 8.0, [0, 4, 0]),
    "thirdperson_righthand": ([0, 90, 0], 9.0, [0, 3, 1]),
    "thirdperson_lefthand": ([0, 90, 0], 9.0, [0, 3, 1]),
    "firstperson_righthand": ([0, 90, 0], 10.0, [1, 3, 0]),
    "firstperson_lefthand": ([0, 90, 0], 10.0, [1, 3, 0]),
}


def turn_xyz(deg):
    """Minecraft's display rotation: x, then y, then z, about the item's middle (JOML's rotationXYZ)."""
    x, y, z = (math.radians(a) for a in deg)
    rx = np.array([[1, 0, 0], [0, math.cos(x), -math.sin(x)], [0, math.sin(x), math.cos(x)]])
    ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    rz = np.array([[math.cos(z), -math.sin(z), 0], [math.sin(z), math.cos(z), 0], [0, 0, 1]])
    return rx @ ry @ rz


def fitted(lo, hi, rotation, size, middle):
    """A display that turns the model as asked and fits its box, as seen face on, in size pixels, centred on
    middle: a point p of the model shows at translation + turn * scale * (p - 8)."""
    r = turn_xyz(rotation)
    corners = np.array([[a, b, c] for a in (lo[0], hi[0]) for b in (lo[1], hi[1]) for c in (lo[2], hi[2])], float) - 8
    seen = corners @ r.T
    extent = max(np.ptp(seen[:, 0]), np.ptp(seen[:, 1]))
    scale = min(4.0, size / extent)
    centre = (seen.min(axis=0) + seen.max(axis=0)) / 2 * scale
    translation = [max(-80.0, min(80.0, round(float(m - c), 2))) for m, c in zip(middle, centre)]
    translation[2] = round(float(middle[2]), 2)
    return {"rotation": rotation, "translation": translation, "scale": [round(scale, 4)] * 3}


# ---- the Blockbench model --------------------------------------------------------------------------------------

def euler_zyx(deg):
    x, y, z = (math.radians(a) for a in deg)
    rx = np.array([[1, 0, 0], [0, math.cos(x), -math.sin(x)], [0, math.sin(x), math.cos(x)]])
    ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    rz = np.array([[math.cos(z), -math.sin(z), 0], [math.sin(z), math.cos(z), 0], [0, 0, 1]])
    return rz @ ry @ rx


TILT_M = None


def tilted_uv(uv, size):
    """A face's model uv moved from INSET to TILTED_INSET in from its edges, towards its middle."""
    by = (TILTED_INSET - INSET) * 16 / size
    u0, v0, u1, v1 = uv
    su = 1 if u0 < u1 else -1
    sv = 1 if v0 < v1 else -1
    return [round(u0 + su * by, 6), round(v0 + sv * by, 6), round(u1 - su * by, 6), round(v1 - sv * by, 6)]


def affine(m, t):
    a = np.eye(4)
    a[:3, :3] = m
    a[:3, 3] = t
    return a


def number(v):
    return float(str(v).strip()) if str(v).strip() else 0.0


def sample(keyframes, channel, t, default):
    keys = sorted((k for k in keyframes if k["channel"] == channel), key=lambda k: float(k["time"]))
    if not keys:
        return default
    vals = [(float(k["time"]), np.array([number(k["data_points"][0][a]) for a in "xyz"])) for k in keys]
    if t <= vals[0][0]:
        return vals[0][1]
    for (t0, v0), (t1, v1) in zip(vals, vals[1:]):
        if t <= t1:
            return v0 + (v1 - v0) * ((t - t0) / (t1 - t0) if t1 > t0 else 1.0)
    return vals[-1][1]


def texture_name(texture):
    name = os.path.basename(texture.get("name") or "")
    return name if name.lower().endswith(".png") else name + ".png"


def model_texture(texture, mob):
    """A texture's own pixels: saved inside the .bbmodel (Blockbench's default), else a PNG of its name beside it in
    mobs/models/."""
    name = texture_name(texture)
    source = texture.get("source") or ""
    if source.startswith("data:") and "," in source:
        return Image.open(io.BytesIO(base64.b64decode(source.split(",", 1)[1]))).convert("RGBA")
    path = os.path.join(SOURCES, name)
    if not os.path.exists(path):
        raise ModelError("%s: texture %s isn't saved in the model, and there's no %s beside it in mobs/models/" % (mob["name"], name, name))
    return Image.open(path).convert("RGBA")


def texture_image(texture, mob):
    """A texture's pixels: the PNG the mob swaps it for ("textures", a path from mobs/models/ as "model" is), else the
    model's own (model_texture). A swap is a recolour: it has the model's texture's size (else the build stops), since
    the model's uvs read it as they read that; a different clear area only warns (a recolour may add or take away)."""
    name = texture_name(texture)
    swaps = mob.get("textures", {})
    swap = swaps.get(name, swaps.get(name[:-4]))
    if swap is None:
        return model_texture(texture, mob)
    path = os.path.normpath(os.path.join(SOURCES, swap))
    if not os.path.exists(path):
        raise ModelError("%s: swaps %s for %s, which isn't there (paths are from mobs/models/)" % (mob["name"], name, swap))
    image = Image.open(path).convert("RGBA")
    own = model_texture(texture, mob)
    if image.size != own.size:
        raise ModelError("%s: swaps %s (%d x %d) for %s, which is %d x %d; a swapped texture has its layout and size"
                         % (mob["name"], name, own.width, own.height, swap, image.width, image.height))
    differ = int(np.count_nonzero((np.asarray(image)[..., 3] > 0) != (np.asarray(own)[..., 3] > 0)))
    if differ:
        print("  warning: %s: %s is clear in %d texels where %s isn't, or the other way" % (mob["name"], swap, differ, name))
    return image


def check(d, mob):
    """What in the model the conversion, or an older Minecraft, can't take (errors), and what it plays other than as
    drawn in Blockbench (warnings)."""
    errors, warnings = [], []
    # a swap must name one of the model's textures, or the mob would quietly draw in the model's own colours
    names = {texture_name(t) for t in d.get("textures", [])}
    for swapped in mob.get("textures", {}):
        if swapped not in names and swapped + ".png" not in names:
            errors.append("\"textures\" swaps %s, which the model has no texture called (it has %s)" % (swapped, ", ".join(sorted(names)) or "none"))
    elements = {e["uuid"]: e for e in d.get("elements", [])}
    owner, bones = {}, [0]
    names = {g["uuid"]: g.get("name") or g["uuid"] for g in d.get("groups", [])}

    def walk(nodes, bone):
        for n in nodes:
            uid = n if isinstance(n, str) else n.get("uuid")
            if uid in elements:
                owner[uid] = bone
                continue
            bones[0] += 1
            walk(n.get("children", []) if isinstance(n, dict) else [], names.get(uid, uid))
    walk(d.get("outliner", []), None)

    def cube(e):
        # cubes are often all called "cube": its bone and where it starts say which
        return "cube %s%s at %s" % (e.get("name"), " in bone %s" % owner[e["uuid"]] if owner.get(e["uuid"]) else "",
                                    "/".join("%g" % c for c in e.get("from", [])))
    for e in elements.values():
        turned = [(axis, a) for axis, a in zip("xyz", e.get("rotation", [0, 0, 0])) if abs(a) > 1e-6]
        if len(turned) > 1:
            errors.append("%s is rotated about %s; a cube may turn about one axis only" % (cube(e), " and ".join(t[0] for t in turned)))
        for axis, a in turned:
            if not any(abs(a - ok) < 1e-4 for ok in CUBE_ANGLES):
                errors.append("%s is rotated %g degrees about %s; use -45, -22.5, 22.5 or 45" % (cube(e), a, axis))
        if not owner.get(e["uuid"]):
            errors.append("%s isn't in a bone (group)" % cube(e))
    if bones[0] > 255:
        errors.append("%d bones; at most 255" % bones[0])
    for g in d.get("groups", []):
        if any(abs(a) > 1e-6 for a in g.get("rotation", [0, 0, 0])):
            warnings.append("bone %s has its own rest rotation, which shows only while an animation plays" % g.get("name"))
    animations = {a["name"]: a for a in d.get("animations", [])}
    if len(mob["clips"]) > MAX_CLIPS:
        errors.append("%d clips; at most %d" % (len(mob["clips"]), MAX_CLIPS))
    for clip in mob.get("sounds", []):
        if clip not in mob["clips"]:
            errors.append("a sound for a clip it hasn't got, %s" % clip)
    for clip in mob["clips"]:
        if clip not in animations:
            errors.append("mobs/animated.json plays %s, which the model has no animation called" % clip)
    for a in animations.values():
        if a["name"] not in mob["clips"]:
            continue
        if round(float(a.get("length", 0)) * 20) > MAX_FRAMES - 1:
            errors.append("animation %s is %.2f s long; at most %.2f s" % (a["name"], float(a["length"]), (MAX_FRAMES - 1) / 20))
        clip = mob["clips"][a["name"]]
        end = (clip.get("end") if isinstance(clip, dict) else None) or a.get("loop")
        if end != "loop" and round(float(a.get("length", 0)) * 20) >= 240:
            # a played clip's start is the game time mod 240 ticks: by 240 ticks in it would start again
            errors.append("animation %s is %.2f s long and doesn't loop; at most 11.95 s" % (a["name"], float(a["length"])))
        for an in a.get("animators", {}).values():
            if an.get("type") != "bone":
                if an.get("keyframes"):
                    warnings.append("animation %s has %s keyframes, which are left out" % (a["name"], an.get("type", "effect")))
                continue
            for k in an.get("keyframes", []):
                if k.get("channel") not in ("rotation", "position", "scale"):
                    continue
                where = "animation %s, bone %s, %s at %ss" % (a["name"], an.get("name"), k.get("channel"), k.get("time"))
                values = []
                for point in k.get("data_points", []):
                    for axis in "xyz":
                        v = point.get(axis, 0)
                        try:
                            values.append(number(v))
                        except ValueError:
                            errors.append("%s: %s is %r; keyframes must be plain numbers, not Molang" % (where, axis, v))
                if k.get("interpolation", "linear") != "linear":
                    warnings.append("%s is %s, which plays as linear" % (where, k.get("interpolation")))
    return errors, warnings


def clip_list(mob, animations):
    """The mob's clips in id order: (id, animation, end)."""
    out = []
    for name, c in mob["clips"].items():
        c = c if isinstance(c, dict) else {"id": c}
        assert name in animations, "%s: the model has no animation %s" % (mob["name"], name)
        end = c.get("end", animations[name]["loop"])
        out.append((c["id"], name, END[end]))
    out.sort()
    assert [c[0] for c in out] == list(range(1, len(out) + 1)), "%s: clip ids run from 1 with none missed" % mob["name"]
    return out


def face_texels(src, uv):
    """A face's texels as it draws them: its uv rect's, read left to right and top down whichever way the uv runs, at
    least MIN_FACE each way (a smaller one stretched), the nearest texel where it runs past the texture's edge."""
    u0, v0, u1, v1 = uv
    su, sv, sw, sh = min(u0, u1), min(v0, v1), abs(u1 - u0), abs(v1 - v0)
    w, h = max(MIN_FACE, sw), max(MIN_FACE, sh)
    xs = np.clip(su + np.arange(w) * sw // w, 0, src.shape[1] - 1)
    ys = np.clip(sv + np.arange(h) * sh // h, 0, src.shape[0] - 1)
    return src[ys][:, xs]


def smallest(a):
    """The fewest texels a nearest-neighbour stretch of which is exactly a: one for a flat colour, else each way the
    smallest whole fraction of it that stretches back to it."""
    h, w = a.shape[:2]
    if (a == a[0, 0]).all():
        return a[:1, :1]
    for d in range(1, w):
        if w % d == 0 and (a[:, ::w // d].repeat(w // d, axis=1) == a).all():
            a = a[:, ::w // d]
            break
    for d in range(1, h):
        if h % d == 0 and (a[::h // d].repeat(h // d, axis=0) == a).all():
            a = a[::h // d]
            break
    return a


def turned(a, turn):
    """a turned turn // 2 quarter turns (numpy's rot90), then mirrored left to right if turn is odd."""
    a = np.rot90(a, turn // 2)
    return a[:, ::-1] if turn % 2 else a


def turned_point(x, y, w, h, turn):
    """Where a point (x across, y down, in texels) of a w x h block lands in turned(block, turn)."""
    for _ in range(turn // 2):
        # numpy's rot90: new[i, j] = old[j, w - 1 - i]
        x, y, w, h = y, w - x, h, w
    if turn % 2:
        x = w - x
    return x, y


def canonical(a):
    """One key for a block of texels and its 7 flips and quarter turns, and the turn of a that the key is."""
    best = None
    for turn in range(8):
        t = turned(a, turn)
        key = (t.shape, t.tobytes())
        if best is None or key < best[0]:
            best = (key, turn)
    return best


def skyline(rects, width, height):
    """Rects (w, h) packed on a skyline in a width x height area, tallest then widest first, each where its top ends
    lowest, then wastes least under it, then furthest left: their places (x, y), or None if they don't fit."""
    if height <= 0 or sum(w * h for w, h in rects) > width * height:
        return None
    sky = [[0, 0, width]]  # x, y, width
    place = {}
    for i in sorted(range(len(rects)), key=lambda i: (-rects[i][1], -rects[i][0], i)):
        w, h = rects[i]
        best = None
        for s in range(len(sky)):
            x = sky[s][0]
            if x + w > width:
                break
            y, waste, left, j = 0, 0, w, s
            while left > 0:
                y = max(y, sky[j][1])
                left -= sky[j][2]
                j += 1
            if y + h > height:
                continue
            left, j = w, s
            while left > 0:
                take = min(left, sky[j][2])
                waste += (y - sky[j][1]) * take
                left -= take
                j += 1
            key = (y + h, waste, x)
            if best is None or key < best[0]:
                best = (key, x, y)
        if best is None:
            return None
        _, x, y = best
        place[i] = (x, y)
        out = []
        for sx, sy, sw in sky:
            if sx + sw <= x or sx >= x + w:
                out.append([sx, sy, sw])
                continue
            if sx < x:
                out.append([sx, sy, x - sx])
            if sx + sw > x + w:
                out.append([x + w, sy, sx + sw - x - w])
        out.append([x, y + h, w])
        out.sort()
        sky = []
        for seg in out:
            if sky and sky[-1][1] == seg[1] and sky[-1][0] + sky[-1][2] == seg[0]:
                sky[-1][2] += seg[2]
            else:
                sky.append(seg)
    return place


def shelf(rects, width, height):
    """Rects (w, h) in rows edge to edge, tallest first: their places (x, y), or None if they don't fit."""
    place, x, y, row = {}, 0, 0, 0
    for i in sorted(range(len(rects)), key=lambda i: (-rects[i][1], i)):
        w, h = rects[i]
        if x + w > width:
            x, y, row = 0, y + row, 0
        place[i] = (x, y)
        x += w
        row = max(row, h)
    return place if height > 0 and y + row <= height else None


def is_hitbox(node):
    return str(node.get("name", "")).strip().lower() == HITBOX


def load_model(path):
    """A model, its hitbox (see HITBOX) taken out of it: the cubes under d[HITBOX_KEY], gone from its elements, groups
    and outliner, so nothing else here (or in bedrock_entities.py) draws, fits, centres or animates them."""
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    groups = {g["uuid"]: g for g in d.get("groups", [])}
    elements = {e["uuid"]: e for e in d.get("elements", [])}
    taken = {u for u, e in elements.items() if is_hitbox(e)}
    gone_groups = set()

    def prune(nodes, inside):
        kept = []
        for n in nodes:
            uid = n if isinstance(n, str) else n.get("uuid")
            if uid in elements:
                if inside:
                    taken.add(uid)
                if uid not in taken:
                    kept.append(n)
                continue
            g = groups.get(uid, n if isinstance(n, dict) else {})
            box = inside or is_hitbox(g)
            children = prune(n.get("children", []) if isinstance(n, dict) else [], box)
            if box:
                gone_groups.add(uid)
                continue
            if isinstance(n, dict):
                n = dict(n, children=children)
            kept.append(n)
        return kept
    d["outliner"] = prune(d.get("outliner", []), False)
    if "groups" in d:
        d["groups"] = [g for g in d["groups"] if g["uuid"] not in gone_groups]
    d[HITBOX_KEY] = [elements[u] for u in elements if u in taken]
    d["elements"] = [e for e in d.get("elements", []) if e["uuid"] not in taken]
    return d


def placement(d, mob):
    """Where the model's cubes go in Java's units: its bounds (lo, hi), whether it is a prop, a prop's reach, the
    fit (f units a model unit, then shift) and the centring every frame is moved by (a 4 x 4)."""
    groups = {g["uuid"]: g for g in d["groups"]}
    elements = {e["uuid"]: e for e in d["elements"]}
    bones, parent, owner = [], {}, {}

    def walk(nodes, up):
        for n in nodes:
            uid = n if isinstance(n, str) else n["uuid"]
            if uid in elements:
                owner[uid] = up
                continue
            parent[uid] = up
            bones.append(uid)
            walk(n.get("children", []) if isinstance(n, dict) else [], uid)
    walk(d["outliner"], None)
    # the cubes fitted into Java's -16 to 32, ground (y 0) kept level: a mob's middle over the stand, as big as it
    # fits; a prop's ("origin": true) own origin over the stand, which its display grows back to a block a 16 units
    lo = np.min([e["from"] for e in d["elements"]] + [e["to"] for e in d["elements"]], axis=0)
    hi = np.max([e["from"] for e in d["elements"]] + [e["to"] for e in d["elements"]], axis=0)
    anchored = bool(mob.get("origin", False))
    reach = None
    if anchored:
        reach = max(abs(float(v)) for v in (lo[0], hi[0], lo[2], hi[2]))
        f = min(24.0 / max(reach, 1e-6), 47.0 / float(hi[1] - lo[1]))
        shift = np.array([8.0, -15.5 - f * lo[1], 8.0])
    else:
        f = 47.0 / float(max(hi - lo))
        shift = np.array([8 - f * (lo[0] + hi[0]) / 2, -15.5 - f * lo[1], 8 - f * (lo[2] + hi[2]) / 2])
    # Every frame plays the bones' own rest rotations too, so the model as drawn can stand elsewhere than its cubes
    # (a scorpion's root bone turns it round near its tail, which then stood over the stand). Each frame is moved
    # across by the same amount, so the middle of the model at rest, as drawn, is over the stand; its height stays.
    centring = np.eye(4)
    if not anchored:
        rest = {}
        for uid in bones:
            g = groups[uid]
            pivot = np.array(g.get("origin", [0, 0, 0]), float)
            local = affine(np.eye(3), pivot) @ affine(euler_zyx(g.get("rotation", [0, 0, 0])), np.zeros(3)) @ affine(np.eye(3), -pivot)
            rest[uid] = (rest[parent[uid]] @ local) if parent[uid] else local
        posed = []
        for uid, e in elements.items():
            o = np.array(e.get("origin", [0, 0, 0]), float)
            r = e.get("rotation", [0, 0, 0])
            turn = euler_zyx(r) if any(abs(a) > 1e-6 for a in r) else np.eye(3)
            for x in (e["from"][0], e["to"][0]):
                for y in (e["from"][1], e["to"][1]):
                    for z in (e["from"][2], e["to"][2]):
                        p = turn @ (np.array([x, y, z], float) - o) + o
                        posed.append(f * (rest[owner[uid]] @ np.append(p, 1.0))[:3] + shift)
        plo, phi = np.min(posed, axis=0), np.max(posed, axis=0)
        centring = affine(np.eye(3), np.array([8 - (plo[0] + phi[0]) / 2, 0.0, 8 - (plo[2] + phi[2]) / 2]))
        if "centre" in mob:
            # the model's own point (x and z, in its units) to stand over the stand and turn about, where its middle
            # isn't its body's (a mob holding a long weapon out in front: Bryophyta's club)
            cx, cz = (float(v) for v in mob["centre"])
            centring = affine(np.eye(3), np.array([8 - (f * cx + shift[0]), 0.0, 8 - (f * cz + shift[2])]))
    return lo, hi, anchored, reach, f, shift, centring


def _hitbox_frame(f, shift, centring, scale):
    # a model point p is drawn at Java f * p + shift, moved across by the centring; the stand's feet are at Java
    # (8, ground, 8), ground being model y 0 (shift's y); a Java unit is HEAD_ITEM * scale blocks
    origin = np.array([8.0 - centring[0, 3], shift[1], 8.0 - centring[2, 3]])
    return origin, HEAD_ITEM * scale


def dropped(box, drop):
    """A hitbox (blocks about the stand's feet) moved down by the mob's drop, as its model is drawn; its bottom kept out
    of the ground where the box was on or above it (a sunk model is still clicked from the ground up)."""
    if not drop:
        return box
    bottom = box[1] - drop
    if bottom < 0 <= box[1]:
        bottom = 0.0
    return [box[0], round(bottom, 2) + 0.0, box[2], box[3], round(box[4] - drop, 2) + 0.0, box[5]]


def about_stand(box, mob):
    """A hitbox as big, its middle over the stand, for a mob given a "centre" (placement()), whose box is more than its
    body (a club held out in front); one with "hitbox_on_model" keeps it where its model is, a body all to one side of
    the stand (none today: every mob stands on its middle). The plugin turns either with the mob."""
    if "centre" not in mob or mob.get("hitbox_on_model"):
        return box
    hx, hz = (box[3] - box[0]) / 2, (box[5] - box[2]) / 2
    return [round(-hx, 2) + 0.0, box[1], round(-hz, 2) + 0.0, round(hx, 2) + 0.0, box[4], round(hz, 2) + 0.0]


def cube_hitbox(cubes, f, shift, centring, scale, drop=0.0):
    """The hitbox (blocks about the stand's feet, to 0.01) of a model's hitbox cubes: the box around them as they are
    in the model (a cube's own rotation is ignored), placed where the model is drawn: drop lowers it with the model
    (Java's; Bedrock draws no drop and gives none)."""
    lo = np.min([c["from"] for c in cubes] + [c["to"] for c in cubes], axis=0)
    hi = np.max([c["from"] for c in cubes] + [c["to"] for c in cubes], axis=0)
    origin, block = _hitbox_frame(f, shift, centring, scale)
    a = (f * np.array(lo, float) + shift - origin) * block
    b = (f * np.array(hi, float) + shift - origin) * block
    return dropped([round(float(v), 2) + 0.0 for v in (*a, *b)], drop)


def hitbox_cube(box, f, shift, centring, scale):
    """cube_hitbox the other way (with no drop): a hitbox in blocks as a cube's from and to, in the model's units."""
    origin, block = _hitbox_frame(f, shift, centring, scale)
    a = (np.array(box[:3], float) / block + origin - shift) / f
    b = (np.array(box[3:], float) / block + origin - shift) / f
    return [float(v) for v in a], [float(v) for v in b]


def build(mob, write=True):
    """The mob's texture and model, and what the plugin needs of it (for run/mobs.json). With write False, nothing is
    written and the result carries the model's placement too (add_hitboxes.py)."""
    name = mob["name"]
    path = os.path.join(SOURCES, mob["model"])
    if not os.path.exists(path):
        raise ModelError("%s: no %s in mobs/models/" % (name, mob["model"]))
    d = load_model(path)
    errors, warnings = check(d, mob)
    for w in warnings:
        print("  warning: %s: %s" % (name, w))
    if errors:
        raise ModelError("\n".join("%s: %s" % (name, e) for e in errors))
    groups = {g["uuid"]: g for g in d["groups"]}
    elements = {e["uuid"]: e for e in d["elements"]}
    animations = {a["name"]: a for a in d["animations"]}
    boxes = d.pop(HITBOX_KEY)
    clips = clip_list(mob, animations)
    bones, parent, owner = [], {}, {}

    def walk(nodes, up):
        for n in nodes:
            uid = n if isinstance(n, str) else n["uuid"]
            if uid in elements:
                owner[uid] = up
                continue
            parent[uid] = up
            bones.append(uid)
            walk(n.get("children", []) if isinstance(n, dict) else [], uid)
    walk(d["outliner"], None)
    assert all(owner.get(u) is not None for u in elements), "%s: a cube outside every bone" % name
    assert len(bones) < 256
    index = {u: i for i, u in enumerate(bones)}

    lo, hi, anchored, reach, f, shift, centring = placement(d, mob)
    A = affine(np.eye(3) * f, shift)
    A_inv = np.linalg.inv(A)

    def java(p):
        return f * np.array(p, float) + shift

    # the textures the faces read, loaded as a face first needs each: its pixels, and its pixels per uv unit
    images = {}

    def texture_of(ref):
        if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
            index = int(ref)
        else:
            index = next((i for i, t in enumerate(d["textures"]) if ref in (t.get("uuid"), t.get("id"))), None)
        if index is None or not 0 <= index < len(d["textures"]):
            raise ModelError("%s: a face reads a texture the model hasn't got" % name)
        if index not in images:
            texture = d["textures"][index]
            image = texture_image(texture, mob)
            images[index] = (image, image.width / texture.get("uv_width", image.width))
        return images[index]

    normals = {"north": (0, 0, -1), "south": (0, 0, 1), "east": (1, 0, 0), "west": (-1, 0, 0), "up": (0, 1, 0), "down": (0, -1, 0)}
    turns = {}
    for uid, e in elements.items():
        r = e.get("rotation", [0, 0, 0])
        turns[uid] = euler_zyx(r) if any(abs(a) > 1e-6 for a in r) else np.eye(3)

    def inside(p, other):
        e = elements[other]
        o = np.array(e["origin"], float)
        q = turns[other].T @ (p - o) + o
        return all(min(e["from"][i], e["to"][i]) - 1e-4 <= q[i] <= max(e["from"][i], e["to"][i]) + 1e-4 for i in range(3))

    def face_uv(fd):
        """A face's texture and its uv rect in that texture's pixels."""
        src, per = texture_of(fd["texture"])
        uv = [c * per for c in fd["uv"]]
        u0, v0, u1, v1 = (round(c) for c in uv)
        # a face whose uv is a point, or under a texel of a small texture (a solid colour), draws the texel its uv is
        # in, as Blockbench does: at least one texel each way, inside the texture. The texel is the one its middle falls
        # in, not the nearest edge's: a uv from 67.61 to 67.9 is in texel 67, and read as 68 (clear) it left the
        # abyssal guardian without its shins
        if u0 == u1:
            u0 = max(0, min(math.floor((uv[0] + uv[2]) / 2 + UV_NOISE), src.width - 1))
            u1 = u0 + 1
        if v0 == v1:
            v0 = max(0, min(math.floor((uv[1] + uv[3]) / 2 + UV_NOISE), src.height - 1))
            v1 = v0 + 1
        return src, (u0, v0, u1, v1)

    # Whether a cube is see-through: a texel of a face it draws not opaque (alpha below 255). It hides nothing inside
    # it: the ankou's skeleton inside its translucent robe, culled as hidden, left the animated ankou an empty red
    # ghost where its static model shows the bones through; and a cut-out plane (a screaming banshee's trailing cloth,
    # a box with only its two zigzag sides drawn) shows what is inside its box through its clear texels, the strips
    # that close the cloth's edges, which were culled as hidden and left holes along the bottom of the robe.
    see_through = {}

    def is_see_through(uid):
        if uid not in see_through:
            see_through[uid] = False
            for fd in elements[uid]["faces"].values():
                if fd.get("texture") is None or not fd.get("uv"):
                    continue
                src, uv = face_uv(fd)
                alpha = face_texels(np.asarray(src, dtype=np.uint8), uv)[..., 3]
                if np.any(alpha < 255):
                    see_through[uid] = True
                    break
        return see_through[uid]

    def hidden(uid, face, inward=False):
        e = elements[uid]
        others = [u for u in elements if u != uid and owner[u] == owner[uid] and not is_see_through(u)]
        if not others:
            return False
        o = np.array(e["origin"], float)
        corners = [turns[uid] @ (np.array(c, float) - o) + o for c in face_corners(face, e["from"], e["to"])]
        out = turns[uid] @ np.array(normals[face], float) * (-0.02 if inward else 0.02)
        for a in np.linspace(0.02, 0.98, 7):
            for b in np.linspace(0.02, 0.98, 7):
                p = (corners[0] * (1 - a) + corners[3] * a) * (1 - b) + (corners[1] * (1 - a) + corners[2] * a) * b + out
                if not any(inside(p, other) for other in others):
                    return False
        return True

    faces, culled = [], 0
    for uid, e in elements.items():
        for face, fd in e["faces"].items():
            if fd.get("texture") is None or not fd.get("uv"):
                continue
            src, uv = face_uv(fd)
            if hidden(uid, face):
                culled += 1
                continue
            faces.append((uid, face, fd, uv, src, False))
        # A cube with a face left out, where no other cube of its bone covers the gap, is open, and Blockbench draws
        # faces from both sides: through the gap its other faces show from inside (a dragon's mouth as it opens).
        # Minecraft draws a face from its front only, so each of an open cube's faces also gets a copy facing in, on
        # the same plane with the same texels. (Most left-out faces are against another cube: those stay as they are.)
        if any((fd.get("texture") is None or not fd.get("uv")) and not hidden(uid, face) for face, fd in e["faces"].items()):
            for (fuid, face, fd, uv, src, _) in [f for f in faces if f[0] == uid and not f[5]]:
                if hidden(uid, face, inward=True):
                    culled += 1
                    continue
                faces.append((uid, face, fd, uv, src, True))

    # each face's texels as it draws them (at least 4 x 4: a smaller face's stretched to it); each set of those once,
    # at its smallest; each face's 4 x 4 id block; packed in the smallest sprite that leaves room for the records
    lengths = {}
    for _, anim, end in clips:
        lengths[anim] = max(1, round(float(animations[anim]["length"]) * 20)) + (0 if end == LOOP else 1)
    records = Sprite.records_needed(len(faces), sum(lengths.values()), len(bones), len(clips))
    arrays, stored = {}, {}
    drawn, shared, uses = [], [], []
    for _, _, _, uv, src, _ in faces:
        if id(src) not in arrays:
            arrays[id(src)] = np.asarray(src, dtype=np.uint8)
        a = face_texels(arrays[id(src)], uv)
        drawn.append(a)
        small = smallest(a)
        key, turn = canonical(small)
        if key not in stored:
            stored[key] = len(shared)
            shared.append(np.ascontiguousarray(turned(small, turn)))
        uses.append((stored[key], turn, small.shape[1], small.shape[0]))
    rects = [(MIN_FACE, MIN_FACE)] * len(faces) + [(c.shape[1], c.shape[0]) for c in shared]
    for size in SIZES:
        rows = size - 1 - -(-records // size)
        # a skyline, else rows of the tallest first (which some sets of big, even faces fill better)
        place = skyline(rects, size, rows) or shelf(rects, size, rows)
        if place is not None:
            break
    else:
        raise ModelError("%s: its %d faces' pixels and %d animation frames don't fit 1024 x 1024; use fewer or lower-resolution"
                         " faces, or shorter animations" % (name, len(faces), sum(lengths.values())))
    sprite = Sprite(size, len(bones))

    by_element = {}
    geometry = {}
    pixels = np.zeros((size, size, 4), np.uint8)
    for j, c in enumerate(shared):
        x, y = place[len(faces) + j]
        pixels[y:y + c.shape[0], x:x + c.shape[1]] = c
    for i, a in enumerate(drawn):
        # the id block: the face at 4 x 4, what a client without the stitch draws
        x, y = place[i]
        h, w = a.shape[:2]
        block = a[(np.arange(MIN_FACE) * h) // MIN_FACE][:, (np.arange(MIN_FACE) * w) // MIN_FACE].copy()
        alpha = a[..., 3].astype(np.int64)
        if alpha.any():
            # its clear texels in the face's mean colour (by alpha), not the black they mostly are, should they show
            mean = (a[..., :3].astype(np.int64) * alpha[..., None]).sum(axis=(0, 1)) / alpha.sum()
            block[block[..., 3] == 0, :3] = np.round(mean).astype(np.uint8)
        if not alpha.any():
            # a face with nothing to draw: alpha 1, under the 0.1 every version's item shader cuts at, so a client
            # without the stitch draws nothing of it either (as the stitch, its texels being all clear)
            block[..., 3] = 1
        elif np.any((alpha > 0) & (alpha < 255)):
            # a part-clear face's id block is part-clear too, so 26.1+ draws the face as see-through (see the top)
            block[..., 3] = np.clip(block[..., 3], 1, 254)
        pixels[y:y + MIN_FACE, x:x + MIN_FACE] = block
    sprite.img = Image.fromarray(pixels, "RGBA")
    sprite.bottom = max(place[i][1] + rects[i][1] for i in range(len(rects)))
    for i, (uid, face, fd, (u0, v0, u1, v1), src, inward) in enumerate(faces):
        e = elements[uid]
        px, py = place[i]
        w, h = MIN_FACE, MIN_FACE
        # where the face's texels are at each corner of its id block, an eighth of its own texel in as the model's uv
        # is, so each fragment reads the texel it read from the face's own copy before
        dh, dw = drawn[i].shape[:2]
        j, turn, sw, sh = uses[i]
        cx, cy = place[len(faces) + j]
        content = []
        for X, Y in ((INSET, INSET), (dw - INSET, INSET), (dw - INSET, dh - INSET), (INSET, dh - INSET)):
            tx, ty = turned_point(X * sw / dw, Y * sh / dh, sw, sh, turn)
            content.append((cx + tx, cy + ty))
        # the same corners of the copy, flipped as the face was
        nu0, nu1 = (px, px + w) if u0 < u1 else (px + w, px)
        nv0, nv1 = (py, py + h) if v0 < v1 else (py + h, py)
        rotation = int(fd.get("rotation", 0)) % 360
        turn = None
        r = e.get("rotation", [0, 0, 0])
        if any(abs(a) > 1e-6 for a in r):
            origin = java(e["origin"])
            m = euler_zyx(r)
            turn = lambda p, m=m, o=origin: m @ (p - o) + o
        lo_j, hi_j = java(e["from"]), java(e["to"])
        corners = rect_corners(face, lo_j, hi_j, (nu0, nv0, nu1, nv1), rotation, turn)
        outward = (euler_zyx(r) if any(abs(a) > 1e-6 for a in r) else np.eye(3)) @ np.array(normals[face], float)
        side = face
        if inward:
            # a flat element on the face's plane, facing the other way, its uv laid so each texel stays where it was
            axis = {"east": 0, "west": 0, "up": 1, "down": 1, "south": 2, "north": 2}[face]
            plane = (hi_j if face in ("east", "up", "south") else lo_j)[axis]
            lo_j, hi_j = lo_j.copy(), hi_j.copy()
            lo_j[axis] = hi_j[axis] = plane
            side = OPPOSITE[face]
            want = [np.array(v) for v in corners]
            for (a0, b0, a1, b1) in ((nu0, nv0, nu1, nv1), (nu1, nv0, nu0, nv1), (nu0, nv1, nu1, nv0), (nu1, nv1, nu0, nv0)):
                hit = next((rot for rot in (0, 90, 180, 270)
                            if all(np.allclose(np.array(x), y, atol=1e-6) for x, y in zip(rect_corners(side, lo_j, hi_j, (a0, b0, a1, b1), rot, turn), want))), None)
                if hit is not None:
                    nu0, nv0, nu1, nv1, rotation = a0, b0, a1, b1, hit
                    break
            else:
                raise ModelError("%s: no uv lays a face's inside copy on it" % name)
            outward = -outward
        middle = (lo_j + hi_j) / 2
        tilted = rect_corners(side, lo_j, hi_j, (nu0, nv0, nu1, nv1), rotation, lambda p, o=middle: TILT_M @ (p - o) + o)
        c = [np.array(v) for v in corners]
        flip = float(np.cross(c[1] - c[0], c[3] - c[0]) @ outward) < 0
        sprite.face(index[owner[uid]], (px, py, px + w, py + h), corners, tilted, flip, side, content)
        s = 16 / size
        # each edge an eighth of a texel in, towards the face's middle: the mob's mark (INSET)
        iu0, iu1 = (nu0 + INSET, nu1 - INSET) if nu0 < nu1 else (nu0 - INSET, nu1 + INSET)
        iv0, iv1 = (nv0 + INSET, nv1 - INSET) if nv0 < nv1 else (nv0 - INSET, nv1 + INSET)
        out = {"uv": [round(c * s, 6) for c in (iu0, iv0, iu1, iv1)], "texture": "#skin", "tintindex": 0}
        if rotation:
            out["rotation"] = rotation
        key = (uid, face) if inward else uid
        geometry[key] = (uid, lo_j, hi_j)
        by_element.setdefault(key, {})[side] = out
    model_elements = []
    for key, fs in by_element.items():
        uid, lo_j, hi_j = geometry[key]
        e = elements[uid]
        el = {"from": [round(float(v), 4) for v in lo_j], "to": [round(float(v), 4) for v in hi_j], "faces": fs}
        r = e.get("rotation", [0, 0, 0])
        nz = [(a, v) for a, v in zip("xyz", r) if abs(v) > 1e-6]
        if nz:
            assert len(nz) == 1, "%s: a cube turned about two axes, which Java models can't" % name
            el["rotation"] = {"angle": nz[0][1], "axis": nz[0][0], "origin": [round(v, 4) for v in java(e["origin"])]}
        model_elements.append(el)

    # the clips, a frame a tick
    played_frames = {}
    for cid, anim, end in clips:
        a = animations[anim]
        animators = {an.get("name"): an.get("keyframes", []) for an in a.get("animators", {}).values() if an.get("type") == "bone"}
        length = float(a["length"])
        frames = []
        for fi in range(lengths[anim]):
            t = min(fi / 20.0, length)
            world = {}
            for uid in bones:
                g = groups[uid]
                keys = animators.get(g["name"], [])
                rot = np.array(g.get("rotation", [0, 0, 0]), float) + sample(keys, "rotation", t, np.zeros(3))
                pos = sample(keys, "position", t, np.zeros(3))
                scl = sample(keys, "scale", t, np.ones(3))
                pivot = np.array(g["origin"], float)
                local = affine(np.eye(3), pivot + pos) @ affine(euler_zyx(rot) @ np.diag(scl), np.zeros(3)) @ affine(np.eye(3), -pivot)
                world[uid] = (world[parent[uid]] @ local) if parent[uid] else local
            frames.append([((centring @ A @ world[uid] @ A_inv)[:3, :3], (centring @ A @ world[uid] @ A_inv)[:3, 3]) for uid in bones])
            # a keyframe's offset is kept to within 64 Java units of where the bone rests (the sprite's encoding)
            for uid, (_, offset) in zip(bones, frames[-1]):
                if np.max(np.abs(offset)) >= 63.9:
                    raise ModelError("%s: animation %s at %.2f s takes bone %s %.0f units from where it rests; at most %.0f here"
                                     % (name, anim, t, groups[uid]["name"], np.max(np.abs(offset)) / f, 63.9 / f))
        assert sprite.clip(frames, end) == cid
        played_frames[anim] = frames

    tilted_elements = []
    for el, key in zip(model_elements, by_element):
        _, lo_j, hi_j = geometry[key]
        middle = (lo_j + hi_j) / 2
        t = dict(el)
        t["rotation"] = {"origin": [round(float(v), 4) for v in middle], "x": TILT[0], "y": TILT[1], "z": TILT[2]}
        t["faces"] = {side: dict(f, uv=tilted_uv(f["uv"], size)) for side, f in el["faces"].items()}
        tilted_elements.append(t)
    box_lo = np.min([e["from"] for e in model_elements] + [e["to"] for e in model_elements], axis=0)
    box_hi = np.max([e["from"] for e in model_elements] + [e["to"] for e in model_elements], axis=0)
    ground = float(java([0, 0, 0])[1])
    if anchored:
        # sixteen of the model's units a block: f Java units each, HEAD_ITEM blocks a Java unit at display scale 1
        assert "scale" not in mob, "%s: a prop (origin) is drawn a block a 16 units; it takes no scale" % name
        scale = 1.0 / (f * HEAD_ITEM * 16)
        if scale > 4:
            raise ModelError("%s: reaches %.1f units from its origin and stands %.1f tall; a prop reaches at most %.0f and stands at most %.0f"
                             % (name, reach, float(hi[1] - lo[1]), 24 * 4 * HEAD_ITEM * 16, 47 * 4 * HEAD_ITEM * 16))
        scale = round(scale, 4)
    else:
        scale = float(mob.get("scale", 1))
    assert 0 < scale <= 4, "%s: a display scale is at most 4" % name
    # how far below the stand's feet the model's origin (y 0) is drawn, in blocks: 0 stands a model whose feet are at
    # its origin on the ground; more sinks it, less (negative) raises it, as for a mob that hovers as its static model
    # did; a translation unit on the head is HEAD_ITEM blocks
    drop = float(mob.get("drop", 0))
    sprite.display_scale = scale
    # A screen shows a mob playing its idle (else its walking), as the bestiary and the pets menu dye it, never its
    # cubes as built: those stand without the bones' own rest rotations, elsewhere than the mob as drawn (the scorpions
    # by their tails, a rat beside its middle). Its icon is fitted to the box that clip's frames sweep, so it stays
    # whole and in the middle of the slot as it plays. A prop's clips are emotes it is never shown playing in a screen.
    icon_box = (box_lo, box_hi)
    icon_clip = next((a for a in ("idle", "walking") if a in played_frames), None)
    if icon_clip and not anchored:
        swept = [m @ np.array(c, float) + t for frame in played_frames[icon_clip]
                 for bone, _, corners, _, _, _, _ in sprite.faces for m, t in [frame[bone]] for c in corners]
        icon_box = (np.min(swept, axis=0), np.max(swept, axis=0))
    gui = fitted(*icon_box, *DISPLAYS["gui"])
    sprite.gui_display = (gui["scale"][0], gui["translation"][0], gui["translation"][1])
    image = sprite.write()
    if write:
        os.makedirs(TEXTURES, exist_ok=True)
        image.save(os.path.join(TEXTURES, name + ".png"))
    model = {"textures": {"skin": "ms:item/mobs/" + name, "particle": "ms:item/mobs/" + name},
             "elements": model_elements,
             # on the stand's head, facing its front (the model faces +z), feet on the ground; anywhere else fitted, a
             # screen's icon to the model as its idle plays it
             "display": dict({place: gui if place == "gui" else fitted(box_lo, box_hi, *d) for place, d in DISPLAYS.items()},
                             head={"rotation": [0, 180, 0], "translation": [0, round(GROUND - scale * (ground - 8) - drop / HEAD_ITEM, 2), 0],
                                   "scale": [scale] * 3})}
    if write:
        os.makedirs(MODELS, exist_ok=True)
        with open(os.path.join(MODELS, name + ".json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(model, fh, separators=(",", ":"))
        os.makedirs(TILTED, exist_ok=True)
        with open(os.path.join(TILTED, name + ".json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(dict(model, elements=tilted_elements), fh, separators=(",", ":"))
        if icon_clip and not anchored:
            # its own model and one face of the clock, a speck in its middle the screen never shows (the clock is clear)
            clock = {"from": [8, 8, 8], "to": [8.01, 8.01, 8.01],
                     "faces": {"north": {"uv": [0, 0, 16, 16], "texture": "#clock"}}}
            screen = dict(model, textures=dict(model["textures"], clock="ms:item/mobs/" + SCREEN_CLOCK),
                          elements=model_elements + [clock])
            os.makedirs(SCREEN_MODELS, exist_ok=True)
            with open(os.path.join(SCREEN_MODELS, name + ".json"), "w", encoding="utf-8", newline="\n") as fh:
                json.dump(screen, fh, separators=(",", ":"))
    # a hitbox about the stand's feet, in blocks, which the plugin turns with the mob: the model's hitbox cube (see
    # HITBOX), else one fitted to it: the model's height, and most of its width and length at rest (players click its
    # body more than the tips of its wings and tail)
    block = HEAD_ITEM * scale
    half_x = 0.4 * (box_hi[0] - box_lo[0]) * block
    half_z = 0.4 * (box_hi[2] - box_lo[2]) * block
    height = (box_hi[1] - ground) * block
    fitted_box = [float(v) for v in (-half_x, 0, -half_z, half_x, height, half_z)]
    # both where the model is drawn, so lowered or raised with it by its drop (the name above it stands at the top)
    if boxes:
        hitbox = about_stand(cube_hitbox(boxes, f, shift, centring, scale, drop), mob)
    else:
        hitbox = dropped([round(v, 2) for v in fitted_box], drop)
    print("%s (%d): %d bones, %d faces (%d inside their own bone left out), %d x %d sprite, hitbox %s%s"
          % (name, mob["custom_model_data"], len(bones), len(faces), culled, size, size, hitbox, " (its cube)" if boxes else ""))
    played = {}
    for cid, anim, end in clips:
        # how long it plays: a loop's frames, any other's last frame
        played[anim] = {"clip": cid, "ticks": lengths[anim] - (0 if end == LOOP else 1)}
        print("  clip %2d %-14s %3d ticks, %s" % (cid, anim, played[anim]["ticks"], {v: k for k, v in END.items()}[end]))
    out = {"custom_model_data": mob["custom_model_data"], "clips": played, "hitbox": hitbox}
    if boxes:
        # the plugin can tell a hitbox the modeller drew from a fitted one
        out["hitbox_modelled"] = True
    for size in ("walk_side", "front"):
        # the plugin's sizes for it other than the hitbox's own (mobs/animated.json's "_sizes")
        if size in mob:
            out[size] = mob[size]
    if mob.get("sounds"):
        # the plugin plays the mob type's own mob:<type id>.<clip> event for these (assets/mob/sounds.json)
        out["sounds"] = mob["sounds"]
    if not write:
        # for add_hitboxes.py: what turns a box in blocks into the model's units and back
        out["placement"] = {"f": f, "shift": shift, "centring": centring, "scale": scale, "fitted": fitted_box, "anchored": anchored}
    return out


def start_worker():
    """Readies one of main()'s processes."""
    global TILT_M
    TILT_M = euler_zyx(TILT)
    if "GENERATED_READS" in os.environ:
        # a build whose files are watched (generated.py), whichever process reads them
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import generated
        generated.watch()


def build_one(mob):
    """(its name, what build gives or None, its ModelError's message or None, what it printed)"""
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        try:
            built, error = build(mob), None
        except ModelError as e:
            built, error = None, str(e)
    return mob["name"], built, error, said.getvalue()


def main():
    published, failed = {}, []
    # the screen models' clock: two clear frames, a tick each (SCREEN_MODELS)
    os.makedirs(TEXTURES, exist_ok=True)
    Image.new("RGBA", (4, 8), (0, 0, 0, 0)).save(os.path.join(TEXTURES, SCREEN_CLOCK + ".png"))
    with open(os.path.join(TEXTURES, SCREEN_CLOCK + ".png.mcmeta"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"animation": {"frametime": 1}}, fh)
    # a mob a process, as many at once as there are cores (eight at most); what each prints comes in the mobs' own order
    with ProcessPoolExecutor(min(8, os.cpu_count() or 1), mp_context=get_context("spawn"), initializer=start_worker) as pool:
        for name, built, error, said in pool.map(build_one, definitions()):
            print(said, end="")
            if error is None:
                published[name] = built
            else:
                failed.append(error)
    if failed:
        raise SystemExit("These models can't be built:\n  " + "\n  ".join("\n".join(failed).split("\n")))
    os.makedirs(os.path.dirname(PUBLISHED), exist_ok=True)
    with open(PUBLISHED, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(published, fh, indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
