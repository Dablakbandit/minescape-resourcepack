// MineScape posed wearers' armour (poses.py): a card's fragments (armour_posed.vert.glsl) trace the posed part's armour.
// The card lies square to the eye through its sphere's middle: its plane (from the position's steps across the screen)
// gives the middle back, and with the card's yaw and what it draws (its texture coordinate) the rider's origin, as the
// vertex stage had it. Any other fragment (its texture coordinate inside the texture) passes through.
#if defined(MSP_POSE_FORM) && defined(MSP_W2S)
%(tables)s
%(looks)s
// the colour a model's texels are dyed (model_texel)
vec4 tint = vec4(1.0);
%(trace)s
%(common)s

const float AMULET_OUT = %(amulet_out)s;
const float AMULET_PULL = 2.25;
// Many looks' models lie closer to the body than the skin's outer layer (0.25 pixels out: sleeves, trousers, jacket),
// some flush with it: a model's hit is drawn as though MODEL_LIFT pixels further out along its face's normal, so it
// covers the outer layer as worn armour does on a standing player, where the skin's tracer would otherwise win the
// depth test wherever the outer layer is opaque (a coloured sleeve over a platebody's arm)
const float MODEL_LIFT = 0.3;
const ivec2 SHEET_TILE = ivec2(%(tile_w)d, %(tile_h)d);
const int SHEET_TOP = %(top)d;

// the nearest hit so far: how far along the ray, its colour, its face's normal (the trace's frame), the limb's half
// it is on, how much nearer the eye its depth is drawn (an amulet's, pixels; less than 0, a model's MODEL_LIFT)
struct ApoHit {
    float t;
    vec4 c;
    vec3 n;
    int seg;
    float pull;
};

// where a tile's texels start on the sheet (its body half from SHEET_TOP, in texture texels); an item's own tile is
// the whole texture
ivec2 apo_tile(int tile, bool own) {
    if (own) {
        return ivec2(0);
    }
    int columns = stitch_texture_size().x / SHEET_TILE.x;
    return ivec2(tile % columns, tile / columns) * SHEET_TILE - ivec2(0, SHEET_TOP);
}

// the texture position (Minecraft's 64x32 layout, pixels) under h on face f (down, up, west, north, east, south) of
// part's box lo-hi, kept inside the face; a left limb's box is the right one's mirrored
vec2 apo_box_px(int part, int f, vec3 h, vec3 lo, vec3 hi) {
    ivec2 o = APO_UVO[part];
    vec3 s = vec3(APO_SIZE[part]);
    if (part == 3 || part == 5) {
        h.x = lo.x + hi.x - h.x;
        f = f == 2 ? 4 : (f == 4 ? 2 : f);
    }
    vec3 q = (h - lo) / (hi - lo);
    vec2 a;
    vec2 e;
    vec2 g;
    if (f == 0) {
        a = vec2(s.z, 0.0); e = s.xz; g = vec2(q.x, 1.0 - q.z);
    } else if (f == 1) {
        a = vec2(s.z + s.x, 0.0); e = s.xz; g = vec2(q.x, 1.0 - q.z);
    } else if (f == 2) {
        a = vec2(0.0, s.z); e = s.zy; g = vec2(1.0 - q.z, q.y);
    } else if (f == 3) {
        a = vec2(s.z, s.z); e = s.xy; g = q.xy;
    } else if (f == 4) {
        a = vec2(s.z + s.x, s.z); e = s.zy; g = q.zy;
    } else {
        a = vec2(2.0 * s.z + s.x, s.z); e = s.xy; g = vec2(1.0 - q.x, q.y);
    }
    return vec2(o) + a + clamp(g, 0.001, 0.999) * e;
}

// the face (down, up, west, north, east, south) on axis a at the box's low or high side
int apo_face(int a, bool high) {
    return a == 0 ? (high ? 4 : 2) : (a == 1 ? (high ? 1 : 0) : (high ? 5 : 3));
}

vec3 apo_normal(int f) {
    return f == 0 ? vec3(0.0, -1.0, 0.0) : (f == 1 ? vec3(0.0, 1.0, 0.0) : (f == 2 ? vec3(-1.0, 0.0, 0.0)
        : (f == 3 ? vec3(0.0, 0.0, -1.0) : (f == 4 ? vec3(1.0, 0.0, 0.0) : vec3(0.0, 0.0, 1.0)))));
}

// A flat look on piece's box for part (the trace in the frame of the limb's half seg; bd its bend: cos, sin, tan of
// half): the nearest texel at least half opaque kept on clip's side, its front and back rows stretched so the hinge
// row ends on the mitre, as the skin's are. tile: the look's sheet tile (-1 none); glove: gloves' tile over it.
void apo_flat(int piece, int part, int seg, vec3 o, vec3 d, vec4 clip, vec3 bd, int tile, int glove, bool own, inout ApoHit best) {
    vec3 lo = APO_FLO[piece * 6 + part];
    vec3 hi = APO_FHI[piece * 6 + part];
    vec3 inv = 1.0 / d;
    vec3 ta = (lo - o) * inv;
    vec3 tb = (hi - o) * inv;
    vec3 tn = min(ta, tb);
    vec3 tf = max(ta, tb);
    float t0 = max(max(tn.x, tn.y), tn.z);
    float t1 = min(min(tf.x, tf.y), tf.z);
    if (t0 >= t1 || t1 <= 0.0) {
        return;
    }
    int a0 = tn.x >= tn.y && tn.x >= tn.z ? 0 : (tn.y >= tn.z ? 1 : 2);
    int a1 = tf.x <= tf.y && tf.x <= tf.z ? 0 : (tf.y <= tf.z ? 1 : 2);
    float hy = part >= 4 ? 6.0 : 4.0;
    for (int e = 0; e < 2; e++) {
        float t = e == 0 ? t0 : t1;
        if (t <= 0.0 || t >= best.t) {
            continue;
        }
        int a = e == 0 ? a0 : a1;
        bool high = e == 1 ? d[a] > 0.0 : d[a] < 0.0;
        int f = apo_face(a, high);
        vec3 h = o + d * t;
        if (dot(clip.xyz, h) > clip.w + 1e-4) {
            continue;
        }
        vec3 q = h;
        if (part >= 2 && (f == 3 || f == 5)) {
            float zt = h.z * bd.z;
            if (seg == 0) {
                q.y = lo.y + (h.y - lo.y) * (hy - lo.y) / max(hy - zt - lo.y, 1e-4);
            } else {
                q.y = hi.y - (hi.y - h.y) * (hi.y - hy) / max(hi.y - hy - zt, 1e-4);
            }
        }
        ivec2 at = ivec2(floor(apo_box_px(part, f, q, lo, hi) * 4.0));
        vec4 c = vec4(0.0);
        if (glove >= 0) {
            vec4 g = stitch_texel_fetch(apo_tile(glove, false) + at);
            if (g.a > 0.5) {
                c = vec4(g.rgb, 1.0);
            }
        }
        if (c.a < 0.5 && tile >= 0) {
            vec4 g = stitch_texel_fetch(apo_tile(tile, own) + at);
            if (g.a > 0.5) {
                // the plain look (tile 0) keeps its dye codes: leather's own colour
                int k = int(round(g.a * 255.0));
                vec3 leather = vec3(0.627, 0.396, 0.251);
                vec3 dye = tile == 0 && !own ? (k == 254 ? vec3(1.0) : (k == 253 ? mix(leather, vec3(1.0), 0.55) : leather)) : vec3(1.0);
                c = vec4(g.rgb * dye, 1.0);
            }
        }
        if (c.a < 0.5) {
            continue;
        }
        best = ApoHit(t, c, apo_normal(f), seg, 0.0);
    }
}

// A model's cubes (row; its look's records from recs) against the ray: the nearest hit kept on clip's side, dyed
// tintc; pull: drawn nearer the eye where it hangs in front of the body (an amulet's)
void apo_model(int row, int recs, vec3 o, vec3 d, vec4 clip, int seg, vec3 tintc, bool pull, inout ApoHit best) {
    Hit h = Hit(best.t, ivec2(0), -1, vec3(0.0), vec3(0.0));
    trace_row(row, recs, o, d, clip, h);
    if (h.face < 0) {
        return;
    }
    tint = vec4(tintc, 1.0);
    vec4 c = model_texel(stitch_texel_fetch(ivec2(face_texel(h.cube, h.face, h.q))), 1.0);
    if (c.a < 0.5) {
        return;
    }
    best = ApoHit(h.best, c, h.normal, seg, pull && (o + d * h.best).z < -2.0 ? AMULET_PULL : -MODEL_LIFT);
}

// An amulet's flat look on the leggings' body (its frame): on the plane AMULET_OUT in front of the box's front face
void apo_amulet(vec3 o, vec3 d, int tile, inout ApoHit best) {
    vec3 lo = APO_FLO[7];
    vec3 hi = APO_FHI[7];
    float z = lo.z - AMULET_OUT;
    if (abs(d.z) < 1e-6) {
        return;
    }
    float t = (z - o.z) / d.z;
    vec3 h = o + d * t;
    if (t <= 0.0 || t >= best.t || h.x < lo.x || h.x > hi.x || h.y < lo.y || h.y > hi.y) {
        return;
    }
    vec4 g = stitch_texel_fetch(apo_tile(tile, false) + ivec2(floor(apo_box_px(1, 3, h, lo, hi) * 4.0)));
    if (g.a > 0.5) {
        best = ApoHit(t, vec4(g.rgb, 1.0), vec3(0.0, 0.0, -1.0), 0, AMULET_PULL);
    }
}

// A cape (its model's rows from row, as armour_stitch's trace_cape has them) in the posed body's frame: it hangs from
// the shoulders as a standing wearer's does with no step (its swinging rows CAPE_REST back, the breeze, its sides'
// flap), and nothing of it shows below the ground (the plane dot(e, p) <= k in the leg's frame it is modelled in)
void apo_cape(int row, int recs, vec3 tintc, vec3 o, vec3 d, vec3 e, float k, inout ApoHit best) {
    vec4 split = stitch_texel_fetch(ivec2(9, row));
    int fixedRows = int(round(split.r * 255.0));
    int swingEnd = fixedRows + int(round(split.g * 255.0));
    int leftEnd = swingEnd + int(round(split.b * 255.0));
    int rows = leftEnd + int(round(stitch_texel_fetch(ivec2(11, row)).r * 255.0));
    float seconds = stitch_game_time * 1200.0;
    float back = CAPE_REST;
    float sway = CAPE_BREEZE * sin(seconds / CAPE_BREEZE_SECONDS * 6.2831853);
    float flap = CAPE_FLAP * (0.5 - 0.5 * cos(seconds / CAPE_FLAP_SECONDS * 6.2831853));
    vec3 hinge = apo_point(stitch_texel_fetch(ivec2(5, row)));
    vec3 pivot = apo_point(stitch_texel_fetch(ivec2(10, row)));
    Hit h = Hit(best.t, ivec2(0), -1, vec3(0.0), vec3(0.0));
    int hitKind = 0;
    for (int j = 0; j < 5; j++) {
        if (j < rows) {
            int kind = j < fixedRows ? 0 : (j < swingEnd ? 1 : (j < leftEnd ? 2 : 3));
            vec3 ok = o;
            vec3 dk = d;
            vec4 clip = vec4(e, k);
            if (kind == 1) {
                ok = hinge + turn_x(turn_z(o - hinge, -sway), -back);
                dk = turn_x(turn_z(d, -sway), -back);
                vec3 n = turn_x(turn_z(e, -sway), -back);
                clip = vec4(n, k - dot(e, hinge) + dot(n, hinge));
            } else if (kind >= 2) {
                float a = kind == 2 ? flap : -flap;
                ok = pivot + turn_y(o - pivot, -a);
                dk = turn_y(d, -a);
                vec3 n = turn_y(e, -a);
                clip = vec4(n, k - dot(e, pivot) + dot(n, pivot));
            }
            float before = h.best;
            trace_row(row + j, recs, ok, dk, clip, h);
            if (h.best < before) {
                hitKind = kind;
            }
        }
    }
    if (h.face < 0) {
        return;
    }
    vec3 nb = h.normal;
    if (hitKind == 1) {
        nb = turn_z(turn_x(nb, back), sway);
    } else if (hitKind >= 2) {
        nb = turn_y(nb, hitKind == 2 ? flap : -flap);
    }
    tint = vec4(tintc, 1.0);
    vec4 c = model_texel(animated_texel(h, recs), 1.0);
    if (c.a > 0.5) {
        best = ApoHit(h.best, c, nb, 0, 0.0);
    }
}

// Minecraft's entity lighting (minecraft_mix_light) for a normal in the vertex's space
float apo_light(vec3 n) {
    vec3 l0 = MSP_W2S * APO_L0;
    vec3 l1 = MSP_W2S * APO_L1;
    return min(1.0, (max(0.0, dot(l0, n)) + max(0.0, dot(l1, n))) * 0.6 + 0.4);
}
#endif

vec4 stitch_texel(StitchFragment f, vec4 texel) {
    // the card's plane, while every pixel of the quad still runs
    vec3 dx = dFdx(f.position);
    vec3 dy = dFdy(f.position);
#if defined(MSP_POSE_FORM) && defined(MSP_W2S) && defined(STITCH_HAS_FRAGMENT_POSITION)
    if (f.uv.x < 3.0) {
        return texel;
    }
    int c1 = int(round(f.uv.x - 4.0));
    int c2 = int(round(f.uv.y - 4.0));
    int part = c1 & 7;
    int pose = (c1 >> 3) & 63;
    int look = (c1 >> 9) & 255;
    int worn = c2 & 255;
    int turn = (c2 >> 8) & 255;
    vec3 np = cross(dx, dy);
    if (pose >= APO_NPOSE || part > 5 || dot(np, np) < 1e-30) {
        return vec4(0.0);
    }
    ivec2 size = stitch_texture_size();
    vec4 mark = stitch_texel_fetch(ivec2(size.x - 1, 0));
    int layer = mark.g < 0.25 ? 1 : 2;
    bool own = int(round(mark.a * 255.0)) == 2;
    int piece = layer == 2 ? 1 : (part == 0 ? 3 : (part <= 3 ? 0 : 2));
    int top = apo_u24(stitch_texel_fetch(ivec2(size.x - 2, 0)));
    vec4 s = apo_sphere(pose, piece, part, look, worn, own, top);
    float at = float(turn) * (6.2831853 / 256.0);
    mat3 Q = apo_q(MSP_W2S, vec2(cos(at), sin(at)));
    float sc = APO_SCALE / 16.0;
    vec3 eye = apo_eye();
    // the sphere's middle: the card's plane is square to the line from the eye to it
    vec3 n = normalize(np);
    if (dot(n, f.position - eye) < 0.0) {
        n = -n;
    }
    vec3 C = eye + n * dot(f.position - eye, n);
    vec3 origin = C - sc * (Q * apo_rider(s.xyz));
    // the ray in the part's frame (a cape's in the body's)
    int tp = part == 0 ? 1 : part;
    mat3 Ru = APO_ROT[pose * 6 + tp];
    vec3 base = apo_rider(APO_PPIVOT[tp] + APO_OFF[pose * 6 + tp]);
    mat3 Mi = transpose(Ru) * transpose(Q) / sc;
    vec3 o0 = Mi * (eye - origin) - transpose(Ru) * base;
    vec3 d0 = Mi * (f.position - eye);
    ApoHit best = ApoHit(1e30, vec4(0.0), vec3(0.0), 0, 0.0);
    bool limb = tp >= 2;
    vec3 bd = limb ? APO_BEND[pose * 4 + tp - 2] : vec3(1.0, 0.0, 0.0);
    mat3 B = limb ? apo_bend(pose, tp) : mat3(1.0);
    if (piece == 3) {
        int column = MS_CAPE_COLUMN + worn;
        // the ground's plane in the cape's (the standing leg's) frame: pose space y <= APO_GROUND
        vec3 e = transpose(Ru) * vec3(0.0, 1.0, 0.0);
        float k = APO_GROUND - (APO_PPIVOT[1] + APO_OFF[pose * 6 + 1]).y - dot(e, APO_CAPE_ORIGIN);
        apo_cape(apo_u24(stitch_texel_fetch(ivec2(column, top + 1))), apo_u24(stitch_texel_fetch(ivec2(column, top + 5))),
                 stitch_texel_fetch(ivec2(column, top + 3)).rgb, o0 - APO_CAPE_ORIGIN, d0, e, k, best);
    } else {
        int column = own ? 0 : look;
        int kind = piece == 2 ? 1 : 0;
        int model = top > 0 ? apo_u24(stitch_texel_fetch(ivec2(column, top + kind))) : 0;
        int recs = model > 0 ? apo_u24(stitch_texel_fetch(ivec2(column, top + 4 + kind))) : 0;
        vec3 tintc = model > 0 ? stitch_texel_fetch(ivec2(column, top + 2 + kind)).rgb : vec3(1.0);
        int tile = own ? 0 : (layer == 1 ? MS_TILE_1[look] : MS_TILE_2[look]);
        int flatTile = model > 0 || (!own && look == APO_BARE[piece]) ? -1 : tile;
        int glove = !own && piece == 0 && tp >= 2 && worn < MS_GLOVES_COUNT ? MS_GLOVES_TILE[worn] : -1;
        bool cubes = model > 0 && stitch_texel_fetch(ivec2(0, model + tp - 1)).r > 0.5 / 255.0;
        float hy = tp >= 4 ? 6.0 : 4.0;
        vec3 H = vec3(0.0, hy, 0.0);
        for (int seg = 0; seg < 2; seg++) {
            if (seg == 1 && !limb) {
                break;
            }
            vec3 o = seg == 0 ? o0 : H + transpose(B) * (o0 - H);
            vec3 d = seg == 0 ? d0 : transpose(B) * d0;
            // a limb's half keeps to its side of the mitre; a chestplate's body stops at the waist
            vec4 clip = limb ? (seg == 0 ? vec4(0.0, 1.0, bd.z, hy) : vec4(0.0, -1.0, bd.z, -hy))
                : (piece == 0 ? vec4(0.0, 1.0, 0.0, APO_WAIST) : vec4(0.0, 0.0, 0.0, 1.0));
            if (cubes) {
                apo_model(model + tp - 1, recs, o, d, clip, seg, tintc, false, best);
            }
            if (flatTile >= 0 || glove >= 0) {
                apo_flat(piece, tp, seg, o, d, clip, bd, flatTile, glove, own, best);
            }
        }
        if (!own && piece == 1 && tp == 1 && worn < MS_AMULET_COUNT) {
            int am = top > 0 ? apo_u24(stitch_texel_fetch(ivec2(worn, top + 1))) : 0;
            if (am > 0) {
                apo_model(am, apo_u24(stitch_texel_fetch(ivec2(worn, top + 5))), o0, d0, vec4(0.0, 0.0, 0.0, 1.0), 0,
                          stitch_texel_fetch(ivec2(worn, top + 3)).rgb, true, best);
            } else {
                apo_amulet(o0, d0, MS_AMULET_TILE[worn], best);
            }
        }
    }
    if (best.t >= 1e29) {
        return vec4(0.0);
    }
    // the hit where the pose has it (a lower half's point is the same point of the unbent ray), lit by its face
    vec3 hit = origin + sc * (Q * (base + Ru * (o0 + d0 * best.t)));
    vec3 nrm = normalize(Q * (Ru * (best.seg == 1 ? B * best.n : best.n)));
#ifdef STITCH_HAS_FRAGMENT_DEPTH
    vec3 depthAt = hit;
    if (best.pull != 0.0) {
        float dist = length(hit - eye);
        vec3 toEye = normalize(eye - hit);
        // an amulet's, nearer the eye where it hangs in front and is seen from the front (as the armour stitch's);
        // a model's, MODEL_LIFT out along its normal (along the eye's line, the steeper the further, to four times)
        float nearer = best.pull > 0.0 ? best.pull * sc * clamp(dot(toEye, normalize(Q * (Ru * vec3(0.0, 0.0, -1.0)))), 0.0, 1.0)
            : -best.pull * sc / max(abs(dot(toEye, nrm)), 0.25);
        depthAt = eye + (hit - eye) * max(dist - nearer, dist * 0.5) / max(dist, 1e-4);
    }
    stitch_set_depth(depthAt);
#endif
    return vec4(best.c.rgb * apo_light(nrm), 1.0);
#else
    return texel;
#endif
}
