
// The pose a posed wearer's piece carries (its dye's layout 3) if the armour_posed stitch draws it here, else -1: only
// in Minecraft's own shaders where the entity shader traces the posed skin (build_shaders.py defines MSP_POSE_FORM and
// MSP_W2S there, never in a shader pack's), in the world, where the quad's corner is known, and for a pose the tables
// define. The armour stitch and armour_posed both ask, so they never both draw a piece, nor neither. Vertex stage.
int apo_posed(vec4 color, int corner) {
#if defined(MSP_POSE_FORM) && defined(MSP_W2S)
    if (stitch_in_screen() || corner < 0) {
        return -1;
    }
    ivec3 c = ivec3(round(color.rgb * 255.0));
    int dye = c.r << 16 | c.g << 8 | c.b;
    if ((dye >> 22) != 3) {
        return -1;
    }
    int pose = ((dye >> 21) & 1) << 5 | ((dye >> 8) & 31);
    return pose < APO_NPOSE && APO_DEFINED[pose] != 0 ? pose : -1;
#else
    return -1;
#endif
}
