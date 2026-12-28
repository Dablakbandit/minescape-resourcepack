"""Builds the slot text shader into the pack for every Minecraft release from 1.18.2 on, new ones included.

The plugin writes numbers in the corners of menu slots through a window's title, which Minecraft draws
behind the items. The slot fonts (font/slot.png, font/slot_box.png) mark their glyph cells with a
pixel the text vertex shader looks for, and it lifts those glyphs level with stack counts, in front of
the items.

From 1.21.6 the GUI is drawn in layers, not by depth: an item goes in the layer above any text it
overlaps, and in a layer text is drawn after images. Lifted, slot text would stay behind the items it
overlaps. So for those releases an overlay (shader_slot_layers) sets the slot font's glyphs up in the
title's own line, clear of every item, which puts the title in the items' layer, and its markers say
which row each glyph belongs to; the shader moves it down there, in front of the items.

The text shader changes form between versions (rendertype_text, then core/text from 26.2), so nothing
is stored here but the change itself. Mojang's version list gives every release since 1.18.2; from
each client jar only its text shader and pack format are read (HTTP range requests, cached in
cache/mc_shaders). Releases with the same shader share one overlay over their pack formats, holding
that vanilla shader with the change applied. Two lines anchor the change, the same in every release so
far: `void main()` and the line setting gl_Position. A release where either is missing gets no
overlay, keeps its vanilla shader and loses only the lift, and the build says so.

    python .github/scripts/build_shaders.py            base folder (1.18.2's shader) and overlays
    python .github/scripts/build_shaders.py --no-base  every shader in an overlay, the base folder empty

The base copy is for clients that read no overlays (1.20.1 and older), which only get the "normal"
pack. The 20 and 21 packs are built --no-base, so a release newer than the last build keeps its own
shader rather than meet an old one in the base folder and reject the pack.
"""
import hashlib, io, json, os, re, shutil, sys, urllib.request, zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CACHE = os.path.join(ROOT, "cache", "mc_shaders")
CORE = "assets/minecraft/shaders/core/"
MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
FIRST = "1.18.2"
# The base folder holds the oldest release's shader; overlays are named after their first release.
NAMES = ("text", "rendertype_text")

FUNCTIONS = """uniform sampler2D Sampler0;

// MineScape slot text: glyph cells 16 texels wide with a marker texel (255, 0, 255, alpha 1) at the
// top and bottom of their left column. A glyph's four vertices come in the order top left, bottom
// left, bottom right, top right; each reads the marker on its own row of the left column.
const float SLOT_CELL = 16.0;
// A container draws its slots' items at 200 and their stack counts at 300: level with the counts.
const float SLOT_LIFT = 300.0;
// From 1.21.6 the slot font sets its glyphs in the title's line (the shader_slot_layers overlay) and
// this moves them down to their row: the first row's 21 pixels below it, each row 18 under the last.
const float SLOT_DROP = 21.0;
const float SLOT_ROW = 18.0;

// 26.3 compiles every shader as Vulkan GLSL (OpenGL too, through SPIR-V), which has no gl_VertexID.
#if defined(VULKAN) && defined(MS_DRAW_PARAMETERS) && defined(RENDERPEARL_INSTANCE_INDEX_INCLUDES_BASE_INSTANCE)
#define SLOT_VERTEX (gl_VertexIndex - gl_BaseVertexARB)
#elif defined(VULKAN)
#define SLOT_VERTEX gl_VertexIndex
#else
#define SLOT_VERTEX gl_VertexID
#endif

// Which slot text this glyph is: -1 for none, 0 where the font sets it in its row, or its row from 1
// where the font sets it in the title's line, from its marker's green.
// The marker is looked for at each of the four places it could be from this vertex (its own texel,
// one row up, a cell to the left, both) rather than from the vertex's corner: from 26.3 a draw starts
// part way into a shared buffer, so the vertex index no longer tells the corner.
int slotText() {
    ivec2 size = textureSize(Sampler0, 0);
    ivec2 at = ivec2(floor(UV0 * vec2(size) + 0.5));
    for (int i = 0; i < 4; i++) {
        ivec2 p = at - ivec2((i & 1) * int(SLOT_CELL), i >> 1);
        if (p.x < 0 || p.y < 0 || p.x >= size.x || p.y >= size.y) {
            continue;
        }
        vec4 marker = texelFetch(Sampler0, p, 0);
        if (marker.a > 0.0 && marker.a < 2.5 / 255.0 && marker.r > 0.9 && marker.g < 0.1 && marker.b > 0.9) {
            return int(round(marker.g * 255.0));
        }
    }
    return -1;
}

$OVERHEAD
void main() {
    vec4 msColor = Color;
    vec2 msUV = UV0;
    vec2 msOffset = vec2(0.0);
    int msSpeech = ProjMat[2][3] == 0.0 ? 0 : msOverhead(msColor, msUV, SLOT_VERTEX % 4, vec2(textureSize(Sampler0, 0)), msOffset);"""
# MineScape overhead chat: OSRS's coloured and moving speech ("red:wave:hello"). The plugin (OverheadSpeechBubble)
# colours each glyph of a speech bubble with its effect packed into the colour, and this reads it: here in Minecraft's
# text shader, and in a shader pack's through the Stitch mod, by the stitch written from the same text (write_stitch).
# Where a shader pack has replaced this shader and there is no Stitch the codes are seen as they are, so the high bits
# are near the colour meant, and still: red's and green's high four and blue's high three, the key, say which colour (and
# with a clock which effect) by its place in a list, OVERHEAD_KEYS or OVERHEAD_FRAME_KEYS. The low four, four and five,
# red's first, say the rest, where they hardly show. Each key is the nearest to its colour that no other has, nor any of
# Minecraft's sixteen colours or a dyed sign's. The plugin has the same lists.
# Only world text (a perspective projection) is read. Minecraft draws a name twice, faintly through walls and then as it
# is: a code's faint copy is left out, so nothing shows through walls (patch_through). From 26.2 Minecraft draws that copy
# last, its band over the letters, so there it is drawn too, moving with them: without it they are a quarter darker.
# Distances are a name tag's pixels (0.025 blocks), an OSRS pixel being three quarters of one; time is OSRS client
# cycles (20 ms).
OVERHEAD_COMMON = """
const float MS_BLOCKS = 0.025;
const float MS_OSRS = 0.75;
const float MS_LIFE = 150.0;
// The default font's glyph cell, in pixels and texels alike.
const float MS_CELL = 8.0;
const float MS_WINDOW = 50.0 * MS_OSRS;
// Less opaque than this, it is the copy of a name Minecraft draws through walls.
const float MS_FAINT = 0.75;
// Each key and its place in the list, by key: key * 512 + place.
const int MS_KEYS[$COUNT] = int[]($KEYS);

// What a colour's key stands for, or -1.
int msKey(ivec3 c) {
    int key = ((c.r >> 4) << 7) | ((c.g >> 4) << 3) | (c.b >> 5);
    int low = 0;
    int high = $COUNT - 1;
    while (low < high) {
        int middle = (low + high) / 2;
        if ((MS_KEYS[middle] >> 9) < key) {
            low = middle + 1;
        } else {
            high = middle;
        }
    }
    return (MS_KEYS[low] >> 9) == key ? MS_KEYS[low] & 511 : -1;
}

// The low bits, 0 to 8191.
int msData(ivec3 c) {
    return ((c.r & 15) << 9) | ((c.g & 15) << 5) | (c.b & 31);
}

// OSRS's pattern colours, by their keys 0-9 then a-z.
const vec3 MS_PATTERN[36] = vec3[](
    vec3(0xFF, 0xFF, 0xFF), vec3(0xE4, 0x03, 0x03), vec3(0xFF, 0x8C, 0x00), vec3(0xFF, 0xED, 0x00),
    vec3(0x00, 0x80, 0x26), vec3(0x24, 0x40, 0x8E), vec3(0x73, 0x29, 0x82), vec3(0xFF, 0x21, 0x8C),
    vec3(0xB5, 0x56, 0x90), vec3(0x50, 0x49, 0xCC), vec3(0xA3, 0xA3, 0xA3), vec3(0xD5, 0x2D, 0x00),
    vec3(0xEF, 0x76, 0x27), vec3(0xFC, 0xF4, 0x34), vec3(0x07, 0x8D, 0x70), vec3(0x21, 0xB1, 0xFF),
    vec3(0x9B, 0x4F, 0x96), vec3(0xFF, 0xAF, 0xC7), vec3(0xD1, 0x62, 0xA4), vec3(0x7B, 0xAD, 0xE3),
    vec3(0xFF, 0x9A, 0x56), vec3(0x26, 0xCE, 0xAA), vec3(0x73, 0xD7, 0xEE), vec3(0x9C, 0x59, 0xD1),
    vec3(0x98, 0xE8, 0xC1), vec3(0xB5, 0x7E, 0xDC), vec3(0x2C, 0x2C, 0x2C), vec3(0x94, 0x02, 0x02),
    vec3(0x61, 0x39, 0x15), vec3(0xD0, 0xC1, 0x00), vec3(0x4A, 0x81, 0x23), vec3(0x00, 0x38, 0xA8),
    vec3(0x80, 0x00, 0x80), vec3(0xD6, 0x02, 0x70), vec3(0xA3, 0x02, 0x62), vec3(0x3D, 0x1A, 0x78));

vec3 msScheme(int scheme, float cycle, float age) {
    bool first = mod(cycle, 20.0) < 10.0;
    float j = clamp(age, 0.0, MS_LIFE);
    float s = 5.0 / 255.0;
    if (scheme == 0) return vec3(1.0, 1.0, 0.0);
    if (scheme == 1) return vec3(1.0, 0.0, 0.0);
    if (scheme == 2) return vec3(0.0, 1.0, 0.0);
    if (scheme == 3) return vec3(0.0, 1.0, 1.0);
    if (scheme == 4) return vec3(1.0, 0.0, 1.0);
    if (scheme == 5) return vec3(1.0);
    if (scheme == 6) return first ? vec3(1.0, 0.0, 0.0) : vec3(1.0, 1.0, 0.0);
    if (scheme == 7) return first ? vec3(0.0, 0.0, 1.0) : vec3(0.0, 1.0, 1.0);
    if (scheme == 8) return first ? vec3(0.0, 176.0 / 255.0, 0.0) : vec3(128.0 / 255.0, 1.0, 128.0 / 255.0);
    if (scheme == 9) {
        if (j < 50.0) return vec3(1.0, j * s, 0.0);
        if (j < 100.0) return vec3(1.0 - (j - 50.0) * s, 1.0, 0.0);
        return vec3(0.0, 1.0, (j - 100.0) * s);
    }
    if (scheme == 10) {
        if (j < 50.0) return vec3(1.0, 0.0, j * s);
        if (j < 100.0) return vec3(1.0 - (j - 50.0) * s, 0.0, 1.0);
        return vec3((j - 100.0) * s, 0.0, 1.0 - (j - 100.0) * s);
    }
    if (j < 50.0) return vec3(1.0 - j * s, 1.0, 1.0 - j * s);
    if (j < 100.0) return vec3((j - 50.0) * s, 1.0, (j - 50.0) * s);
    return vec3(1.0 - (j - 100.0) * s, 1.0, 1.0);
}

"""
# From the game clock, where the version gives text shaders one: a glyph is the same colour all its life. The colours are
# MS_PATTERN's 36 and msScheme's 12, and the keys six for each, for wave, wave2, shake, slide and two for scroll; then one
# each for the six colours that change, not moving. The low bits are
#   start tick mod 64 (6), the glyph's index in the message (7)
#   scroll: start tick / 8 mod 8 (3), the glyph's left edge / 4 (7, signed), half the line's width plus the window / 40
#           (3), whose half, 20 more, is the second key's
OVERHEAD_KEYS = (
    "77F7FE7EF7767EE6776806886005805885817C87407B87487C16C07707E87687E07E96E80390380400B90C103111C09C0A419C1A411B"
    "39331431339C38C39B78C71479370C78B79C52C5A462C5B453462422622E2AE21E29E1A64D554D5544CD4D454C6986106187185906A0"
    "7B97317B17387416B97F17797717F277A77204B0C30CB03B0420440DF1570D71DF1D705F4AC52442442C4A54AD7DE7DD75675E7CE7E6"
    "6356AD62D6B46346AC3D63DF4573DE45645F7C27CB74A7D37527C316D0E50ED1E51ED16436F3E73F736746F37752E4B642E4A6536526"
    "4F54765764755754EE5C653E5BF5465C753F1911190911091100994004884083805084812983202A02903193986606586D85E07605D8"
    "2392402382C12B91C101501C02509D01402438338440330448438B60370368B68268460B48348258358250B50A20B19318C21310B183"
    "7786F86F06F96786F178878968171178A7990F80700F00791780F90FF0770F707E17F0FE70778F70F7866877067F76FF6F76FE6EF76E"
    "70879079179869171908700F08F0061070860580D00D80480600C878170968960160979270171060870270A68A77777E76F67F6F67E7"
    "61100E0E07127A067E"
)
OVERHEAD_CLOCK = OVERHEAD_COMMON + """
float msAge(float ticks, float start) {
    return mod(ticks - start, 64.0) * 2.5;
}

// Whether the glyph is overhead chat's (0 if not), and then its colour and texture place for its effect and how far to
// move this vertex, in blocks right and up of the view (a name tag faces the camera); or 2, to leave it out.
int msOverhead(inout vec4 colour, inout vec2 uv, int corner, vec2 size, out vec2 moved) {
    moved = vec2(0.0);
    ivec3 c = ivec3(round(colour.rgb * 255.0));
    int found = corner < 0 ? -1 : msKey(c);
    if (found < 0) {
        return 0;
    }
    if (colour.a < MS_FAINT) {
        return 2;
    }
    vec2 texel = 1.0 / size;
    vec2 offset = vec2(0.0);
    float ticks = $TICKS;
    float cycle = ticks * 2.5;
    int data = msData(c);
    int tint = found < 288 ? found / 6 : found - 288 + 42;
    int effect = found < 288 ? found % 6 + 1 : 0;
    float age = msAge(ticks, float(effect < 5 ? data >> 7 : (data >> 10) * 8));
    if (effect < 5) {
        float i = float(data & 127);
        if (effect == 1) {
            // wave
            offset.y = trunc(sin(i / 2.0 + cycle / 5.0) * 5.0);
        } else if (effect == 2) {
            // wave2
            offset = vec2(trunc(sin(i / 5.0 + cycle / 5.0) * 5.0), trunc(sin(i / 3.0 + cycle / 5.0) * 5.0));
        } else if (effect == 3) {
            // shake, settling over the first second
            offset.y = trunc(sin(i / 1.5 + cycle) * max(7.0 - age / 8.0, 0.0));
        }
        offset *= MS_OSRS;
        if (effect == 4) {
            // slide: down into its line, and on out of it at the end, cut to the line
            float shift = (age < 25.0 ? age - 25.0 : (age > 125.0 ? age - 125.0 : 0.0)) * MS_OSRS;
$SLIDE        }
    } else {
        // scroll: the line passes right to left through a window over the head
        int left = (data >> 3) & 127;
        float x = float(left >= 64 ? left - 128 : left) * 4.0 + (corner >= 2 ? MS_CELL : 0.0);
        float span = float((data & 7) * 2 + effect - 5) * 20.0;
        float shift = span * (1.0 - age / (MS_LIFE / 2.0));
        float drawn = clamp(x + shift, -MS_WINDOW, MS_WINDOW);
        uv.x += (drawn - x - shift) * texel.x;
        offset.x = drawn - x;
    }
    colour = vec4(tint < 36 ? MS_PATTERN[tint] / 255.0 : msScheme(tint - 36, cycle, age), colour.a);
    moved = vec2(offset.x, -offset.y) * MS_BLOCKS;
    return 1;
}
"""
OVERHEAD_SLIDE = """            bool top = corner == 0 || corner == 3;
            float drawn = clamp(shift, top ? -1.0 : -MS_CELL - 1.0, top ? MS_CELL + 1.0 : 1.0);
            uv.y += (drawn - shift) * texel.y;
            offset.y = drawn;
"""
OVERHEAD_CLOCK = OVERHEAD_CLOCK.replace("$SLIDE", OVERHEAD_SLIDE)
# Where there is no clock (1.21.5 to 26.1) the plugin sends each tick's frame. The keys are for MS_PATTERN's colours, the
# six plain ones, each flash's two and each glow's 30 (every other tick), and the low bits
#   0 to 120       moved by n % 11 - 5 down and n / 11 - 5 right, in OSRS pixels (wave, wave2)
#   121 to 135     by n - 128 down (shake)
#   136 to 156     sliding, n - 146 ticks from its line
#   160 to 7679    scrolling: (n - 160) / 16 - 235 is half the line's shift, and the low four bits (signed) how many
#                  pixels to cut off the glyph's left, or off its right when negative, -8 all of it
OVERHEAD_FRAME_KEYS = (
    "77F7007C07F00411243947945AC2A65546907B97F904315F4AC7DE6B53D77CA16D3EF52E4F65C61914803186E024101D40468350320B"
    "7787880F80FF78F7F770877008707705847C7817907987A07B07B87C87D87E07E86F86F06785F84F84783782781F81780700790F90FA"
    "07B07C0FC0FD07E0FE68078970178A78378478C78D78670770F68760758748740730720718710700F086186205304384483582601681"
    "7FE77E6FE5FD4FC47B37B27A1F91790F01702791FA37A3FB57C67D67E6FF7776F767F5FF4FF47F37F27F1FF17F"
)
OVERHEAD_FRAMES = OVERHEAD_COMMON + """
// As the shader with a clock has it: whether the glyph is overhead chat's (0 if not), and then its colour and texture
// place and how far to move this vertex, in blocks right and up of the view; or 2, to leave it out.
int msOverhead(inout vec4 colour, inout vec2 uv, int corner, vec2 size, out vec2 moved) {
    moved = vec2(0.0);
    ivec3 c = ivec3(round(colour.rgb * 255.0));
    int n = msData(c);
    if (n >= 7680 || (n > 156 && n < 160) || corner < 0) {
        return 0;
    }
    int found = msKey(c);
    if (found < 0) {
        return 0;
    }
    if (colour.a < MS_FAINT) {
        return 2;
    }
    vec2 texel = 1.0 / size;
    vec2 offset = vec2(0.0);
    if (n <= 120) {
        offset = vec2(n / 11 - 5, n % 11 - 5) * MS_OSRS;
    } else if (n <= 135) {
        offset.y = float(n - 128) * MS_OSRS;
    } else if (n <= 156) {
        // slide: down into its line, and on out of it at the end, cut to the line
        float shift = float(n - 146) * 2.5 * MS_OSRS;
        {
$SLIDE        }
    } else {
        // scroll: the line's place, and what of this glyph the window cuts off
        int cut = (n - 160) & 15;
        cut = cut >= 8 ? cut - 16 : cut;
        float trim = corner >= 2 ? min(float(cut), 0.0) : max(float(cut), 0.0);
        uv.x += trim * texel.x;
        offset.x = float(((n - 160) >> 4) - 235) * 2.0 + trim;
    }
    vec3 drawn;
    if (found < 36) {
        drawn = MS_PATTERN[found] / 255.0;
    } else if (found < 42) {
        drawn = msScheme(found - 36, 0.0, 0.0);
    } else if (found < 48) {
        drawn = msScheme(6 + (found - 42) / 2, float((found - 42) % 2) * 10.0, 0.0);
    } else {
        drawn = msScheme(9 + (found - 48) / 30, 0.0, float((found - 48) % 30) * 5.0);
    }
    colour = vec4(drawn, colour.a);
    moved = vec2(offset.x, -offset.y) * MS_BLOCKS;
    return 1;
}
"""
OVERHEAD_FRAMES = OVERHEAD_FRAMES.replace("$SLIDE", OVERHEAD_SLIDE)


def with_keys(code, keys):
    """The code with a list of keys, three hex digits each, as the shader looks them up."""
    table = sorted(int(keys[i:i + 3], 16) << 9 | i // 3 for i in range(0, len(keys), 3))
    return code.replace("$COUNT", str(len(table))).replace("$KEYS", ", ".join(map(str, table)))


OVERHEAD_FRAMES = with_keys(OVERHEAD_FRAMES, OVERHEAD_FRAME_KEYS)
OVERHEAD_CLOCK = with_keys(OVERHEAD_CLOCK, OVERHEAD_KEYS)
# The stitch the Stitch mod weaves into a shader pack's world text, there alone: Minecraft's own has the code already.
OVERHEAD_STITCH = """// MineScape's overhead chat effects under a shader pack: written by build_shaders.py from the text shader's own.
$CODE
void stitch_vertex(inout StitchVertex v) {
    // the font's textures are this size, and what else a program may draw (OptiFine's draw all of an entity) is not text
    if (stitch_texture_size() != ivec2(256)) {
        return;
    }
    vec4 colour = v.color;
    vec2 uv = v.uv;
    vec2 moved;
    int speech = msOverhead(colour, uv, v.corner, vec2(256.0), moved);
    if (speech == 0) {
        return;
    }
    if (speech == 2) {
        v.hidden = true;
        return;
    }
    v.color = colour;
    v.uv = uv;
#ifdef STITCH_HAS_POSITION_MODEL_SPACE
    v.position += transpose(stitch_view_rotation()) * vec3(moved, 0.0);
#else
    v.position += vec3(moved, 0.0);
#endif
}
"""
# To 1.21.4 and from 26.2 the text shader has a clock; between, the plugin sends frames (OverheadSpeechBubble).
FRAMES_FROM, FRAMES_TO = 55, 87


def frames(form):
    return FRAMES_FROM <= form <= FRAMES_TO


def overhead(form, ticks):
    return OVERHEAD_FRAMES if frames(form) else OVERHEAD_CLOCK.replace("$TICKS", ticks)


def overhead_core(form):
    """For Minecraft's own text shader, which from 26.2 draws names' copies through walls too."""
    code = overhead(form, "GameTime * 24000.0")
    return code.replace("MS_FAINT = 0.75", "MS_FAINT = 0.0") if form >= GLOBALS_CLOCK_FROM else code


def write_stitch(root, form):
    """The overhead chat stitch for clients of a pack format, into the base folder or an overlay's."""
    directory = os.path.join(root, "assets", "minescape", "stitches")
    os.makedirs(directory, exist_ok=True)
    # a clock that is not the world's would put every effect at some other point of its three seconds
    clock = {} if frames(form) else {"uniforms": ["game_time"]}
    stitch = {"format": 1, "targets": ["text_world"], "vertex": "minescape:stitches/overhead.vert.glsl", **clock,
              "requires": ["texture_size", "vertex_corner", "view_rotation"] + (["world_time"] if clock else []),
              "uses": ["position_model_space"], "passes": ["main"], "core": False}
    text = OVERHEAD_STITCH.replace("$CODE", overhead(form, "stitch_game_time * 24000.0"))
    for name, content in (("overhead.json", json.dumps(stitch, indent=2) + "\n"), ("overhead.vert.glsl", text)):
        open(os.path.join(directory, name), "w", encoding="utf-8", newline="\n").write(content)


# The minimap (assets/minescape/stitches/minimap.*, which Stitch weaves into the text shader) is placed by these:
# half its height on screen as a player chooses it, its gap from the corner, in clip space (half the screen is 1),
# how far past the map's own 64 pixels its frame reaches, and the hotbar's half width it goes beside, in GUI pixels.
# The orbs (ORBS_VERTEX) find its ring from them, so they must match the stitch's.
MINIMAP_SIZES = """
const float MS_MINIMAP_SIZE = 0.3;
const float MS_MINIMAP_SMALL = 0.2;
const float MS_MINIMAP_LARGE = 0.4;
const float MS_MINIMAP_EXTRA_LARGE = 0.5;
const float MS_MINIMAP_GAP = 0.03;
const float MS_MINIMAP_REACH = 66.0 / 64.0;
const float MS_MINIMAP_HOTBAR = 91.0;
const float MS_MINIMAP_HOTBAR_GAP = 2.0;
"""
MAIN = "void main() {"
POSITION = "gl_Position = ProjMat * ModelViewMat * vec4(Position, 1.0);"
LIFT = """vec3 position = Position;
    int slotRow = slotText();
    if (slotRow >= 0) {
        // level with the slots' stack counts, in front of their items
        position.z += SLOT_LIFT;
        if (slotRow > 0) {
            position.y += SLOT_DROP + SLOT_ROW * float(slotRow - 1);
        }
    }
    vec4 view = ModelViewMat * vec4(position, 1.0);
    if (!msTextMap(msColor, view.xy)) {
        view.xy += msOffset;
        view.xy += msSidebar(msColor, view.xy);
        view.xy += msOrbs(msColor, view.xy);
    }
    gl_Position = msSpeech == 2 ? vec4(-2.0, -2.0, -2.0, 1.0) : ProjMat * view;"""
# MineScape's sidebar (the plugin's SidebarText): its title and lines are coloured with a mark in their
# low bits, red's low four 9 (never its high four, where the plugin keeps the colour), and a setting in
# green's and blue's, the bits from green's up: 1 to put it on the left, then how far up it goes in two
# pixel steps, 64 more. In a screen, those are moved there, and their colour comes back as it was (each
# low four as its high four, as every legacy colour's are). The plugin draws each line's background as
# its first glyph, so Minecraft's own boxes go (FILL_VERTEX_END), and the red score numbers at the
# screen's right edge, which it can't move, are left out. The plugin makes every line measure 0 and the
# title MS_SIDEBAR_WIDTH, so Minecraft's frame is always that wide, its left edge the screen's width less
# it and 3, and lays the panel out in it at its real width itself: the shader only moves the frame.
SIDEBAR_VERTEX = """
const float MS_SIDEBAR_WIDTH = %(width)d.0;
// how far from the screen's right edge the score numbers' glyphs can start
const float MS_SIDEBAR_NUMBERS = 24.0;

vec2 msSidebar(inout vec4 color, vec2 at) {
    if (ProjMat[2][3] != 0.0) {
        return vec2(0.0);
    }
    ivec3 c = ivec3(round(color.rgb * 255.0));
    float width = 2.0 / ProjMat[0][0];
    if (c == ivec3(255, 85, 85) && at.x > width - MS_SIDEBAR_NUMBERS) {
        return vec2(0.0, 100000.0);
    }
    if ((c.r & 15) != 9 || (c.r >> 4) == 9) {
        return vec2(0.0);
    }
    int setting = (c.g & 15) | ((c.b & 15) << 4);
    color.rgb = vec3(ivec3((c.r & 240) | (c.r >> 4), (c.g & 240) | (c.g >> 4), (c.b & 240) | (c.b >> 4))) / 255.0;
    float up = float((setting >> 1) - 64) * 2.0;
    return vec2((setting & 1) != 0 ? MS_SIDEBAR_WIDTH + 6.0 - width : 0.0, -up);
}
"""
SIDEBAR_WIDTH = 150
# MineScape's orbs beside the minimap (the plugin's HudOrbs): with the setting on, the action bar hud's
# compass and its hitpoints, prayer, run and special attack orbs, each with its number, go round the
# minimap's ring as OSRS has them, on its side away from the screen's edge. The plugin sets each one in a
# slot of its own along the action bar, MS_ORBS_SLOT apart from the line's middle (the line measures 0),
# or, the minimap moved across, in one that says how far (MS_ORBS_MOVED), and colours every glyph with what the
# shader needs to find
# the minimap: in the top six bits of each channel, a mark (110), the minimap's position (MinimapCorner's
# order), its size (MinimapSize's), the colour the glyph is drawn in (white, green, yellow, red), and
# how far up it's been moved, 128 more; the low two bits are 11, so red's low four are never the sidebar's
# 9. A shadow, a quarter as bright, has those same bits at the bottom of each channel and its top two clear,
# so it moves with its glyph. The ring is found as the minimap stitch places it, in GUI pixels.
# XP drops (the plugin's HudXpDrops) ride the same line with the mark 101: each drop is a line of skill icons
# and its amount, in a slot of its own from MS_DROPS_FIRST on, the slot past that how many client ticks it has
# risen; the colour's two bits are whether the orbs are round the map. In a top corner they go beside the map,
# on its side away from the screen's edge, past the orbs when they're there, and rise MS_DROPS_RISE to the
# map's top, as OSRS's rise to its XP counter; in a bottom corner the same, but up from the map's top, clear
# of the hotbar; beside the hotbar, over the map from its side by the hotbar, above the orbs' row if there. The server sends the line each client
# tick while one is rising, so they move on every client, those whose text shaders have no clock too.
# The XP tracker (HudOrbs.tracker), the panel OSRS has at the top of its drops, is the mark 100: it stands
# where the drops end, in the first drop slots, the slot its size: 1, 1.5 and 2 times. In a top corner the
# drops then rise to under it, the colour's second bit set on them; where they end above the map it goes
# above their end. A drop's size is its slot's too, MS_DROPS_LIFE slots for each. The minimap's position 6
# puts both under the boss bars in the middle of the screen's top, and 7 in its left or right corner, by
# the size's low bit, whatever the minimap does. The minimap's offset across is told apart from a glyph's
# place in the two, so that they are kept on the screen with it: whole steps of MS_DROPS_STEP, the rest,
# always inwards from the side they reach out to, left in the glyphs' places. The tracker's steps are in its
# slot, the sizes over again for each; a drop's with any are its colour's, marked 111 or 011: the mark's top
# bit, two of the low eight's top bits under it, then how far up in fours, 32 more.
ORBS_VERTEX = """
const float MS_ORBS_SLOT = 512.0;
// with the minimap moved across the orbs go in slots of their own instead, for them to be kept on the screen with it:
// from here on, this far apart, five for each of the pixels it can be moved, right then left by 1, 2 and on to 120
const float MS_ORBS_MOVED = 2560.0;
const float MS_ORBS_MOVED_SLOT = 80.0;
const int MS_ORBS_MOVES = 240;
// XP drops: the first one's slot and how many client ticks one rises for; how far it rises; how far its top
// is below the map's; how far from the ring it goes, and from the ring when the orbs are between
const int MS_DROPS_FIRST = 8;
const int MS_DROPS_LIFE = 48;
const float MS_DROPS_RISE = 60.0;
const float MS_DROPS_BELOW_TOP = 4.0;
const float MS_DROPS_GAP = 8.0;
const float MS_DROPS_PAST_ORBS = 50.0;
const float MS_DROPS_OVER_ORBS = 26.0;
// the minimap's offset across: how many GUI pixels a step of it is and how many steps there are, those past
// the furthest one going the other way
const float MS_DROPS_STEP = 32.0;
const int MS_DROPS_STEPS = 8;
// how many sizes there are, each half as big again; the tracker's height with the gap under it, its width, and its top above
// the middle of its first line; where the top of the screen's middle is free, under the boss bars, and its corners
const int MS_TRACKER_SIZES = 3;
const float MS_TRACKER_HEIGHT = 31.0;
const float MS_TRACKER_WIDTH = 78.0;
const float MS_TRACKER_TOP = 7.0;
const float MS_TRACKER_UNDER_BARS = 42.0;
const float MS_TRACKER_CORNER = 4.0;
// the action bar's line: its top this far above the screen's bottom
const float MS_ORBS_ROW = 72.0;
// a glyph's middle below the line's top (the hud font sets every one of them on it)
const float MS_ORBS_MIDDLE = 33.0;
// After OSRS's, its pixels as ours at an orb's size (27 to 16), drawn a little tighter: round the ring on an
// arc, an orb's middle 8 out from it, so it rests on it, the compass's 11; the orbs (hitpoints, prayer, run,
// special) evenly spaced along it, each middle MS_ORBS_APART from the next, a pixel between them, and the
// compass MS_ORBS_COMPASS_APART above the first, just clear; the orbs' middle at MS_ORBS_MIDDLE_ANGLE down
// from level, as OSRS's are. The arc bends no tighter than MS_ORBS_FLATTEST: round a smaller ring it keeps
// that curve, touching the ring level with its middle, so the last orbs don't wrap under the map.
const float MS_ORBS_OUT = 8.0;
const float MS_ORBS_COMPASS_OUT = 11.0;
const float MS_ORBS_APART = 17.0;
const float MS_ORBS_COMPASS_APART = 20.0;
// OSRS's own steps round its ring, in degrees, orb to orb and compass to first: round a ring big enough the
// orbs spread out as OSRS's do, and round a smaller one they close up to MS_ORBS_APART, never meeting
const float MS_ORBS_OSRS_STEP = 22.0;
const float MS_ORBS_OSRS_COMPASS_STEP = 25.0;
const float MS_ORBS_MIDDLE_ANGLE = 20.0;
const float MS_ORBS_FLATTEST = 52.0;
// how far the compass's and the last orb's middles keep from the screen's top and bottom: in a corner the
// arc moves down or up as a whole just as far as that needs
const float MS_ORBS_KEEP = 12.0;
// beside the hotbar, where there may be no room beside the map: a row over it, the compass at its end away
// from the hotbar, then each orb with its number on that same side, a tab's and an orb's width apart (HudOrbs);
// where each one's middle is from that end, the row's width, and how far above the ring the orbs' middles are
const float MS_ORBS_ROW_AT[5] = float[](11.0, 56.0, 97.0, 138.0, 179.0);
const float MS_ORBS_ROW_WIDTH = 187.0;
const float MS_ORBS_ROW_UP = 12.0;
// the least from the drops' start to the screen's edge, in GUI pixels
const float MS_ORBS_EDGE = 9.0;
// how far an orb's number reaches from its middle, its tab's shadow with it, and an orb's and the compass's half width
const float MS_ORBS_TAB = 33.0;
const float MS_ORBS_HALF = 8.0;
const float MS_ORBS_COMPASS_HALF = 11.0;
// white for the orbs, then OSRS's colours for a number, full to empty
const vec3 MS_ORBS_COLOUR[4] = vec3[](vec3(255.0), vec3(0.0, 255.0, 0.0), vec3(255.0, 255.0, 0.0), vec3(255.0, 0.0, 0.0));

// The minimap's middle in GUI pixels, where the minimap stitch puts it (half the screen's height is 1 there), its
// ring's radius, which side of the map is away from the screen's edge, and how big the map's own GUI pixels are: they
// are at Minecraft's automatic scale, which may not be the one chosen.
vec2 msRing(int corner, int size, float up, float width, float height, out float radius, out float side, out float pixel) {
    float halfSize = (size == 0 ? MS_MINIMAP_SMALL : size == 2 ? MS_MINIMAP_LARGE : size == 3 ? MS_MINIMAP_EXTRA_LARGE : MS_MINIMAP_SIZE) * MS_MINIMAP_REACH;
    radius = halfSize * height / 2.0;
    float edge = (halfSize + MS_MINIMAP_GAP) * height / 2.0;
    vec2 screen = %(screen)s;
    float gui = max(1.0, min(floor(screen.x / 320.0), floor(screen.y / 240.0)));
    // (never under 1: no scale past the automatic one can be chosen, and the screen's size may be a guess)
    pixel = max(1.0, gui * height / screen.y);
    vec2 centre;
    if (corner >= 4) {
        side = corner == 4 ? -1.0 : 1.0;
        centre = vec2(width / 2.0 + side * ((MS_MINIMAP_HOTBAR + MS_MINIMAP_HOTBAR_GAP) * pixel + radius), height - edge);
    } else {
        side = corner == 0 || corner == 3 ? 1.0 : -1.0;
        centre = vec2(side > 0.0 ? edge : width - edge, corner >= 2 ? height - edge : edge);
    }
    centre.y -= up * pixel;
    return centre;
}

// Where an orb's middle goes round the ring in a corner, and how far down (its last) the orbs are moved as a whole to
// keep the compass below the screen's top, or up to keep the last orb above its bottom: moved, not turned, so the
// spacing stays even and the tabs clear.
vec3 msOrbsArc(int slot, vec2 centre, float radius, float side, float height) {
    float bend = max(radius + MS_ORBS_OUT, MS_ORBS_FLATTEST);
    float compassBend = bend + MS_ORBS_COMPASS_OUT - MS_ORBS_OUT;
    // the arc's middle, so that it touches the ring level with the map's
    vec2 hub = centre - vec2(side * (bend - radius - MS_ORBS_OUT), 0.0);
    float step = max(2.0 * asin(MS_ORBS_APART / 2.0 / bend), radians(MS_ORBS_OSRS_STEP));
    float compassStep = max(2.0 * asin(MS_ORBS_COMPASS_APART / 2.0 / bend), radians(MS_ORBS_OSRS_COMPASS_STEP));
    float first = radians(MS_ORBS_MIDDLE_ANGLE) - 1.5 * step;
    float angle = slot == 0 ? first - compassStep : first + float(slot - 1) * step;
    vec2 middle = hub + (slot == 0 ? compassBend : bend) * vec2(side * cos(angle), sin(angle));
    float top = hub.y + compassBend * sin(first - compassStep), bottom = hub.y + bend * sin(first + 3.0 * step);
    float down = max(0.0, MS_ORBS_KEEP - top);
    down -= max(0.0, bottom + down - height + MS_ORBS_KEEP);
    return vec3(middle.x, middle.y + down, down);
}

// How far across the orbs in a corner are moved, as a whole too: off the ring, where moving them down or up took them
// into it, then on to the screen, their numbers with them. The tracker and drops, past them, go as far; what is left of
// a step is in their glyphs' places, so they stop that much (`rest`) before the edge the orbs stop at.
float msOrbsAcross(vec2 centre, float radius, float side, float width, float height, float rest) {
    float off = 0.0, least = 100000.0, most = -100000.0;
    for (int slot = 0; slot < 5; slot++) {
        vec3 middle = msOrbsArc(slot, centre, radius, side, height);
        float clear = radius + (slot == 0 ? MS_ORBS_COMPASS_OUT : MS_ORBS_OUT), level = middle.y - centre.y;
        if (middle.z != 0.0 && abs(level) < clear) {
            off = max(off, sqrt(clear * clear - level * level) - side * (middle.x - centre.x));
        }
        float reach = slot == 0 ? MS_ORBS_COMPASS_HALF : MS_ORBS_HALF, tab = slot == 0 ? reach : MS_ORBS_TAB;
        least = min(least, middle.x - (side > 0.0 ? reach : tab));
        most = max(most, middle.x + (side > 0.0 ? tab : reach));
    }
    float across = side * off;
    across += max(0.0, 1.0 + (side > 0.0 ? rest : 0.0) - least - across);
    across -= max(0.0, most + across - width + 1.0 + (side > 0.0 ? 0.0 : rest));
    return across;
}

vec2 msOrbs(inout vec4 color, vec2 at) {
    if (ProjMat[2][3] != 0.0) {
        return vec2(0.0);
    }
    float width = 2.0 / ProjMat[0][0];
    float height = -2.0 / ProjMat[1][1];
    float row = height - MS_ORBS_ROW;
    if (at.y < row - 8.0 || at.y > row + 64.0) {
        return vec2(0.0);
    }
    ivec3 c = ivec3(round(color.rgb * 255.0));
    ivec3 info;
    bool shadow = false;
    if ((c.r & 3) == 3 && (c.g & 3) == 3 && (c.b & 3) == 3) {
        info = c >> 2;
    } else if (c.r < 64 && c.g < 64 && c.b < 64) {
        info = c;
        shadow = true;
    } else {
        return vec2(0.0);
    }
    int mark = info.r >> 3;
    bool nudged = mark == 7 || mark == 3;
    if (mark != 6 && mark != 5 && mark != 4 && !nudged) {
        return vec2(0.0);
    }
    bool tracker = mark == 4;
    bool drop = mark == 5 || nudged;
    int corner = info.r & 7;
    int size = info.g >> 4;
    int colour = (info.g >> 2) & 3;
    int low = (info.g & 3) << 6 | info.b;
    float up = nudged ? float((low & 63) - 32) * 4.0 : float(low - 128);
    int slot = int(round((at.x - width / 2.0) / MS_ORBS_SLOT));
    float slotMiddle = float(slot) * MS_ORBS_SLOT, across = 0.0;
    int moved = int(round((at.x - width / 2.0 - MS_ORBS_MOVED) / MS_ORBS_MOVED_SLOT));
    if (mark == 6 && moved >= 0 && moved < 5 * MS_ORBS_MOVES) {
        slotMiddle = MS_ORBS_MOVED + float(moved) * MS_ORBS_MOVED_SLOT;
        slot = moved %% 5;
        across = float(moved / 10 + 1) * (moved / 5 %% 2 == 0 ? 1.0 : -1.0);
    }
    int last = tracker ? MS_DROPS_FIRST + MS_TRACKER_SIZES * MS_DROPS_STEPS : drop ? MS_DROPS_FIRST + MS_TRACKER_SIZES * MS_DROPS_LIFE : 5;
    if (slot < (tracker || drop ? MS_DROPS_FIRST : 0) || slot >= last) {
        return vec2(0.0);
    }
    // a drop and the tracker are white, their two bits not a colour
    vec3 drawn = MS_ORBS_COLOUR[tracker || drop ? 0 : colour];
    color.rgb = (shadow ? floor(drawn / 4.0) : drawn) / 255.0;

    float radius, side, pixel;
    vec2 centre = msRing(corner, size, up, width, height, radius, side, pixel);
    bool bottom = corner >= 2;
    centre.x += across * pixel;
    // the glyph's place in its slot
    vec2 inSlot = at - vec2(width / 2.0 + slotMiddle, row + MS_ORBS_MIDDLE);

    if (tracker || drop) {
        float away = corner == 0 || corner == 3 || corner == 5 ? 1.0 : -1.0;
        bool orbs = (colour & 1) != 0;
        float top = centre.y - radius;
        float scale = 1.0 + 0.5 * float(tracker ? (slot - MS_DROPS_FIRST) %% MS_TRACKER_SIZES : (slot - MS_DROPS_FIRST) / MS_DROPS_LIFE);
        if (corner < 6) {
            // the minimap's offset across, but for the rest of a step in the glyphs' places, which only takes them away
            // from the side they reach out to
            int steps = tracker ? (slot - MS_DROPS_FIRST) / MS_TRACKER_SIZES : nudged ? (mark >> 2) << 2 | low >> 6 : 0;
            centre.x += float(steps > (away > 0.0 ? 4 : 3) ? steps - MS_DROPS_STEPS : steps) * MS_DROPS_STEP * pixel;
        }
        float x, end;
        bool tracked = tracker || (colour & 2) != 0;
        // whether the drops end above the map, the tracker then over their end and not they under it
        bool over = bottom && corner < 6;
        if (corner >= 6) {
            x = corner == 6 ? width / 2.0 : (size & 1) != 0 ? width - MS_TRACKER_CORNER : MS_TRACKER_CORNER;
            end = corner == 6 ? MS_TRACKER_UNDER_BARS : MS_TRACKER_CORNER + MS_TRACKER_TOP;
        } else if (corner >= 4) {
            x = centre.x - away * radius;
            end = top - (orbs ? MS_DROPS_OVER_ORBS : MS_DROPS_GAP) - MS_DROPS_RISE;
        } else {
            x = centre.x + away * (radius + (orbs ? MS_DROPS_PAST_ORBS : MS_DROPS_GAP));
            if (orbs) {
                x += msOrbsAcross(centre, radius, away, width, height, MS_DROPS_STEP);
            }
            end = bottom ? top - MS_DROPS_RISE : top + MS_DROPS_BELOW_TOP;
        }
        if (corner < 6) {
            // the whole tracker on the screen, the drops under it with it, wherever the minimap's been moved
            float wide = tracked || nudged ? MS_TRACKER_WIDTH * scale + MS_TRACKER_CORNER : MS_ORBS_EDGE;
            float inner = MS_ORBS_EDGE + MS_DROPS_STEP;
            x = clamp(x, away < 0.0 ? wide : inner, away > 0.0 ? width - wide : width - inner);
        }
        float room = MS_TRACKER_HEIGHT * scale;
        // MS_DROPS_RISE up to its end, moved as a whole to stay on the screen, the tracker with it
        float shift = max(0.0, MS_ORBS_KEEP + (tracked && over ? room : 0.0) - end);
        shift -= max(0.0, end + MS_DROPS_RISE + shift - height + MS_ORBS_KEEP);
        if (tracker) {
            float panel = over ? end + shift - room : max(end + shift - MS_DROPS_BELOW_TOP, MS_TRACKER_CORNER);
            return vec2(x, panel + MS_TRACKER_TOP * scale) + inSlot * scale - at;
        }
        if (tracked && !over) {
            shift += room;
        }
        float risen = MS_DROPS_RISE * float((slot - MS_DROPS_FIRST) %% MS_DROPS_LIFE) / float(MS_DROPS_LIFE - 1);
        return vec2(x, end + shift + MS_DROPS_RISE - risen) + inSlot * scale - at;
    }

    // Round the ring: in a corner, down its side away from the edge; beside the hotbar, over its top.
    vec2 middle;
    if (corner >= 4) {
        // the row's end away from the hotbar, kept on the screen
        float end = clamp(centre.x + side * MS_ORBS_ROW_WIDTH / 2.0, side > 0.0 ? MS_ORBS_ROW_WIDTH + 4.0 : 4.0, side > 0.0 ? width - 4.0 : width - MS_ORBS_ROW_WIDTH - 4.0);
        float above = centre.y - radius - MS_ORBS_ROW_UP, under = centre.y + radius + MS_ORBS_ROW_UP;
        // under the map where it's been moved up too far for them over it
        middle = vec2(end - side * MS_ORBS_ROW_AT[slot], above < MS_ORBS_KEEP && under <= height - MS_ORBS_KEEP ? under : above);
    } else {
        middle = msOrbsArc(slot, centre, radius, side, height).xy;
        middle.x += msOrbsAcross(centre, radius, side, width, height, 0.0);
    }
    middle.y = clamp(middle.y, MS_ORBS_KEEP, height - MS_ORBS_KEEP);
    return middle + inSlot - at;
}
"""
# The minimap as text (minimap_font.py's glyphs, the plugin's TextMinimap), for players whose shader pack replaces the
# world's text shader and with it the minimap stitch: a screen's text keeps this one. The line, a boss bar's title, is
# the map's glyphs a row after the other, MS_TEXT_MAP_ACROSS to a row, then its ring, and it doesn't matter where on the
# screen it is drawn: how far along it a glyph is says which it is, its own pixels which of its corners, and the line's
# colour where the minimap goes, 128 more for each offset: red the top bit, then the position (3 bits), the size (2)
# and 01; green up; blue across. The shadow, a quarter as bright, has no top bit and is left out.
TEXT_MAP_VERTEX = """
const int MS_TEXT_MAP_ACROSS = 62;
// what Minecraft moves the pen for a glyph, a glyph's width, and half the line's: 62 rows of 62, and the ring's 133
const float MS_TEXT_MAP_ADVANCE = 3.0;
const float MS_TEXT_MAP_CELL = 2.0;
const float MS_TEXT_MAP_HALF = 5832.0;

bool msTextMap(inout vec4 color, inout vec2 at) {
    if (ProjMat[2][3] != 0.0) {
        return false;
    }
    ivec2 texel = ivec2(floor(UV0 * vec2(textureSize(Sampler0, 0))));
    ivec4 pixel = ivec4(round(texelFetch(Sampler0, texel, 0) * 255.0));
    bool ring = pixel.a == 3 && pixel.r == 200 && pixel.g == 0 && pixel.b % 50 == 0;
    int corner = ring ? pixel.b / 50 : pixel.a - 251;
    if (corner < 0 || corner > 3) {
        return false;
    }
    ivec2 end = ivec2(corner & 1, corner >> 1);
    if (!ring && int(round(texelFetch(Sampler0, texel + 1 - 2 * end, 0).a * 255.0)) != 254 - corner) {
        return false;
    }
    ivec3 c = ivec3(round(color.rgb * 255.0));
    if (c.r < 128 || (c.r & 3) != 1) {
        at = vec2(-100000.0);
        return true;
    }
    color.rgb = vec3(1.0);
    float width = 2.0 / ProjMat[0][0], height = -2.0 / ProjMat[1][1];
    // the vertex's place on the map, in its pixels from the middle
    vec2 place = vec2(end * 2 - 1) * 64.0 * MS_MINIMAP_REACH;
    if (!ring) {
        float along = at.x - (width / 2.0 - MS_TEXT_MAP_HALF) - float(end.x) * MS_TEXT_MAP_CELL;
        int glyph = int(round(along / MS_TEXT_MAP_ADVANCE));
        place = (vec2(glyph % MS_TEXT_MAP_ACROSS, glyph / MS_TEXT_MAP_ACROSS) + vec2(end) - float(MS_TEXT_MAP_ACROSS / 2)) * MS_TEXT_MAP_CELL;
    }
    float radius, side, scale;
    vec2 centre = msRing((c.r >> 4) & 7, (c.r >> 2) & 3, float(c.g - 128), width, height, radius, side, scale);
    centre.x += float(c.b - 128) * scale;
    at = centre + place * radius / (64.0 * MS_MINIMAP_REACH);
    return true;
}
"""
# The screen's size in GUI drawing, where the game gives no ScreenSize: 1080 high, as wide as the GUI's shape.
ORBS_SCREEN_GUESS = "vec2(-1080.0 * ProjMat[1][1] / ProjMat[0][0], 1080.0)"
# The fill shader Minecraft draws a screen's boxes with: position_color to 1.19.4, rendertype_gui to
# 1.21.1, gui after. Its sidebar boxes are black at 0.3 and 0.4 alpha (Options.getBackgroundColor), in
# the right half of the screen; position_color draws in the world too, which a screen's flat projection
# tells apart. position_color is a target of its own, in every release: the base folder's is 1.18.2's,
# which a newer release must never meet, so each has its own copy in an overlay.
FILL_NAMES = ("gui", "rendertype_gui")
POSITION_COLOR_NAMES = ("position_color",)
FILL_VERTEX_END = """
    // MineScape's sidebar draws its own boxes with its text (SIDEBAR_VERTEX): Minecraft's go
    if (ProjMat[2][3] == 0.0 && gl_Position.x > 0.0) {
        ivec4 msFill = ivec4(round(Color * 255.0));
        if (msFill.rgb == ivec3(0) && (msFill.a == 76 || msFill.a == 102)) {
            gl_Position = vec4(-2.0, -2.0, -2.0, 1.0);
        }
    }"""
# The game clock the overhead effects animate by: up to 1.21.4 a GameTime uniform the program json
# declares; from 26.2 (pack format 88) the Globals block, which the text pipelines bind from then on.
# 1.21.5 to 26.1 give text shaders neither (their pipelines, decompiled, bind no clock), and a
# Vulkan pipeline rejects a shader using a block it does not bind.
GLOBALS_CLOCK_FROM = 88
GAME_TIME = {"name": "GameTime", "type": "float", "count": 1, "values": [0.0]}
# The screen's size in pixels, for the orbs' GUI pixels: the same two places give it, as the game sets
# ScreenSize on every shader that declares it; the values are only what it starts as. 1.21.5 to 26.1 give
# it to no text shader, so there the screen is taken to be 1080 high, as wide as the projection's shape.
SCREEN_SIZE = {"name": "ScreenSize", "type": "float", "count": 2, "values": [1920.0, 1080.0]}
SCREEN_GUESS = "vec2(1080.0 * ProjMat[1][1] / ProjMat[0][0], 1080.0)"

# Armour is built by Stitch (the armour stitch, armour_stitch.py, woven by the Stitch action in the
# workflow), not here.
TEXTURE = "texture(Sampler0, texCoord0)"
# From 26.3 (pack format 97, the renderpearl renderer) a draw starts at a base vertex part way into a
# shared buffer, so gl_VertexIndex % 4 is no longer a quad's corner: the index is counted from the
# draw's start instead, gl_VertexIndex - gl_BaseVertexARB. That built-in needs GLSL 450 and the
# device's draw parameters, which renderpearl announces with RENDERPEARL_INSTANCE_INDEX_INCLUDES_
# BASE_INSTANCE; so those versions' vertex shaders are raised to 450 with the extension enabled.
SHAPES_BEFORE = 97
DRAW_PARAMETERS_HEADER = "#version 450\n#extension GL_ARB_shader_draw_parameters : enable\n#define MS_DRAW_PARAMETERS\n"


def with_draw_parameters(vsh, form):
    """The vertex shader raised to GLSL 450 with draw parameters on, from 26.3."""
    if form < SHAPES_BEFORE:
        return vsh
    first, rest = vsh.split("\n", 1)
    if not first.startswith("#version"):
        return vsh
    return DRAW_PARAMETERS_HEADER + rest


def varying_location(*sources):
    """The next free varying location, or None where varyings have none."""
    found = [int(n) for s in sources for n in re.findall(r"layout\s*\(\s*location\s*=\s*(\d+)\s*\)\s*(?:flat\s+)?(?:in|out)\s+(?!vec3 Position|vec4 Color|vec2 UV|ivec2 UV|vec3 Normal)", s)]
    return max(found) + 1 if found else None


def fetch(url):
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


class RemoteFile(io.RawIOBase):
    """A file on a server read through Range requests, enough for zipfile to read a few entries."""

    BLOCK = 256 * 1024

    def __init__(self, url, size):
        self.url, self.size, self.pos, self.blocks = url, size, 0, {}

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = offset if whence == 0 else self.pos + offset if whence == 1 else self.size + offset
        return self.pos

    def _block(self, index):
        if index not in self.blocks:
            start = index * self.BLOCK
            end = min(self.size, start + self.BLOCK) - 1
            request = urllib.request.Request(self.url, headers={"Range": "bytes=%d-%d" % (start, end)})
            with urllib.request.urlopen(request, timeout=60) as response:
                if response.status != 206:
                    raise IOError("no range requests")
                self.blocks[index] = response.read()
        return self.blocks[index]

    def readinto(self, buffer):
        if self.pos >= self.size:
            return 0
        count = min(len(buffer), self.size - self.pos)
        out, done = memoryview(buffer), 0
        while done < count:
            index, offset = divmod(self.pos + done, self.BLOCK)
            chunk = self._block(index)[offset:offset + count - done]
            out[done:done + len(chunk)] = chunk
            done += len(chunk)
        self.pos += count
        return count


def pack_format(version_json):
    pack = json.loads(version_json).get("pack_version")
    if isinstance(pack, int):
        return pack
    return pack.get("resource_major", pack.get("resource"))


def release_shader(version, names=NAMES, cache_suffix=""):
    """(pack format, {file name: text}) of a release's shader, the first of `names` it has; cached
    after the first read."""
    cached = os.path.join(CACHE, version + cache_suffix + ".json")
    if os.path.exists(cached):
        data = json.load(open(cached, encoding="utf-8"))
        # read again when the target's names changed since (the fills once took position_color too)
        if all(n.rsplit(".", 1)[0] in names for n in data["files"]):
            return data["format"], data["files"]
    meta = json.loads(fetch(VERSIONS[version]))["downloads"]["client"]
    try:
        jar = zipfile.ZipFile(io.BufferedReader(RemoteFile(meta["url"], meta["size"]), RemoteFile.BLOCK))
    except IOError:
        jar = zipfile.ZipFile(io.BytesIO(fetch(meta["url"])))
    entries = set(jar.namelist())
    name = next((n for n in names if CORE + n + ".vsh" in entries), None)
    files = {}
    for ext in (".vsh", ".fsh", ".json"):
        if name and CORE + name + ext in entries:
            files[name + ext] = jar.read(CORE + name + ext).decode("utf-8")
    form = pack_format(jar.read("version.json"))
    os.makedirs(CACHE, exist_ok=True)
    json.dump({"format": form, "files": files}, open(cached, "w", encoding="utf-8"))
    return form, files


def patch(files, form):
    """The shader with the slot text lift and overhead effects, or None if its anchors are not there."""
    vsh_name = next(n for n in files if n.endswith(".vsh"))
    json_name = vsh_name[:-4] + ".json"
    fsh_name = vsh_name[:-4] + ".fsh"
    vsh, fsh = files[vsh_name], files.get(fsh_name, "")
    if vsh.count(MAIN) != 1 or vsh.count(POSITION) != 1 or fsh.count(MAIN) != 1:
        return None
    patched = dict(files)
    head, body = vsh.split(MAIN, 1)
    # main reads the effect's colour and texture place instead of the vertex's own
    body = re.sub(r"\bColor\b", "msColor", body)
    body = re.sub(r"\bUV0\b", "msUV", body)
    clock = ""
    screen = SCREEN_GUESS
    if json_name in files:
        program = json.loads(files[json_name])
        for uniform in (GAME_TIME, SCREEN_SIZE):
            if not any(u["name"] == uniform["name"] for u in program.get("uniforms", [])):
                program.setdefault("uniforms", []).append(uniform)
        patched[json_name] = json.dumps(program, indent=4) + "\n"
        clock = "uniform float GameTime;\nuniform vec2 ScreenSize;\n\n"
        screen = "ScreenSize"
    elif form >= GLOBALS_CLOCK_FROM:
        directive = "#include" if "#include" in vsh else "#moj_import"
        include = "" if "globals.glsl" in vsh else directive + " <minecraft:globals.glsl>\n"
        clock = include + "\n"
        screen = "ScreenSize"
    added = MINIMAP_SIZES + SIDEBAR_VERTEX % {"width": SIDEBAR_WIDTH}
    added += ORBS_VERTEX % {"screen": ORBS_SCREEN_GUESS if screen == SCREEN_GUESS else screen}
    added += TEXT_MAP_VERTEX
    moved = body.replace(POSITION, LIFT, 1)
    # after Sampler0, which the functions start by declaring
    sampler = "uniform sampler2D Sampler0;\n"
    patched[vsh_name] = with_draw_parameters(head + clock + FUNCTIONS.replace(sampler, sampler + added, 1).replace("$OVERHEAD", overhead_core(form)) + moved, form)
    return patched


# The shader names were drawn through walls with, until 26.2's text shader took that too: a name tag's faint copy.
THROUGH_NAMES = ("rendertype_text_see_through",)


def patch_through(files, form):
    """That shader without overhead chat's moving speech, whose copy would stand still behind it."""
    vsh_name = next(n for n in files if n.endswith(".vsh"))
    vsh = files[vsh_name]
    if vsh.count(MAIN) != 1 or vsh.count(POSITION) != 1:
        return None
    patched = dict(files)
    patched[vsh_name] = vsh.replace(MAIN, overhead(form, "0.0") + "\n" + MAIN, 1).replace(POSITION, POSITION + """
    if (ProjMat[2][3] != 0.0) {
        vec4 msColor = Color;
        vec2 msUV = UV0;
        vec2 msOffset;
        if (msOverhead(msColor, msUV, 0, vec2(1.0), msOffset) != 0) {
            gl_Position = vec4(-2.0, -2.0, -2.0, 1.0);
        }
    }""", 1)
    return patched


# MineScape stack counts (count_icons.py): the shaders that draw items in a screen, which are
# rendertype_entity_translucent_cull up to 1.21.1, rendertype_item_entity_translucent_cull from 1.21.2
# and item from 26.1. Both of the older ones are changed while they exist; only a count face is touched.
COUNT_NAMES = ("item", "rendertype_item_entity_translucent_cull")
COUNT_CULL_NAMES = ("rendertype_entity_translucent_cull",)
COUNT_VERTEX = """
// MineScape stack counts (.github/scripts/count_icons.py): a count face's texels are markers, the blue
// saying which quarter of the face they are in; the face's corner is the quarter whose texel lies inside
// the face from this vertex, found without counting vertices. Its dye is the count, as the plugin
// shortened it: %(dye)s.
// Before 1.21.4 the face is a point (the inner markers), which a renderer without this shader (a shader
// pack) can't show; it is spread here to the icon's 16, its corners by their order in the quad.
#if defined(VULKAN) && defined(MS_DRAW_PARAMETERS) && defined(RENDERPEARL_INSTANCE_INDEX_INCLUDES_BASE_INSTANCE)
#define MS_COUNT_VERTEX (gl_VertexIndex - gl_BaseVertexARB)
#elif defined(VULKAN)
#define MS_COUNT_VERTEX gl_VertexIndex
#else
#define MS_COUNT_VERTEX gl_VertexID
#endif
int msCountCorner() {
    ivec2 size = textureSize(Sampler0, 0);
    ivec2 at = ivec2(floor(UV0 * vec2(size) + 0.5));
    for (int q = 0; q < 4; q++) {
        ivec2 p = at - ivec2(q & 1, q >> 1);
        if (p.x < 0 || p.y < 0 || p.x >= size.x || p.y >= size.y) {
            continue;
        }
        ivec4 c = ivec4(round(texelFetch(Sampler0, p, 0) * 255.0));
        if (c.r == %(red)d && c.g == %(green)d && c.a == 255) {
            // a face square to the slot (1.21.4's overlay), or a point to spread
            if (c.b == %(blue)d + q) {
                return q;
            }
            if (c.b == %(blue)d + %(centred)d + q) {
                return 4 + q;
            }
        }
    }
    return -1;
}

"""
COUNT_VERTEX_END = """
    msCount = -1;
    msLocal = vec2(0.0);
    int msQuarter = msCountCorner();
    if (msQuarter >= 0) {
        if (ProjMat[2][3] != 0.0) {
            // in the world (a hand, the ground, a frame): no count
            gl_Position = vec4(-2.0, -2.0, -2.0, 1.0);
        } else {
            ivec3 dye = ivec3(round(Color.rgb * 255.0));
            int code = dye.r << 16 | dye.g << 8 | dye.b;
            if ((code >> 22) == 1) {
                // a worn chestplate's: its low twelve bits are the gloves worn with it, not a count
                code = (code & 4096) | 4095;
            }
            // layout 3 in a screen is a menu item's slot text (posed armour's is only ever worn): its kind
            // (bits 13-20: a level, or from 201 the one text there is) counts as something to draw, as a count does
            bool msText = (code >> 22) == 3;
            bool msLevel = msText && ((code >> 13) & 255) != 0;
            if (code == %(undyed)d || ((code >> 22) != 0 && !msText) || ((code & 4095) == 4095 && ((code >> 12) & 1) == 0 && !msLevel)) {
                // an item without a count or a frame: never dyed, or dyed to say so
                gl_Position = vec4(-2.0, -2.0, -2.0, 1.0);
            } else {
                msCount = code;
                msLocal = vec2(float(msQuarter & 1), float((msQuarter >> 1) & 1));
                if (msQuarter >= 4) {
                    // a point, at the slot's middle, which a slot's item has on whole GUI pixels; anything
                    // else drawn in a screen (an item held by the inventory's player) lands between them
                    vec2 at = (gl_Position.xy / gl_Position.w - vec2(ProjMat[3][0], ProjMat[3][1])) / vec2(ProjMat[0][0], ProjMat[1][1]);
                    if (any(greaterThan(abs(at - floor(at + 0.5)), vec2(0.02)))) {
                        gl_Position = vec4(-2.0, -2.0, -2.0, 1.0);
                        msCount = -1;
                    } else {
                        // out to the icon's 16 around it, in GUI pixels through the projection, the
                        // quad's corners top left, bottom left, bottom right, top right (Minecraft's
                        // order, facing the screen), its local place taken from that
                        int corner = MS_COUNT_VERTEX %% 4;
                        msLocal = vec2(corner >= 2 ? 1.0 : 0.0, corner == 1 || corner == 2 ? 1.0 : 0.0);
                        gl_Position.xy += (msLocal - 0.5) * MS_COUNT_FACE_SIZE * vec2(ProjMat[0][0], ProjMat[1][1]) * gl_Position.w;
                        // through the middle of a 3D model, or before a flat one: in front of it
                        gl_Position.z += ProjMat[2][2] * 24.0 * gl_Position.w;
                    }
                }
                vertexColor = vec4(1.0);
            }
        }
    }
"""
COUNT_FRAGMENT = """
// MineScape stack counts: the slot font's glyphs (0-9, K, M, the point, B, the slash), 5x7 pixels as two ints of rows
// 0-3 and 4-6, five bits a row with the left pixel lowest; their advances; and their blank columns on
// the left (the 1's).
const ivec2 MS_GLYPHS[15] = ivec2[](%(glyphs)s);
const int MS_ADVANCE[15] = int[](%(advances)s);
const int MS_BLANK[15] = int[](%(blanks)s);
// OSRS's count colours: yellow, white from 100K, green from 10M.
const vec3 MS_COUNT_COLOURS[3] = vec3[](vec3(1.0, 1.0, 0.0), vec3(1.0), vec3(0.0, 1.0, 128.0 / 255.0));
// A glyph pixel's size in screen pixels: two thirds of a GUI pixel, whole, and at least one.
const float MS_COUNT_SIZE = 2.0 / 3.0;
// The count face in GUI pixels (count_icons.py): its size, and its top left from the icon's.
const vec2 MS_COUNT_FACE = vec2(%(width)d.0, %(height)d.0);
const vec2 MS_COUNT_ORIGIN = vec2(%(left)d.0, %(top)d.0);
// The selected item's frame: light blue, clear of the counts' yellow, white and green, a GUI pixel
// along the inside of the icon's 16.
const vec4 MS_SELECTED = vec4(64.0 / 255.0, 184.0 / 255.0, 1.0, 1.0);
// The width a count has, the icon's, in GUI pixels: a count wider (2147M at GUI scale 3) closes up,
// its glyphs full size with one screen pixel between them instead of a glyph pixel and none to the left
// of a 1, or with none between them if it is still too wide.
const float MS_SLOT_PITCH = 16.0;

int msGlyphPixel(int glyph, int x, int y) {
    if (x < 0 || x > 4 || y < 0 || y > 6) {
        return 0;
    }
    int bits = y < 4 ? MS_GLYPHS[glyph].x : MS_GLYPHS[glyph].y;
    return (bits >> ((y < 4 ? y : y - 4) * 5 + x)) & 1;
}

// MineScape slot text carried on a menu item (the plugin's SlotText, for clients from 1.21.6, whose layered GUI
// puts a hovered slot's neighbours over the window title's slot text): dye 3 << 22 | alt << 21 | kind << 13 |
// selected << 12 | value. A kind of 1-200 is a level (or a cost), along the bottom left in green, or red if alt
// says so; 0 with an amount (a count's code, 4095 none) is the amount alone, along the bottom right in white. A
// level with an amount leaves the amount to the stack count's place (msCountTexture), at the top left in its
// colours, as older clients show the item's own count there: both along the bottom ran into each other. From 201
// the value is the one text there is: 201 a number on the left in yellow, 202 the same in gold, 203 a count's
// code on the left (a cost) in green or red, 204 a count's code on the right in green or red; 205-212 a fraction
// on the right, top << 7 | bottom (each to 127) with its top two bits the kind past 205 (white, red if alt says
// so) or past 209 (green), the rest the value: the plugin's ItemCount.slotTextFraction. Each as the
// slot_box font draws it in the title, each glyph on a see-through dark box, in half GUI pixels (the font's
// texels).
const vec3 MS_SLOT_GREEN = vec3(85.0 / 255.0, 1.0, 85.0 / 255.0);
const vec3 MS_SLOT_RED = vec3(1.0, 85.0 / 255.0, 85.0 / 255.0);
const vec3 MS_SLOT_YELLOW = vec3(1.0, 1.0, 85.0 / 255.0);
const vec3 MS_SLOT_GOLD = vec3(1.0, 170.0 / 255.0, 0.0);
const float MS_SLOT_BOX = 150.0 / 255.0;
// the box's top in half GUI pixels from the icon's top, and its height: it ends on the icon's bottom edge
const int MS_SLOT_TOP = 23;
const int MS_SLOT_ROWS = 9;
// where the left text starts, a GUI pixel in; the right text ends half a pixel short of the icon's 16
const int MS_SLOT_LEFT = 2;
const int MS_SLOT_RIGHT = 30;

// a glyph's box width in half pixels: the font's advance less the pull between characters, the point's 1
int msBoxWidth(int glyph) {
    return glyph == 12 ? 2 : 6;
}

// 2 on a glyph's pixel, 1 on its box (or the box's closing column), 0 off the text, for text starting at x0
int msBoxRun(int glyphs[6], int count, int x0, ivec2 t) {
    int x = t.x - x0;
    if (x < 0) {
        return 0;
    }
    for (int i = 0; i < count; i++) {
        int w = msBoxWidth(glyphs[i]);
        if (x < w) {
            return msGlyphPixel(glyphs[i], x - 1, t.y - MS_SLOT_TOP - 1) == 1 ? 2 : 1;
        }
        x -= w;
    }
    return x == 0 ? 1 : 0;
}

// a whole number's digits (up to four) as glyphs, from glyph start; the count after them
int msDigits(int whole, inout int glyphs[6], int start) {
    int count = start;
    int place = 1;
    for (int i = 0; i < 3 && whole / place >= 10; i++) {
        place *= 10;
    }
    for (int i = 0; i < 4 && place > 0; i++) {
        glyphs[count++] = (whole / place) %% 10;
        place /= 10;
    }
    return count;
}

// a count's code (the plugin's ItemCount.code) as glyphs, shortened the OSRS way: digits, a point and a
// tenth, a K, M or B; how many
int msCodeGlyphs(int code, inout int glyphs[6]) {
    int number = code;
    bool tenths = false;
    int suffix = 0;
    if (code >= 3160) {
        number = code - 3160 + 10; tenths = true; suffix = 3;
    } else if (code >= 2170) {
        number = code - 2170 + 10; suffix = 2;
    } else if (code >= 2080) {
        number = code - 2080 + 10; tenths = true; suffix = 2;
    } else if (code >= 1090) {
        number = code - 1090 + 10; suffix = 1;
    } else if (code >= 1000) {
        number = code - 1000 + 10; tenths = true; suffix = 1;
    }
    if (tenths && number %% 10 == 0) {
        number /= 10;
        tenths = false;
    }
    int count = msDigits(tenths ? number / 10 : number, glyphs, 0);
    if (tenths) {
        glyphs[count++] = 12;
        glyphs[count++] = number %% 10;
    }
    if (suffix > 0) {
        glyphs[count++] = suffix == 3 ? 13 : 9 + suffix;
    }
    return count;
}

// with leftOnly (a level with an amount): the level alone, and vec4(-1.0) where it draws nothing, for the count
vec4 msSlotText(vec2 slot, bool framed, bool leftOnly) {
    ivec2 t = ivec2(floor(slot * 2.0));
    int lit = 0;
    vec3 colour = vec3(1.0);
    if (t.y >= MS_SLOT_TOP && t.y < MS_SLOT_TOP + MS_SLOT_ROWS && slot.x >= 0.0 && slot.x < 16.0) {
        int kind = (msCount >> 13) & 255;
        bool alt = ((msCount >> 21) & 1) == 1;
        int value = msCount & 4095;
        int left[6];
        int right[6];
        int leftCount = 0;
        int rightCount = 0;
        vec3 leftColour = alt ? MS_SLOT_RED : MS_SLOT_GREEN;
        vec3 rightColour = vec3(1.0);
        if (kind <= 200) {
            if (value != 4095 && !leftOnly) {
                rightCount = msCodeGlyphs(value, right);
            }
            if (kind > 0) {
                leftCount = msDigits(kind, left, 0);
            }
        } else if (kind == 201 || kind == 202) {
            leftCount = msDigits(value, left, 0);
            leftColour = kind == 201 ? MS_SLOT_YELLOW : MS_SLOT_GOLD;
        } else if (kind == 203) {
            leftCount = msCodeGlyphs(value, left);
        } else if (kind == 204) {
            rightCount = msCodeGlyphs(value, right);
            rightColour = leftColour;
        } else if (kind >= 205 && kind <= 212) {
            int fraction = ((kind - 205) & 3) << 12 | value;
            int top = fraction >> 7;
            int bottom = fraction & 127;
            // four digits at most, as the plugin sends them, so the slash makes five of the six glyphs
            if ((top >= 100 ? 3 : top >= 10 ? 2 : 1) + (bottom >= 100 ? 3 : bottom >= 10 ? 2 : 1) <= 4) {
                rightCount = msDigits(top, right, 0);
                right[rightCount++] = 14;
                rightCount = msDigits(bottom, right, rightCount);
                rightColour = kind >= 209 ? MS_SLOT_GREEN : alt ? MS_SLOT_RED : vec3(1.0);
            }
        }
        // the right text first, drawn over the left as the title draws it after
        if (rightCount > 0) {
            int width = 0;
            for (int i = 0; i < rightCount; i++) {
                width += msBoxWidth(right[i]);
            }
            lit = msBoxRun(right, rightCount, MS_SLOT_RIGHT - width, t);
            colour = rightColour;
        }
        if (lit == 0 && leftCount > 0) {
            lit = msBoxRun(left, leftCount, MS_SLOT_LEFT, t);
            colour = leftColour;
        }
    }
    if (lit == 2) {
        return vec4(colour, 1.0);
    }
    if (lit == 1) {
        return framed ? vec4(mix(MS_SELECTED.rgb, vec3(0.0), MS_SLOT_BOX), 1.0) : vec4(0.0, 0.0, 0.0, MS_SLOT_BOX);
    }
    if (leftOnly) {
        return vec4(-1.0);
    }
    if (framed) {
        return MS_SELECTED;
    }
    discard;
}

vec4 msCountTexture(vec4 texel) {
    if (msCount < 0) {
        return texel;
    }
    // screen pixels a GUI pixel, and GUI pixels from the icon's top left, across the face
    float gui = 1.0 / (MS_COUNT_FACE.x * length(vec2(dFdx(msLocal.x), dFdy(msLocal.x))));
    vec2 slot = msLocal * MS_COUNT_FACE + MS_COUNT_ORIGIN;
    bool framed = ((msCount >> 12) & 1) == 1 && slot.x >= 0.0 && slot.y >= 0.0 && slot.x < 16.0 && slot.y < 16.0
            && (slot.x < 1.0 || slot.y < 1.0 || slot.x >= 15.0 || slot.y >= 15.0);
    if ((msCount >> 22) == 3) {
        int kind = (msCount >> 13) & 255;
        if (kind == 0 || kind > 200 || (msCount & 4095) == 4095) {
            return msSlotText(slot, framed, false);
        }
        // a level with an amount: the level along the bottom left, the amount at the top left as a stack's count
        vec4 level = msSlotText(slot, framed, true);
        if (level.a >= 0.0) {
            return level;
        }
    }
    int code = msCount & 4095;
    if (code == 4095) {
        if (framed) {
            return MS_SELECTED;
        }
        discard;
    }
    // the count's number, in tenths where it has a point; its suffix (0 none, 1 K, 2 M, 3 B); its colour
    int number = code;
    bool tenths = false;
    int suffix = 0;
    int colour = 0;
    if (code >= 3160) {
        number = code - 3160 + 10; tenths = true; suffix = 3; colour = 2;
    } else if (code >= 2170) {
        number = code - 2170 + 10; suffix = 2; colour = 2;
    } else if (code >= 2080) {
        number = code - 2080 + 10; tenths = true; suffix = 2; colour = 1;
    } else if (code >= 1090) {
        number = code - 1090 + 10; suffix = 1; colour = number >= 100 ? 1 : 0;
    } else if (code >= 1000) {
        number = code - 1000 + 10; tenths = true; suffix = 1;
    }
    // a decimal of 0 is left out
    if (tenths && number %% 10 == 0) {
        number /= 10;
        tenths = false;
    }
    int whole = tenths ? number / 10 : number;
    int glyphs[6];
    int count = 0;
    int place = 1;
    for (int i = 0; i < 3 && whole / place >= 10; i++) {
        place *= 10;
    }
    for (int i = 0; i < 4 && place > 0; i++) {
        glyphs[count++] = (whole / place) %% 10;
        place /= 10;
    }
    if (tenths) {
        glyphs[count++] = 12;
        glyphs[count++] = number %% 10;
    }
    if (suffix > 0) {
        glyphs[count++] = suffix == 3 ? 13 : 9 + suffix;
    }
    int size = max(1, int(floor(gui * MS_COUNT_SIZE + 0.01)));
    int width = 0;
    int ink = 0;
    for (int i = 0; i < count; i++) {
        width += MS_ADVANCE[glyphs[i]];
        ink += MS_ADVANCE[glyphs[i]] - 1 - MS_BLANK[glyphs[i]];
    }
    // the advances end with a column for the shadow; closed up, a screen pixel between glyphs, or none
    float room = MS_SLOT_PITCH * gui + 0.5;
    bool close = float(width * size) > room;
    float gap = float((ink + 1) * size + count - 1) > room ? 0.0 : 1.0;
    // in screen pixels from the face's top left, glyph pixels counted from each glyph's own left
    vec2 at = floor(slot * gui);
    float glyph = float(size);
    int y = int(floor(at.y / glyph));
    int below = int(floor((at.y - glyph) / glyph));
    int lit = 0;
    int shadow = 0;
    float left = 0.0;
    for (int i = 0; i < count; i++) {
        int g = glyphs[i];
        float start = close ? left - float(MS_BLANK[g]) * glyph : left;
        lit |= msGlyphPixel(g, int(floor((at.x - start) / glyph)), y);
        shadow |= msGlyphPixel(g, int(floor((at.x - start - glyph) / glyph)), below);
        left += close ? float(MS_ADVANCE[g] - 1 - MS_BLANK[g]) * glyph + gap : float(MS_ADVANCE[g]) * glyph;
    }
    // the count over the frame, inside the icon's 16
    if (slot.x < MS_SLOT_PITCH) {
        if (lit == 1) {
            return vec4(MS_COUNT_COLOURS[colour], 1.0);
        }
        if (shadow == 1) {
            return vec4(0.0, 0.0, 0.0, 1.0);
        }
    }
    if (framed) {
        return MS_SELECTED;
    }
    discard;
}

"""


# MineScape posed NPCs' head items (posed_heads.py): the NPC's own (kind 2) and the copy a marker stand wears posed
# (kind 1), told apart by their dye. Where the posed skin is traced (poses.py: the world, quad corners, a defined
# pose) the copy shows and the NPC's own hides; anywhere else the other way round. Both are dyed white but for a few
# low bits, which are taken off here.
HEAD_VERTEX = """
// MineScape posed NPCs' head items (.github/scripts/posed_heads.py): dye %(dye)s, kind 1 the copy a marker stand
// wears where the posed head is, 2 the NPC's own. The copy's textures are dormant (alpha 0 to 3): msHead brings
// them back in the fragment stage.
%(tables)s%(corners)s
"""
HEAD_VERTEX_END = """
    msHead = 0;
    {
        ivec3 mshDye = ivec3(round(Color.rgb * 255.0));
        int mshKind = 255 - mshDye.r;
        if ((mshKind == 1 || mshKind == 2) && mshDye.g >= 248 && mshDye.b >= 248) {
            int mshPose = (255 - mshDye.g) << 3 | (255 - mshDye.b);
            // as the entity shader traces the posed skin: in the world, with quad corners, a pose the tables define
            bool mshPosed = ProjMat[2][3] != 0.0 && MSH_CORNERS && mshPose < MSH_NPOSE && MSH_DEFINED[mshPose] != 0;
            if (mshKind == 2 ? mshPosed : !mshPosed) {
                gl_Position = vec4(-2.0, -2.0, -2.0, 1.0);
            } else {
                vertexColor.rgb /= max(Color.rgb, vec3(0.5));
                msHead = mshKind == 1 ? 1 : 0;
            }
        }
    }
"""
HEAD_FRAGMENT = """
// MineScape posed NPCs' head items: a dormant texel's alpha (0 to 3, posed_heads.py) back to 0 to 1
vec4 msHeadTexture(vec4 texel) {
    if (msHead != 1) {
        return texel;
    }
    float a = floor(texel.a * 255.0 + 0.5);
    return vec4(texel.rgb, min(a, %(levels)d.0) / %(levels)d.0);
}

"""


def head_corners(form):
    """MSH_CORNERS: whether this release's shaders know a quad's corner, as pose_corner() counts it for the skin."""
    import poses
    if poses.client(form)["corner"] == "vulkan":
        return ("#if defined(VULKAN) && !defined(RENDERPEARL_INSTANCE_INDEX_INCLUDES_BASE_INSTANCE)\n#define MSH_CORNERS false\n"
                "#else\n#define MSH_CORNERS true\n#endif\n")
    return "#define MSH_CORNERS true\n"


def head_tables():
    import poses
    spec = poses.load()
    ids = {p["id"] for p in spec["poses"]}
    n = max(ids) + 1
    return "const int MSH_NPOSE = %d;\nconst int MSH_DEFINED[%d] = int[](%s);\n" % (n, n, ", ".join("1" if i in ids else "0" for i in range(n)))


def patch_count(files, form):
    """The item shader with stack counts, or None if its anchors are not there."""
    sys.path.insert(0, os.path.dirname(__file__))
    import count_icons
    vsh_name = next(n for n in files if n.endswith(".vsh"))
    fsh_name = vsh_name[:-4] + ".fsh"
    vsh, fsh = files[vsh_name], files.get(fsh_name, "")
    if vsh.count(MAIN) != 1 or vsh.count(POSITION) != 1 or fsh.count(MAIN) != 1 or fsh.count(TEXTURE) != 1:
        return None
    if not vsh.rstrip().endswith("}") or not re.search(r"\bvertexColor\s*=", vsh):
        return None
    patched = dict(files)
    location = varying_location(vsh, fsh)
    layout = (lambda n: "") if location is None else (lambda n: "layout(location = %d) " % (location + n))
    glyphs, advances, blanks = count_icons.glyphs()
    import posed_heads
    head, body = vsh.split(MAIN, 1)
    declarations = layout(0) + "flat out int msCount;\n" + layout(1) + "out vec2 msLocal;\n" + layout(2) + "flat out int msHead;\n"
    if not re.search(r"uniform\s+sampler2D\s+Sampler0\s*;", vsh):
        declarations += "uniform sampler2D Sampler0;\n"
    declarations += "const vec2 MS_COUNT_FACE_SIZE = vec2(%d.0, %d.0);\n" % (count_icons.COUNT_FACE["width"], count_icons.COUNT_FACE["height"])
    declarations += COUNT_VERTEX % {"dye": count_icons.DYE, "red": count_icons.MARKER_RED,
                                    "green": count_icons.MARKER_GREEN, "blue": count_icons.MARKER_BLUE,
                                    "centred": count_icons.CENTRED}
    declarations += HEAD_VERTEX % {"dye": posed_heads.DYE_TEXT, "tables": head_tables(), "corners": head_corners(form)}
    body = body.rstrip()
    body = body[:-1].rstrip() + "\n" + COUNT_VERTEX_END % {"undyed": count_icons.UNDYED} + HEAD_VERTEX_END + "}\n"
    patched[vsh_name] = head + declarations + MAIN + body
    head, body = fsh.split(MAIN, 1)
    declarations = layout(0) + "flat in int msCount;\n" + layout(1) + "in vec2 msLocal;\n" + layout(2) + "flat in int msHead;\n"
    declarations += COUNT_FRAGMENT % {"glyphs": ", ".join(glyphs), "advances": ", ".join(advances), "blanks": ", ".join(blanks),
                                      "width": count_icons.COUNT_FACE["width"], "height": count_icons.COUNT_FACE["height"],
                                      "left": count_icons.COUNT_FACE["left"], "top": count_icons.COUNT_FACE["top"]}
    declarations += HEAD_FRAGMENT % {"levels": posed_heads.DORMANT_LEVELS}
    patched[fsh_name] = head + declarations + MAIN + body.replace(TEXTURE, "msHeadTexture(msCountTexture(" + TEXTURE + "))", 1)
    return patched


def patch_fill(files, form):
    """The screen's fill shader without Minecraft's sidebar boxes, or None if its anchors are not there."""
    vsh_name = next(n for n in files if n.endswith(".vsh"))
    vsh = files[vsh_name]
    if vsh.count(MAIN) != 1 or vsh.count(POSITION) != 1 or not re.search(r"\bin vec4 Color\s*;", vsh):
        return None
    patched = dict(files)
    patched[vsh_name] = vsh.replace(POSITION, POSITION + FILL_VERTEX_END, 1)
    return patched


def patch_position_color(files, form):
    """position_color as patch_fill has it, or the release's own unchanged where its anchors are not
    there: a copy either way, so the base folder's never reaches a release it isn't for."""
    return patch_fill(files, form) or dict(files)


# MineScape posed NPCs (poses.py): a player riding an invisible armour stand whose skin carries a pose's marker is
# drawn in that pose, traced. Players are drawn with rendertype_entity_translucent up to 1.21.1 and with the entity
# shader from 1.21.2, which every entity shares; there armour's programs (NO_OVERLAY, where the Stitch action weaves
# the armour stitch into this copy) are left exactly as they were. The vertex stage keeps one face per part as a card
# (poses.msp_vertex); the fragment stage traces the posed part through it (poses.msp_trace) and hands the rest of
# the release's own fragment shader the texel, the colour lit by the hit face, the fog distances at the hit, and
# writes the hit's depth. Entities are drawn in view space before 1.20.5 (IViewRotMat turns the world's axes into
# it); in the world's axes from then.
POSE_NAMES = ("entity", "rendertype_entity_translucent")
POSE_GUARD = "#ifndef NO_OVERLAY"
POSE_COLOURS = ("vertexColor", "vertexPerFaceColorBack", "vertexPerFaceColorFront")
POSE_INCLUDES = ("light.glsl", "projection.glsl", "dynamictransforms.glsl")
POSE_DROP = "vec4(-10.0, -10.0, -10.0, 1.0)"


def pose_corner(form):
    """(header lines after #version, the MSP_CORNER macro) for a release, by poses.client()'s corner."""
    import poses
    how = poses.client(form)["corner"]
    if how == "vulkan":
        # renderpearl's Vulkan GLSL: counted from the draw's base vertex where the device has draw parameters
        return ("#extension GL_ARB_shader_draw_parameters : enable\n",
                "#if defined(VULKAN) && defined(RENDERPEARL_INSTANCE_INDEX_INCLUDES_BASE_INSTANCE)\n"
                "#define MSP_CORNER ((gl_VertexIndex - gl_BaseVertexARB) % 4)\n#elif defined(VULKAN)\n#define MSP_CORNER (-1)\n"
                "#else\n#define MSP_CORNER (gl_VertexIndex % 4)\n#endif\n")
    if how == "base_vertex":
        # 26.2's Vulkan backend compiles this GLSL 330 as Vulkan GLSL: gl_VertexID is gl_VertexIndex there, which
        # counts the base vertex in, and glslang declares gl_BaseVertexARB only from GLSL 440. The backend requires
        # the device's shaderDrawParameters, so the SPIR-V BaseVertex built-in (4424, capability DrawParameters
        # 4427) is declared directly, once per shader under SPIRV_BASE_VERTEX (the Stitch compiler's name for it too).
        return ("#extension GL_ARB_shader_draw_parameters : enable\n",
                "#if defined(VULKAN)\n#ifndef SPIRV_BASE_VERTEX\n#extension GL_EXT_spirv_intrinsics : enable\n"
                "spirv_decorate(capabilities = [4427], 11, 4424) in int msp_base_vertex;\n"
                "#define SPIRV_BASE_VERTEX msp_base_vertex\n#endif\n"
                "#define MSP_CORNER ((gl_VertexIndex - SPIRV_BASE_VERTEX) % 4)\n"
                "#elif defined(GL_ARB_shader_draw_parameters)\n#define MSP_CORNER ((gl_VertexID - gl_BaseVertexARB) % 4)\n"
                "#else\n#define MSP_CORNER (gl_VertexID % 4)\n#endif\n")
    return "", "#define MSP_CORNER (gl_VertexID % 4)\n"


def main_end(text):
    """The index of main's closing brace."""
    i = text.index(MAIN) + len(MAIN)
    depth = 1
    while depth:
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    return i - 1


def after_includes(text):
    """Where declarations can go after the includes (and any #if around one) at the top."""
    lines = text.split("\n")
    last = 0
    for i, line in enumerate(lines):
        if re.match(r"\s*#(moj_import|include|version|extension)\b", line):
            last = i + (1 if i + 1 < len(lines) and lines[i + 1].strip() == "#endif" else 0)
    return len("\n".join(lines[:last + 1])) + 1


def patch_pose(files, form):
    """The entity shader with the posed NPCs' tracer, or None if its anchors are not there."""
    sys.path.insert(0, os.path.dirname(__file__))
    import poses
    vsh_name = next(n for n in files if n.endswith(".vsh"))
    fsh_name = next(n for n in files if n.endswith(".fsh"))
    vsh, fsh = files[vsh_name], files[fsh_name]
    if vsh.count(MAIN) != 1 or fsh.count(MAIN) != 1:
        return None
    for name in ("Position", "Normal", "UV0", "Color"):
        if not re.search(r"\bin\s+\w+\s+%s\s*;" % name, vsh):
            return None
    sample = r"texture\(\s*Sampler0\s*,\s*texCoord0\s*\)"
    if not re.search(sample, fsh) or not re.search(r"\bin\s+vec4\s+(vertexColor|vertexPerFaceColorFront)\s*;", fsh):
        return None
    c = poses.client(form)
    if c["model_space"]:
        w2s = "mat3(1.0)"
    elif re.search(r"uniform\s+mat3\s+IViewRotMat\s*;", vsh):
        w2s = "transpose(IViewRotMat)"
    else:
        return None
    header, corner = pose_corner(form)
    # from 1.21.2 armour is drawn with this shader too: the posed wearers' armour stitch (poses.py's armour_posed),
    # woven in after this, draws only where these say the skin is traced
    marks = pose_marks(form, "mat3(1.0)") if form >= ARMOUR_IN_ENTITY_FROM else ""
    location = varying_location(vsh, fsh)
    varyings = []
    for i, (kind, name, flat) in enumerate((("vec4", "mspRay", False), ("vec3", "mspOrigin", False), ("vec4", "mspInfo", True))):
        layout = "layout(location = %d) " % (location + i) if location is not None else ""
        varyings.append((layout, "flat " if flat else "", kind, name))
    include = poses.skin_glsl(form)

    # the vertex shader: the card, or the vertex dropped
    first, rest = vsh.split("\n", 1)
    if not first.startswith("#version"):
        return None
    if c["corner"] == "vulkan":
        first = "#version 450"
    vsh = with_marks(first + "\n" + header + rest, marks)
    declarations = "" if re.search(r"uniform\s+sampler2D\s+Sampler0\s*;", vsh) else "uniform sampler2D Sampler0;\n"
    declarations += (POSE_GUARD + "\n" + corner + include
                     + "".join("%s%sout %s %s;\n" % v for v in varyings) + "#endif\n\n")
    at = vsh.index(MAIN)
    vsh = vsh[:at] + declarations + vsh[at:]
    end = main_end(vsh)
    step = (POSE_GUARD + "\n    {\n        vec4 mspClip;\n"
            "        int mspMode = msp_vertex(Sampler0, UV0, Position, Normal, MSP_CORNER, %s, ProjMat * ModelViewMat,\n"
            "                                 ProjMat[2][3], mspClip, mspRay, mspOrigin, mspInfo);\n"
            "        if (mspMode == 1) {\n            gl_Position = %s;\n        } else if (mspMode == 2) {\n"
            "            gl_Position = mspClip;\n"
            "            // the card's colour unlit: the fragment stage lights each hit by its own face\n"
            "#ifdef PER_FACE_LIGHTING\n            vertexPerFaceColorBack = Color;\n            vertexPerFaceColorFront = Color;\n"
            "#else\n            vertexColor = Color;\n#endif\n        }\n    }\n#endif\n") % (w2s, POSE_DROP)
    vsh = vsh[:end] + step + vsh[end:]

    # the fragment shader: the release's own, handed the traced texel, colour, fog distances and depth
    distances = {}
    for name in re.findall(r"\bout\s+float\s+(\w*[dD]istance)\s*;", vsh):
        m = re.search(r"\b%s\s*=\s*([^;]+);" % name, vsh)
        if not m or not re.search(r"\bin\s+float\s+%s\s*;" % name, fsh):
            continue
        distances[name] = re.sub(r"\bPosition\b", "mspHit", m.group(1).strip())
    lines = []
    for line in fsh.split("\n"):
        if not re.search(r"\b(in|out|uniform)\s+\w+\s+\w+\s*;", line):
            for name in POSE_COLOURS:
                line = re.sub(r"\b%s\b" % name, "(mspPosed ? mspLit : %s)" % name, line)
            for name in distances:
                line = re.sub(r"\b%s\b" % name, "(mspPosed ? mspDist_%s : %s)" % (name, name), line)
            line = re.sub(r"\bgl_FragCoord\.z\b", "(mspPosed ? mspDepth : gl_FragCoord.z)", line)
            line = re.sub(sample, "msp_sample(texture(Sampler0, texCoord0))", line)
        lines.append(line)
    fsh = "\n".join(lines)
    # what the fragment stage needs that only the vertex shader brought in: lighting, the matrices, the fog's shape
    top = []
    vlines = vsh.split("\n")
    for i, line in enumerate(vlines):
        m = re.match(r"\s*#(moj_import|include)\s*<(?:minecraft:)?([^>]+)>", line)
        if not m or m.group(2) not in POSE_INCLUDES or re.search(r"<(minecraft:)?%s>" % re.escape(m.group(2)), fsh):
            continue
        if i + 1 < len(vlines) and vlines[i - 1].strip().startswith("#if") and vlines[i + 1].strip() == "#endif":
            top += [vlines[i - 1], line, vlines[i + 1]]
        else:
            top.append(line)
    for kind, name in re.findall(r"^\s*uniform\s+(?!sampler)(\w+)\s+(\w+)\s*;", vsh, re.M):
        if not re.search(r"\buniform\s+\w+\s+%s\s*;" % name, fsh):
            top.append("uniform %s %s;" % (kind, name))
    top.append("#define MSP_FRAGMENT")
    top.append(POSE_GUARD)
    top.append(include + "".join("%s%sin %s %s;\n" % v for v in varyings) + "#endif")
    top.append("bool mspPosed = false;\nvec4 mspTex = vec4(0.0);\nvec4 mspLit = vec4(1.0);\nfloat mspDepth = 0.0;")
    top += ["float mspDist_%s = 0.0;" % name for name in distances]
    top.append("vec4 msp_sample(vec4 texel) {\n    return mspPosed ? mspTex : texel;\n}\n")
    at = after_includes(fsh)
    fsh = fsh[:at] + "\n".join(top) + "\n" + fsh[at:]
    fsh = with_marks(fsh, marks)
    step = (POSE_GUARD + "\n    gl_FragDepth = gl_FragCoord.z;\n    if (mspInfo.x >= 0.0) {\n"
            "        mat4 mspPm = ProjMat * ModelViewMat;\n        vec3 mspHit, mspN;\n        bool mspBack;\n"
            "        float mspCut = 0.1;\n#ifdef ALPHA_CUTOUT\n        mspCut = max(ALPHA_CUTOUT, 0.004);\n#endif\n"
            "        if (!msp_trace(Sampler0, mspRay, mspOrigin, msp_q(%s, mspInfo.yz), mspInfo, msp_eye(mspPm), mspCut,\n"
            "                       mspHit, mspN, mspTex, mspBack)) {\n            discard;\n        }\n"
            "        mspPosed = true;\n"
            "#ifdef PER_FACE_LIGHTING\n"
            "        vec2 mspL = minecraft_compute_light(Light0_Direction, Light1_Direction, mspN);\n"
            "        mspLit = minecraft_mix_light_separate(mspBack ? -mspL : mspL, vertexPerFaceColorFront);\n"
            "#elif defined(NO_CARDINAL_LIGHTING)\n        mspLit = vertexColor;\n"
            "#else\n        mspLit = minecraft_mix_light(Light0_Direction, Light1_Direction, mspN, vertexColor);\n#endif\n"
            % w2s
            + "".join("        mspDist_%s = %s;\n" % (name, expr) for name, expr in distances.items())
            + "        mspDepth = msp_depth(mspPm, mspHit, mspRay);\n        gl_FragDepth = mspDepth;\n    }\n#endif\n")
    at = fsh.index(MAIN) + len(MAIN) + 1
    fsh = fsh[:at] + step + fsh[at:]
    patched = dict(files)
    patched[vsh_name] = vsh
    patched[fsh_name] = fsh
    return patched


def pose_split(form):
    """What, besides its shader, a release's posed NPC patch depends on: where a rider sits (poses.client)."""
    sys.path.insert(0, os.path.dirname(__file__))
    import poses
    return poses.client(form)["lift"]


# Posed wearers' armour (poses.py's armour_posed stitch, which the Stitch action weaves into the armour's shaders) is
# drawn only where the entity shader traces the posed skin: there these lines, ahead of the stitches, say so, with the
# pack format (the rider's seat and pivots, poses.client()) and the world's axes into the vertex's space (view space
# before 1.20.5). A shader pack's programs, where the skin isn't traced, never have them. To 1.21.1 armour has its own
# shader, given here as the release's own with the lines added (and IViewRotMat in its fragment stage before
# 1.20.5); from 1.21.2 the entity shader draws both (patch_pose adds them).
ARMOUR_IN_ENTITY_FROM = 42
POSE_ARMOUR_NAMES = ("rendertype_armor_cutout_no_cull",)


def pose_marks(form, w2s):
    return "#define MSP_POSE_FORM %d\n#define MSP_W2S %s\n" % (form, w2s)


def with_marks(text, marks):
    """The shader with marks after the #version and #extension lines it starts with."""
    if not marks:
        return text
    lines = text.split("\n")
    at = 0
    while at < len(lines) and re.match(r"\s*#(version|extension)\b", lines[at]):
        at += 1
    return "\n".join(lines[:at] + [marks.rstrip("\n")] + lines[at:])


def patch_pose_armour(files, form):
    """The armour shader (to 1.21.1) with the posed wearers' marks, or None if it is not the shape expected."""
    sys.path.insert(0, os.path.dirname(__file__))
    import poses
    vsh_name = next(n for n in files if n.endswith(".vsh"))
    fsh_name = vsh_name[:-4] + ".fsh"
    json_name = vsh_name[:-4] + ".json"
    if fsh_name not in files or form >= ARMOUR_IN_ENTITY_FROM:
        return None
    vsh, fsh = files[vsh_name], files[fsh_name]
    if vsh.count(MAIN) != 1 or fsh.count(MAIN) != 1:
        return None
    if poses.client(form)["model_space"]:
        w2s = "mat3(1.0)"
    else:
        # (Minecraft sets it on any shader whose program lists it; the Stitch action's orientation reads it too)
        w2s = "transpose(IViewRotMat)"
        if not re.search(r"uniform\s+mat3\s+IViewRotMat\s*;", vsh):
            vsh = vsh.replace(MAIN, "uniform mat3 IViewRotMat;\n\n" + MAIN, 1)
        if not re.search(r"uniform\s+mat3\s+IViewRotMat\s*;", fsh):
            fsh = fsh.replace(MAIN, "uniform mat3 IViewRotMat;\n\n" + MAIN, 1)
    marks = pose_marks(form, w2s)
    patched = dict(files)
    for name, text in ((vsh_name, vsh), (fsh_name, fsh)):
        if not text.startswith("#version"):
            return None
        patched[name] = with_marks(text, marks)
    if w2s != "mat3(1.0)" and json_name in files:
        program = json.loads(files[json_name])
        uniforms = program.setdefault("uniforms", [])
        if not any(u.get("name") == "IViewRotMat" for u in uniforms):
            uniforms.append({"name": "IViewRotMat", "type": "matrix3x3", "count": 9, "values": [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]})
        patched[json_name] = json.dumps(program, indent=4) + "\n"
    return patched


SPLITS = {"text": frames, "through": frames, "pose": pose_split, "pose_armour": pose_split}

TARGETS = [
    # (name, shader names, the files besides the vertex shader, patch, overlay directory prefix)
    ("text", NAMES, (".fsh", ".json"), patch, "shader_"),
    ("through", THROUGH_NAMES, (".fsh", ".json"), patch_through, "shader_through_"),
    ("count", COUNT_NAMES, (".fsh", ".json"), patch_count, "shader_count_"),
    ("count_cull", COUNT_CULL_NAMES, (".fsh", ".json"), patch_count, "shader_count_cull_"),
    ("fill", FILL_NAMES, (".fsh", ".json"), patch_fill, "shader_fill_"),
    ("position_color", POSITION_COLOR_NAMES, (".fsh", ".json"), patch_position_color, "shader_position_color_"),
    ("pose", POSE_NAMES, (".fsh", ".json"), patch_pose, "shader_pose_"),
    ("pose_armour", POSE_ARMOUR_NAMES, (".fsh", ".json"), patch_pose_armour, "shader_pose_armour_"),
]


def write(files, directory, names):
    if os.path.exists(directory):
        for old in os.listdir(directory):
            if old.split(".")[0] in names:
                os.remove(os.path.join(directory, old))
    os.makedirs(directory, exist_ok=True)
    for name, text in files.items():
        open(os.path.join(directory, name), "w", encoding="utf-8", newline="\n").write(text)


# The slot font's rows, set in the title's line for the layered GUI from 1.21.6 (pack format 63).
LAYERED_GUI_FROM = 63
SLOT_OVERLAY = "shader_slot_layers"
GUI_FONT = "assets/gui/font/default.json"
SLOT_FONTS = ("slot", "slot_box")
# The base font's first row's ascent, each row 18 under the last; and the ascent that sets a glyph
# in the title's line (the label's 6 pixels down to 14, clear of the first row's items at 18).
SLOT_FIRST_ASCENT, SLOT_ROW_HEIGHT, SLOT_TITLE_ASCENT = -14, 18, 7


# The fonts whose glyphs only move the cursor, drawn as bitmaps far off the line (ascent -32768) for
# 1.18.2, which has no space glyphs. From 1.21.6 a title's glyphs, those included, decide its layer:
# far-off quads stretch a title over every item. The overlay gives them as space glyphs instead,
# each with the advance its bitmap had.
SPACE_FONTS = ("assets/offset/font/default.json",)
FAR_ASCENT = -1000


def space_font(path):
    """The font with its far-off bitmap glyphs as space glyphs of the same advance, or None if it has
    none. The advance is Minecraft's for a bitmap glyph: its drawn width scaled to its height, plus one."""
    from PIL import Image
    font = json.load(open(os.path.join(ROOT, path), encoding="utf-8"))
    advances, providers = {}, []
    for provider in font["providers"]:
        if provider.get("type") != "bitmap" or provider.get("ascent", 0) > FAR_ASCENT:
            providers.append(provider)
            continue
        namespace, _, rel = provider["file"].partition(":")
        texture = os.path.join(ROOT, "assets", namespace, "textures", rel)
        image = Image.open(texture).convert("RGBA")
        rows = provider["chars"]
        cell_w, cell_h = image.width // len(rows[0]), image.height // len(rows)
        alpha = image.getchannel("A").load()
        for y, row in enumerate(rows):
            for x, char in enumerate(row):
                if char in ("\u0000", " "):
                    continue
                width = 0
                for cx in range(cell_w - 1, -1, -1):
                    if any(alpha[x * cell_w + cx, y * cell_h + cy] for cy in range(cell_h)):
                        width = cx + 1
                        break
                # Java's (int) truncates toward zero
                advances[char] = int(0.5 + width * provider["height"] / cell_h) + 1
    if not advances:
        return None
    providers.append({"type": "space", "advances": advances})
    return {"providers": providers}


def slot_layers(last_format):
    """The overlay that sets slot text in the title's line, each row's glyphs from its own copy of the
    font texture (build_slot_rows.py), its markers' green the row from 1. None if the font has no slot
    rows."""
    font = json.load(open(os.path.join(ROOT, GUI_FONT), encoding="utf-8"))
    found = False
    for provider in font["providers"]:
        # (CI's Python predates str.removeprefix)
        match = re.fullmatch(r"minecraft:font/(.+)\.png", provider.get("file", ""))
        name = match.group(1) if match else None
        if name not in SLOT_FONTS:
            continue
        row = (SLOT_FIRST_ASCENT - provider["ascent"]) // SLOT_ROW_HEIGHT
        texture = "%s_row%d" % (name, row)
        if not os.path.exists(os.path.join(ROOT, "assets", "minecraft", "textures", "font", texture + ".png")):
            print("WARNING: no %s.png - run build_slot_rows.py; slot text stays behind items from 1.21.6" % texture)
            return None
        provider["file"] = "minecraft:font/%s.png" % texture
        provider["ascent"] = SLOT_TITLE_ASCENT
        found = True
    if not found:
        return None
    path = os.path.join(ROOT, SLOT_OVERLAY, GUI_FONT)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8", newline="\n").write(json.dumps(font, indent=2, ensure_ascii=False) + "\n")
    for rel in SPACE_FONTS:
        spaced = space_font(rel)
        if spaced:
            out = os.path.join(ROOT, SLOT_OVERLAY, rel)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            open(out, "w", encoding="utf-8", newline="\n").write(json.dumps(spaced, indent=2, ensure_ascii=False) + "\n")
            print("overlay %s: %s as space glyphs" % (SLOT_OVERLAY, rel))
    print("overlay %s: slot text in the title's line, formats %d-%d" % (SLOT_OVERLAY, LAYERED_GUI_FROM, last_format))
    return {"formats": {"min_inclusive": LAYERED_GUI_FROM, "max_inclusive": last_format},
            "min_format": LAYERED_GUI_FROM, "max_format": last_format, "directory": SLOT_OVERLAY}


def main():
    global VERSIONS
    no_base = "--no-base" in sys.argv[1:]
    manifest = json.loads(fetch(MANIFEST))
    releases = [v for v in manifest["versions"] if v["type"] == "release"]
    releases.reverse()
    ids = [v["id"] for v in releases]
    VERSIONS = {v["id"]: v["url"] for v in releases}
    releases = ids[ids.index(FIRST):]

    for path in os.listdir(ROOT):
        if path.startswith("shader_") and os.path.isdir(os.path.join(ROOT, path)):
            shutil.rmtree(os.path.join(ROOT, path))

    base = os.path.join(ROOT, CORE)
    entries = []
    write_stitch(ROOT, 0)
    for target, names, _, patcher, prefix in TARGETS:
        suffix = "" if target == "text" else "." + target
        # Consecutive releases with the same shader, each run one group.
        groups = []
        for version in releases:
            form, files = release_shader(version, names, suffix)
            # (a target whose patch changes with the release, not only its shader, groups by that too)
            split = SPLITS.get(target)
            digest = hashlib.sha1(json.dumps([files, split(form) if split else None], sort_keys=True).encode()).hexdigest()
            if groups and groups[-1]["digest"] == digest:
                groups[-1]["last"] = form
            else:
                groups.append({"digest": digest, "first_version": version, "first": form, "last": form, "files": files})
        # A group runs up to the next one's format, covering the snapshots between releases.
        for group, following in zip(groups, groups[1:]):
            group["last"] = max(group["last"], following["first"] - 1)

        # The base folder takes the oldest release that has these shaders: for the fills that's 1.20's
        # rendertype_gui, which 1.20 and 1.20.1, reading no overlays, would otherwise never get.
        oldest = next((i for i, group in enumerate(groups) if group["files"]), None)
        for i, group in enumerate(groups):
            if not group["files"]:
                # the release has none of these shaders (one drawn by another from then on)
                continue
            patched = patcher(group["files"], group["first"])
            span = "%s %s, formats %d-%d" % (target, group["first_version"], group["first"], group["last"])
            if patched is None:
                print("WARNING: nothing for %s - its shader no longer has the anchor lines" % span)
                continue
            if i == oldest and not no_base:
                write(patched, base, names)
                print("base folder:", span)
                continue
            directory = prefix + group["first_version"].replace(".", "_")
            write(patched, os.path.join(ROOT, directory, CORE), names)
            if target == "text" and frames(group["first"]):
                write_stitch(os.path.join(ROOT, directory), group["first"])
            # formats for clients before 1.21.9, min/max_format for those after; both, as the list spans both
            entries.append({"formats": {"min_inclusive": group["first"], "max_inclusive": group["last"]},
                            "min_format": group["first"], "max_format": group["last"], "directory": directory})
            print("overlay %s: %s" % (directory, span))
        if no_base:
            write({}, base, names)

    last = max(e["max_format"] for e in entries)
    slot_entry = slot_layers(last)
    if slot_entry:
        entries.append(slot_entry)
    # OptiFine's armour rules, as each range of versions matches custom model data (build_armour.py)
    sys.path.insert(0, os.path.dirname(__file__))
    import armour_looks
    # and the animated mobs' tilted models (build_mobs.py)
    import build_mobs
    # and the models as drawn, for the clients that take their rotations (legacy_models.py)
    import legacy_models
    # and the cropped GUI overlays' models without the UV shrink's shift, for 1.21.11 on (crop_overlays.py)
    import crop_overlays
    for directory, first, final in ([m[:3] for m in armour_looks.CIT_MATCH] + armour_looks.MODEL_OVERLAYS + build_mobs.OVERLAYS
                                    + legacy_models.OVERLAYS + crop_overlays.OVERLAYS):
        if directory:
            final = final or last
            entries.append({"formats": {"min_inclusive": first, "max_inclusive": final},
                            "min_format": first, "max_format": final, "directory": directory})

    meta_path = os.path.join(ROOT, "pack.mcmeta")
    raw = open(meta_path, encoding="utf-8").read()
    meta = json.loads(raw)
    # Rewritten from the pack section as it stands, its escapes kept, then the overlays.
    start = raw.index('"pack"')
    depth, end = 0, start
    for i in range(raw.index("{", start), len(raw)):
        depth += {"{": 1, "}": -1}.get(raw[i], 0)
        if depth == 0:
            end = i + 1
            break
    overlays = json.dumps({"entries": entries}, indent=2).replace("\n", "\n  ")
    text = "{\n  " + raw[start:end] + ',\n  "overlays": ' + overlays + "\n}\n"
    assert json.loads(text)["pack"] == meta["pack"]
    open(meta_path, "w", encoding="utf-8", newline="\n").write(text)


if __name__ == "__main__":
    main()
