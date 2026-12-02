"""Checks posed NPCs (poses.py) offline, without a game: the poses' file, the skin's marker, the dye, the plugin's
tables, and the entity shader's tracer run in Python line for line against an independent model of the posed NPC.

    python .github/scripts/check_poses.py [--full] [posed skin PNGs to read their markers back]

1. poses.json: every pose loads; bad files are refused (a repeated id or name, an id past 63, a bend past 140, a bend
   on a head, an unknown part or key, a missing marker_version, a far offset).
2. The marker: every defined pose and kind stamped and read back as the shader reads it (msp_marker); the tag with
   another version, kind 2, an undefined id, a clear pixel, random corners: none read as posed.
3. The dye and the plugin's file: every pose id, tile and index through dye() and back, through the formula text and
   the armour stitch's own reading; layouts 0-2 never read as posed;
   run/poses.json (format 2) as the plugin gets it, its gloves', amulets' and capes' order the armour shader's.
4. The shader's tables: for each client group (pack formats), poses.skin_glsl()'s turns and bounding spheres against
   the poses; build_shaders.patch_pose() takes every cached release's player shader.
5. The vertex stage (msp_vertex): every vertex Minecraft draws for a riding player (both kinds), over byte yaws, the
   arms' idle sway and turned views (view space before 1.20.5): exactly each part's inner west face kept, the yaw and
   the rider's origin it works out, and the card it emits holding every corner of the posed part from cameras near,
   far, above, below, grazing (inside: the whole-screen card).
6. The fragment stage (msp_trace): random rays at every part of every pose, both kinds, against an independent ray
   caster of the posed model (each limb half a box cut by its mitre plane, its front and back rows stretched to the
   mitre): hit or miss, distance and texel colour.
7. The armour (armour_posed, a posed wearer's layout 3 pieces): the card codes through float32; the stitch files' sizes
   and the superseded hooks gone; its pose tables and every client's rider the skin's; build_shaders marking exactly the
   shaders the skin is traced in; every vertex of a riding wearer's chestplate, leggings and boots (Minecraft's Cube
   polygons, mirrored left limbs, both layers) over byte yaws, the arms' sway and turned views: exactly the kept side
   faces, the yaw and origin each works out against the truth and against the skin's own, every card holding its posed
   flat box from cameras near, far, above, below, grazing, its middle found again from its plane, anticlockwise; and
   random rays at every flat piece's part against an independent caster of the posed, mitred, narrowed boxes.
8. Head items (posed_heads.py): the dye's every kind and pose through dye(), undye() and its text, and the item shader's
   choice (show the stand's posed copy and hide the NPC's own exactly where the skin is traced); no count, mob or other
   dye reads as one; the dormant textures cut out; every cached release's item shaders take the head step, their corners
   as the skin's; the export's table; and the marker stand's chain (an independent one of matrices) with each posed
   copy's head display putting the item where the posed skin's head puts it on a rider, on every client's seat.
Exits 1 on any failure. --full: every byte yaw and more rays (slow: about an hour).
"""
import json, math, os, random, re, sys, tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import poses as P

FAIL = []


def check(ok, what):
    if not ok:
        FAIL.append(what)
        print("FAIL: " + what)
    return ok


# ------------------------------------------------------------------------------------------------- maths
def rx(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def ry(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def euler(r):
    return rz(r[2]) @ ry(r[1]) @ rx(r[0])


F = np.diag([-1.0, -1.0, 1.0])
T = np.array([0.0, P.ORIGIN_Y, 0.0])
FACE_N = [(0, -1, 0), (0, 1, 0), (-1, 0, 0), (0, 0, -1), (1, 0, 0), (0, 0, 1)]
# per face (ModelPart.Cube's order: down, up, west, north, east, south): its fixed axis and side, the axes u and v run
# along and whether their first texel is at the low end
FACE_MAP = [dict(fix=1, hi=False, u=0, u_lo=True, v=2, v_lo=False), dict(fix=1, hi=True, u=0, u_lo=True, v=2, v_lo=False),
            dict(fix=0, hi=False, u=2, u_lo=False, v=1, v_lo=True), dict(fix=2, hi=False, u=0, u_lo=True, v=1, v_lo=True),
            dict(fix=0, hi=True, u=2, u_lo=True, v=1, v_lo=True), dict(fix=2, hi=True, u=0, u_lo=False, v=1, v_lo=True)]
KEPT_FACE = 2
# a quad's corner k -> (u is the face rect's u0, v is its v0): ModelPart.Polygon's (u1, v0), (u0, v0), (u0, v1), (u1, v1)
K_UV = [(False, True), (True, True), (True, False), (False, False)]


def face_rect(uv, size, f):
    xo, yo = uv
    w, h, d = size
    return [(xo + d, yo, xo + d + w, yo + d), (xo + d + w, yo, xo + d + 2 * w, yo + d),
            (xo, yo + d, xo + d, yo + d + h), (xo + d, yo + d, xo + d + w, yo + d + h),
            (xo + d + w, yo + d, xo + 2 * d + w, yo + d + h), (xo + 2 * d + w, yo + d, xo + 2 * d + 2 * w, yo + d + h)][f]


def bounds(b):
    lo, hi = P.box_bounds(b)
    return np.array(lo, float), np.array(hi, float)


def face_corner(b, f, ua, va):
    lo, hi = bounds(b)
    m = FACE_MAP[f]
    c = np.zeros(3)
    c[m["fix"]] = hi[m["fix"]] if m["hi"] else lo[m["fix"]]
    c[m["u"]] = lo[m["u"]] if ua == m["u_lo"] else hi[m["u"]]
    c[m["v"]] = lo[m["v"]] if va == m["v_lo"] else hi[m["v"]]
    return c


def wrap(a):
    return (a + 180.0) % 360.0 - 180.0


# ------------------------------------------------------------------------------------------------- 1. poses.json
def check_file():
    spec = P.load()
    print("poses: %s" % ", ".join("%d %s" % (p["id"], p["name"]) for p in spec["poses"]))
    good = json.load(open(P.SOURCE, encoding="utf-8"))
    bad_cases = {
        "a repeated id": lambda d: d["poses"].append(dict(d["poses"][0], name="copy")),
        "a repeated name": lambda d: d["poses"].append(dict(d["poses"][0], id=60)),
        "an id past 63": lambda d: d["poses"][0].update(id=64),
        "a bend past 140": lambda d: d["poses"][0]["parts"].update(right_leg={"bend": 141}),
        "a head bending": lambda d: d["poses"][0]["parts"].update(head={"bend": 10}),
        "an unknown part": lambda d: d["poses"][0]["parts"].update(tail={}),
        "an unknown key": lambda d: d["poses"][0]["parts"].update(body={"rotaton": [0, 0, 0]}),
        "no marker_version": lambda d: d.pop("marker_version"),
        "a far offset": lambda d: d["poses"][0]["parts"].update(body={"offset": [0, 40, 0]}),
    }
    refused = 0
    for what, change in bad_cases.items():
        d = json.loads(json.dumps(good))
        change(d)
        path = os.path.join(tempfile.mkdtemp(), "poses.json")
        with open(path, "w") as f:
            json.dump(d, f)
        try:
            P.load(path)
            check(False, "poses.json with %s accepted" % what)
        except (ValueError, KeyError, TypeError):
            refused += 1
    print("poses.json: %d of %d bad files refused" % (refused, len(bad_cases)))
    return spec


# ------------------------------------------------------------------------------------------------- 2. the marker
def check_marker(spec, rng):
    defined = {p["id"] for p in spec["poses"]}
    from PIL import Image
    base = Image.new("RGBA", (64, 64), (120, 90, 60, 255))
    n = 0
    for pid in defined:
        for kind in (0, 1):
            im = P.stamp(base, pid, kind)
            check(P.parse(im.getpixel((0, 0)), im.getpixel((1, 0)), defined) == (pid, kind), "marker %d %d reads back" % (pid, kind))
            n += 1
    undefined = max(i for i in range(64) if i not in defined)
    negatives = {"no marker": ((120, 90, 60, 255), (120, 90, 60, 255)),
                 "version 3": (P.TAG + (255,), (3, 0, 0, 255)), "version 1": (P.TAG + (255,), (1, 0, 0, 255)),
                 "kind 2": (P.TAG + (255,), (2, 2, 0, 255)), "undefined id %d" % undefined: (P.TAG + (255,), (2, 0, undefined, 255)),
                 "id 64": (P.TAG + (255,), (2, 0, 64, 255)), "a clear tag": (P.TAG + (254,), (2, 0, 0, 255)),
                 "a clear second pixel": (P.TAG + (255,), (2, 0, 0, 0))}
    for what, (a, b) in negatives.items():
        check(P.parse(a, b, defined) is None, "marker with %s reads as posed" % what)
    trig = 0
    for _ in range(200000):
        a = tuple(rng.randrange(256) for _ in range(4))
        b = tuple(rng.randrange(256) for _ in range(4))
        trig += P.parse(a, b, defined) is not None
    check(trig == 0, "%d random corners read as posed" % trig)
    print("marker: %d pose x kind stamps read back; %d negatives and 200000 random corners draw vanilla" % (n, len(negatives)))


def check_skin_files(paths, spec):
    from PIL import Image
    defined = {p["id"] for p in spec["poses"]}
    for path in paths:
        im = Image.open(path).convert("RGBA")
        r = P.parse(im.getpixel((0, 0)), im.getpixel((1, 0)), defined) if im.size == (64, 64) else None
        check(r is not None, "%s carries no marker this pack defines" % path)
        if r:
            print("skin %s: pose %d (%s), kind %s" % (os.path.basename(path), r[0], next(p["name"] for p in spec["poses"] if p["id"] == r[0]),
                                                    "wide" if r[1] == 0 else "slim"))


# ------------------------------------------------------------------------------------------------- 3. dye, export
UNDYED = 0xA06540


def stitch_reads(dye, gloves, amulets, capes):
    """What the armour stitch reads from a dye: (tile, pose id or -1, gloves, amulet, cape) as armour_stitch.py's
    item_tile, worn_index, cape_index and apo_posed have them."""
    layout = dye >> 22
    # eight tile bits in every layout: bit 21 is the low-detail switch in layouts 0 to 2, the pose's in layout 3
    tile = (dye >> 13) & 255 if layout == 3 or (dye != UNDYED and layout <= 2) else 0
    pose = ((dye >> 21) & 1) << 5 | ((dye >> 8) & 31) if layout == 3 else -1
    if layout == 3:
        i = dye & 255
        return tile, pose, i if i < gloves else -1, i if i < amulets else -1, i if i < capes else -1
    return tile, pose, None, None, None


def count_shows(code):
    """build_shaders.py's COUNT_VERTEX_END: whether a slot draws a count or frame for this dye."""
    if (code >> 22) == 1:
        code = (code & 4096) | 4095
    return not (code == UNDYED or (code >> 22) != 0 or ((code & 4095) == 4095 and ((code >> 12) & 1) == 0))


def check_dye(export):
    gloves, amulets, capes = len(export["gloves"]), len(export["amulets"]), len(export["capes"])
    bad = total = 0
    for pose in range(64):
        for tile in (0, 1, 48, 94, 115, 200, 255):
            for index in list(range(0, 256, 7)) + [254, 255]:
                d = P.dye(tile, pose, index)
                total += 1
                bad += P.undye(d) != (3, tile, pose, index)
                bad += eval(P.DYE_TEXT, {}, {"pose": pose, "tile": tile, "index": index}) != d
                t, r, g, a, c = stitch_reads(d, gloves, amulets, capes)
                bad += (t, r) != (tile, pose) or g != (index if index < gloves else -1) or a != (index if index < amulets else -1) \
                    or c != (index if index < capes else -1)
                bad += d == UNDYED or count_shows(d) or d > 0xFFFFFF
    check(bad == 0, "dye round trip: %d of %d wrong" % (bad, total))
    check(export["dye"] == P.DYE_TEXT, "export: the dye's text")
    for d in (0, UNDYED, 1 << 22 | 94 << 13 | 4095, 2 << 22 | 48 << 13 | 1027, 511 << 13 | 4095, 0x3FFFFF):
        check(stitch_reads(d, gloves, amulets, capes)[1] == -1 and P.undye(d) is None, "dye %06x reads as posed" % d)
    for args in ((256, 0, 0), (0, 64, 0), (0, 0, 256), (-1, 0, 0)):
        try:
            P.dye(*args)
            check(False, "dye%s accepted" % (args,))
        except ValueError:
            pass
    # the armour stitch leaves a posed piece to armour_posed only through apo_posed, which reads the same bits
    test = P.armour_glsl()
    check("int apo_posed(vec4 color, int corner)" in test and "((dye >> 21) & 1) << 5 | ((dye >> 8) & 31)" in test, "the posed test's reading")
    print("dye: %d posed dyes round trip (pose ids 0-63, tiles to 255, indices to 255), the formula text agreeing; "
          "layouts 0-2 read as before" % total)


def glsl_array(text, name):
    m = re.search(r"const \w+ %s\[\d+\] = \w+\[\d*\]\(([^;]*)\);" % name, text)
    return m.group(1) if m else None


def check_export(spec):
    import armour_looks
    path = os.path.join(tempfile.mkdtemp(), "poses.json")
    P.export(path, spec)
    export = json.load(open(path, encoding="utf-8"))
    check(export["format"] == 2 and export["marker"] == {"version": 2, "tag": [80, 79, 83], "kinds": {"wide": 0, "slim": 1}},
          "export: format and marker")
    check([p["id"] for p in export["poses"]] == [p["id"] for p in spec["poses"]]
          and all(set(p) == {"id", "name", "description"} for p in export["poses"]), "export: poses")
    check(set(export) == {"format", "marker", "dye", "bare_tiles", "poses", "gloves", "amulets", "capes", "heads"}, "export: keys %s" % sorted(export))
    text = armour_looks.glsl()
    for kind, name, items in (("gloves", "MS_GLOVES_NUMBER", armour_looks.gloves()),
                              ("amulets", "MS_AMULET_NUMBER", armour_looks.amulets()),
                              ("capes", "MS_CAPE_NUMBER", armour_looks.capes())):
        arr = glsl_array(text, name)
        shader = [int(x) for x in arr.split(",")] if arr else []
        numbers = export[kind]
        check(numbers == sorted(items) == (shader if items else []), "%s: export order differs from the shader's" % kind)
        check(len(numbers) <= P.MAX_INDEX + 1, "%s: %d items, past the index's room" % (kind, len(numbers)))
        print("export: %s %d, index 0 = %s, last = %s, the same order as %s" % (kind, len(numbers), numbers[0] if numbers else "-",
                                                                             numbers[-1] if numbers else "-", name))
    return export


# ------------------------------------------------------------------------------------------------- 4. tables
CLIENT_GROUPS = (8, 18, 32, 42, 63, 69, 84, 88, 97)


def floats(text):
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", re.sub(r"\b(i?vec\d|mat3|int|float)\b", "", text))]


def check_tables(spec):
    worst = 0.0
    for form in CLIENT_GROUPS:
        c = P.client(form)
        g = P.skin_glsl(form, spec)
        n = max(p["id"] for p in spec["poses"]) + 1
        check(int(re.search(r"#define MSP_NPOSE (\d+)", g).group(1)) == n, "%d: MSP_NPOSE" % form)
        check(abs(float(re.search(r"#define MSP_LIFT (\S+)", g).group(1)) - c["lift"]) < 1e-6, "%d: MSP_LIFT" % form)
        defined = floats(glsl_array(g, "MSP_DEFINED"))
        check(defined == [1.0 if any(p["id"] == i for p in spec["poses"]) else 0.0 for i in range(n)], "%d: MSP_DEFINED" % form)
        rot = floats(glsl_array(g, "MSP_ROT"))
        sph = floats(glsl_array(g, "MSP_SPHERE"))
        for pose in spec["poses"]:
            for p in range(6):
                R = np.array(P.upper_matrix(pose["parts"][p]))
                got = np.array(rot[(pose["id"] * 6 + p) * 9:(pose["id"] * 6 + p) * 9 + 9]).reshape(3, 3).T
                worst = max(worst, float(np.abs(got - R).max()))
                for kind in (0, 1):
                    pts = np.array(P.part_points(kind, pose, p))
                    s = sph[((kind * n + pose["id"]) * 6 + p) * 4:((kind * n + pose["id"]) * 6 + p) * 4 + 4]
                    d = np.linalg.norm(pts - np.array(s[:3]), axis=1).max()
                    check(d <= s[3] + 1e-4, "%d: %s part %d kind %d sphere misses a corner by %.4f" % (form, pose["name"], p, kind, d - s[3]))
    check(worst < 1e-5, "MSP_ROT differs by %g" % worst)
    import build_shaders as B
    cache = os.path.join(P.ROOT, "cache", "mc_shaders")
    done = []
    if os.path.isdir(cache):
        for name in sorted(os.listdir(cache)):
            if not name.endswith(".pose.json"):
                continue
            data = json.load(open(os.path.join(cache, name), encoding="utf-8"))
            if not data["files"]:
                continue
            patched = B.patch_pose(data["files"], data["format"])
            if check(patched is not None, "patch_pose refuses %s" % name):
                done.append(name[:-len(".pose.json")])
                fsh = next(t for n_, t in patched.items() if n_.endswith(".fsh"))
                check(fsh.count("msp_sample(texture(Sampler0, texCoord0))") >= 1 and "gl_FragDepth = mspDepth" in fsh, "%s: fragment step" % name)
    print("tables: %d client groups (formats %s), turns within %.1e, every sphere holds its part's corners; patch_pose takes "
          "%d cached releases%s" % (len(CLIENT_GROUPS), ", ".join(map(str, CLIENT_GROUPS)), worst, len(done),
                                    "" if done else " (no cache/mc_shaders: run build_shaders.py once)"))


# ------------------------------------------------------------------------------------------------- 5. the vertex stage
def bob(part, age):
    sg = 1.0 if part == 2 else -1.0
    return sg * math.sin(age * 0.067) * 0.05, sg * (math.cos(age * 0.09) * 0.05 + 0.05)


def frame(c, kind, yaw, age, w2s):
    """Every vertex Minecraft draws for the riding player: (box, face, uv, corner k, drawn position, drawn normal),
    and the true origin E (camera relative, world axes), Q and the scale."""
    s = c["scale"] / 16.0
    E = np.array([0.37, 1.13, -0.21])
    Q = ry(math.radians(180.0 - yaw)) @ F
    Rp = []
    for part in range(6):
        r = list(c["rot"][part])
        if part in (2, 3):
            dx, dz = bob(part, age)
            r[0] += dx
            r[2] += dz
        Rp.append(euler(r))
    out = []
    for bi, b in enumerate(P.boxes(kind)):
        part = b["part"]
        for f in range(6):
            u0, v0, u1, v1 = face_rect(b["uv"], b["size"], f)
            for k, (ua, va) in enumerate(K_UV):
                cc = face_corner(b, f, ua, va)
                Pw = E + Q @ (s * (np.array(c["pivot"][part]) + Rp[part] @ cc - T))
                # normals packed into bytes, truncated (1.18.2's vertex format)
                N = np.trunc(np.clip(w2s @ (Q @ (Rp[part] @ np.array(FACE_N[f], float))), -1, 1) * 127.0) / 127.0
                out.append((bi, f, ((u0 if ua else u1), (v0 if va else v1)), k, w2s @ Pw, N))
    return out, E, Q, s


def vertex(c, kind, uv, k, pos, nrm, w2s):
    """msp_vertex's choice of face and what it works out, line for line: None (dropped) or (part, ua, va, yaw, origin,
    Q) in vertex space."""
    nw = w2s.T @ (nrm / np.linalg.norm(nrm))
    ua, va = K_UV[k]
    bx = P.boxes(kind)
    inner, _ = P.inner_outer()
    part = -1
    for i in range(6):
        b = bx[inner[i]]
        o, sz = b["uv"], b["size"]
        want = (o[0] if ua else o[0] + sz[2], o[1] + sz[2] if va else o[1] + sz[2] + sz[1])
        if tuple(uv) != want or abs(nw[1] - P.expected_up(c, i)) > 0.12:
            continue
        part = i
    if part < 0:
        return None
    b = bx[inner[part]]
    r = list(c["rot"][part])
    if part in (2, 3):
        r[2] = math.asin(max(-1.0, min(1.0, nw[1])))
    Rb = euler(r)
    u = F @ Rb @ np.array([-1.0, 0, 0])
    yaw = math.pi - (math.atan2(nw[0], nw[2]) - math.atan2(u[0], u[2]))
    Q = w2s @ ry(math.pi - yaw) @ F
    lo, hi = bounds(b)
    cc = np.array([lo[0], lo[1] if va else hi[1], hi[2] if ua else lo[2]])
    sc = c["scale"] / 16.0
    origin = pos - sc * (Q @ (np.array(c["pivot"][part]) + Rb @ cc - T))
    return part, ua, va, math.degrees(yaw) % 360.0, origin, Q


def lift_px(c):
    return np.array([0, c["lift"] * 16.0 / c["scale"], 0])


def cameras(E):
    feet = E + np.array([0, 0.62, 0])
    cams = {}
    for name, dist, h in (("near", 0.9, 0.5), ("mid", 3.0, 0.6), ("far", 24.0, 1.0), ("above", 1.2, 2.6),
                          ("below", 1.5, -0.6), ("grazing", 2.5, 0.05), ("inside", 0.08, 0.35)):
        for a in range(0, 360, 30):
            ar = math.radians(a)
            cams["%s_%d" % (name, a)] = feet + np.array([dist * math.sin(ar), h, dist * math.cos(ar)])
    return cams


def project(p, eye, fwd, right, up):
    v = p - eye
    z = v @ fwd
    return np.array([v @ right / z, v @ up / z]), z


def inside(poly, q):
    sgn = 0
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        cr = (b[0] - a[0]) * (q[1] - a[1]) - (b[1] - a[1]) * (q[0] - a[0])
        if abs(cr) < 1e-12:
            continue
        s_ = 1 if cr > 0 else -1
        if sgn == 0:
            sgn = s_
        elif s_ != sgn:
            return False
    return True


def survey(form, kind, spec, yaws, ages, views, card_yaws):
    c = P.client(form)
    res = dict(n=0, kept_wrong=0, missing=0, yaw_err=0.0, org_err=0.0, spread=0.0, card_n=0, card_bad=0, fallback=0, bad=set())
    sph = {(pose["id"], p): P.bound_sphere(kind, pose, p) for pose in spec["poses"] for p in range(6)}
    pts = {(pose["id"], p): np.array(P.part_points(kind, pose, p)) for pose in spec["poses"] for p in range(6)}
    bx = P.boxes(kind)
    for yaw in yaws:
        for age in ages:
            for vi, w2s in enumerate(views):
                verts, E, Qt, s = frame(c, kind, yaw, age, w2s)
                per = {}
                for bi, f, uv, k, Pv, N in verts:
                    res["n"] += 1
                    r = vertex(c, kind, uv, k, Pv, N, w2s)
                    b = bx[bi]
                    truth = not b["overlay"] and f == KEPT_FACE
                    if r is None:
                        res["missing"] += truth
                        continue
                    part, ua, va, yd, Ev, Qv = r
                    if not truth or part != b["part"]:
                        res["kept_wrong"] += 1
                        continue
                    per.setdefault(part, []).append((ua, va, yd, w2s.T @ Ev, w2s.T @ Qv))
                for part, vs in per.items():
                    if not check(len(vs) == 4 and len({(a, b_) for a, b_, *_ in vs}) == 4, "%d part %d: not 4 corners" % (form, part)):
                        continue
                    res["yaw_err"] = max(res["yaw_err"], max(abs(wrap(v[2] - yaw)) for v in vs))
                    res["org_err"] = max(res["org_err"], max(np.linalg.norm(v[3] - E) for v in vs) / s)
                    res["spread"] = max(res["spread"], max(np.linalg.norm(a[3] - b_[3]) for a in vs for b_ in vs) / s)
                    if vi != 0 or yaw not in card_yaws:
                        continue
                    for pose in spec["poses"]:
                        c0, r0 = sph[pose["id"], part]
                        true_w = [E + s * (Qt @ (q - T - lift_px(c))) for q in pts[pose["id"], part]]
                        for cname, eye in cameras(E).items():
                            res["card_n"] += 1
                            corners = []
                            for ua, va, _, Ev, Qv in vs:
                                C = Ev + s * (Qv @ (np.array(c0) - T - lift_px(c)))
                                rp = s * (r0 + 0.5)
                                v = C - eye
                                d = np.linalg.norm(v)
                                if d - rp <= 0.1:
                                    corners = None
                                    break
                                # the screen's x axis (the camera looking level at the NPC)
                                look = (E + np.array([0, 0.62, 0])) - eye
                                look[1] = 0.0 if np.linalg.norm(look[[0, 2]]) > 1e-3 else look[1]
                                cr = np.cross(look / np.linalg.norm(look), [0, 1.0, 0])
                                cr = cr / np.linalg.norm(cr) if np.linalg.norm(cr) > 1e-6 else np.array([1.0, 0, 0])
                                fwd = v / d
                                right = cr - fwd * (cr @ fwd)
                                right /= np.linalg.norm(right)
                                up = np.cross(right, fwd)
                                corners.append((ua, va, C - fwd * rp + ((-1 if ua else 1) * right + (-1 if va else 1) * up) * rp))
                            if corners is None:
                                res["fallback"] += 1
                                continue
                            mid = sum(cc[2] for cc in corners) / 4
                            fwd = (mid - eye) / np.linalg.norm(mid - eye)
                            up0 = np.array([0, 1.0, 0]) if abs(fwd[1]) < 0.9 else np.array([1.0, 0, 0])
                            right = np.cross(fwd, up0)
                            right /= np.linalg.norm(right)
                            up = np.cross(right, fwd)
                            order = sorted(corners, key=lambda cc: K_UV.index((cc[0], cc[1])))
                            poly, ok = [], True
                            for _, _, cc in order:
                                p2, z = project(cc, eye, fwd, right, up)
                                ok &= z > 0
                                poly.append(p2)
                            for tp in true_w:
                                p2, z = project(tp, eye, fwd, right, up)
                                if z <= 0 or not ok or not inside(poly, p2):
                                    res["card_bad"] += 1
                                    res["bad"].add((pose["name"], P.PARTS[part], cname.split("_")[0]))
                                    break
    return res


def views_for(c):
    if c["model_space"]:
        return [np.eye(3)]
    rng = random.Random(3)
    return [np.eye(3)] + [rx(rng.uniform(-1.2, 1.2)) @ ry(rng.uniform(-3.1, 3.1)) for _ in range(2)]


def check_vertex(spec, full):
    yaws = [k * 360.0 / 256 for k in range(0, 256, 1 if full else 8)] + [22.5, 99.84, 292.5]
    card_yaws = set(yaws[::4 if full else 2] + yaws[-3:])
    ages = [i * 997.0 / 24 for i in range(0, 24, 3 if full else 6)]
    for form in (8, 97):
        c = P.client(form)
        for kind in (0, 1):
            r = survey(form, kind, spec, yaws, ages, views_for(c), card_yaws)
            check(r["kept_wrong"] == 0 and r["missing"] == 0, "format %d kind %d: faces kept wrongly %d, missed %d"
                  % (form, kind, r["kept_wrong"], r["missing"]))
            check(r["yaw_err"] < 1.0 and r["org_err"] < 1.0, "format %d kind %d: yaw %.3f, origin %.3f px off" % (form, kind, r["yaw_err"], r["org_err"]))
            check(r["card_bad"] == 0, "format %d kind %d: %d cards miss part of their part %s" % (form, kind, r["card_bad"], sorted(r["bad"])[:6]))
            print("vertex %s (format %d, lift %.5f) %s: %d vertices, kept wrongly %d, missed %d; yaw err %.4f deg, origin err %.4f px, "
                  "4-vertex spread %.4f px; cards %d (whole screen %d), not covering %d"
                  % ("view space" if not c["model_space"] else "world axes", form, c["lift"], "wide" if kind == 0 else "slim",
                     r["n"], r["kept_wrong"], r["missing"], r["yaw_err"], r["org_err"], r["spread"], r["card_n"], r["fallback"],
                     r["card_bad"]))


# ------------------------------------------------------------------------------------------------- 6. the fragment stage
class Seg:
    def __init__(self, part, Mx, b, side, bend):
        self.part, self.Mx, self.b, self.side, self.bend = part, np.array(Mx), np.asarray(b, float), side, bend
        self.t = math.tan(bend / 2.0)
        self.hy = P.HINGE_Y.get(part, 0.0)


def model_segments(pose, p):
    """The posed part as this check models it (independently of the shader's tables): numpy, its own mitre."""
    part = pose["parts"][p]
    R = euler([math.radians(a) for a in part["rotation"]]) @ ry(math.radians(part["twist"]))
    base = np.array(P.POSE_PIVOT[p], float) + np.array(part["offset"])
    if p not in P.LIMBS:
        return [Seg(p, R, base, -1, 0.0)]
    bend = math.radians(part["bend"])
    B = rx(bend)
    H = np.array([0.0, P.HINGE_Y[p], 0.0])
    return [Seg(p, R, base, 0, bend), Seg(p, R @ B, base + R @ (H - B @ H), 1, bend)]


def caster(skin, kind, pose, part, E, Q, s, lift, eye, dv):
    """The first texel at least 0.1 opaque along the ray from eye (world): (distance, rgba) or None."""
    best = None
    A = Q * s
    t0 = E + A @ (-T - lift)
    for seg in model_segments(pose, part):
        Mi = np.linalg.inv(seg.Mx) @ np.linalg.inv(A)
        o = Mi @ (eye - t0) - np.linalg.inv(seg.Mx) @ seg.b
        d = Mi @ dv
        for b in P.boxes(kind):
            if b["part"] != part:
                continue
            lo, hi = bounds(b)
            with np.errstate(divide="ignore", invalid="ignore"):
                ta, tb = (lo - o) / d, (hi - o) / d
            tmin, tmax = np.minimum(ta, tb), np.maximum(ta, tb)
            tin, tout = np.nanmax(tmin), np.nanmin(tmax)
            if not (tin < tout and tout > 0):
                continue
            for t, ax in ((tin, int(np.nanargmax(tmin))), (tout, int(np.nanargmin(tmax)))):
                if t <= 0 or (best and t >= best[0]):
                    continue
                h = o + d * t
                if seg.side >= 0:
                    y, z = h[1] - seg.hy, h[2]
                    if not ((y <= -z * seg.t + 1e-4) if seg.side == 0 else (y >= z * seg.t - 1e-4)):
                        continue
                hi_side = abs(h[ax] - hi[ax]) < abs(h[ax] - lo[ax])
                f = next(i for i, m in enumerate(FACE_MAP) if m["fix"] == ax and m["hi"] == hi_side)
                q = h.copy()
                if seg.side >= 0 and f in (3, 5):
                    if seg.side == 0:
                        cut = seg.hy - h[2] * seg.t
                        q[1] = lo[1] + (h[1] - lo[1]) * (seg.hy - lo[1]) / max(cut - lo[1], 1e-6)
                    else:
                        cut = seg.hy + h[2] * seg.t
                        q[1] = hi[1] - (hi[1] - h[1]) * (hi[1] - seg.hy) / max(hi[1] - cut, 1e-6)
                m = FACE_MAP[f]
                u0, v0, u1, v1 = face_rect(b["uv"], b["size"], f)
                a0u, a1u = (lo[m["u"]], hi[m["u"]]) if m["u_lo"] else (hi[m["u"]], lo[m["u"]])
                a0v, a1v = (lo[m["v"]], hi[m["v"]]) if m["v_lo"] else (hi[m["v"]], lo[m["v"]])
                tu = min(max(int(math.floor(u0 + (q[m["u"]] - a0u) / (a1u - a0u) * (u1 - u0))), u0), u1 - 1)
                tv = min(max(int(math.floor(v0 + (q[m["v"]] - a0v) / (a1v - a0v) * (v1 - v0))), v0), v1 - 1)
                col = skin[tv, tu]
                if col[3] / 255.0 >= 0.1:
                    best = (t, col)  # dv is a unit vector: t is the distance
    return best


def trace(skin, kind, pose, c, rayPt, origin, Q, part, eye, cutout=0.1):
    """msp_trace, line for line: (hit point, rgba) or None."""
    bx = P.boxes(kind)
    inner, outer = P.inner_outer()
    sc = c["scale"] / 16.0
    Ru = np.array(P.upper_matrix(pose["parts"][part]))
    base = np.array(P.POSE_PIVOT[part]) + np.array(pose["parts"][part]["offset"]) - T - lift_px(c)
    Mi = Ru.T @ Q.T / sc
    o0 = Mi @ (eye - origin) - Ru.T @ base
    d0 = Mi @ (rayPt - eye)
    limb = part >= 2
    b_ = math.radians(pose["parts"][part]["bend"]) if limb else 0.0
    bd = (math.cos(b_), math.sin(b_), math.tan(b_ / 2)) if limb else (1.0, 0.0, 0.0)
    B = np.array([[1, 0, 0], [0, bd[0], -bd[1]], [0, bd[1], bd[0]]])
    hy = 6.0 if part >= 4 else 4.0
    H = np.array([0, hy, 0.0])
    best, out = 1e30, None
    for s in range(2):
        if s == 1 and not limb:
            break
        o = o0 if s == 0 else H + B.T @ (o0 - H)
        d = d0 if s == 0 else B.T @ d0
        for k in range(2):
            bi = outer[part] if k == 0 else inner[part]
            b = bx[bi]
            lo = np.array(b["min"], float) - b["grow"]
            hi = np.array(b["min"], float) + np.array(b["size"], float) + b["grow"]
            with np.errstate(divide="ignore", invalid="ignore"):
                inv = 1.0 / d
            ta, tb = (lo - o) * inv, (hi - o) * inv
            tn, tf = np.minimum(ta, tb), np.maximum(ta, tb)
            t0, t1 = tn.max(), tf.min()
            if not (t0 < t1 and t1 > 0):
                continue
            a0 = 0 if tn[0] >= tn[1] and tn[0] >= tn[2] else (1 if tn[1] >= tn[2] else 2)
            a1 = 0 if tf[0] <= tf[1] and tf[0] <= tf[2] else (1 if tf[1] <= tf[2] else 2)
            for e in range(2):
                t = t0 if e == 0 else t1
                if t <= 0 or t >= best:
                    continue
                a = a0 if e == 0 else a1
                high = d[a] > 0 if e == 1 else d[a] < 0
                f = (4 if high else 2) if a == 0 else ((1 if high else 0) if a == 1 else (5 if high else 3))
                h = o + d * t
                q = h.copy()
                if limb:
                    yy, zt = h[1] - hy, h[2] * bd[2]
                    if (yy > 1e-4 - zt) if s == 0 else (yy < zt - 1e-4):
                        continue
                    if f in (3, 5):
                        if s == 0:
                            q[1] = lo[1] + (h[1] - lo[1]) * (hy - lo[1]) / max(hy - zt - lo[1], 1e-4)
                        else:
                            q[1] = hi[1] - (hi[1] - h[1]) * (hi[1] - hy) / max(hi[1] - hy - zt, 1e-4)
                # msp_texel
                o_, (w, ht, dp) = b["uv"], b["size"]
                if f == 0:
                    r = (o_[0] + dp, o_[1], o_[0] + dp + w, o_[1] + dp); fu = (q[0] - lo[0]) / (hi[0] - lo[0]); fv = (hi[2] - q[2]) / (hi[2] - lo[2])
                elif f == 1:
                    r = (o_[0] + dp + w, o_[1], o_[0] + dp + 2 * w, o_[1] + dp); fu = (q[0] - lo[0]) / (hi[0] - lo[0]); fv = (hi[2] - q[2]) / (hi[2] - lo[2])
                elif f == 2:
                    r = (o_[0], o_[1] + dp, o_[0] + dp, o_[1] + dp + ht); fu = (hi[2] - q[2]) / (hi[2] - lo[2]); fv = (q[1] - lo[1]) / (hi[1] - lo[1])
                elif f == 3:
                    r = (o_[0] + dp, o_[1] + dp, o_[0] + dp + w, o_[1] + dp + ht); fu = (q[0] - lo[0]) / (hi[0] - lo[0]); fv = (q[1] - lo[1]) / (hi[1] - lo[1])
                elif f == 4:
                    r = (o_[0] + dp + w, o_[1] + dp, o_[0] + 2 * dp + w, o_[1] + dp + ht); fu = (q[2] - lo[2]) / (hi[2] - lo[2]); fv = (q[1] - lo[1]) / (hi[1] - lo[1])
                else:
                    r = (o_[0] + 2 * dp + w, o_[1] + dp, o_[0] + 2 * dp + 2 * w, o_[1] + dp + ht); fu = (hi[0] - q[0]) / (hi[0] - lo[0]); fv = (q[1] - lo[1]) / (hi[1] - lo[1])
                tx = min(max(int(math.floor(r[0] + fu * (r[2] - r[0]))), r[0]), r[2] - 1)
                ty = min(max(int(math.floor(r[1] + fv * (r[3] - r[1]))), r[1]), r[3] - 1)
                col = skin[ty, tx]
                if col[3] / 255.0 < cutout:
                    continue
                best = t
                hm = h if s == 0 else H + B @ (h - H)
                out = (origin + sc * (Q @ (base + Ru @ hm)), col)
    return out


def test_skin(kind, rng):
    """A skin with every texel its own colour (a wrong texel shows), the outer layer's faces half clear."""
    a = np.zeros((64, 64, 4), np.uint8)
    for y in range(64):
        for x in range(64):
            a[y, x] = (x * 4, y * 4, (x * 7 + y * 13) % 256, 255)
    for b in P.boxes(kind):
        if b["overlay"]:
            for f in range(6):
                u0, v0, u1, v1 = face_rect(b["uv"], b["size"], f)
                for y in range(v0, v1):
                    for x in range(u0, u1):
                        if rng.random() < 0.5:
                            a[y, x, 3] = 0
    return a


def check_fragment(spec, rng, n_rays):
    for form in (8, 97):
        c = P.client(form)
        for kind in (0, 1):
            skin = test_skin(kind, rng)
            res = dict(n=0, agree=0, hitmiss=0, dist=0, colour=0, worst=0.0)
            per = {}
            for pose in spec["poses"]:
                yaw = rng.uniform(0, 360)
                Q = ry(math.radians(180.0 - yaw)) @ F
                s = c["scale"] / 16.0
                origin = np.array([0.3, 1.2, -0.2])
                bad = 0
                for part in range(6):
                    c0, r0 = P.bound_sphere(kind, pose, part)
                    C = origin + s * (Q @ (np.array(c0) - T - lift_px(c)))
                    for _ in range(n_rays):
                        dirv = np.array([rng.gauss(0, 1) for _ in range(3)])
                        dirv /= np.linalg.norm(dirv)
                        eye = C + dirv * rng.uniform(0.6, 3.0)
                        tgt = C + np.array([rng.uniform(-1, 1) for _ in range(3)]) * s * r0
                        dv = (tgt - eye) / np.linalg.norm(tgt - eye)
                        want = caster(skin, kind, pose, part, origin, Q, s, lift_px(c), eye, dv)
                        got = trace(skin, kind, pose, c, eye + dv * 0.37, origin, Q, part, eye)
                        res["n"] += 1
                        if (got is None) != (want is None):
                            res["hitmiss"] += 1
                            bad += 1
                        elif got is None:
                            res["agree"] += 1
                        elif abs(np.linalg.norm(got[0] - eye) - want[0]) > 1e-4:
                            res["dist"] += 1
                            res["worst"] = max(res["worst"], abs(np.linalg.norm(got[0] - eye) - want[0]))
                            bad += 1
                        elif tuple(got[1]) != tuple(want[1]):
                            res["colour"] += 1
                            bad += 1
                        else:
                            res["agree"] += 1
                per[pose["name"]] = bad
            check(res["agree"] == res["n"], "fragment format %d kind %d: %d of %d rays differ %s" % (form, kind, res["n"] - res["agree"], res["n"], per))
            print("fragment format %d %s: %d rays, agree %d; hit/miss differ %d, distance %d (worst %.2g), colour %d"
                  % (form, "wide" if kind == 0 else "slim", res["n"], res["agree"], res["hitmiss"], res["dist"], res["worst"], res["colour"]))


# ------------------------------------------------------------------------------------------------- 7. the armour
# The posed wearers' armour stitch (poses.py's armour_posed), its vertex and fragment stages run here line for line
# against Minecraft's own armour model, built as ModelPart.Cube builds it (mirrored left limbs included) and drawn by
# the rider's pose, and against an independent ray caster of the posed flat looks.
def cube_polys(mn, size, grow, uv, mirror):
    """ModelPart.Cube's six polygons: (face name, [(position, (u, v) in texture pixels)] in Minecraft's vertex order,
    the face's normal), mirrored as Cube and Polygon mirror them."""
    x, y, z = mn
    w, h, d = size
    g = grow if isinstance(grow, tuple) else (grow, grow, grow)
    f, f1, f2 = x + w, y + h, z + d
    x, y, z, f, f1, f2 = x - g[0], y - g[1], z - g[2], f + g[0], f1 + g[1], f2 + g[2]
    if mirror:
        x, f = f, x
    v7, v, v1, v2 = (x, y, z), (f, y, z), (f, f1, z), (x, f1, z)
    v3, v4, v5, v6 = (x, y, f2), (f, y, f2), (f, f1, f2), (x, f1, f2)
    u, vv = uv
    f4, f5, f6, f7, f8, f9 = u, u + d, u + d + w, u + d + w + w, u + d + w + d, u + d + w + d + w
    f10, f11, f12 = vv, vv + d, vv + d + h
    polys = [("down", [v4, v3, v7, v], f5, f10, f6, f11, (0, -1, 0)), ("up", [v1, v2, v6, v5], f6, f11, f7, f10, (0, 1, 0)),
             ("west", [v7, v3, v6, v2], f4, f11, f5, f12, (-1, 0, 0)), ("north", [v, v7, v2, v1], f5, f11, f6, f12, (0, 0, -1)),
             ("east", [v4, v, v1, v5], f6, f11, f8, f12, (1, 0, 0)), ("south", [v3, v4, v5, v6], f8, f11, f9, f12, (0, 0, 1))]
    out = []
    for name, vs, u0, v0, u1, v1, n in polys:
        verts = list(zip(vs, [(u1, v0), (u0, v0), (u0, v1), (u1, v1)]))
        if mirror:
            verts.reverse()
            n = (-n[0], n[1], n[2])
        out.append((name, verts, n))
    return out


PIECE_OF = {(1, 1): 0, (1, 2): 0, (1, 3): 0, (1, 4): 2, (1, 5): 2, (2, 1): 1, (2, 4): 1, (2, 5): 1}


def armour_frame(c, yaw, age, w2s):
    """Every vertex of a riding wearer's chestplate, leggings and boots (both armour layers' models): (piece, part,
    face name, column texture pixel, corner k, drawn position, drawn normal), the true origin E and Q."""
    s = c["scale"] / 16.0
    E = np.array([0.37, 1.13, -0.21])
    Q = ry(math.radians(180.0 - yaw)) @ F
    Rp = {}
    for part in range(1, 6):
        r = list(c["rot"][part])
        if part in (2, 3):
            dx, dz = bob(part, age)
            r[0] += dx
            r[2] += dz
        Rp[part] = euler(r)
    out = []
    for (layer, part), piece in PIECE_OF.items():
        mn, size, uv = P.ARMOUR_BOX[part]
        for name, verts, n in cube_polys(mn, size, P.VANILLA_GROW[layer][part], uv, part in P.MIRRORED):
            N = np.trunc(np.clip(w2s @ (Q @ (Rp[part] @ np.array(n, float))), -1, 1) * 127.0) / 127.0
            for k, (vpos, vuv) in enumerate(verts):
                Pw = E + Q @ (s * (np.array(c["pivot"][part]) + Rp[part] @ np.array(vpos, float) - T))
                out.append((piece, layer, part, name, vuv, k, w2s @ Pw, N))
    return out, E, Q, s


def expected_face(piece, part, name):
    """The kept face (ARMOUR_FACES index) Minecraft's polygon is, or -1: a west column is the WEST polygon (which a
    mirrored box puts on its east side), an east column the EAST one."""
    for i, (pc, pt, polygon, card) in enumerate(P.ARMOUR_FACES):
        if pc == piece and pt == part and name == P.POLYGONS[polygon]:
            return i
    return -1


def apo_vertex(c, layer, px, k, pos, nrm, w2s):
    """armour_posed.vert.glsl's choice of face and what it works out, line for line: None (hidden) or (kept face, card
    part, origin, turn, Q)."""
    nw = w2s.T @ (nrm / np.linalg.norm(nrm))
    first = 3 if layer == 2 else (6 if px[0] < 16.0 and px[1] > 15.5 else 0)
    kept, ua, va = -1, False, False
    for i in range(3):
        f = first + i
        piece, part, polygon, card = P.ARMOUR_FACES[f]
        r = P.face_rect(part, polygon)
        kk = 3 - k if part in P.MIRRORED else k
        a, b = kk in (1, 2), kk <= 1
        if tuple(px) != ((r[0] if a else r[2]), (r[1] if b else r[3])) or abs(nw[1] - P.armour_face_up(c, part, polygon)) > 0.03:
            continue
        kept, ua, va = f, a, b
    if kept < 0:
        return None
    piece, fp, poly, part = P.ARMOUR_FACES[kept]
    mirrored = fp in P.MIRRORED
    Rb = euler(c["rot"][fp])
    u = Rb @ np.array(P.face_normal(fp, poly), float)
    a = math.atan2(nw[0], nw[2]) - math.atan2(-u[0], u[2])
    turn = int(round((a / (2 * math.pi)) % 1.0 * 256.0)) & 255
    at = turn * 2 * math.pi / 256.0
    Q = w2s @ ry(at) @ F
    lo, hi = (np.array(x, float) for x in P.vanilla_box(P.PIECE_LAYER[piece], fp))
    corner = np.array([0.0, lo[1] if va else hi[1], 0.0])
    if poly < 2:
        corner[0] = lo[0] if (poly == 0) != mirrored else hi[0]
        corner[2] = hi[2] if ua != (poly == 1) else lo[2]
    else:
        corner[0] = lo[0] if (ua != mirrored) != (poly == 3) else hi[0]
        corner[2] = lo[2] if poly == 2 else hi[2]
    sc = c["scale"] / 16.0
    origin = pos - sc * (Q @ (np.array(c["pivot"][fp]) + Rb @ corner - T))
    return kept, part, origin, turn, Q


def armour_flat_sphere(pose, piece, part, amulet_out):
    return P.flat_sphere(pose, piece, part, amulet_out)


def armour_card(C, rp, eye, up, k):
    """The card's corner k as armour_posed.vert.glsl puts it."""
    d = np.linalg.norm(C - eye)
    fwd = (C - eye) / max(d, 1e-6)
    right = np.cross(fwd, up)
    if np.linalg.norm(right) > 1e-3:
        right /= np.linalg.norm(right)
    else:
        right = np.cross(fwd, [1.0, 0, 0] if abs(fwd[0]) < 0.9 else [0, 0, 1.0])
        right /= np.linalg.norm(right)
    above = np.cross(right, fwd)
    h = rp * d / math.sqrt(d * d - rp * rp) + P.SCALE / 16.0 * 0.25 if d > rp * 1.05 else 40.0 * rp
    sg = (1.0 if k in (0, 3) else -1.0, 1.0 if k <= 1 else -1.0)
    return C + (right * sg[0] + above * sg[1]) * h


def survey_armour(form, spec, yaws, ages, views, card_yaws, amulet_out):
    c = P.client(form)
    res = dict(n=0, kept_wrong=0, missing=0, yaw_err=0.0, org_err=0.0, skin_org=0.0, skin_yaw=0.0, card_n=0, card_bad=0,
               plane_err=0.0, ccw_bad=0, bad=set(), cards=0)
    for yaw in yaws:
        for age in ages:
            for vi, w2s in enumerate(views):
                verts, E, Qt, s = armour_frame(c, yaw, age, w2s)
                # the skin's own reading of the same rider (its kept faces), for armour and skin to agree
                skin_verts, _, _, _ = frame(c, 0, yaw, age, w2s)
                skin = {}
                for bi, f, uv, k, Pv, N in skin_verts:
                    r = vertex(c, 0, uv, k, Pv, N, w2s)
                    if r is not None:
                        skin.setdefault(r[0], []).append((r[3], w2s.T @ r[4]))
                per = {}
                for piece, layer, part, name, px, k, Pv, N in verts:
                    res["n"] += 1
                    truth = expected_face(piece, part, name)
                    r = apo_vertex(c, layer, px, k, Pv, N, w2s)
                    if r is None:
                        res["missing"] += truth >= 0
                        continue
                    kept, cpart, Ev, turn, Qv = r
                    if kept != truth:
                        res["kept_wrong"] += 1
                        continue
                    per.setdefault(kept, []).append((k, w2s.T @ Ev, turn, Qv, Pv))
                for kept, vs in per.items():
                    if not check(len(vs) == 4 and sorted(v[0] for v in vs) == [0, 1, 2, 3], "%d face %d: not 4 corners" % (form, kept)):
                        continue
                    # against the skin's own reading of the same part (a cape's card, the body's)
                    sp = P.ARMOUR_FACES[kept][3] or 1
                    for v in vs:
                        yd = (180.0 - v[2] * 360.0 / 256.0) % 360.0
                        res["yaw_err"] = max(res["yaw_err"], abs(wrap(yd - yaw)))
                        res["org_err"] = max(res["org_err"], np.linalg.norm(v[1] - E) / s)
                        for sy, sE in skin[sp]:
                            res["skin_yaw"] = max(res["skin_yaw"], abs(wrap(yd - sy)))
                            res["skin_org"] = max(res["skin_org"], np.linalg.norm(v[1] - sE) / s)
                            key = "arm" if sp in (2, 3) else "body and legs"
                            res.setdefault("skin_by", {})
                            res["skin_by"][key] = max(res["skin_by"].get(key, 0.0), np.linalg.norm(v[1] - sE) / s)
                    if vi != 0 or yaw not in card_yaws:
                        continue
                    piece, fp, poly, part = P.ARMOUR_FACES[kept]
                    tp = 1 if part == 0 else part
                    for pose in spec["poses"]:
                        if part == 0:
                            continue  # the cape's card holds its model, read from the sheet in game
                        ctr, rad = armour_flat_sphere(pose, piece, tp, amulet_out)
                        true_w = [E + s * (Qt @ (np.array(q) - T - lift_px(c))) for q in P.flat_points(pose, piece, tp, amulet_out)]
                        for cname, eye in cameras(E).items():
                            res["card_n"] += 1
                            corners = []
                            for k, Ev, turn, Qv, Pv in sorted(vs, key=lambda v: v[0]):
                                C = Ev + s * (Qv @ (np.array(ctr) - T - lift_px(c)))
                                corners.append(armour_card(C, s * (rad + 0.5), eye, np.array([0, 1.0, 0]), k))
                            # the fragment stage's middle, from the card's plane
                            nrm = np.cross(corners[1] - corners[0], corners[3] - corners[0])
                            nrm /= np.linalg.norm(nrm)
                            if nrm @ (corners[0] - eye) < 0:
                                nrm = -nrm
                            Cf = eye + nrm * (nrm @ (corners[2] - eye))
                            res["plane_err"] = max(res["plane_err"], np.linalg.norm(Cf - C) / s)
                            res.setdefault("plane_by", {})
                            res["plane_by"][cname.split("_")[0]] = max(res["plane_by"].get(cname.split("_")[0], 0), np.linalg.norm(Cf - C) / s)
                            mid = sum(corners) / 4
                            fwd = (mid - eye) / np.linalg.norm(mid - eye)
                            up0 = np.array([0, 1.0, 0]) if abs(fwd[1]) < 0.9 else np.array([1.0, 0, 0])
                            right = np.cross(fwd, up0)
                            right /= np.linalg.norm(right)
                            up = np.cross(right, fwd)
                            poly, ok = [], True
                            for cc in corners:
                                p2, z = project(cc, eye, fwd, right, up)
                                ok &= z > 0
                                poly.append(p2)
                            # anticlockwise on the screen (corner order 0-3), so it is a front face
                            area = sum(poly[i][0] * poly[(i + 1) % 4][1] - poly[(i + 1) % 4][0] * poly[i][1] for i in range(4))
                            if ok and area <= 0:
                                res["ccw_bad"] += 1
                            if not ok:
                                continue  # the eye inside the sphere: the card is the wide one, through the middle
                            for tp_ in true_w:
                                p2, z = project(tp_, eye, fwd, right, up)
                                # (behind the near plane nothing is drawn)
                                if (tp_ - eye) @ fwd <= 0.05:
                                    continue
                                if z <= 0 or not inside(poly, p2):
                                    res["card_bad"] += 1
                                    res["bad"].add((pose["name"], P.PIECES[piece], P.PARTS[tp], cname.split("_")[0]))
                                    break
    return res


def check_armour_vertex(spec, full, amulet_out):
    # the yaws a client is sent (an entity's yaw is a byte): 99.84 arrives as 71/256 of a turn
    yaws = [k * 360.0 / 256 for k in range(0, 256, 1 if full else 8)] + [22.5, 71 * 360.0 / 256, 292.5]
    card_yaws = set(yaws[::4 if full else 4] + yaws[-3:])
    ages = [i * 997.0 / 24 for i in range(0, 24, 3 if full else 6)]
    for form in (8, 18, 97):
        c = P.client(form)
        r = survey_armour(form, spec, yaws, ages, views_for(c), card_yaws, amulet_out)
        check(r["kept_wrong"] == 0 and r["missing"] == 0, "armour format %d: faces kept wrongly %d, missed %d" % (form, r["kept_wrong"], r["missing"]))
        check(r["yaw_err"] < 1.0 and r["org_err"] < 1.0, "armour format %d: yaw %.3f, origin %.3f px off" % (form, r["yaw_err"], r["org_err"]))
        check(r["skin_yaw"] < 1.0 and r["skin_org"] < 1.0, "armour format %d: %.3f deg, %.3f px from the skin's" % (form, r["skin_yaw"], r["skin_org"]))
        check(r["card_bad"] == 0, "armour format %d: %d cards miss part of their armour %s" % (form, r["card_bad"], sorted(r["bad"])[:6]))
        check(r["plane_err"] < 1e-3 and r["ccw_bad"] == 0, "armour format %d: card middle from its plane %.2g px off, %d cards clockwise"
              % (form, r["plane_err"], r["ccw_bad"]))
        print("armour vertex %s (format %d): %d vertices of all three pieces, kept wrongly %d, missed %d; yaw err %.4f deg "
              "(%.4f from the skin's same part), origin err %.4f px (from the skin's: %s); cards %d, not covering %d, middle "
              "from the plane within %.1e px, clockwise %d"
              % ("view space" if not c["model_space"] else "world axes", form, r["n"], r["kept_wrong"], r["missing"],
                 r["yaw_err"], r["skin_yaw"], r["org_err"], ", ".join("%s %.4f" % kv for kv in sorted(r.get("skin_by", {}).items())),
                 r["card_n"], r["card_bad"], r["plane_err"], r["ccw_bad"]))


def armour_texture(rng):
    """A 64x32 armour texture with every texel its own colour, a quarter of them clear."""
    a = np.zeros((32, 64, 4), np.uint8)
    for y in range(32):
        for x in range(64):
            a[y, x] = (x * 4, y * 8, (x * 7 + y * 13) % 256, 255 if rng.random() > 0.25 else 0)
    return a


def apo_box_px(part, f, h, lo, hi):
    """armour_posed.frag.glsl's apo_box_px, line for line."""
    (_, size, o) = P.ARMOUR_BOX[part]
    s = np.array(size, float)
    h = h.copy()
    if part in P.MIRRORED:
        h[0] = lo[0] + hi[0] - h[0]
        f = 4 if f == 2 else (2 if f == 4 else f)
    q = (h - lo) / (hi - lo)
    if f == 0:
        a, e, g = (s[2], 0.0), (s[0], s[2]), (q[0], 1 - q[2])
    elif f == 1:
        a, e, g = (s[2] + s[0], 0.0), (s[0], s[2]), (q[0], 1 - q[2])
    elif f == 2:
        a, e, g = (0.0, s[2]), (s[2], s[1]), (1 - q[2], q[1])
    elif f == 3:
        a, e, g = (s[2], s[2]), (s[0], s[1]), (q[0], q[1])
    elif f == 4:
        a, e, g = (s[2] + s[0], s[2]), (s[2], s[1]), (q[2], q[1])
    else:
        a, e, g = (2 * s[2] + s[0], s[2]), (s[0], s[1]), (1 - q[0], q[1])
    g = np.clip(np.array(g), 0.001, 0.999)
    return np.array(o, float) + np.array(a) + g * np.array(e)


def apo_flat_trace(tex, piece, pose, part, c, rayPt, origin, Q, eye):
    """armour_posed.frag.glsl's flat look (apo_flat, its segments and clips), line for line: (hit, texel px) or None."""
    sc = c["scale"] / 16.0
    Ru = np.array(P.upper_matrix(pose["parts"][part]))
    base = np.array(P.POSE_PIVOT[part]) + np.array(pose["parts"][part]["offset"]) - T - lift_px(c)
    Mi = Ru.T @ Q.T / sc
    o0 = Mi @ (eye - origin) - Ru.T @ base
    d0 = Mi @ (rayPt - eye)
    limb = part >= 2
    b_ = math.radians(pose["parts"][part]["bend"]) if limb else 0.0
    bd = (math.cos(b_), math.sin(b_), math.tan(b_ / 2)) if limb else (1.0, 0.0, 0.0)
    B = np.array([[1, 0, 0], [0, bd[0], -bd[1]], [0, bd[1], bd[0]]])
    hy = 6.0 if part >= 4 else 4.0
    H = np.array([0, hy, 0.0])
    lo, hi = (np.array(x, float) for x in P.flat_box(piece, part))
    best, out = 1e30, None
    for seg in range(2 if limb else 1):
        o = o0 if seg == 0 else H + B.T @ (o0 - H)
        d = d0 if seg == 0 else B.T @ d0
        clip = (np.array([0, 1.0, bd[2]]), hy) if limb and seg == 0 else ((np.array([0, -1.0, bd[2]]), -hy) if limb else
                                                                          ((np.array([0, 1.0, 0]), P.WAIST) if piece == 0 else (np.zeros(3), 1.0)))
        with np.errstate(divide="ignore"):
            inv = 1.0 / d
        ta, tb = (lo - o) * inv, (hi - o) * inv
        tn, tf = np.minimum(ta, tb), np.maximum(ta, tb)
        t0, t1 = tn.max(), tf.min()
        if not (t0 < t1 and t1 > 0):
            continue
        a0 = 0 if tn[0] >= tn[1] and tn[0] >= tn[2] else (1 if tn[1] >= tn[2] else 2)
        a1 = 0 if tf[0] <= tf[1] and tf[0] <= tf[2] else (1 if tf[1] <= tf[2] else 2)
        for e in range(2):
            t = t0 if e == 0 else t1
            if t <= 0 or t >= best:
                continue
            a = a0 if e == 0 else a1
            high = d[a] > 0 if e == 1 else d[a] < 0
            f = (4 if high else 2) if a == 0 else ((1 if high else 0) if a == 1 else (5 if high else 3))
            h = o + d * t
            if clip[0] @ h > clip[1] + 1e-4:
                continue
            q = h.copy()
            if part >= 2 and f in (3, 5):
                zt = h[2] * bd[2]
                if seg == 0:
                    q[1] = lo[1] + (h[1] - lo[1]) * (hy - lo[1]) / max(hy - zt - lo[1], 1e-4)
                else:
                    q[1] = hi[1] - (hi[1] - h[1]) * (hi[1] - hy) / max(hi[1] - hy - zt, 1e-4)
            px = np.floor(apo_box_px(part, f, q, lo, hi)).astype(int)
            if tex[px[1], px[0], 3] < 128:
                continue
            best = t
            out = (origin + sc * (Q @ (base + Ru @ (o0 + d0 * t))), tuple(px))
    return out


def armour_caster(tex, piece, pose, part, E, Q, s, lift, eye, dv):
    """An independent caster of a posed flat look: Minecraft's polygons of the narrowed box (mirrored ones as Cube makes
    them), each limb half cut by its mitre, a hit's texel from the polygon's own corner texture positions (the front
    and back rows stretched to the mitre as the skin's are). (distance, texel px) or None."""
    best = None
    A = Q * s
    t0w = E + A @ (-T - lift)
    lo, hi = (np.array(x, float) for x in P.flat_box(piece, part))
    mn, size, uv = P.ARMOUR_BOX[part]
    # the box as Cube builds it, its texture rectangles its own size's, its sides narrowed
    real = cube_polys(mn, size, tuple(float(mn[i] - lo[i]) for i in range(3)), uv, part in P.MIRRORED)
    for seg in model_segments(pose, part):
        Mi = np.linalg.inv(seg.Mx) @ np.linalg.inv(A)
        o = Mi @ (eye - t0w) - np.linalg.inv(seg.Mx) @ seg.b
        d = Mi @ dv
        for name, verts, n in real:
            n = np.array(n, float)
            pts = np.array([v[0] for v in verts], float)
            denom = n @ d
            if abs(denom) < 1e-12:
                continue
            t = (n @ (pts[0] - o)) / denom
            if t <= 0 or (best and t >= best[0]):
                continue
            h = o + d * t
            if np.any(h < lo - 1e-6) or np.any(h > hi + 1e-6):
                continue
            if seg.side >= 0:
                y, z = h[1] - seg.hy, h[2]
                if not ((y <= -z * seg.t + 1e-4) if seg.side == 0 else (y >= z * seg.t - 1e-4)):
                    continue
            if piece == 0 and part == 1 and h[1] > P.WAIST + 1e-4:
                continue
            q = h.copy()
            if seg.side >= 0 and abs(n[2]) > 0.5:
                if seg.side == 0:
                    q[1] = lo[1] + (h[1] - lo[1]) * (seg.hy - lo[1]) / max(seg.hy - h[2] * seg.t - lo[1], 1e-6)
                else:
                    q[1] = hi[1] - (hi[1] - h[1]) * (hi[1] - seg.hy) / max(hi[1] - seg.hy - h[2] * seg.t, 1e-6)
            # bilinear in the polygon's corners: corner 1 (u0, v0), 0 (u1, v0), 2 (u0, v1)
            byk = {i: v for i, v in enumerate(verts)}
            uvs = [v[1] for v in verts]
            i00 = next(i for i, v in enumerate(uvs) if v[0] == min(x[0] for x in uvs) and v[1] == min(x[1] for x in uvs))
            i10 = next(i for i, v in enumerate(uvs) if v[0] == max(x[0] for x in uvs) and v[1] == min(x[1] for x in uvs))
            i01 = next(i for i, v in enumerate(uvs) if v[0] == min(x[0] for x in uvs) and v[1] == max(x[1] for x in uvs))
            p00, p10, p01 = (np.array(byk[i][0], float) for i in (i00, i10, i01))
            fu = (q - p00) @ (p10 - p00) / ((p10 - p00) @ (p10 - p00))
            fv = (q - p00) @ (p01 - p00) / ((p01 - p00) @ (p01 - p00))
            u0, v0 = uvs[i00]
            u1, v1 = uvs[i10][0], uvs[i01][1]
            tu = min(max(int(math.floor(u0 + min(max(fu, 0.001), 0.999) * (u1 - u0))), u0), u1 - 1)
            tv = min(max(int(math.floor(v0 + min(max(fv, 0.001), 0.999) * (v1 - v0))), v0), v1 - 1)
            if tex[tv, tu, 3] >= 128:
                best = (t, (tu, tv))
    return best


def check_armour_fragment(spec, rng, n_rays, amulet_out):
    tex = armour_texture(rng)
    for form in (8, 97):
        c = P.client(form)
        res = dict(n=0, agree=0, hitmiss=0, dist=0, texel=0, worst=0.0)
        per = {}
        for pose in spec["poses"]:
            yaw = rng.uniform(0, 360)
            Q = ry(math.radians(180.0 - yaw)) @ F
            s = c["scale"] / 16.0
            origin = np.array([0.3, 1.2, -0.2])
            for piece in range(3):
                for part in P.PIECE_PARTS[piece]:
                    c0, r0 = P.flat_sphere(pose, piece, part, amulet_out)
                    C = origin + s * (Q @ (np.array(c0) - T - lift_px(c)))
                    bad = 0
                    for _ in range(n_rays):
                        dirv = np.array([rng.gauss(0, 1) for _ in range(3)])
                        dirv /= np.linalg.norm(dirv)
                        eye = C + dirv * rng.uniform(0.6, 3.0)
                        tgt = C + np.array([rng.uniform(-1, 1) for _ in range(3)]) * s * r0
                        dv = (tgt - eye) / np.linalg.norm(tgt - eye)
                        want = armour_caster(tex, piece, pose, part, origin, Q, s, lift_px(c), eye, dv)
                        got = apo_flat_trace(tex, piece, pose, part, c, eye + dv * 0.37, origin, Q, eye)
                        res["n"] += 1
                        if (got is None) != (want is None):
                            res["hitmiss"] += 1
                            bad += 1
                        elif got is None:
                            res["agree"] += 1
                        elif abs(np.linalg.norm(got[0] - eye) - want[0]) > 1e-4:
                            res["dist"] += 1
                            res["worst"] = max(res["worst"], abs(np.linalg.norm(got[0] - eye) - want[0]))
                            bad += 1
                        elif tuple(got[1]) != tuple(want[1]):
                            res["texel"] += 1
                            bad += 1
                        else:
                            res["agree"] += 1
                    if bad:
                        per["%s %s %s" % (pose["name"], P.PIECES[piece], P.PARTS[part])] = bad
        # a ray grazing an edge or the mitre can fall either side in the two: at most one in two hundred
        check(res["n"] - res["agree"] <= res["n"] // 200, "armour fragment format %d: %d of %d rays differ %s"
              % (form, res["n"] - res["agree"], res["n"], per))
        print("armour fragment format %d: %d rays at every flat piece's part of every pose, agree %d; hit/miss differ %d, "
              "distance %d (worst %.2g), texel %d" % (form, res["n"], res["agree"], res["hitmiss"], res["dist"], res["worst"], res["texel"]))


def check_armour_tables(spec, amulet_out):
    import armour_stitch
    files = armour_stitch.write(tempfile.mkdtemp())
    for name, text in files.items():
        size = len(text.encode("utf-8"))
        check(size <= 65536, "%s: %d bytes" % (name, size))
    sizes = ", ".join("%s %d" % (n, len(t.encode("utf-8"))) for n, t in files.items())
    vert, frag = files["armour_posed.vert.glsl"], files["armour_posed.frag.glsl"]
    check("%(" not in vert + frag + files["armour.vert.glsl"] + files["armour.frag.glsl"], "a stitch file has a placeholder left")
    check(files["armour.vert.glsl"].count("apo_posed(v.color, v.corner) >= 0") == 1, "the armour stitch leaves posed pieces to armour_posed")
    check("pose_begin" not in files["armour.vert.glsl"] and "pose_point" not in files["armour.vert.glsl"], "the superseded layout 3 hooks")
    code = re.sub(r"//[^\n]*", "", vert + frag)
    check(not re.search(r"\b(flat|smooth|sample|common|partition|active|filter|input|output|union|half|fixed|superp)\s*[=;,)]", code),
          "a GLSL reserved word used as a name")
    # the poses' tables as the skin's have them, every client's rider by MSP_POSE_FORM
    g = P.armour_tables_glsl(spec, amulet_out)
    for form in CLIENT_GROUPS:
        cl = P.client(form)
        branch = next(f for f in P.ARMOUR_RIDER_FORMS if form >= f) if form >= min(P.ARMOUR_RIDER_FORMS) else P.ARMOUR_RIDER_FORMS[-1]
        bc = P.client(branch)
        check(abs(bc["lift"] - cl["lift"]) < 1e-9 and bc["pivot"] == cl["pivot"] and bc["rot"] == cl["rot"],
              "format %d: the armour's rider (branch %d) is not the skin's" % (form, branch))
        sk = P.skin_glsl(form, spec)
        check(glsl_array(sk, "MSP_ROT") == glsl_array(g, "APO_ROT") and glsl_array(sk, "MSP_BEND") == glsl_array(g, "APO_BEND")
              and glsl_array(sk, "MSP_OFF") == glsl_array(g, "APO_OFF") and glsl_array(sk, "MSP_DEFINED") == glsl_array(g, "APO_DEFINED")
              and glsl_array(sk, "MSP_PPIVOT") == glsl_array(g, "APO_PPIVOT"), "format %d: the armour's pose tables differ from the skin's" % form)
    # every posed flat box corner inside its sphere
    flat = floats(glsl_array(g, "APO_FLAT"))
    worst = -1e9
    for pose in spec["poses"]:
        for piece in range(3):
            for part in P.PIECE_PARTS[piece]:
                i = ((pose["id"] * 3 + piece) * 6 + part) * 4
                pts = np.array(P.flat_points(pose, piece, part, amulet_out))
                worst = max(worst, np.linalg.norm(pts - np.array(flat[i:i + 3]), axis=1).max() - flat[i + 3])
    check(worst <= 1e-4, "a flat sphere misses a corner by %.4f" % worst)
    # the build marks the shaders the posed armour may draw in, and only those
    import build_shaders as B
    cache = os.path.join(P.ROOT, "cache", "mc_shaders")
    marked = []
    if os.path.isdir(cache):
        for name in sorted(os.listdir(cache)):
            data = json.load(open(os.path.join(cache, name), encoding="utf-8")) if name.endswith((".pose.json", ".pose_armour.json")) else None
            if not data or not data["files"]:
                continue
            form = data["format"]
            patched = B.patch_pose(data["files"], form) if name.endswith(".pose.json") else B.patch_pose_armour(data["files"], form)
            if patched is None:
                continue
            want = name.endswith(".pose_armour.json") or form >= B.ARMOUR_IN_ENTITY_FROM
            for n_, t in patched.items():
                if n_.endswith((".vsh", ".fsh")):
                    has = ("#define MSP_POSE_FORM %d\n" % form) in t and "#define MSP_W2S" in t
                    check(has == want, "%s %s: marks %s" % (name, n_, has))
            if want:
                marked.append(name)
    print("armour tables: the poses' turns, offsets, bends and riders the skin's for formats %s; every flat sphere holds its "
          "box (worst %.4f px); stitch files %s; marked shaders %d" % (", ".join(map(str, CLIENT_GROUPS)), worst, sizes, len(marked)))


def check_armour_codes(spec, export):
    """The card's texture coordinate (part, pose, tile; worn, turn) round trips exactly in 32-bit floats, and the
    posed test reads the dye as the armour stitch does."""
    bad = n = 0
    for part in range(6):
        for pose in range(64):
            for look in (0, 1, 94, 115, 48, 200, 255):
                for worn in (0, 3, 254, 255):
                    for turn in (0, 1, 128, 255):
                        x = np.float32(4.0 + float(part | pose << 3 | look << 9))
                        y = np.float32(4.0 + float(worn | turn << 8))
                        for wobble in (1.0 - 3e-7, 1.0, 1.0 + 3e-7):
                            c1 = int(round(float(np.float32(x * np.float32(wobble))) - 4.0))
                            c2 = int(round(float(np.float32(y * np.float32(wobble))) - 4.0))
                            n += 1
                            bad += (c1 & 7, (c1 >> 3) & 63, (c1 >> 9) & 255, c2 & 255, (c2 >> 8) & 255) != (part, pose, look, worn, turn)
    check(bad == 0, "card codes: %d of %d wrong" % (bad, n))
    defined = {p["id"] for p in spec["poses"]}
    wrong = 0
    for pose in range(64):
        d = P.dye(115, pose, 7)
        # apo_posed: layout 3 and a defined pose
        got = (((d >> 21) & 1) << 5 | ((d >> 8) & 31)) if (d >> 22) == 3 else -1
        wrong += (got if got in defined else -1) != (pose if pose in defined else -1)
    check(wrong == 0, "apo_posed reads %d dyes wrongly" % wrong)
    print("armour codes: %d card codes round trip through float32 with interpolation error; apo_posed takes the %d defined "
          "poses and refuses the other %d" % (n, len(defined), 64 - len(defined)))


# ------------------------------------------------------------------------------------------------- 8. head items
def head_reads(value, form_corners, persp, defined):
    """build_shaders.py's HEAD_VERTEX_END for a vertex dyed value: None (not a head item's), "drop", or "show" (drawn,
    the tint taken off; restore: its dormant texture brought back)."""
    r, g, b = value >> 16 & 255, value >> 8 & 255, value & 255
    kind = 255 - r
    if kind not in (1, 2) or g < 248 or b < 248:
        return None, False
    pose = (255 - g) << 3 | (255 - b)
    posed = persp and form_corners and pose < len(defined) and defined[pose]
    if (posed if kind == 2 else not posed):
        return "drop", False
    return "show", kind == 1


def head_stand_point(display, v):
    """Where the marker stand (at the origin, yaw 0) draws an item model's point v (block units of its 0-1 cube) on its
    head: LivingEntityRenderer (half a turn about y, flipped, down 1.501), ArmorStandModel's head at (0, 1, 0),
    CustomHeadLayer, the item's head display, centred. An independent chain of numpy matrices."""
    def T(t):
        m = np.eye(4)
        m[:3, 3] = t
        return m

    def L(m3):
        m = np.eye(4)
        m[:3, :3] = m3
        return m
    t = np.array(display.get("translation", (0, 0, 0)), float) / 16.0
    a = [math.radians(x) for x in display.get("rotation", (0, 0, 0))]
    s = display.get("scale", (1, 1, 1))
    D = T(t) @ L(rx(a[0]) @ ry(a[1]) @ rz(a[2])) @ L(np.diag(s))
    layer = T([0, -0.25, 0]) @ L(ry(math.pi)) @ L(np.diag([0.625, -0.625, -0.625]))
    chain = L(ry(math.pi)) @ L(np.diag([-1.0, -1.0, 1.0])) @ T([0, -1.501, 0]) @ T([0, 1 / 16.0, 0]) @ layer @ D @ T([-0.5] * 3)
    return (chain @ np.append(v, 1.0))[:3]


def head_posed_point(c, pose, display, v):
    """Where the posed skin's head (poses.py's tracer: the rider's model origin, the pose's head turn and pivot) puts the
    point v of the item as Minecraft wears it on a rider's head (CustomHeadLayer, its head display): the NPC at the
    origin, yaw 0, the rider on a seat SEAT_DROP below at client c's seat height."""
    def T(t):
        m = np.eye(4)
        m[:3, 3] = t
        return m

    def L(m3):
        m = np.eye(4)
        m[:3, :3] = m3
        return m
    t = np.array(display.get("translation", (0, 0, 0)), float) / 16.0
    a = [math.radians(x) for x in display.get("rotation", (0, 0, 0))]
    s = display.get("scale", (1, 1, 1))
    D = T(t) @ L(rx(a[0]) @ ry(a[1]) @ rz(a[2])) @ L(np.diag(s))
    layer = T([0, -0.25, 0]) @ L(ry(math.pi)) @ L(np.diag([0.625, -0.625, -0.625]))
    q = 16.0 * (layer @ D @ T([-0.5] * 3) @ np.append(v, 1.0))[:3]
    part = pose["parts"][0]
    base = np.array(P.POSE_PIVOT[0]) + np.array(part["offset"]) - np.array([0.0, P.ORIGIN_Y + c["lift"] * 16.0 / P.SCALE, 0.0])
    Q = ry(math.pi) @ np.diag([-1.0, -1.0, 1.0])
    origin = np.array([0.0, -P.SEAT_DROP + c["seat"], 0.0])
    return origin + P.SCALE / 16.0 * (Q @ (base + np.array(P.upper_matrix(part)) @ q))


def check_heads(spec, export, rng, full):
    import posed_heads as H
    import build_shaders as B
    n = max(p["id"] for p in spec["poses"]) + 1
    defined = [any(p["id"] == i for p in spec["poses"]) for i in range(n)]
    # the dye: every kind and pose round trip, the formula text agreeing; the shader's decision as the skin's tracer
    bad = total = 0
    for kind in (H.SHOW, H.HIDE):
        for pose in range(64):
            d = H.dye(kind, pose)
            total += 1
            bad += H.undye(d) != (kind, pose) or eval(H.DYE_TEXT, {}, {"kind": kind, "pose": pose}) != d
            bad += count_shows(d) or d > 0xFFFFFF
            for corners in (True, False):
                for persp in (True, False):
                    traced = persp and corners and pose < n and defined[pose]
                    got, restore = head_reads(d, corners, persp, defined)
                    want = ("show" if traced else "drop") if kind == H.SHOW else ("drop" if traced else "show")
                    bad += got != want or restore != (kind == H.SHOW and got == "show")
    check(bad == 0, "head dyes: %d of %d wrong" % (bad, total))
    # no other dye reads as a head item's: counts (layouts 0-2), worn and posed armour's layouts never reach a horse
    # armour item's faces but are tried too, mobs' clips (at most 30: red to 0xF7), leather's own colour, white
    others = [UNDYED, 0xFFFFFF, 0xFEFFF7, 0xFDF7FF, 0xFCFFFF, 0x000000] + [rng.randint(0, 0xBFFFFF) for _ in range(20000)]
    others += [(clip << 19) | rng.randint(0, (1 << 19) - 1) for clip in range(31) for _ in range(200)]
    check(all(head_reads(d, True, True, defined)[0] is None for d in others), "a count, mob or other dye reads as a head item's")
    check(export["heads"]["dye"] == H.DYE_TEXT and export["heads"]["kinds"] == {"show": H.SHOW, "hide": H.HIDE}, "export: heads' dye")
    # the dormant textures: cut out by any renderer (alpha < 0.1), brought back by the shader in levels
    for a in range(256):
        d = 0 if a < H.CUT else max(1, min(H.DORMANT_LEVELS, int(round(a * H.DORMANT_LEVELS / 255.0))))
        check(d / 255.0 < 0.1, "dormant alpha %d shows" % d)
        if a >= 255 - 255 // (2 * H.DORMANT_LEVELS):
            check(d == H.DORMANT_LEVELS, "an opaque texel's dormant alpha %d" % d)
    # the item shader: every cached release's count shaders take the head step, the corners as the skin's tracer has them
    cache = os.path.join(P.ROOT, "cache", "mc_shaders")
    done = 0
    if os.path.isdir(cache):
        for name in sorted(os.listdir(cache)):
            if not re.search(r"\.count(_cull)?\.json$", name):
                continue
            data = json.load(open(os.path.join(cache, name), encoding="utf-8"))
            if not data.get("files"):
                continue
            patched = B.patch_count(data["files"], data["format"])
            if patched is None:
                continue
            vsh = next(t for n_, t in patched.items() if n_.endswith(".vsh"))
            fsh = next(t for n_, t in patched.items() if n_.endswith(".fsh"))
            check("flat out int msHead;" in vsh and "MSH_CORNERS" in vsh and "msHead = mshKind == 1 ? 1 : 0;" in vsh, "%s: head step" % name)
            check("msHeadTexture(msCountTexture(" in fsh and "flat in int msHead;" in fsh, "%s: head fragment step" % name)
            how = P.client(data["format"])["corner"]
            # the skin's tracer has no corners only on 26.3's Vulkan GLSL without renderpearl's base instance: so here
            vulkan = "#elif defined(VULKAN)\n#define MSP_CORNER (-1)" in B.pose_corner(data["format"])[1]
            mine = "#if defined(VULKAN) && !defined(RENDERPEARL_INSTANCE_INDEX_INCLUDES_BASE_INSTANCE)\n#define MSH_CORNERS false" in vsh
            check(vulkan == mine == (how == "vulkan") and ("#define MSH_CORNERS false" in vsh) == mine, "%s: corners as the skin's" % name)
            done += 1
    # the copies: the stand's chain with each written display puts every point of the item where the posed skin's head
    # puts the item worn on a rider's head, on every client's seat, to the display's rounding
    items, skipped = H.plan(spec)
    table = H.table(spec)
    check(export["heads"]["items"] == {str(k): v for k, v in table.items()}, "export: heads' table")
    numbers = set()
    for number, row in table.items():
        check(row[0] == H.cmd(number, 0) and all(row[1 + i] == (H.cmd(number, 1 + i) if defined[i] else None) for i in range(n)),
              "head %d: its numbers" % number)
        numbers.update(x for x in row if x)
    check(len(numbers) == sum(1 + sum(defined) for _ in table) and min(numbers, default=H.HEAD_FROM) >= H.HEAD_FROM
          and max(numbers, default=0) < 1 << 24, "head copies' numbers unique, past the items' and mobs', whole as a float")
    worst, tried = 0.0, 0
    sample = sorted(items) if full else sorted(rng.sample(sorted(items), min(40, len(items))) + ([1967] if 1967 in items else []))
    for number in sample:
        item = items[number]
        for pose in spec["poses"]:
            d = item["shows"][pose["id"]]
            for form in CLIENT_GROUPS:
                c = P.client(form)
                for _ in range(6):
                    v = np.array([rng.uniform(-0.5, 1.5) for _ in range(3)])
                    worst = max(worst, float(np.abs(head_stand_point(d, v) - head_posed_point(c, pose, item["head"], v)).max()))
                    tried += 1
    check(worst < 2e-4, "a head item's posed copy is %.2g blocks off the posed head" % worst)
    # the NPC's own copy is the item's elements as they are, every face tinted
    for number in sample:
        el = H.tinted(items[number]["elements"])
        same = json.loads(json.dumps(items[number]["elements"]))
        for e in same:
            for f in e.get("faces", {}).values():
                f["tintindex"] = 0
        check(el == same, "head %d: its own copy's faces" % number)
    print("heads: %d dyes and the shader's choice (corners, screens, undefined poses), no count, mob or other dye read as one; "
          "%d cached item shaders take the head step; %d items posable, %d not (%s); %d points of %d items' posed copies within "
          "%.1e blocks of the posed head on %d clients" % (total, done, len(items), len(skipped),
                                                           ", ".join("%s %d" % (s[0], s[1]) for s in skipped), tried, len(sample),
                                                           worst, len(CLIENT_GROUPS)))


def main(args):
    full = "--full" in args
    paths = [a for a in args if not a.startswith("--")]
    rng = random.Random(7)
    spec = check_file()
    check_marker(spec, rng)
    export = check_export(spec)
    check_dye(export)
    check_tables(spec)
    check_vertex(spec, full)
    check_fragment(spec, rng, 200 if full else 60)
    import armour_models
    amulet_out = float(armour_models.AMULET_OUT)
    check_armour_codes(spec, export)
    check_armour_tables(spec, amulet_out)
    check_armour_vertex(spec, full, amulet_out)
    check_armour_fragment(spec, rng, 120 if full else 40, amulet_out)
    check_heads(spec, export, rng, full)
    check_skin_files(paths, spec)
    print("FAILED: %d" % len(FAIL) if FAIL else "all checks passed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
