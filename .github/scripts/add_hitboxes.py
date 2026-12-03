"""Gives every animated mob's model (mobs/animated.json) that has no hitbox cube one (see build_mobs.py's top), sized
so the mob hits as it did: the hitbox build_mobs.py fitted to it, or one given in blocks.

    python .github/scripts/add_hitboxes.py [--seed hitboxes.json] [--dry-run]

--seed: {"<mob name>": [x0, y0, z0, x1, y1, z1], ...} in blocks about the stand's feet (as run/mobs.json has them),
for mobs whose hitbox should be that rather than the fitted one (a mob type's own, say).

Rerunnable: a model that has a hitbox cube is left alone. Props ("origin": true) get none: they are emotes, not
clicked; nor does a model all under the ground (an effect). The cube is added as Blockbench saves one (an untextured cube at the outliner's root, not exported), and the
rest of the file is left byte for byte as it was.
"""
import argparse
import json
import os
import sys
import uuid

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPTS)
import build_mobs  # noqa: E402

PLACES = 5


def array_end(text, key):
    """Where the top-level "key": [...] array of a JSON text closes (the index of its ']'), and whether it is empty."""
    depth, i, n = 0, 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            if depth == 1 and text[i + 1:j] == key:
                k = j + 1
                while text[k] in " \t\r\n:":
                    k += 1
                assert text[k] == "[", key
                start, d2, k = k, 0, k
                while True:
                    c2 = text[k]
                    if c2 == '"':
                        k += 1
                        while text[k] != '"':
                            k += 2 if text[k] == "\\" else 1
                    elif c2 in "[{":
                        d2 += 1
                    elif c2 in "]}":
                        d2 -= 1
                        if d2 == 0:
                            return k, not text[start + 1:k].strip()
                    k += 1
            i = j + 1
            continue
        if c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        i += 1
    raise ValueError("no top-level %s" % key)


def cube(lo, hi, uid):
    r = lambda v: round(float(v), PLACES) + 0.0
    lo, hi = [r(v) for v in lo], [r(v) for v in hi]
    size = [hi[i] - lo[i] for i in range(3)]
    faces = {"north": (0, 1), "east": (2, 1), "south": (0, 1), "west": (2, 1), "up": (0, 2), "down": (0, 2)}
    return {"name": "hitbox", "box_uv": False, "render_order": "default", "locked": False, "export": False,
            "visibility": True, "scope": 0, "allow_mirror_modeling": True, "from": lo, "to": hi, "autouv": 0, "color": 1,
            "origin": [r((lo[0] + hi[0]) / 2), lo[1], r((lo[2] + hi[2]) / 2)],
            "faces": {face: {"uv": [0, 0, r(size[a]), r(size[b])], "texture": None} for face, (a, b) in faces.items()},
            "type": "cube", "uuid": uid}


def insert(text, element):
    """The model's text with the cube added to its elements and the outliner's root, in the file's own style."""
    pretty = "\n" in text.strip()
    newline = "\r\n" if "\r\n" in text else "\n"
    if pretty:
        indent = text.split(newline)[1][:len(text.split(newline)[1]) - len(text.split(newline)[1].lstrip())]
        body = json.dumps(element, indent=len(indent), ensure_ascii=False).replace("\n", newline)
        body = newline.join(2 * indent + line for line in body.split(newline))
        item = lambda s: newline + s
    else:
        body = json.dumps(element, separators=(",", ":"), ensure_ascii=False)
        item = lambda s: s
    end, empty = array_end(text, "elements")
    if pretty:
        text = text[:end].rstrip() + ("" if empty else ",") + item(body) + newline + indent + text[end:]
    else:
        text = text[:end] + ("" if empty else ",") + body + text[end:]
    end, empty = array_end(text, "outliner")
    entry = json.dumps(element["uuid"])
    if pretty:
        text = text[:end].rstrip() + ("" if empty else ",") + newline + 2 * indent + entry + newline + indent + text[end:]
    else:
        text = text[:end] + ("" if empty else ",") + entry + text[end:]
    return text


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seed", help="hitboxes in blocks by mob name, instead of the fitted ones")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    seeds = json.load(open(args.seed, encoding="utf-8")) if args.seed else {}
    build_mobs.TILT_M = build_mobs.euler_zyx(build_mobs.TILT)  # as build_mobs.main() sets it
    done, by_file = [], {}
    for mob in build_mobs.definitions():
        by_file.setdefault(os.path.normpath(os.path.join(build_mobs.SOURCES, mob["model"])), []).append(mob)
    for path, mobs in sorted(by_file.items()):
        mob = mobs[0]
        if mob.get("origin"):
            continue
        if build_mobs.load_model(path)[build_mobs.HITBOX_KEY]:
            continue
        if len(mobs) > 1:
            # one cube for the file, in the model's units: each mob drawn from it hits at its own scale
            print("  %s: %d mobs share it; its cube is sized for %s" % (os.path.relpath(path, build_mobs.ROOT), len(mobs), mob["name"]))
        p = build_mobs.build(mob, write=False)["placement"]
        box = seeds.get(mob["name"], p["fitted"])
        if box[4] <= box[1]:
            # all of it under the ground (an effect, such as dragonfire): its fitted box is upside down, which no cube
            # is, and nothing clicks it; it keeps the fitted one
            print("%s: under the ground, no hitbox cube" % mob["name"])
            continue
        lo, hi = build_mobs.hitbox_cube(box, p["f"], p["shift"], p["centring"], p["scale"])
        with open(path, "rb") as fh:
            raw = fh.read()
        text = raw.decode("utf-8")
        uid = str(uuid.uuid5(uuid.NAMESPACE_URL, "minescape/hitbox/" + os.path.relpath(path, build_mobs.ROOT).replace(os.sep, "/")))
        out = insert(text, cube(lo, hi, uid))
        d = json.loads(out)
        assert len(d["elements"]) == len(json.loads(text)["elements"]) + 1 and uid in d["outliner"]
        if not args.dry_run:
            with open(path, "wb") as fh:
                fh.write(out.encode("utf-8"))
        done.append(mob["name"])
        print("%s: hitbox %s%s" % (mob["name"], [round(v, 2) + 0.0 for v in box], " (seeded)" if mob["name"] in seeds else ""))
    print("%d models given a hitbox cube%s" % (len(done), " (dry run)" if args.dry_run else ""))


if __name__ == "__main__":
    main()
