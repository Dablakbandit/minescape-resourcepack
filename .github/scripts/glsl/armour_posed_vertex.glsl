// MineScape posed wearers' armour (poses.py, armour/poses.json): leather in layout 3 on a posed NPC, drawn the way the
// entity shader draws its skin (build_shaders.py's pose target), and only where that shader traces it (apo_posed());
// anywhere else the armour stitch, which runs first, has drawn the piece as ordinary worn armour and this leaves it.
// One side face of each of the piece's parts is kept (APO_RECT, APO_KEPT: a quad's corner and its texture position
// say which, a mirrored left limb's corners listed the other way round): its normal gives the rider's yaw (an arm's
// its sway's roll too), its corner where the rider's model origin is, exactly as the skin's kept faces do; it becomes
// a corner of a card through the middle of a sphere holding the part's posed armour, square to the eye. Every other
// face of the piece hides. The card's fragments find the sphere again from the card's own plane, so all they need
// rides in the texture coordinate: x 4 + the card's part (0 the cape) | pose << 3 | the item's tile << 9, y 4 + what's
// worn | the yaw's angle (256ths of a turn) << 8.
#if defined(MSP_POSE_FORM) && defined(MSP_W2S)
%(tables)s
%(common)s
#endif

void stitch_vertex(inout StitchVertex v) {
#if defined(MSP_POSE_FORM) && defined(MSP_W2S)
    int pose = apo_posed(v.color, v.corner);
    if (pose < 0) {
        return;
    }
    ivec2 size = stitch_texture_size();
    vec4 mark = stitch_texel_fetch(ivec2(size.x - 1, 0));
    int code = int(round(mark.a * 255.0));
    if (mark.r < 0.99 || mark.b < 0.99) {
        return;
    }
    // leather's model layers (1.21.2 on): the sheet's traced models stand in for them
    if (code == 4 || code == 5) {
        v.hidden = true;
        return;
    }
    // a sheet (1), an item's own tile (2); its overlay (3) the armour stitch hides
    if (code != 1 && code != 2) {
        return;
    }
    int layer = mark.g < 0.25 ? 1 : 2;
    bool own = code == 2;
    ivec3 dc = ivec3(round(v.color.rgb * 255.0));
    int dye = dc.r << 16 | dc.g << 8 | dc.b;
    int look = (dye >> 13) & 255;
    int worn = dye & 255;
    vec2 p = floor(v.uv * vec2(64.0, 32.0) + 0.5);
    // the piece's kept faces: the leggings' (layer 2), the boots' (layer 1's legs), the chestplate's
    int first = layer == 2 ? 3 : (p.x < 16.0 && p.y > 15.5 ? 6 : 0);
    vec3 nw = transpose(MSP_W2S) * normalize(v.normal);
    int kept = -1;
    bool ua = false;
    bool va = false;
    for (int i = 0; i < 3; i++) {
        int f = first + i;
        ivec4 r = APO_RECT[f];
        // ModelPart.Polygon: corner 0 at (u1, v0), 1 (u0, v0), 2 (u0, v1), 3 (u1, v1); mirrored, the other way round
        int k = APO_KEPT[f].w != 0 ? 3 - v.corner : v.corner;
        bool a = k == 1 || k == 2;
        bool b = k <= 1;
        if (p != vec2(float(a ? r.x : r.z), float(b ? r.y : r.w)) || abs(nw.y - APO_UP[f]) > 0.03) {
            continue;
        }
        kept = f;
        ua = a;
        va = b;
    }
    if (kept < 0) {
        v.hidden = true;
        return;
    }
    ivec4 kf = APO_KEPT[kept];
    int fp = kf.x;
    int part = kf.y;
    int poly = kf.z;
    bool mirrored = kf.w != 0;
    mat3 Rb = apo_euler(APO_BASE_ROT[fp]);
    vec3 u = Rb * APO_N0[kept];
    // the face's turn about the world's up from where it faces at yaw 180, snapped to the 256ths of a turn the server
    // sends an entity's yaw in: the byte normal's half a degree or so of error goes, and the four corners of a face
    // put the rider in the same place to the float, so the card they make is flat
    float a = atan(nw.x, nw.z) - atan(-u.x, u.z);
    int turn = int(round(fract(a / 6.2831853) * 256.0)) & 255;
    float at = float(turn) * (6.2831853 / 256.0);
    mat3 Q = apo_q(MSP_W2S, vec2(cos(at), sin(at)));
    vec3 lo = APO_VLO[kept];
    vec3 hi = APO_VHI[kept];
    // the corner (ModelPart.Cube): y from min y at v0; west, u0 at max z; east, u0 at min z; north, u0 at min x; south,
    // u0 at max x; a mirrored box's x the other way
    vec3 c = vec3(0.0, va ? lo.y : hi.y, 0.0);
    if (poly < 2) {
        c.x = (poly == 0) != mirrored ? lo.x : hi.x;
        c.z = ua != (poly == 1) ? hi.z : lo.z;
    } else {
        c.x = ua != mirrored != (poly == 3) ? lo.x : hi.x;
        c.z = poly == 2 ? lo.z : hi.z;
    }
    float sc = APO_SCALE / 16.0;
    vec3 origin = v.position - sc * (Q * (APO_PIVOT[fp] + Rb * c - vec3(0.0, APO_ORIGIN_Y, 0.0)));
    int piece = layer == 2 ? 1 : (part == 0 ? 3 : (part <= 3 ? 0 : 2));
    int top = apo_u24(stitch_texel_fetch(ivec2(size.x - 2, 0)));
    vec4 s = apo_sphere(pose, piece, part, look, worn, own, top);
    if (s.w <= 0.0) {
        v.hidden = true;
        return;
    }
    vec3 C = origin + sc * (Q * apo_rider(s.xyz));
    float rp = sc * (s.w + 0.5);
    vec3 eye = apo_eye();
    float d = length(C - eye);
    vec3 fwd = (C - eye) / max(d, 1e-6);
    vec3 up = stitch_up();
    vec3 right = cross(fwd, up);
    right = length(right) > 1e-3 ? normalize(right) : normalize(cross(fwd, abs(fwd.x) < 0.9 ? vec3(1.0, 0.0, 0.0) : vec3(0.0, 0.0, 1.0)));
    vec3 above = cross(right, fwd);
    // wide enough to hold the sphere as the eye sees it, on the plane through its middle; the eye in (or by) it, wide
    float h = d > rp * 1.05 ? rp * d / sqrt(d * d - rp * rp) + sc * 0.25 : 40.0 * rp;
    // corners 0 to 3 anticlockwise on the screen, so the card faces the eye (per-face lighting lights its front)
    vec2 sg = vec2(v.corner == 0 || v.corner == 3 ? 1.0 : -1.0, v.corner <= 1 ? 1.0 : -1.0);
    v.position = C + (right * sg.x + above * sg.y) * h;
    // lit from above, which Minecraft lights in full: the fragment stage lights each hit by its own face
    v.normal = up;
    v.color = vec4(1.0, 1.0, 1.0, v.color.a);
    v.uv = vec2(4.0 + float(part | pose << 3 | look << 9), 4.0 + float(worn | turn << 8));
#endif
}
