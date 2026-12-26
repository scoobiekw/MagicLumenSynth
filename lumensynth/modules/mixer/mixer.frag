// Mixer: Pictures A and B blended by one of blend.py's modes (mode: index into blend.MODES,
// which the manifest's choices follow, then LumenSynth's own mask modes and blends), with MoireField.glsl's
// blendLayers(), included unchanged in front of this file, so the Mixer agrees with Magic Moire
// Studio and the plugins. A is the backdrop and B is drawn on top. A Picture is linear and
// premultiplied: its straight colour is the layer colour and its alpha the coverage, which the
// side's crossfade level scales (as a layer colour's alpha does in blend.py).
//
// The crossfade's curve (curve: index into the manifest's choices, scoobiekw/MagicLumenSynth#653)
// shapes the levels. Full middle, the default, is Resolume's curve: each side's level is
// min(1, 2 x its share), so 0 is A alone, 1 is B alone and the middle shows both at full. Linear
// is 1 - x and x; Equal power cos(x pi/2) and sin(x pi/2), about 0.71 each in the middle, so the
// brightness holds. S-curve eases the position with smoothstep (slow off each end, quick through
// the middle) and Ease at centre with its inverse (quick off each end, slow through the middle,
// to hold the blend), both then taking Full middle's levels, so the blend held in the middle is
// both at full, as Full middle's middle is. Every curve is A alone at 0 and B alone at 1, so the
// manifest's "unread" holds for all of them. Add, Difference and Difference inverted run Linear and
// Equal power as Full middle (Mixer 0.3.0), so each reaches its full blend in the middle, as
// Resolume's Difference does: A alone, |A - B| at the middle, B alone; a straight line between,
// for opaque sides. Intersect keeps only where both
// are, so levels alone would leave nothing at either end: instead it shows A alone at 0, B alone
// at 1 and the intersection of both at full in the middle, mixed (premultiplied) in a straight
// line between them. The mask modes (LumenMask.glsl, LumenSynth's own, after blend.MODES: B's
// alpha or brightness keeps A) run the same way: A alone at 0, A masked by B at full in the middle,
// B alone at 1, so the first half's crossfade is the mask's strength (0 A as it is, the middle A
// fully masked); A isn't read at 1 nor B at 0, as the manifest's "unread" says. These have no
// levels, so S-curve and Ease at centre ease their position, and Linear and Equal power, which
// shape only levels, run them as Full middle does. An unplugged input
// is transparent black. Auto (a Trigger) is the host's: it moves the crossfade over beats (the
// manifest's "fade").
//
// Alpha (Mixer 0.4.0) is a crossfade centred on every curve. Where only one side covers, it is
// shown at its level, so Full middle's middle still has both sides of a moire at full. Where both
// cover, B on top at full would hide A from the middle on; there the two dissolve instead, B's
// share the eased position (sin^2 for Equal power): half and half in the middle, and opaque sides
// stay opaque all the way.
//
// Since #811 the Mixer shares the Compositor's list of modes (blends.SHARED): after the mask modes
// come the 50 modes, then the separable blends. A 50 mode (add_50, difference_50,
// difference_inverted_50) is its plain mode at the curve's own levels, as Mixer 0.2.0 drew Add and
// the Differences: the same on Full middle, S-curve and Ease at centre, half of each in Linear's
// middle. The separable blends, multiply, screen, subtract, divide, overlay, lighten and darken
// (LumenBlend.glsl, LumenSynth's own; reference lumensynth/blends.py), blend as Add and the
// Differences do, by the W3C compositing model at the sides' levels, peaking in the middle on
// every curve. The earlier modes draw as they did.
//
// The crossfade's ends are landing zones (Mixer 0.4.0): its first and last LANDING of travel are A
// alone and B alone, on every mode, and the fade runs over what is between, its middle still 0.5.
//
// Reveal (Mixer 0.4.0, LumenReveal.glsl) brings B in over A brightest parts first, over the whole
// fader; reveal.vert measures B for it. The curves run it as they do the mask modes.
//
// Landed, the picture is that side's texel as its wire carries it, bit for bit, in every mode
// (scoobiekw/MagicLumenSynth#884): the manifest's "cuts" has the host read that wire with no pass,
// and this pass, where it still draws, must give the same. (The blends' own arithmetic gives the
// side back only to a rounding: its colour divided by its alpha and multiplied again.)
flat in vec4 measured_b;            // reveal.vert's

const int INTERSECT = 5;            // blend.MODES.index("intersect")
const int ALPHA = 0;                // blend.MODES.index("alpha")
const int ADD = 1;                  // blend.MODES' add .. difference_inverted
const int DIFFERENCE_INVERTED = 3;
const int LINEAR = 1;               // the manifest's curve choices: full_middle, linear, s_curve,
const int S_CURVE = 2;              // equal_power, ease_center
const int EQUAL_POWER = 3;
const int EASE_CENTRE = 4;
const int FIFTY = 10;               // the shared add_50 .. difference_inverted_50 (blends.FIFTY):
                                    // add .. difference_inverted at FIFTY - ADD past them
const float HALF_PI = 1.5707963;
const float LANDING = 0.05;         // of the crossfade's travel at each end (the manifest's "unread")

uniform sampler2D in_a;
uniform sampler2D in_b;
uniform int plug_a;
uniform int plug_b;
uniform int kind_a;
uniform int kind_b;
uniform int mode;
uniform float crossfade;
uniform int curve;

layout(location = 0) out vec4 picture;

// Where the fade is, 0 A alone .. 1 B alone, with the crossfade at its landing zones or between.
float position()
{
    return clamp((crossfade - LANDING) / (1.0 - 2.0 * LANDING), 0.0, 1.0);
}

// The position as the curve eases it: smoothstep for S-curve, its inverse for Ease at centre
// (x = 1/2 - sin(asin(1 - 2y) / 3) solves 3x^2 - 2x^3 = y), as it is for the others. The ends
// stay exactly 0 and 1, which float sin() wouldn't quite give, so A alone and B alone are exact.
float eased(float x)
{
    if (x <= 0.0 || x >= 1.0)
        return x;
    if (curve == S_CURVE)
        return x * x * (3.0 - 2.0 * x);
    if (curve == EASE_CENTRE)
        return 0.5 - sin(asin(clamp(1.0 - 2.0 * x, -1.0, 1.0)) / 3.0);
    return x;
}

// Side A's level and side B's at position x. Add, Difference, Difference inverted and the
// separable blends (blended: true) peak in the middle on every curve: Linear and Equal power run
// them as Full middle.
vec2 levels(float x, bool blended)
{
    if (blended && (curve == LINEAR || curve == EQUAL_POWER))
        return vec2(min(1.0, 2.0 * (1.0 - x)), min(1.0, 2.0 * x));
    if (curve == LINEAR)
        return vec2(1.0 - x, x);
    if (curve == EQUAL_POWER)                       // sin((1 - x) pi/2) is cos(x pi/2), exactly 0 at 1
        return vec2(sin((1.0 - x) * HALF_PI), sin(x * HALF_PI));
    x = eased(x);
    return vec2(min(1.0, 2.0 * (1.0 - x)), min(1.0, 2.0 * x));
}

// Alpha: A into B, a and b premultiplied. Alone, each side has its level; where both cover, B's
// share of the two is `share`. The ends are A and B exactly.
vec4 dissolved(vec4 a, vec4 b)
{
    float x = position();
    if (x <= 0.0 || x >= 1.0)
        return x <= 0.0 ? a : b;
    vec2 level = levels(x, false);
    float share = curve == EQUAL_POWER ? level.y * level.y : eased(x);
    return a * mix(level.x, 1.0 - share, b.a) + b * mix(level.y, share, a.a);
}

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
    float landed = position();
    if (landed <= 0.0 || landed >= 1.0) {               // A alone, B alone: as it came (the manifest's "cuts")
        picture = landed <= 0.0 ? a : b;
        return;
    }
    if (mode == INTERSECT || lumen_is_mask(mode)) {     // A alone, into both at the middle, into B alone
        vec4 both = mode == INTERSECT ? blendLayers(straight(a), a.a, straight(b), b.a, mode)
                                      : lumen_mask(a, b, 1.0, mode);
        float x = eased(position());
        picture = x <= 0.5 ? mix(a, both, 2.0 * x) : mix(both, b, 2.0 * x - 1.0);
        return;
    }
    if (mode == LUMEN_REVEAL) {
        float share = reveal_share(b, measured_b, eased(position()));
        picture = share <= 0.0 ? a : share >= 1.0 ? b : mix(a, b, share);
        return;
    }
    if (mode == ALPHA) {
        picture = dissolved(a, b);
        return;
    }
    bool separable = lumen_is_blend(mode);
    vec2 level = levels(position(), separable || (mode >= ADD && mode <= DIFFERENCE_INVERTED));
    int m = mode >= FIFTY && !separable ? mode - (FIFTY - ADD) : mode;    // a 50 mode: its own levels
    picture = separable ? lumen_blend(straight(a), a.a * level.x, straight(b), b.a * level.y, mode)
                        : blendLayers(straight(a), a.a * level.x, straight(b), b.a * level.y, m);
}
