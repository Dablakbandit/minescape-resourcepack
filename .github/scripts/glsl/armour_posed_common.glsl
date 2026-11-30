
mat3 apo_rx(float a) { float c = cos(a), s = sin(a); return mat3(1.0, 0.0, 0.0, 0.0, c, s, 0.0, -s, c); }
mat3 apo_ry(float a) { float c = cos(a), s = sin(a); return mat3(c, 0.0, -s, 0.0, 1.0, 0.0, s, 0.0, c); }
mat3 apo_rz(float a) { float c = cos(a), s = sin(a); return mat3(c, s, 0.0, -s, c, 0.0, 0.0, 0.0, 1.0); }
// ModelPart's order: z, then y, then x
mat3 apo_euler(vec3 r) { return apo_rz(r.z) * apo_ry(r.y) * apo_rx(r.x); }

// model space to the vertex's (poses.py's msp_q): w2s * Ry(a) * diag(-1, -1, 1), cs = (cos a, sin a), a = 180 degrees
// less the yaw
mat3 apo_q(mat3 w2s, vec2 cs) {
    return w2s * mat3(cs.x, 0.0, -cs.y, 0.0, 1.0, 0.0, cs.y, 0.0, cs.x) * mat3(-1.0, 0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0, 1.0);
}

// a pose-space point (model px from the standing model's origin) from the rider's model origin, as msp_base has it
vec3 apo_rider(vec3 p) {
    return p - vec3(0.0, APO_ORIGIN_Y + APO_LIFT * 16.0 / APO_SCALE, 0.0);
}

// a limb's bend at its knee or elbow (about x)
mat3 apo_bend(int pose, int part) {
    vec3 bd = APO_BEND[pose * 4 + part - 2];
    return mat3(1.0, 0.0, 0.0, 0.0, bd.x, bd.y, 0.0, -bd.y, bd.x);
}

int apo_u24(vec4 t) {
    ivec3 b = ivec3(round(t.rgb * 255.0));
    return (b.r << 16) | (b.g << 8) | b.b;
}

// armour_models' points: model px, a quarter pixel a step from 128
vec3 apo_point(vec4 t) {
    return (round(t.rgb * 255.0) - 128.0) / 4.0;
}

// where the eye is (eye_position), else the origin
vec3 apo_eye() {
#ifdef STITCH_HAS_EYE_POSITION
    return stitch_eye_position();
#else
    return vec3(0.0);
#endif
}

// the smallest sphere holding two (centre, radius; radius 0 none)
vec4 apo_union(vec4 a, vec4 b) {
    if (b.w <= 0.0) {
        return a;
    }
    if (a.w <= 0.0) {
        return b;
    }
    float d = length(b.xyz - a.xyz);
    if (d + b.w <= a.w) {
        return a;
    }
    if (d + a.w <= b.w) {
        return b;
    }
    float r = (d + a.w + b.w) * 0.5;
    return vec4(a.xyz + (b.xyz - a.xyz) * ((r - a.w) / max(d, 1e-6)), r);
}

// a sphere in part's own space where the pose puts it (pose space): a limb's, one holding it on both halves
vec4 apo_posed_sphere(int pose, int part, vec3 c, float r) {
    mat3 R = APO_ROT[pose * 6 + part];
    vec3 base = APO_PPIVOT[part] + APO_OFF[pose * 6 + part];
    if (part < 2) {
        return vec4(base + R * c, r);
    }
    vec3 H = vec3(0.0, part >= 4 ? 6.0 : 4.0, 0.0);
    vec3 u = R * c;
    vec3 l = R * (H + apo_bend(pose, part) * (c - H));
    return vec4(base + (u + l) * 0.5, length(u - l) * 0.5 + r);
}

// a traced part's sphere from its row (armour_models.traced: texel 1 its centre, 2 its radius)
vec4 apo_row_sphere(int pose, int part, int row) {
    return apo_posed_sphere(pose, part, apo_point(stitch_texel_fetch(ivec2(1, row))), stitch_texel_fetch(ivec2(2, row)).r * 255.0 / 4.0);
}

// how far a cape's model reaches from its space's origin, every row turned as far as it goes (as armour_stitch's
// trace_card works it out)
float apo_cape_reach(int row) {
    vec4 split = stitch_texel_fetch(ivec2(9, row));
    int fixedRows = int(round(split.r * 255.0));
    int swingEnd = fixedRows + int(round(split.g * 255.0));
    int rows = swingEnd + int(round(split.b * 255.0)) + int(round(stitch_texel_fetch(ivec2(11, row)).r * 255.0));
    vec3 hinge = apo_point(stitch_texel_fetch(ivec2(5, row)));
    vec3 pivot = apo_point(stitch_texel_fetch(ivec2(10, row)));
    float far = 0.0;
    for (int k = 0; k < 5; k++) {
        if (k < rows) {
            vec3 c = apo_point(stitch_texel_fetch(ivec2(1, row + k)));
            float span = stitch_texel_fetch(ivec2(2, row + k)).r * 255.0 / 4.0;
            vec3 about = k < fixedRows ? vec3(0.0) : (k < swingEnd ? hinge : pivot);
            far = max(far, length(about) + length(c - about) + span);
        }
    }
    return far;
}

// What a card of piece (0 chest, 1 legs, 2 boots, 3 the cape) draws on part, posed: a sphere holding it (pose space,
// px), radius 0 for nothing. look: the item's tile; worn: what it carries (gloves, an amulet, a cape) by its table's
// index; own: an item's own tile (OptiFine's CIT, the tables' column 0); top: the sheet's traced models' first row.
vec4 apo_sphere(int pose, int piece, int part, int look, int worn, bool own, int top) {
    if (piece == 3) {
        if (own || worn >= MS_CAPE_COUNT || top <= 0) {
            return vec4(0.0);
        }
        int row = apo_u24(stitch_texel_fetch(ivec2(MS_CAPE_COLUMN + worn, top + 1)));
        return row > 0 ? apo_posed_sphere(pose, 1, APO_CAPE_ORIGIN, apo_cape_reach(row) + 1.0) : vec4(0.0);
    }
    int fi = (pose * 3 + piece) * 6 + part;
    int model = top > 0 ? apo_u24(stitch_texel_fetch(ivec2(own ? 0 : look, top + (piece == 2 ? 1 : 0)))) : 0;
    vec4 s = vec4(0.0);
    if (model > 0) {
        int row = model + part - 1;
        if (stitch_texel_fetch(ivec2(0, row)).r > 0.5 / 255.0) {
            s = apo_row_sphere(pose, part, row);
        }
    } else if (own || look != APO_BARE[piece]) {
        s = APO_FLAT[fi];
    }
    if (!own && piece == 0 && part >= 2 && worn < MS_GLOVES_COUNT) {
        s = apo_union(s, APO_FLAT[fi]);
    }
    if (!own && piece == 1 && part == 1 && worn < MS_AMULET_COUNT) {
        int am = top > 0 ? apo_u24(stitch_texel_fetch(ivec2(worn, top + 1))) : 0;
        s = apo_union(s, am > 0 ? apo_row_sphere(pose, 1, am) : APO_FLAT[fi]);
    }
    return s;
}
