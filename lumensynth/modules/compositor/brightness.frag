// Compositor, before its own pass: each layer set to Reveal measured (LumenReveal.glsl), the i-th
// layer up into pixel (i % 4, i / 4) of the target. Nothing else is worked out.
const int MOST = 16;                // compositor.MOST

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

layout(location = 0) out vec4 brightness;

vec4 measured(int i)
{
    if (i == 0) return reveal_measure(layer_1, layer_kind[i]);
    if (i == 1) return reveal_measure(layer_2, layer_kind[i]);
    if (i == 2) return reveal_measure(layer_3, layer_kind[i]);
    if (i == 3) return reveal_measure(layer_4, layer_kind[i]);
    if (i == 4) return reveal_measure(layer_5, layer_kind[i]);
    if (i == 5) return reveal_measure(layer_6, layer_kind[i]);
    if (i == 6) return reveal_measure(layer_7, layer_kind[i]);
    if (i == 7) return reveal_measure(layer_8, layer_kind[i]);
    if (i == 8) return reveal_measure(layer_9, layer_kind[i]);
    if (i == 9) return reveal_measure(layer_10, layer_kind[i]);
    if (i == 10) return reveal_measure(layer_11, layer_kind[i]);
    if (i == 11) return reveal_measure(layer_12, layer_kind[i]);
    if (i == 12) return reveal_measure(layer_13, layer_kind[i]);
    if (i == 13) return reveal_measure(layer_14, layer_kind[i]);
    if (i == 14) return reveal_measure(layer_15, layer_kind[i]);
    return reveal_measure(layer_16, layer_kind[15]);
}

void main()
{
    ivec2 at = ivec2(gl_FragCoord.xy);
    int i = at.y * 4 + at.x;
    brightness = vec4(0.0);
    if (at.x < 4 && at.y < 4 && i < layer_count && layer_mode[i] == LUMEN_REVEAL && layer_opacity[i] > 0.0)
        brightness = measured(i);
}
