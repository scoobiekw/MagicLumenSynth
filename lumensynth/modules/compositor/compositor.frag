// The Compositor (compositor.py): its wired layers composited bottom to top, each blended onto
// what is beneath it by its own mode (layer_mode: an index into blend.MODES, then masks.MODES,
// the 50 modes and blends.MODES, which the manifest's choices follow) with MoireField.glsl's blendLayers(), included unchanged
// in front of this file, so each mode agrees with the Mixer's and Magic Moire Studio's. A Picture
// is linear and premultiplied: its straight colour is the layer colour and its alpha the
// coverage, which the layer's opacity scales (as a layer colour's alpha does in blend.py). The bottom layer blends
// onto transparent black. After blend.MODES come LumenSynth's own mask modes (LumenMask.glsl): the
// layer's alpha or brightness keeps everything beneath it, its opacity the mask's strength (0 the
// layers beneath as they are), its colour not drawn. XOR and Intersect take their opacity the same
// way, as the blend's strength (0 the layers beneath as they are, 1 the blend at the layer's own
// coverage): as a coverage, a layer faded to 0 set to Intersect would leave nothing at all.
//
// Add, Difference and Difference inverted take their opacity as Resolume's blends do (its manual:
// at 50 % they fully mix with the layers beneath, at 100 % they fully cover them): 0 the layers
// beneath as they are, 0.5 the full blend (the layer at its own coverage), 1 the layer alone over
// them (Alpha), mixed (premultiplied) in a straight line between, as the Mixer's crossfade runs
// A, the blend, B. Their 50 modes, after the masks, are Resolume's 50 blends and Compositor
// 0.1.0's: the opacity scales the layer's coverage, so the full blend comes at 1.
//
// #811 added the separable blends after the 50 modes: multiply, screen, subtract,
// divide, overlay, lighten and darken (LumenBlend.glsl, LumenSynth's own, shared with the Mixer; reference
// lumensynth/blends.py). Their opacity scales the layer's coverage, as the 50 modes' does, so the
// full blend comes at 1, as a layer stack's multiply does. The earlier modes draw as they did.
//
// Reveal (LumenReveal.glsl) brings the layer in over what is beneath brightest parts first as its
// opacity rises: 0 the layers beneath, 1 the layer over them (Alpha). At either end it isn't measured.
//
// The host's compositor service (services.py) binds the wired layers in z order, bottom first, to
// layer_1 .. layer_<layer_count>, with each one's wire kind, opacity and mode at the same index
// (0-based) of the arrays; unwired layers aren't among them. A reorder rebinds: nothing compiles.
const int MOST = 16;                // compositor.MOST
const int XOR = 4;                  // blend.MODES' xor and intersect
const int INTERSECT = 5;
const int ADD = 1;                  // blend.MODES' add .. difference_inverted
const int DIFFERENCE_INVERTED = 3;
const int FIFTY = 10;               // the manifest's add_50, difference_50, difference_inverted_50:
                                    // add .. difference_inverted at FIFTY - ADD past them

uniform sampler2D layer_1;
uniform sampler2D layer_2;
uniform sampler2D layer_3;
uniform sampler2D layer_4;
uniform sampler2D layer_5;
uniform sampler2D layer_6;
uniform sampler2D layer_7;
uniform sampler2D layer_8;
uniform sampler2D layer_9;
uniform sampler2D layer_10;
uniform sampler2D layer_11;
uniform sampler2D layer_12;
uniform sampler2D layer_13;
uniform sampler2D layer_14;
uniform sampler2D layer_15;
uniform sampler2D layer_16;
uniform int layer_count;
uniform int layer_kind[MOST];
uniform float layer_opacity[MOST];
uniform int layer_mode[MOST];

layout(location = 0) out vec4 picture;

vec4 fetch(sampler2D s)
{
    return texelFetch(s, ivec2(gl_FragCoord.xy), 0);
}

vec4 layer(int i)                   // the i-th layer up (0-based), as its wire carries it
{
    if (i == 0) return fetch(layer_1);
    if (i == 1) return fetch(layer_2);
    if (i == 2) return fetch(layer_3);
    if (i == 3) return fetch(layer_4);
    if (i == 4) return fetch(layer_5);
    if (i == 5) return fetch(layer_6);
    if (i == 6) return fetch(layer_7);
    if (i == 7) return fetch(layer_8);
    if (i == 8) return fetch(layer_9);
    if (i == 9) return fetch(layer_10);
    if (i == 10) return fetch(layer_11);
    if (i == 11) return fetch(layer_12);
    if (i == 12) return fetch(layer_13);
    if (i == 13) return fetch(layer_14);
    if (i == 14) return fetch(layer_15);
    return fetch(layer_16);
}

vec4 measured(int i)                // the i-th layer up, for Reveal
{
    if (i == 0) return reveal_measure(layer_1, layer_kind[i], REVEAL_COARSE);
    if (i == 1) return reveal_measure(layer_2, layer_kind[i], REVEAL_COARSE);
    if (i == 2) return reveal_measure(layer_3, layer_kind[i], REVEAL_COARSE);
    if (i == 3) return reveal_measure(layer_4, layer_kind[i], REVEAL_COARSE);
    if (i == 4) return reveal_measure(layer_5, layer_kind[i], REVEAL_COARSE);
    if (i == 5) return reveal_measure(layer_6, layer_kind[i], REVEAL_COARSE);
    if (i == 6) return reveal_measure(layer_7, layer_kind[i], REVEAL_COARSE);
    if (i == 7) return reveal_measure(layer_8, layer_kind[i], REVEAL_COARSE);
    if (i == 8) return reveal_measure(layer_9, layer_kind[i], REVEAL_COARSE);
    if (i == 9) return reveal_measure(layer_10, layer_kind[i], REVEAL_COARSE);
    if (i == 10) return reveal_measure(layer_11, layer_kind[i], REVEAL_COARSE);
    if (i == 11) return reveal_measure(layer_12, layer_kind[i], REVEAL_COARSE);
    if (i == 12) return reveal_measure(layer_13, layer_kind[i], REVEAL_COARSE);
    if (i == 13) return reveal_measure(layer_14, layer_kind[i], REVEAL_COARSE);
    if (i == 14) return reveal_measure(layer_15, layer_kind[i], REVEAL_COARSE);
    return reveal_measure(layer_16, layer_kind[15], REVEAL_COARSE);
}

vec3 straight(vec4 v)
{
    return v.a > 0.0 ? v.rgb / v.a : vec3(0.0);
}

void main()
{
    vec4 below = vec4(0.0);
    for (int i = 0; i < MOST; i++) {
        if (i >= layer_count) break;
        vec4 v = lumen_picture(layer(i), layer_kind[i]);
        int m = layer_mode[i];
        float o = layer_opacity[i];
        if (lumen_is_mask(m))
            below = lumen_mask(below, v, o, m);
        else if (m == LUMEN_REVEAL)
            below = mix(below, blendLayers(straight(below), below.a, straight(v), v.a, 0),
                        o <= 0.0 || o >= 1.0 ? o : reveal_share(v, measured(i), o));
        else if (lumen_is_blend(m))                 // the layer's coverage x its opacity
            below = lumen_blend(straight(below), below.a, straight(v), v.a * o, m);
        else if (m == XOR || m == INTERSECT)
            below = mix(below, blendLayers(straight(below), below.a, straight(v), v.a, m), o);
        else if (m >= ADD && m <= DIFFERENCE_INVERTED) {    // beneath, the full blend at 0.5, the layer over it
            vec4 full = blendLayers(straight(below), below.a, straight(v), v.a, m);
            below = o <= 0.5 ? mix(below, full, 2.0 * o)
                             : mix(full, blendLayers(straight(below), below.a, straight(v), v.a, 0), 2.0 * o - 1.0);
        } else {
            if (m >= FIFTY)
                m -= FIFTY - ADD;
            below = blendLayers(straight(below), below.a, straight(v), v.a * o, m);
        }
    }
    picture = below;
}
