// MineScape's animated mobs (.github/scripts/build_mobs.py, mobs/animated.json): a mob is an item on an
// armour stand's head whose texture is a sprite carrying its animations, S x S (a multiple of 64 up to 1024), wherever
// the atlas put it: from the top each face's 4 x 4 id block, the 2 x 2 block at each of its corners saying in its low
// bits which face it is, how big the sprite is and where in it that corner sits, and the texels the faces draw, each
// set once however many faces draw it; a header in the bottom row (the magic at both ends, where the clips and
// keyframes start, the bone count, the head display's scale); the records up from it. A face's model uv covers its id
// block: each vertex finds the sprite from its own uv, points its uv at the face's texels (always, so a face draws
// them still or posed), works out how the model was turned and scaled where it is drawn, and poses its bone as the
// clip the item's dye names has it at this tick. Anything else drawn with these shaders has no magic where its corners
// say and is left as it is.
//
// How the model was turned: where the program can share a quad's corners (subgroup shuffles), from two edges of the
// face at rest and as drawn (a shader pack's program on 26.3 on shares them, and draws 26.3's tilted model: its faces
// say so by their uv, and are measured against their tilted rest). Where it can't (26.3: its OpenGL backend can't
// take shuffles), a mob stands upright and only turns about the vertical, so its turn is the one that takes the face's rest normal to the drawn one and the
// model's up to the world's; 26.3's models are drawn with every cube tilted (build_mobs.py's TILT) so that no face
// points straight up or down, and each vertex is put back where the untilted model, posed, has it. A menu slot's draw
// there isn't upright: its turn is the screen's own, which is known (slotDraw).

const int MARK = 254;
const ivec3 MAGIC = ivec3(77, 66, 52);
const int FACE_TEXELS = 28;
// a face record's uvs of its texels are in this many parts of a texel
const float CONTENT_UNIT = 16384.0;
const int KEY_TEXELS = 5;
// a keyframe's rotation leaves out its largest component: the other three are within this of 0
const float ROOT_HALF = 0.70710678;
const int LOOP = 1;
const int NO_CLIP = 31;
// how far in from its face's edges a mob's uv sits, in texels, and how far off that a vertex may be (some versions
// pull a model's uvs a little towards each face's middle)
const float INSET = 0.125;
const float INSET_SLACK = 0.05;
// a tilted model's uvs (build_mobs.py's TILTED_INSET) sit further in, which tells its faces from the untilted model's
const float TILTED_INSET = 0.3125;
// an armour stand draws its head item at 0.625 of a block per 16 units, times the head display's scale
const float HEAD_ITEM = 0.625 / 16.0;
// a screen's display turns every mob's icon by this (build_mobs.py's GUI_TURN, 30 then 45 degrees, x then y), and
// draws it into its slot of the screen's atlas of items flipped upside down (GuiItemAtlas: scale(s, -s, s))
const mat3 GUI_TURN = mat3(1.0, 0.0, 0.0, 0.0, 0.8660254, 0.5, 0.0, -0.5, 0.8660254)
    * mat3(0.70710678, 0.0, -0.70710678, 0.0, 1.0, 0.0, 0.70710678, 0.0, 0.70710678);
const mat3 SLOT_FLIP = mat3(1.0, 0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0, 1.0);
// where 26.3's tilted cubes' own axes point (build_mobs.py's TILT, a cube's x, y and z): each leans 35 degrees up
const mat3 TILTED_AXES = mat3(0.70710678, 0.57735027, -0.40824829, -0.70710678, 0.57735027, -0.40824829, 0.0, 0.57735027, 0.81649658);
// the biggest gui scale a slot is looked for at (a slot is 16 pixels of the atlas a gui scale)
const int MOST_GUI_SCALE = 16;

ivec4 texel(ivec2 p) {
    return ivec4(round(stitch_texel_fetch(p) * 255.0));
}

bool magic(ivec2 p) {
    ivec4 t = texel(p);
    return t.rgb == MAGIC && t.a == MARK;
}

ivec4 record(ivec2 origin, int size, int i) {
    return texel(origin + ivec2(i % size, size - 2 - i / size));
}

int number(ivec4 t) {
    return (t.r << 16) | (t.g << 8) | t.b;
}

// The face a vertex is a corner of, from its own uv: an eighth of a texel in from its face's edges, so its texel is
// the face's corner texel and the side of it the uv sits says which corner. The 2 x 2 block in from that corner holds
// in the low 3 bits of its red, green and blue (9 bits each: the corner's own, the one beside it, the one under or
// over it, the one across) the face's number (12 bits), the sprite's size (4: 64 * (code + 1)) and the corner texel's
// own place in the sprite (10 across, 10 down); with that the sprite's top left in the atlas. False where it isn't a
// mob's. Tilted where the uv sits TILTED_INSET in: a face of 26.3's tilted model.
bool faceAt(vec2 uv, ivec2 atlas, out int face, out int size, out ivec2 origin, out ivec2 local, out bool tilted) {
    face = 0;
    size = 0;
    origin = ivec2(0);
    local = ivec2(0);
    vec2 t = uv * vec2(atlas);
    vec2 f = fract(t);
    vec2 in_by = min(f, 1.0 - f);
    tilted = all(lessThanEqual(abs(in_by - TILTED_INSET), vec2(INSET_SLACK)));
    if (!tilted && any(greaterThan(abs(in_by - INSET), vec2(INSET_SLACK)))) {
        return false;
    }
    ivec2 p = ivec2(floor(t));
    ivec2 d = ivec2(f.x > 0.5 ? -1 : 1, f.y > 0.5 ? -1 : 1);
    if (any(lessThan(p, ivec2(1))) || any(greaterThanEqual(p, atlas - 1))) {
        return false;
    }
    ivec2 at[4] = ivec2[](p, p + ivec2(d.x, 0), p + ivec2(0, d.y), p + d);
    int bits[4];
    for (int k = 0; k < 4; k++) {
        ivec4 c = texel(at[k]);
        bits[k] = (c.r & 7) | ((c.g & 7) << 3) | ((c.b & 7) << 6);
    }
    int low = bits[0] | (bits[1] << 9) | (bits[2] << 18);
    face = low & 4095;
    size = 64 * (((low >> 12) & 15) + 1);
    local = ivec2((low >> 16) & 1023, ((low >> 26) | (bits[3] << 1)) & 1023);
    origin = p - local;
    return all(greaterThanEqual(origin, ivec2(0))) && all(lessThanEqual(origin + size, atlas))
        && magic(origin + ivec2(0, size - 1)) && magic(origin + ivec2(size - 1));
}

// Which of the face's uv rect corners (min-min, max-min, max-max, min-max) is nearest a place in the sprite.
int cornerOf(ivec2 origin, int size, int face, ivec2 local) {
    int at = face * FACE_TEXELS;
    ivec4 t1 = record(origin, size, at + 1);
    ivec4 t2 = record(origin, size, at + 2);
    ivec4 t3 = record(origin, size, at + 3);
    int u0 = t1.r * 256 + t1.g;
    int v0 = t1.b * 256 + t2.r;
    int u1 = t2.g * 256 + t2.b;
    int v1 = t3.r * 256 + t3.g;
    bool right = abs(local.x - u1) < abs(local.x - u0);
    bool bottom = abs(local.y - v1) < abs(local.y - v0);
    return bottom ? (right ? 2 : 3) : (right ? 1 : 0);
}

// Where the model rests at one of the face's uv rect corners; tilted, where 26.3's tilted model draws it.
vec3 restAt(ivec2 origin, int size, int face, int k, bool tilted) {
    int at = face * FACE_TEXELS + (tilted ? 12 : 4) + 2 * k;
    ivec4 a = record(origin, size, at);
    ivec4 b = record(origin, size, at + 1);
    return vec3(a.r * 256 + a.g, a.b * 256 + b.r, b.g * 256 + b.b) / 512.0 - 32.0;
}

// Where the face's texels are (in the sprite, in texels) at one of its id block's corners.
vec2 texelsAt(ivec2 origin, int size, int face, int k) {
    int at = face * FACE_TEXELS + 20 + 2 * k;
    return vec2(number(record(origin, size, at)), number(record(origin, size, at + 1))) / CONTENT_UNIT;
}

// A bone's keyframe, five 24-bit numbers: 0 which of the rotation's components is left out (its largest, 2 bits) and
// two of the other three (11 bits each), 1 the third (11) and the x scale (12, in 1024ths), 2 and 3 the offset, 4 the y
// and z scales (12 each).
void key(ivec2 origin, int size, int at, out vec4 q, out vec3 offset, out vec3 grow) {
    int w0 = number(record(origin, size, at));
    int w1 = number(record(origin, size, at + 1));
    int w4 = number(record(origin, size, at + 4));
    vec3 c = vec3((w0 >> 11) & 2047, w0 & 2047, w1 >> 13) / 2047.0 * (2.0 * ROOT_HALF) - ROOT_HALF;
    float big = sqrt(max(0.0, 1.0 - dot(c, c)));
    int left = w0 >> 22;
    q = left == 0 ? vec4(big, c) : left == 1 ? vec4(c.x, big, c.yz) : left == 2 ? vec4(c.xy, big, c.z) : vec4(c, big);
    ivec4 a = record(origin, size, at + 2);
    ivec4 b = record(origin, size, at + 3);
    offset = vec3(a.r * 256 + a.g, a.b * 256 + b.r, b.g * 256 + b.b) / 512.0 - 64.0;
    grow = vec3((w1 >> 1) & 4095, w4 >> 12, w4 & 4095) / 1024.0;
}

// Whether a clip poses the model: not the resting pose. A once-clip that has ended still does, standing in its last
// frame until the next dye: the cubes as built, which it went back to, are no pose of the mob's (they lack its bones' own
// turns), and showed for the few frames the clip after it took to fade in.
bool posing(ivec2 origin, int size, int clips, int clip) {
    return clip != 0 && clip != NO_CLIP && record(origin, size, clips + 2 * clip).b > 0;
}

// A bone's transform in a clip, ticks into it (a looping clip plays on the game's clock instead): rotation,
// offset and scale along each of the bone's axes; the resting pose's where the clip is 0, its last frame's once any
// other has ended.
void pose(ivec2 origin, int size, int clips, int keys, int bones, int bone, int clip, float ticks, float now,
          out vec4 q, out vec3 offset, out vec3 grow) {
    q = vec4(0.0, 0.0, 0.0, 1.0);
    offset = vec3(0.0);
    grow = vec3(1.0);
    if (!posing(origin, size, clips, clip)) {
        return;
    }
    ivec4 c0 = record(origin, size, clips + 2 * clip);
    int first = c0.r * 256 + c0.g;
    int frames = c0.b;
    int end = record(origin, size, clips + 2 * clip + 1).r;
    float f = end == LOOP ? mod(now, float(frames)) : min(ticks, float(frames - 1));
    int f0 = int(floor(f));
    int f1 = end == LOOP ? (f0 + 1) % frames : min(f0 + 1, frames - 1);
    float k = f - float(f0);
    int k0 = keys + ((first + f0) * bones + bone) * KEY_TEXELS;
    int k1 = keys + ((first + f1) * bones + bone) * KEY_TEXELS;
    vec4 q0;
    vec4 q1;
    vec3 o0;
    vec3 o1;
    vec3 g0;
    vec3 g1;
    key(origin, size, k0, q0, o0, g0);
    key(origin, size, k1, q1, o1, g1);
    q = normalize(mix(q0, dot(q0, q1) < 0.0 ? -q1 : q1, k));
    offset = mix(o0, o1, k);
    grow = mix(g0, g1, k);
}

// A menu slot's draw of a mob on 26.3. From 1.21.6 a screen draws an item into its own slot of an atlas of items, an
// orthographic one: the vertex is at the slot's middle plus s * SLOT_FLIP * (the gui display's translation, turn and
// scale of the model, about its middle), s the slot's size (16 a gui scale), the slot a whole number of slots in. With
// the display (build_mobs.py writes its scale and translation into the sprite's header) and this vertex's place at rest,
// only the slot's size is unknown: the one for which this vertex sits that many slots in, across and down, is it. A draw
// that isn't a slot's (a mob on a head in the inventory's player preview, turned with the player) fits no size, or its
// normal isn't the face's turned as a slot turns it, and is left as it is.
bool slotDraw(vec3 position, vec3 normal, vec3 rest, vec3 restNormal, ivec2 origin, int header, out float pixels) {
    pixels = 0.0;
    float g = float(number(texel(origin + ivec2(5, header)))) / 4096.0;
    vec2 shift = (vec2(number(texel(origin + ivec2(6, header))), number(texel(origin + ivec2(7, header)))) / 65536.0 - 128.0) / 16.0;
    if (g <= 0.0 || dot(normalize(normal), normalize(SLOT_FLIP * GUI_TURN * restNormal)) < 0.999) {
        return false;
    }
    vec3 a = vec3(shift, 0.0) + GUI_TURN * (g * (rest / 16.0 - 0.5));
    float best = 1.0;
    for (int i = 1; i <= MOST_GUI_SCALE; i++) {
        float s = 16.0 * float(i);
        vec2 slot = vec2(position.x / s - 0.5 - a.x, position.y / s - 0.5 + a.y);
        vec2 off = abs(slot - floor(slot + 0.5));
        float e = max(off.x, off.y);
        if (e < best) {
            best = e;
            pixels = s;
        }
    }
    return best < 0.01;
}

vec3 rotate(vec4 q, vec3 v) {
    return v + 2.0 * cross(q.xyz, cross(q.xyz, v) + q.w * v);
}

// An orthonormal frame from two edges of a face.
mat3 frame(vec3 a, vec3 b) {
    vec3 x = normalize(a);
    vec3 y = normalize(b - x * dot(x, b));
    return mat3(x, y, cross(x, y));
}

void stitch_vertex(inout StitchVertex v) {
#ifdef STITCH_HAS_QUAD_CORNERS
    vec3 corners[4];
    vec2 uvs[4];
    // every vertex shares its corners, whatever it is (the lanes beside it may be a mob's)
    bool quad = stitch_quad_corners(corners, uvs);
#endif
    ivec2 atlas = stitch_texture_size();
    int face;
    int size;
    ivec2 origin;
    ivec2 local;
    bool tilted;
    if (!faceAt(v.uv, atlas, face, size, origin, local, tilted)) {
        return;
    }
    // the dye: the clip (5 bits), the clip before it (5, 31 for none to fade from), how many ticks into that one
    // it was when this one started (6), and the tick this one started (the game time mod 240)
    ivec3 dye = ivec3(round(v.color.rgb * 255.0));
    int value = (dye.r << 16) | (dye.g << 8) | dye.b;
    // the dye is data, not a tint
    v.color = vec4(1.0, 1.0, 1.0, v.color.a);
    int clip = value >> 19;
    int before = (value >> 14) & 31;
    int beforeAt = (value >> 8) & 63;
    int header = size - 1;
    int clips = number(texel(origin + ivec2(1, header)));
    int keys = number(texel(origin + ivec2(2, header)));
    int bones = texel(origin + ivec2(3, header)).r;
    // a clip the model hasn't got is its rest (an undyed head's leather colour reads as one)
    int count = (keys - clips) / 2 - 1;
    if (clip > count) {
        clip = 0;
    }
    if (before > count) {
        before = NO_CLIP;
    }
    float now = stitch_game_time * 24000.0;
    float since = mod(now - float(value & 255), 240.0);
    int blend = clip == NO_CLIP ? 0 : record(origin, size, clips + 2 * clip + 1).g;
    bool fading = before != NO_CLIP && float(blend) > since;
    bool moving = fading || posing(origin, size, clips, clip);
    int at = face * FACE_TEXELS;
    int k = cornerOf(origin, size, face, local);
    // the face draws its texels, not its id block (the quad's corners, shared above, are its uvs as Minecraft gave them)
    v.uv = (vec2(origin) + texelsAt(origin, size, face, k)) / vec2(atlas);
    vec3 rest = restAt(origin, size, face, k, false);
    mat3 turn;
    float scale;
    vec3 here;
    vec3 restNormal;
#ifdef STITCH_HAS_QUAD_CORNERS
    // the turn and scale from two edges of this face at rest and as drawn, each corner's rest found by its own uv
    // (a shader pack's program from 26.3 shares corners too, but draws the tilted model: measured against the tilted
    // rest, and put where the untilted model, posed, has it, at rest as well)
    if ((!moving && !tilted) || !quad) {
        // at rest, or no corners to measure from (a device without subgroup shuffles): it stands still
        return;
    }
    vec3 r[4];
    for (int i = 0; i < 4; i++) {
        r[i] = restAt(origin, size, face, cornerOf(origin, size, face, ivec2(round(uvs[i] * vec2(atlas))) - origin), tilted);
    }
    vec3 r1 = r[1] - r[0];
    vec3 r3 = r[3] - r[0];
    vec3 e1 = corners[1] - corners[0];
    vec3 e3 = corners[3] - corners[0];
    scale = length(e1) / length(r1);
    // A screen from 1.20 mirrors what it draws (the pose that flips its y turns the vertices before they get here),
    // and two edges can't tell a mirror from a turn: the frame as drawn then has its third axis the wrong way, every
    // bone's move off a face's plane went the wrong way, and the model came apart in a menu slot
    float hand = 1.0;
#ifdef STITCH_HAS_ORIENTATION
    hand = stitch_handedness();
#endif
    turn = frame(e1, e3) * mat3(1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, hand) * transpose(frame(r1, r3));
    if (tilted) {
        // the drawn normal is the tilted face's (or the nearest axis to it): the untilted face's own, turned
        vec3 u[4];
        for (int i = 0; i < 4; i++) {
            u[i] = restAt(origin, size, face, i, false);
        }
        float sgn = (record(origin, size, at).g & 1) != 0 ? -1.0 : 1.0;
        here = restAt(origin, size, face, k, true);
        restNormal = sgn * normalize(cross(u[1] - u[0], u[3] - u[0]));
    } else {
        here = rest;
        restNormal = transpose(turn) * v.normal;
    }
#elif defined(STITCH_HAS_ORIENTATION)
    vec3 t[4];
    vec3 u[4];
    for (int i = 0; i < 4; i++) {
        t[i] = restAt(origin, size, face, i, true);
        u[i] = restAt(origin, size, face, i, false);
    }
    float sgn = (record(origin, size, at).g & 1) != 0 ? -1.0 : 1.0;
    restNormal = sgn * normalize(cross(u[1] - u[0], u[3] - u[0]));
    if (stitch_in_screen()) {
        // a screen draws a mob by its model for screens, not tilted (build_mobs.py's SCREEN_MODELS): in a menu slot
        // posed by the slot's own turn and size; anything else in a screen, or at rest, as it is
        float pixels;
        if (!moving || !slotDraw(v.position, v.normal, rest, restNormal, origin, header, pixels)) {
            return;
        }
        turn = SLOT_FLIP * GUI_TURN;
        scale = pixels * float(number(texel(origin + ivec2(5, header)))) / 4096.0 / 16.0;
        here = rest;
    } else {
        // upright, turned about the vertical: the turn that takes the tilted face's rest normal to its drawn one and
        // the model's up to the world's, at the head display's scale; always, to untilt it
        // Minecraft gives a face the normal of the axis nearest its own, which the tilt keeps level; Sodium gives it
        // its own, along one of its tilted cube's axes (which, its record says: a sliver's corners are too rough to),
        // and those all lean: how far up or down the drawn one points (0.577, or 0 for Minecraft's) says which it is
        vec3 n = sgn * cross(t[1] - t[0], t[3] - t[0]);
        vec3 a = abs(n);
        vec3 snapped = a.x >= a.z && a.x >= a.y ? vec3(sign(n.x), 0.0, 0.0) : a.z >= a.y ? vec3(0.0, 0.0, sign(n.z)) : vec3(0.0, sign(n.y), 0.0);
        vec3 drawn = normalize(v.normal);
        int side = record(origin, size, at).b;
        vec3 still = abs(dot(drawn, stitch_up())) < 0.29 ? snapped : (side & 1) != 0 ? -TILTED_AXES[side >> 1] : TILTED_AXES[side >> 1];
        turn = frame(drawn, stitch_up()) * transpose(frame(still, vec3(0.0, 1.0, 0.0)));
        scale = HEAD_ITEM * float(number(texel(origin + ivec2(4, header)))) / 4096.0;
        here = t[k];
    }
#else
    return;
#endif

    int bone = record(origin, size, at).r;
    vec4 q;
    vec3 offset;
    vec3 grow;
    pose(origin, size, clips, keys, bones, bone, clip, since, now, q, offset, grow);
    if (fading) {
        // the clip before goes on from where it was, fading into this one
        vec4 qb;
        vec3 ob;
        vec3 gb;
        pose(origin, size, clips, keys, bones, bone, before, float(beforeAt) + since, now, qb, ob, gb);
        float w = smoothstep(0.0, 1.0, since / float(blend));
        q = normalize(mix(qb, dot(qb, q) < 0.0 ? -q : q, w));
        offset = mix(ob, offset, w);
        grow = mix(gb, grow, w);
    }
    // the bone scales along its own axes, then turns; a normal by the inverse of that scale (times the other two axes'
    // scales: the same direction, and a scale of 0 divides nothing), at its own length
    vec3 posed = rotate(q, grow * rest) + offset;
    vec3 n = restNormal * grow.yzx * grow.zxy;
    v.position += scale * (turn * (posed - here));
    v.normal = turn * rotate(q, dot(n, n) > 0.0 ? normalize(n) * length(restNormal) : restNormal);
}
