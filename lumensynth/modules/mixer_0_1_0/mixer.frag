// Mixer 0.1.0, kept unchanged so patches pinned to it render as they were made; new patches use
// the newest version, in modules/mixer (0.2.0 added the crossfade's curve, scoobiekw/MagicLumenSynth#653).
//
// Mixer: Pictures A and B blended by one of blend.py's modes (mode: index into blend.MODES,
// which the manifest's choices follow, then LumenSynth's own mask modes), with MoireField.glsl's
// blendLayers(), included unchanged in front of this file, so the Mixer agrees with Magic Moire
// Studio and the plugins. A is the backdrop and B is drawn on top. A Picture is linear and
// premultiplied: its straight colour is the layer colour and its alpha the coverage, which the
// side's crossfade level scales (as a layer colour's alpha does in blend.py).
//
// The crossfade levels follow Resolume's curve: each side's level is min(1, 2 x its share), so 0
// is A alone, 1 is B alone and the middle shows both at full. Intersect keeps only where both
// are, so levels alone would leave nothing at either end: instead it shows A alone at 0, B alone
// at 1 and the intersection of both at full in the middle, mixed (premultiplied) in a straight
// line between them. The mask modes (LumenMask.glsl, LumenSynth's own, after blend.MODES: B's
// alpha or brightness keeps A) run the same way: A alone at 0, A masked by B at full in the middle,
// B alone at 1, so the first half's crossfade is the mask's strength (0 A as it is, the middle A
// fully masked); A isn't read at 1 nor B at 0, as the manifest's "unread" says. An unplugged input
// is transparent black. Auto (a Trigger) is the host's: it moves the crossfade over beats (the
// manifest's "fade").
const int INTERSECT = 5;            // blend.MODES.index("intersect")

uniform sampler2D in_a;
uniform sampler2D in_b;
uniform int plug_a;
uniform int plug_b;
uniform int kind_a;
uniform int kind_b;
uniform int mode;
uniform float crossfade;

layout(location = 0) out vec4 picture;

vec4 side(sampler2D tex, int plugged, int kind)
{
    return plugged == 1 ? lumen_picture(texelFetch(tex, ivec2(gl_FragCoord.xy), 0), kind) : vec4(0.0);
}

vec3 straight(vec4 v)
{
    return v.a > 0.0 ? v.rgb / v.a : vec3(0.0);
}

void main()
{
    vec4 a = side(in_a, plug_a, kind_a);
    vec4 b = side(in_b, plug_b, kind_b);
    if (mode == INTERSECT || lumen_is_mask(mode)) {     // A alone, into both at the middle, into B alone
        vec4 both = mode == INTERSECT ? blendLayers(straight(a), a.a, straight(b), b.a, mode)
                                      : lumen_mask(a, b, 1.0, mode);
        picture = crossfade <= 0.5 ? mix(a, both, 2.0 * crossfade) : mix(both, b, 2.0 * crossfade - 1.0);
        return;
    }
    float level_a = min(1.0, 2.0 * (1.0 - crossfade));
    float level_b = min(1.0, 2.0 * crossfade);
    picture = blendLayers(straight(a), a.a * level_a, straight(b), b.a * level_b, mode);
}
