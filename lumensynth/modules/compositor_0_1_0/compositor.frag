// Compositor 0.1.0, kept unchanged so patches pinned to it render as they were made; new patches use
// the newest version, in modules/compositor (0.2.0 gave Add, Difference and Difference inverted
// Resolume's opacity: the full blend at 0.5, the layer alone at 1; their old way is the "50" modes).
//
// The Compositor (compositor.py): its wired layers composited bottom to top, each blended onto
// what is beneath it by its own mode (layer_mode: an index into blend.MODES, then masks.MODES,
// which the manifest's choices follow) with MoireField.glsl's blendLayers(), included unchanged
// in front of this file, so each mode agrees with the Mixer's and Magic Moire Studio's. A Picture
// is linear and premultiplied: its straight colour is the layer colour and its alpha the
// coverage, which the layer's opacity scales (as a layer colour's alpha does in blend.py). The bottom layer blends
// onto transparent black. After blend.MODES come LumenSynth's own mask modes (LumenMask.glsl): the
// layer's alpha or brightness keeps everything beneath it, its opacity the mask's strength (0 the
// layers beneath as they are), its colour not drawn. XOR and Intersect take their opacity the same
// way, as the blend's strength (0 the layers beneath as they are, 1 the blend at the layer's own
// coverage): as a coverage, a layer faded to 0 set to Intersect would leave nothing at all.
//
// The host's compositor service (services.py) binds the wired layers in z order, bottom first, to
// layer_1 .. layer_<layer_count>, with each one's wire kind, opacity and mode at the same index
// (0-based) of the arrays; unwired layers aren't among them. A reorder rebinds: nothing compiles.
const int MOST = 16;                // compositor.MOST
const int XOR = 4;                  // blend.MODES' xor and intersect
const int INTERSECT = 5;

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
        if (lumen_is_mask(layer_mode[i]))
            below = lumen_mask(below, v, layer_opacity[i], layer_mode[i]);
        else if (layer_mode[i] == XOR || layer_mode[i] == INTERSECT)
            below = mix(below, blendLayers(straight(below), below.a, straight(v), v.a, layer_mode[i]), layer_opacity[i]);
        else
            below = blendLayers(straight(below), below.a, straight(v), v.a * layer_opacity[i], layer_mode[i]);
    }
    picture = below;
}
