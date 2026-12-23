#!/usr/bin/env python3
"""
Writes the `ground` display of every item model: how it lies where it is dropped.

    python .github/scripts/ground_displays.py            write the missing and the unfitting ones
    python .github/scripts/ground_displays.py --check    only name them, and fail if there are any (CI)
    python .github/scripts/ground_displays.py --all      write every one again, also those that fit

The plugin shows the top item of a pile in the mouth of a hidden fox (DroppedItems.java), which Minecraft draws by the
model's `ground` display, still. The fox is always stood the same, so where an item lies is only up to its model, and
an item whose model has no fitting `ground` floats, sinks into the floor or stands on its side.

  - Flat icons share one, in assets/minecraft/models/item/generated.json (Minecraft's own model but for its `ground`).
  - A 3D model lies as its `head` display put it on the hidden armour stand piles were before, if that was on the
    floor and in the middle. If it was near enough but sunk into the floor, over it or off to a side it is rested in
    the middle of it, a thin one standing on its edge laid on its flat side. Else a hat stands upright as on a head, a
    creature or box on its base, and anything else lies as flat as its `head` display turned by quarters can.

A `ground` of your own is kept as long as it fits: the model's lowest visible point REST above the floor and its
middle within CENTRED of the block's. Run it after adding a 3D item, or after changing a model's shape. The numbers
only change with the plugin's fox (FOX below). Needs numpy and Pillow.
"""
import argparse
import collections
import functools
import json
import math
import os
import re
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import legacy_models as L  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
GENERATED = "item/generated"
FLAT = {"builtin/generated", GENERATED, "item/handheld", "item/handheld_rod"}
GENERATED_HEAD = {"rotation": [0, 180, 0], "translation": [0, 13, 7], "scale": [1, 1, 1]}

# Where the feet of the plugin's fox are in the pile's block (0 to 1 across, its floor at 0); it looks south, level.
FOX = (0.5, -0.375, 0.5)
# Where the hidden armour stand's were, its head turned down to 90.
STAND, STAND_PITCH = (0.5, -1.65, -0.3), 90

GAP = 0.02                  # a model is rested this far above the floor
REST = (-0.005, 0.05)       # and is fine this far
CENTRED = 0.1
# How the armour stand may have had it for that to be kept: its lowest point, and how far its middle was off.
KEPT, KEPT_OFF = (-0.05, 0.1), 0.2
THIN = 0.55                 # its thickness to its height and its length, for one standing on its edge
MAX_TRANSLATION, MAX_SCALE = 80, 4      # Minecraft cuts a display's off there

# Numbers of leather horse armour worn on the head are in run/helmet.txt; these are told by their model's name.
HAT = re.compile(r"helm|(?<![a-z])hat(?![a-z])|evehat|hood|mask|tiara|afro|headband|snelm|halo(?![a-z])|coif|cavalier|goggles")
NOT_HAT = re.compile(r"(^|[:/])(weapons?|mobs|capes)/")
# Stands on its feet or base: a creature, a box.
UPRIGHT = re.compile(r"(^|:)mobs/|hunter/mobs/|magic_box|imp_in_a_box|castlewars/barricade")
# How the head can be turned for the rest to lie, the stand's own first.
PITCHES = (90, 0, -90, 180)


# ------------------------------------------------------------------------------------------------ Minecraft's transforms

def matrix(m=None, t=(0, 0, 0)):
    r = np.eye(4)
    r[:3, :3] = np.eye(3) if m is None else m
    r[:3, 3] = t
    return r


def turn(axis, degrees):
    return matrix(np.array(L.axis_rotation(axis, degrees)))


def scale(*s):
    return matrix(np.diag(s))


def display(d):
    r = d.get("rotation", [0, 0, 0])
    t = np.clip(np.array(d.get("translation", [0, 0, 0]), float), -MAX_TRANSLATION, MAX_TRANSLATION) / 16
    s = np.clip(np.array(d.get("scale", [1, 1, 1]), float), -MAX_SCALE, MAX_SCALE)
    return matrix(t=t) @ turn("x", r[0]) @ turn("y", r[1]) @ turn("z", r[2]) @ scale(*s) @ matrix(t=(-.5, -.5, -.5))


def body(at):
    """A living entity's model space, its feet at `at`, facing south."""
    return matrix(t=at) @ turn("y", 180) @ scale(-1, -1, 1) @ matrix(t=(0, -1.501, 0))


def on_stand(at, pitch):
    """What an armour stand wears on its head, before its model's `head` display."""
    return body(at) @ matrix(t=(0, 1 / 16, 0)) @ turn("x", pitch) @ matrix(t=(0, -.25, 0)) @ turn("y", 180) @ scale(.625, -.625, -.625)


# What a grown fox awake holds in its mouth, before its model's `ground` display: its head's place, then the held item's.
IN_MOUTH = body(FOX) @ matrix(t=(-1 / 16, 16.5 / 16, -3 / 16)) @ matrix(t=(.06, .27, -.5)) @ turn("x", 90)
OUT_OF_MOUTH = np.linalg.inv(IN_MOUTH)


def rounded(values, digits):
    return [int(v) if v == int(v) else v for v in (float(v) + 0.0 for v in np.round(np.array(values, float), digits))]


def ground(head, before):
    """The `ground` display that puts a model where its `head` display would after `before`."""
    full = before @ display(head)
    s = np.clip(np.array(head.get("scale", [1, 1, 1]), float), -MAX_SCALE, MAX_SCALE)
    k = OUT_OF_MOUTH @ before
    size = np.cbrt(np.linalg.det(k[:3, :3]))
    r = head.get("rotation", [0, 0, 0])
    m = (k[:3, :3] / size) @ (turn("x", r[0]) @ turn("y", r[1]) @ turn("z", r[2]))[:3, :3]
    y = math.asin(max(-1, min(1, m[0, 2])))
    if abs(math.cos(y)) > 1e-6:
        x, z = math.atan2(-m[1, 2], m[2, 2]), math.atan2(-m[0, 1], m[0, 0])
    else:
        x, z = math.atan2(m[2, 1], m[1, 1]), 0
    t = (OUT_OF_MOUTH @ full @ np.array([.5, .5, .5, 1]))[:3] * 16
    return {"rotation": rounded([math.degrees(v) for v in (x, y, z)], 3), "translation": rounded(t, 3),
            "scale": rounded(s * size, 4)}


# ------------------------------------------------------------------------------------------------ the pack's models

def full(ref):
    return ref if ":" in ref else "minecraft:" + ref


def path(ref):
    ns, p = full(ref).split(":", 1)
    return os.path.join(ROOT, "assets", ns, "models", p + ".json")


@functools.lru_cache(None)
def load(ref):
    if not os.path.exists(path(ref)):
        return None
    with open(path(ref), encoding="utf-8-sig") as f:
        return json.load(f)


def chain(ref):
    """The model and its parents, child first, by ref, and whether it ends as a flat icon."""
    out = []
    while ref:
        ref = full(ref)
        flat = ref[10:] in FLAT and ref.startswith("minecraft:")
        m = load(ref)
        if flat or m is None or ref in out:
            return out, flat and not any("elements" in load(r) for r in out)
        out.append(ref)
        ref = m.get("parent")
    return out, False


def first(refs, key, context=None):
    """The file of the chain that has it, and what it has."""
    for ref in refs:
        value = load(ref).get(key)
        if context and value:
            value = value.get(context)
        if value:
            return ref, value
    return None, None


@functools.lru_cache(None)
def alpha(texture):
    ns, p = full(texture).split(":", 1)
    f = os.path.join(ROOT, "assets", ns, "textures", p + ".png")
    if not os.path.exists(f):
        return None
    image = Image.open(f).convert("RGBA")
    if image.height > image.width and os.path.exists(f + ".mcmeta"):
        image = image.crop((0, 0, image.width, image.width))
    return np.asarray(image)[:, :, 3]


def points(refs, grid=6):
    """Samples of a model's visible surface, in blocks, and the area each stands for."""
    textures = {}
    for ref in reversed(refs):
        textures.update(load(ref).get("textures", {}))
    g = np.concatenate([[0.0], (np.arange(grid) + .5) / grid, [1.0]])
    s, t = [q.ravel() for q in np.meshgrid(g, g)]
    corners = np.stack([(1 - s) * (1 - t), (1 - s) * t, s * t, s * (1 - t)], 1)
    inside = (s > 0) & (s < 1) & (t > 0) & (t < 1)
    out, weight = [np.zeros((0, 3))], [np.zeros(0)]
    for e in first(refs, "elements")[1] or []:
        lo, hi = np.array(e["from"], float), np.array(e["to"], float)
        m, o, k, r = np.eye(3), np.zeros(3), np.ones(3), e.get("rotation")
        if r:
            m, o = np.array(L.rotation_matrix(r)), np.array(r.get("origin", [8, 8, 8]), float)
            if r.get("rescale") and "axis" in r:
                stretch = 1 / math.cos(math.radians(abs(r.get("angle", 0))))
                k = np.array([1 if a == r["axis"] else stretch for a in "xyz"])
        for name, face in (e.get("faces") or {}).items():
            c = np.array([lo + (hi - lo) * np.array(q) for q in L.FACE_CORNERS[name]])
            area = np.linalg.norm(np.cross(c[1] - c[0], c[3] - c[0])) / 256
            if area <= 0:
                continue
            pos, w = corners @ c, np.where(inside, area / grid / grid, 0)
            key, n = face.get("texture", "#x"), 0
            while isinstance(key, str) and key.startswith("#") and n < 9:
                key, n = textures.get(key[1:]), n + 1
            a = alpha(key) if isinstance(key, str) else None
            if a is not None:
                uv, turned = face.get("uv") or L.default_uv(name, lo, hi), int(face.get("rotation", 0)) // 90
                q = [(uv[0], uv[1]), (uv[0], uv[3]), (uv[2], uv[3]), (uv[2], uv[1])]
                at = corners @ np.array([q[(i + turned) % 4] for i in range(4)], float)
                at += (at.mean(0) - at) * 1e-3
                h, wd = a.shape
                seen = a[np.clip((at[:, 1] / 16 * h).astype(int), 0, h - 1), np.clip((at[:, 0] / 16 * wd).astype(int), 0, wd - 1)] > 25
                pos, w = pos[seen], w[seen]
            out.append(((pos - o) * k @ m.T + o) / 16)
            weight.append(w)
    return np.concatenate(out), np.concatenate(weight)


def box(p, m):
    q = p @ m[:3, :3].T + m[:3, 3]
    return q.min(0), q.max(0), q


def rests(p, d):
    lo, hi, _ = box(p, IN_MOUTH @ display(d))
    return REST[0] <= lo[1] <= REST[1] and max(abs(lo[0] + hi[0] - 1), abs(lo[2] + hi[2] - 1)) / 2 <= CENTRED


def misplaced(p, w, head):
    """Whether the armour stand put it out of place: well off the middle, much of it under the floor, floating, huge,
    or a speck."""
    lo, hi, q = box(p, on_stand(STAND, STAND_PITCH) @ display(head))
    off = max(abs((lo[0] + hi[0]) / 2 - .5), abs((lo[2] + hi[2]) / 2 - .46))
    size = max(hi - lo)
    return w[q[:, 1] < 0].sum() / max(w.sum(), 1e-9) > .5 or off > .3 or size > 1.6 or size < .12 or lo[1] > .25


def kept(p, head):
    """Whether the armour stand had it on the floor in the middle, near enough."""
    lo, hi, _ = box(p, on_stand(STAND, STAND_PITCH) @ display(head))
    return KEPT[0] <= lo[1] <= KEPT[1] and max(abs(lo[0] + hi[0] - 1), abs(lo[2] + hi[2] - 1)) / 2 <= KEPT_OFF


def level(p, m):
    """The turn that lays a thin model that leans flat, by the way it is thinnest; none if that's no lower."""
    lo, hi, q = box(p, m)
    q = np.unique(q.round(5), axis=0)
    n = np.linalg.eigh(np.cov(q.T))[1][:, 0]
    n = n if n[1] > 0 else -n
    turned = np.eye(4)
    if n[1] > math.cos(math.radians(45)):
        up = np.array([0, 1, 0])
        k = np.outer(up, n) - np.outer(n, up)
        turned[:3, :3] += k + k @ k / (1 + n[1])        # n to straight up, the short way
    lo2, hi2, _ = box(p, turned @ m)
    return turned if hi2[1] - lo2[1] < (hi[1] - lo[1]) * .75 else np.eye(4)


def settled(p, head):
    """The `ground` display that rests it on the floor in the middle as the armour stand had it, but on its flat side
    where that stood it on its edge, and level where it leant."""
    as_was = on_stand((0, 0, 0), STAND_PITCH)
    lo, hi, _ = box(p, as_was @ display(head))
    across, up, along = hi - lo
    if min(across, along) < min(up, max(across, along)) * THIN:
        as_was = (turn("z", 90) if across < along else turn("x", 90)) @ as_was
    as_was = level(p, as_was @ display(head)) @ as_was
    lo, hi, _ = box(p, as_was @ display(head))
    return ground(head, matrix(t=(.5 - (lo[0] + hi[0]) / 2, GAP - lo[1], .5 - (lo[2] + hi[2]) / 2)) @ as_was)


def rested(p, head, pitches):
    """The `ground` display that rests it on the floor in the middle, its head turned by the pitch that has it
    flattest."""
    best = None
    for pitch in pitches:
        lo, hi, _ = box(p, on_stand((0, 0, 0), pitch) @ display(head))
        at = (.5 - (lo[0] + hi[0]) / 2, GAP - lo[1], .5 - (lo[2] + hi[2]) / 2)
        rank = (round((hi[1] - lo[1]) / .12), pitches.index(pitch))
        if best is None or rank < best[0]:
            best = rank, ground(head, on_stand(at, pitch))
    return best[1]


def hats():
    with open(os.path.join(ROOT, "run", "helmet.txt"), encoding="utf-8") as f:
        rows = [line.strip().split(",") for line in f if line.strip()]
    return {int(float(r[2])) for r in rows if r[1] == "LEATHER_HORSE_ARMOR"}


def items():
    """The model of every item there is, by its number on leather horse armour or its leather armour: {ref: numbers}.
    The other materials' models are scenery in item frames and buttons in menus; a noted item is a flat icon."""
    out = collections.defaultdict(set)
    for o in load("item/leather_horse_armor")["overrides"]:
        out[full(o["model"])].add(o["predicate"].get("custom_model_data"))
    for piece in ("chest", "legs", "boots"):
        with open(os.path.join(ROOT, "armour", piece + ".json"), encoding="utf-8") as file:
            for item in json.load(file)["items"]:
                out[full(item["icon"])].add(item["custom_model_data"])
    return out


# ------------------------------------------------------------------------------------------------ what each needs

FLAT_GROUND = ground(GENERATED_HEAD, on_stand(STAND, STAND_PITCH))


def plan():
    """{ref: (kind, its chain, points or None for a flat icon, the display it is given)} for each item's model."""
    worn, out = hats(), {}
    for ref, numbers in items().items():
        refs, flat = chain(ref)
        if flat:
            out[ref] = "flat", refs, None, FLAT_GROUND
            continue
        p, w = points(refs)
        if not len(p):
            continue            # nothing to see
        head = first(refs, "display", "head")[1] or {}
        name = ref.split(":", 1)[1]
        if not NOT_HAT.search(name) and (numbers & worn or HAT.search(name.rsplit("/", 1)[1] if "/" in name else name)):
            kind, d = "hat", rested(p, head, (0,))
        elif not misplaced(p, w, head):
            if kept(p, head):
                kind, d = "as before", ground(head, on_stand(STAND, STAND_PITCH))
            else:
                kind, d = "settled", settled(p, head)
        elif UPRIGHT.search(name):
            kind, d = "upright", rested(p, head, (0,))
        else:
            kind, d = "lying", rested(p, head, PITCHES)
        out[ref] = kind, refs, p, d
    return out


def same(a, b, p):
    """Whether two displays put the model in the same place, to a two hundredth of a block."""
    p = p if p is not None else np.array([[x, y, .5] for x in (0, 1) for y in (0, 1)], float)
    lo, hi = p.min(0), p.max(0)
    c = np.array([[(lo, hi)[i][0], (lo, hi)[j][1], (lo, hi)[k][2], 1] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    return np.abs((c @ (display(a) - display(b)).T)[:, :3]).max() <= .005


def valid(d):
    return max(map(abs, d.get("translation", [0]))) <= MAX_TRANSLATION and max(map(abs, d.get("scale", [1]))) <= MAX_SCALE


def fits(entry, d):
    kind, refs, p, want = entry
    return d is not None and valid(d) and (same(d, want, p) or p is not None and kind != "as before" and rests(p, d))


# ------------------------------------------------------------------------------------------------ writing

def end(s, i):
    """Where the {...} that starts at i ends."""
    depth, quoted = 0, False
    while True:
        c = s[i]
        if quoted:
            if c == "\\":
                i += 1
            elif c == '"':
                quoted = False
        elif c == '"':
            quoted = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if not depth:
                return i + 1
        i += 1


def key(s, name, start, stop):
    """Where the object at `start` has that key of its own (not one deeper), or None."""
    i, depth = start, 0
    while i < stop:
        if s[i] == '"':
            j = i + 1
            while s[j] != '"':
                j += 2 if s[j] == "\\" else 1
            if depth == 1 and s[i + 1:j] == name and re.match(r"\s*:", s[j + 1:]):
                return i
            i = j
        elif s[i] in "{[":
            depth += 1
        elif s[i] in "}]":
            depth -= 1
        i += 1
    return None


def text(d, nl, indent, unit):
    if indent is None:
        return json.dumps(d)
    rows = (indent + unit + json.dumps(k) + ": " + json.dumps(v) for k, v in d.items())
    return "{" + nl + ("," + nl).join(rows) + nl + indent + "}"


def edit(raw, d):
    """The model file's text with that `ground` display, or without one for None, the rest as it is laid out."""
    nl = "\r\n" if "\r\n" in raw else "\n"
    top = raw.index("{")
    at = key(raw, "display", top, len(raw))
    if at is None:
        if d is None:
            return raw
        k = top + 1
        gap = re.match(r"\s*", raw[k:])[0]
        lined = re.search(r"\n([ \t]*)$", gap)
        if not lined:
            return raw[:k] + gap + '"display": {"ground": ' + json.dumps(d) + "}, " + raw[k + len(gap):]
        ind = lined[1]
        unit = ind or "\t"
        return (raw[:k] + gap + '"display": {' + nl + ind + unit + '"ground": ' + text(d, nl, ind + unit, unit) + nl + ind + "},"
                + raw[k:])
    i = raw.index("{", at)
    j = end(raw, i)
    has = key(raw, "ground", i, j)
    if has is not None:
        a = raw.index("{", has)
        b = end(raw, a)
        if d is not None:
            was = re.search(r"\n([ \t]*)[^\s].*\n([ \t]*)\}$", raw[a:b], re.S)
            new = text(d, nl, was[2], was[1][len(was[2]):] or "\t") if was else json.dumps(d)
            return raw[:a] + new + raw[b:]
        after = re.match(r"\s*,\s*", raw[b:])
        if after:
            return raw[:has] + raw[b + after.end():]
        before = re.search(r"\s*,?\s*$", raw[:has])
        return raw[:before.start()] + raw[b:] if "," in before[0] else raw[:has] + raw[b:].lstrip()
    if d is None:
        return raw
    gap = re.match(r"\s*", raw[i + 1:j])[0]
    empty = raw[i + 1 + len(gap)] == "}"
    lined = re.search(r"\n([ \t]*)$", gap)
    if empty or not lined:
        return raw[:i + 1] + ("" if empty else gap) + '"ground": ' + json.dumps(d) + ("" if empty else ", ") + raw[i + 1 + len(gap):]
    outer = re.search(r"([ \t]*)[^\n]*$", raw[:at])[1]
    unit = lined[1][len(outer):] if lined[1].startswith(outer) and len(lined[1]) > len(outer) else "\t"
    return raw[:i + 1] + gap + '"ground": ' + text(d, nl, lined[1], unit) + "," + raw[i + 1:]


def write(ref, d):
    with open(path(ref), "rb") as f:
        old = f.read().decode("utf-8")
    new = edit(old, d)
    a, b = (json.loads(s.lstrip("\ufeff")) for s in (old, new))
    if d is not None:
        assert b["display"].pop("ground") == d, ref
    else:
        assert "ground" not in b.get("display", {}), ref
    for m in (a, b):
        m.setdefault("display", {}).pop("ground", None)
    assert a == b, ref
    if new != old:
        with open(path(ref), "wb") as f:
            f.write(new.encode("utf-8"))
        return 1
    return 0


GENERATED_MODEL = {
    "parent": "builtin/generated",
    "gui_light": "front",
    "display": {
        "ground": FLAT_GROUND,
        "head": GENERATED_HEAD,
        "thirdperson_righthand": {"rotation": [0, 0, 0], "translation": [0, 3, 1], "scale": [0.55, 0.55, 0.55]},
        "firstperson_righthand": {"rotation": [0, -90, 25], "translation": [1.13, 3.2, 1.13], "scale": [0.68, 0.68, 0.68]},
        "fixed": {"rotation": [0, 180, 0], "scale": [1, 1, 1]},
    },
}


def current(refs, flat):
    d = first(refs, "display", "ground")[1]
    if d is None and flat:
        d = ((load(GENERATED) or {}).get("display") or {}).get("ground")
    return d


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    entries = plan()
    never = [ref for ref, e in entries.items() if not valid(e[3])]
    for ref in never:
        print("%s: no `ground` display within Minecraft's limits rests it (%s)" % (ref, entries[ref][3]))
    if not a.check:
        files = 0
        with open(path(GENERATED), "w", encoding="utf-8", newline="\n") as f:
            # a list to a line, as Minecraft has it
            f.write(re.sub(r"\[[^\[\]]*\]", lambda m: json.dumps(json.loads(m[0])), json.dumps(GENERATED_MODEL, indent=2)) + "\n")
        todo = {r: e for r, e in entries.items() if r not in never and (a.all or not fits(e, current(e[1], e[0] == "flat")))}
        # a family with one shape and one way to lie has it on the file they share
        families = collections.defaultdict(list)
        for ref, (kind, refs, p, d) in entries.items():
            if kind != "flat" and ref not in never:
                families[first(refs, "elements")[0]].append(ref)
        for ref, (kind, refs, p, d) in sorted(todo.items()):
            if kind == "flat":
                for r in refs:
                    files += write(r, None)
                continue
            shape = first(refs, "elements")[0]
            family = families[shape]
            to = shape if all(same(entries[r][3], d, entries[r][2]) for r in family) else ref
            files += write(to, entries[min(family)][3] if to == shape else d)
            for r in refs[:refs.index(to)]:
                files += write(r, None)
        load.cache_clear()
        print("%d files written" % files)
    bad = []
    for ref, e in sorted(entries.items()):
        d = current(e[1], e[0] == "flat")
        if not fits(e, d):
            bad.append(ref)
            if ref not in never:
                print("%s: %s" % (ref, "no `ground` display" if d is None else "its `ground` display doesn't lay it on the floor (%s)" % json.dumps(d)))
    print("%d item models (%s), %d without a fitting `ground` display%s" % (
        len(entries), ", ".join("%d %s" % (n, k) for k, n in collections.Counter(e[0] for e in entries.values()).most_common()),
        len(bad), ": run .github/scripts/ground_displays.py" if bad and a.check else ""))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
