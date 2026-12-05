"""GUI overlay pictures cropped to the texels they draw, each face moved so every texel lands where it did.

Menus show full-screen pictures as items: the Tower of Life machines (bone 114-204), the Grand Exchange boxes and
bars (stone_hoe), the bank's divider and info picture and the Animal Magnetism research notes (wooden_shovel). Each
is a flat element far bigger than a slot, its texture the whole picture's canvas, and most of that canvas is
clear: a pipe piece draws 1-4% of its 576x384. Minecraft stitches every item texture into one atlas, clear
texels and all, so these pictures took 17 of the atlas's megapixels.

So each texture under TARGETS is cut down to what its faces draw (the drawn texels, one clear texel round them),
padded out to its own 16-texel grid (whole 16s keep the atlas's mipmaps), and every face drawing it gets an
element of its own over just that part, its UVs the same texels: on screen nothing moves, in any slot. A face
drawing nothing keeps only its size (below). A texture is left alone if anything but a north or south face of an
unturned element draws it (or an animated one, or a model in an overlay folder, or a file outside models names it).

Size: from 1.21.6 an item drawn bigger than its slot is drawn into a texture of its own the size of its faces' extent
(GuiItemRenderState.calculateOversizedItemBounds, from the baked quads' corners) and copied to the screen, so a face
smaller than the one it replaces would move the picture by a pixel. Each cut element is followed by a copy of it at
its old size whose face samples one clear texel of the cut picture: the same extent, and clear where it was clear.

UV shrink: up to 1.21.10 (pack format 74) Minecraft pulls each face's UVs towards their middle by 4 / the atlas's
size (FaceBakery, TextureAtlasSprite.uvShrinkRatio; 1.21.11 dropped it). A cropped face's middle is elsewhere in
the picture, so the base folder's models carry the shift that puts every sample where it was, for an atlas
ATLAS texels on its longer side, and OVERLAY (pack format 75 on, listed by build_shaders.py) the same models
without it.

    python .github/scripts/crop_overlays.py            after adding or redrawing a full-canvas menu picture: cuts it,
                                                       rewrites its models in place and writes their OVERLAY copies;
                                                       commit what it changes
    python .github/scripts/crop_overlays.py --check    lists what it would cut, and the megapixels; changes nothing
    python .github/scripts/crop_overlays.py --root DIR the same on another pack folder (an unzipped release)

The committed pictures and models are the cut ones. A picture already cut is left as it is (cutting it again would
save nothing), so a second run changes nothing. To redraw one, take the picture and its models back to their whole
canvas (git history, before the commit that cut them), draw, then run this. An edit to a cut model by hand goes
into its OVERLAY copy too.
"""
import fnmatch
import json
import os
import sys
from fractions import Fraction

import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
# textures (minecraft namespace, under textures/, no .png) that are GUI overlays
TARGETS = [
    "item/custom/interface/*",
    "item/custom/interface/*/*",
    "item/custom/stone_hoe/*exchange",
    "item/custom/wooden_shovel/quest/animal_magnetism/page*",
    "item/custom/toplist",
    "item/custom/inventoryseperator",
]
# the models without the UV shrink's shift, for 1.21.11 on: (directory, first pack format, last or None for the newest)
OVERLAY = "overlays_crop_1_21_11"
OVERLAYS = [(OVERLAY, 75, None)]
# the item atlas's longer side, which the UV shrink divides: 16384 on every release since 1.18.2 (the game logs it,
# "Created: 16384x8192x4 minecraft:textures/atlas/blocks.png-atlas")
ATLAS = 16384
SHRINK = Fraction(4, ATLAS)
# a texture is cut only if that saves at least this much of it
LEAST_SAVING = 0.25
GRID = 16


def split_id(ref, default="minecraft"):
    ns, _, path = ref.partition(":") if ":" in ref else (default, "", ref)
    return ns, path


class Pack:
    def __init__(self, root):
        self.root = root
        self.assets = os.path.join(root, "assets")
        self.models = {}
        for ns in sorted(os.listdir(self.assets)):
            base = os.path.join(self.assets, ns, "models")
            for folder, _, files in os.walk(base):
                for f in sorted(files):
                    if f.endswith(".json"):
                        path = os.path.join(folder, f)
                        rel = os.path.relpath(path, base).replace(os.sep, "/")[:-5]
                        try:
                            with open(path, encoding="utf-8-sig") as fh:
                                self.models["%s:%s" % (ns, rel)] = json.load(fh)
                        except ValueError:
                            pass

    def model_file(self, mid):
        ns, path = split_id(mid)
        return os.path.join(self.assets, ns, "models", *path.split("/")) + ".json"

    def texture_file(self, tid):
        ns, path = split_id(tid)
        return os.path.join(self.assets, ns, "textures", *path.split("/")) + ".png"

    def chain(self, mid):
        """[the model, its parent, ...] as far as the pack has them."""
        out, seen = [], set()
        while mid in self.models and mid not in seen:
            seen.add(mid)
            out.append(mid)
            parent = self.models[mid].get("parent")
            if not parent:
                break
            mid = "%s:%s" % split_id(parent)
        return out

    def resolved(self, mid):
        """(textures, the model whose elements it draws, or None)."""
        textures, owner = {}, None
        for m in reversed(self.chain(mid)):
            textures.update(self.models[m].get("textures") or {})
        for m in self.chain(mid):
            if "elements" in self.models[m]:
                owner = m
                break
        return textures, owner


def lookup(textures, ref):
    for _ in range(10):
        if not isinstance(ref, str) or not ref.startswith("#"):
            break
        ref = textures.get(ref[1:])
    if not isinstance(ref, str) or ref.startswith("#"):
        return None
    return "%s:%s" % split_id(ref)


def is_target(tid):
    ns, path = split_id(tid)
    return ns == "minecraft" and any(fnmatch.fnmatchcase(path, p) for p in TARGETS)


def frac(v):
    return Fraction(repr(float(v)))


def num(f):
    """A model number as Minecraft reads it (a float), written as briefly as reads back the same."""
    x = np.float32(float(f))
    s = np.format_float_positional(x, unique=True, trim="-")
    return int(s) if "." not in s else float(s)


# a face's texel axes in the model's: (model axis along u and which end u0 is at, the same for v); z-facing faces only
AXES = {"south": ((0, "from"), (1, "to")), "north": ((0, "to"), (1, "to"))}


def is_size_keeper(spec):
    """A face that samples one point: a size keeper (size_keeper below), drawing nothing."""
    uv = spec.get("uv") if isinstance(spec, dict) else None
    return bool(uv) and len(uv) == 4 and uv[0] == uv[2] and uv[1] == uv[3]


def face_uses(pack):
    """{texture: [(model, element index, face)]} for every face of every model, through the model's own textures
    (size keepers left out)."""
    uses = {}
    for mid in sorted(pack.models):
        textures, owner = pack.resolved(mid)
        if owner is None:
            continue
        for i, element in enumerate(pack.models[owner]["elements"]):
            for face, spec in (element.get("faces") or {}).items():
                tid = lookup(textures, spec.get("texture")) if isinstance(spec, dict) else None
                if tid and not is_size_keeper(spec):
                    uses.setdefault(tid, []).append((mid, i, face))
    return uses


def other_references(root, wanted):
    """Textures in `wanted` named anywhere but a model of the base folder (an overlay's models, fonts, CIT...)."""
    names = {}
    for tid in wanted:
        ns, path = split_id(tid)
        names[path] = tid
    found = set()
    for folder, dirs, files in os.walk(root):
        rel = os.path.relpath(folder, root).replace(os.sep, "/")
        if rel.split("/")[0] in (".git", ".github", "cache", "build", "run", "armour", "mobs", "bedrock", OVERLAY):
            dirs[:] = []
            continue
        in_base_models = rel.startswith("assets/") and rel.split("/")[2:3] == ["models"]
        for f in files:
            if in_base_models or not f.endswith((".json", ".properties", ".mcmeta")):
                continue
            try:
                text = open(os.path.join(folder, f), encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            for path, tid in names.items():
                if path in text:
                    found.add(tid)
    return found


def texel_map(element, face, uv, size):
    """The face's texel axes: for u and v, (model axis, model value at texel 0, model units per texel)."""
    (ua, uend), (va, vend) = AXES[face]
    w, h = size
    lo = [frac(v) for v in element["from"]]
    hi = [frac(v) for v in element["to"]]
    u0, v0, u1, v1 = [frac(x) for x in uv]
    out = []
    for axis, end, t0, t1, n in ((ua, uend, u0, u1, w), (va, vend, v0, v1, h)):
        a, b = (lo[axis], hi[axis]) if end == "from" else (hi[axis], lo[axis])
        t0, t1 = t0 * n / 16, t1 * n / 16
        if t1 == t0:
            return None
        per = (b - a) / (t1 - t0)
        out.append((axis, a - t0 * per, per, (t0, t1), end))
    return out


def plan(pack):
    """[(texture, size, crop box, {(model, element, face): drawn box or None}, a clear texel of the cut picture)]
    for every texture to cut."""
    uses = face_uses(pack)
    targets = sorted(t for t in uses if is_target(t))
    elsewhere = other_references(pack.root, targets)
    out, skipped = [], []
    for tid in targets:
        path = pack.texture_file(tid)
        if not os.path.exists(path):
            continue
        why = None
        if os.path.exists(path + ".mcmeta"):
            why = "animated"
        elif tid in elsewhere:
            why = "named outside the base folder's models"
        image = Image.open(path)
        w, h = image.size
        alpha = np.array(image.convert("RGBA"))[:, :, 3]
        drawn = {}
        for mid, i, face in uses[tid]:
            if why:
                break
            _, owner = pack.resolved(mid)
            element = pack.models[owner]["elements"][i]
            spec = element["faces"][face]
            rotation = element.get("rotation")
            if face not in AXES or spec.get("rotation", 0) or (rotation and float(rotation.get("angle", 0) or 0)) \
                    or (rotation and "axis" not in rotation) or "uv" not in spec:
                why = "%s draws it on a %s face that turns or has no uv" % (mid, face)
                break
            m = texel_map(element, face, spec["uv"], (w, h))
            if m is None:
                why = "%s: a face with no width" % mid
                break
            (_, _, _, (ut0, ut1), _), (_, _, _, (vt0, vt1), _) = m
            ulo, uhi, vlo, vhi = min(ut0, ut1), max(ut0, ut1), min(vt0, vt1), max(vt0, vt1)
            if ulo < 0 or vlo < 0 or uhi > w or vhi > h:
                why = "%s: uv outside the texture" % mid
                break
            # the texels the face samples, and those of them drawn
            x0, x1 = int(ulo), -int(-uhi // 1)
            y0, y1 = int(vlo), -int(-vhi // 1)
            sub = alpha[y0:y1, x0:x1]
            ys, xs = np.nonzero(sub)
            if not len(xs):
                drawn[(mid, i, face)] = None
                continue
            # one clear texel round what's drawn, within what the face shows
            box = (max(ulo, x0 + int(xs.min()) - 1), max(vlo, y0 + int(ys.min()) - 1),
                   min(uhi, x0 + int(xs.max()) + 2), min(vhi, y0 + int(ys.max()) + 2))
            drawn[(mid, i, face)] = box
        if why:
            skipped.append((tid, why))
            continue
        boxes = [b for b in drawn.values() if b]
        if boxes:
            # another clear texel round each, then out to the grid
            x0 = max(0, int(min(b[0] for b in boxes)) - 1)
            y0 = max(0, int(min(b[1] for b in boxes)) - 1)
            x1 = min(w, -int(-max(b[2] for b in boxes) // 1) + 1)
            y1 = min(h, -int(-max(b[3] for b in boxes) // 1) + 1)
            if w % GRID == 0 and h % GRID == 0:
                x0, y0 = x0 // GRID * GRID, y0 // GRID * GRID
                x1, y1 = min(w, -(-x1 // GRID) * GRID), min(h, -(-y1 // GRID) * GRID)
            crop = (x0, y0, x1, y1)
        else:
            crop = None
        area = (crop[2] - crop[0]) * (crop[3] - crop[1]) if crop else GRID * GRID
        if area > (1 - LEAST_SAVING) * w * h:
            continue
        clear = (0, 0)
        if crop:
            ys, xs = np.nonzero(alpha[crop[1]:crop[3], crop[0]:crop[2]] == 0)
            if not len(xs):
                skipped.append((tid, "no clear texel left to keep its size with"))
                continue
            clear = (int(xs[0]), int(ys[0]))
        out.append((tid, (w, h), crop, drawn, clear))
    return out, skipped


def cropped_element(element, face, box, crop, size, shrink):
    """The element of its own for one face: over `box` (texels of the whole picture), its UVs in the cropped one."""
    spec = dict(element["faces"][face])
    (ua, ub, uper, (ut0, ut1), uend), (va, vb, vper, (vt0, vt1), vend) = texel_map(element, face, spec["uv"], size)
    lo = [frac(v) for v in element["from"]]
    hi = [frac(v) for v in element["to"]]
    cx, cy = crop[0], crop[1]
    cw, ch = crop[2] - crop[0], crop[3] - crop[1]
    new_lo, new_hi = list(lo), list(hi)
    uv = [None] * 4
    for axis, base, per, (t0, t1), end, (b0, b1), c, n, k in (
            (ua, ub, uper, (ut0, ut1), uend, (box[0], box[2]), cx, cw, 0),
            (va, vb, vper, (vt0, vt1), vend, (box[1], box[3]), cy, ch, 1)):
        # the element over the box's texels; u0 (v0) stays at the end of the element it was at
        m0, m1 = base + b0 * per, base + b1 * per
        new_lo[axis], new_hi[axis] = min(m0, m1), max(m0, m1)
        near, far = (new_lo[axis], new_hi[axis]) if end == "from" else (new_hi[axis], new_lo[axis])
        first, last = (near - base) / per, (far - base) / per
        # the UV shrink pulls a face's UVs towards their middle: the shift that keeps every sample where it was
        shift = shrink * ((t0 + t1) / 2 - (b0 + b1) / 2)
        uv[k] = (first + shift - c) * 16 / n
        uv[k + 2] = (last + shift - c) * 16 / n
    spec["uv"] = [num(v) for v in uv]
    out = {k: v for k, v in element.items() if k not in ("from", "to", "faces")}
    out["from"] = [num(v) for v in new_lo]
    out["to"] = [num(v) for v in new_hi]
    out["faces"] = {face: spec}
    return out


def size_keeper(element, face, clear, crop):
    """The element as it was, its face sampling only the middle of one clear texel: drawn, it draws nothing, but the
    model's extent (which sizes an oversized item's picture from 1.21.6) stays the same."""
    spec = dict(element["faces"][face])
    cw, ch = (crop[2] - crop[0], crop[3] - crop[1]) if crop else (GRID, GRID)
    u, v = (Fraction(2 * clear[0] + 1, 2) * 16 / cw, Fraction(2 * clear[1] + 1, 2) * 16 / ch)
    spec["uv"] = [num(u), num(v), num(u), num(v)]
    out = dict(element)
    out["faces"] = {face: spec}
    return out


def rewrite(pack, jobs, shrink):
    """{model: its JSON with its own elements}, for every model a cut texture's faces are in, and every model that
    took its elements from one of those."""
    cut = {}
    for tid, size, crop, drawn, clear in jobs:
        for (mid, i, face), box in drawn.items():
            cut[(mid, i, face)] = (box, crop, size, clear)
    models = sorted({mid for mid, _, _ in cut})
    out = {}
    for mid in models:
        _, owner = pack.resolved(mid)
        elements = []
        for i, element in enumerate(pack.models[owner]["elements"]):
            kept = {}
            for face, spec in (element.get("faces") or {}).items():
                if (mid, i, face) in cut:
                    box, crop, size, clear = cut[(mid, i, face)]
                    if kept:
                        elements.append(dict(element, faces=kept))
                        kept = {}
                    if box is not None:
                        elements.append(cropped_element(element, face, box, crop, size, shrink))
                    elements.append(size_keeper(element, face, clear, crop))
                else:
                    kept[face] = spec
            if kept:
                elements.append(dict(element, faces=kept))
        model = dict(pack.models[mid])
        model["elements"] = elements
        out[mid] = model
    # a model that took its elements from one rewritten here keeps them as they were
    for mid in sorted(pack.models):
        if mid in out:
            continue
        _, owner = pack.resolved(mid)
        if owner in out and owner != mid:
            model = dict(pack.models[mid])
            model["elements"] = pack.models[owner]["elements"]
            out[mid] = model
    return out


def flat(data):
    """A value written on one line: not a list or object, or a list of such."""
    return not isinstance(data, (dict, list)) or isinstance(data, list) and all(flat(v) for v in data) \
        and not any(isinstance(v, list) for v in data)


def to_json(data, depth=0):
    """Tab-indented, as the models are written (Cubik, Blockbench): a list of numbers on one line, and an object
    of those (a face) too."""
    pad, inner = "\t" * depth, "\t" * (depth + 1)
    if isinstance(data, list):
        if flat(data):
            return "[" + ", ".join(json.dumps(v) for v in data) + "]"
        return "[\n" + ",\n".join(inner + to_json(v, depth + 1) for v in data) + "\n" + pad + "]"
    if isinstance(data, dict):
        if not data:
            return "{}"
        if depth >= 3 and all(flat(v) for v in data.values()):
            return "{" + ", ".join(json.dumps(k) + ": " + to_json(v) for k, v in data.items()) + "}"
        return "{\n" + ",\n".join(inner + json.dumps(k) + ": " + to_json(v, depth + 1) for k, v in data.items()) \
            + "\n" + pad + "}"
    return json.dumps(data)


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(to_json(data) + "\n")


def main(argv):
    root = ROOT
    if "--root" in argv:
        root = os.path.abspath(argv[argv.index("--root") + 1])
    check = "--check" in argv
    pack = Pack(root)
    jobs, skipped = plan(pack)
    before = after = 0
    for tid, (w, h), crop, drawn, _ in jobs:
        cw, ch = (crop[2] - crop[0], crop[3] - crop[1]) if crop else (GRID, GRID)
        before += w * h
        after += cw * ch
        print("%-70s %4dx%-4d -> %4dx%-4d at %s, %d face(s)" % (tid, w, h, cw, ch, crop[:2] if crop else "-", len(drawn)))
    for tid, why in skipped:
        print("left whole: %s (%s)" % (tid, why))
    print("%d textures: %.2f megapixels -> %.2f" % (len(jobs), before / 1e6, after / 1e6))
    if check:
        return
    base = rewrite(pack, jobs, SHRINK)
    # the copies without the shift start from the OVERLAY copy a model already has (faces cut before, unshifted),
    # if it still has the model's elements and faces (one redrawn on its whole canvas again starts afresh)
    unshifted = Pack(root)
    if os.path.isdir(os.path.join(root, OVERLAY, "assets")):
        def shape(model):
            return [sorted(e.get("faces") or {}) for e in model.get("elements") or []]
        for mid, model in Pack(os.path.join(root, OVERLAY)).models.items():
            if mid in unshifted.models and shape(model) == shape(unshifted.models[mid]):
                unshifted.models[mid] = model
    exact = rewrite(unshifted, jobs, Fraction(0))
    for tid, size, crop, drawn, _ in jobs:
        path = pack.texture_file(tid)
        image = Image.open(path)
        image.load()
        out = image.crop(crop) if crop else Image.new("RGBA", (GRID, GRID))
        out.save(path)
    overlay = os.path.join(root, OVERLAY)
    for mid, model in base.items():
        write_json(pack.model_file(mid), model)
        ns, path = split_id(mid)
        copy = os.path.join(overlay, "assets", ns, "models", *path.split("/")) + ".json"
        if exact[mid] != model:
            write_json(copy, exact[mid])
        elif os.path.exists(copy):
            os.remove(copy)
    print("%d models rewritten, %d of them also in %s" % (len(base), sum(exact[m] != base[m] for m in base), OVERLAY))


if __name__ == "__main__":
    main(sys.argv[1:])
