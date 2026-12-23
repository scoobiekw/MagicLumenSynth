// Compositor, vertex stage: each Reveal layer measured once a frame (LumenReveal.glsl). Here rather
// than in a pass of its own: the layers take all 16 samplers a fragment shader is sure of (macOS has
// no more), so compositor.frag couldn't read that pass's target. A vertex stage has 16 more.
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
uniform int layer_mode[MOST];

flat out vec4 layer_dark[4];        // layer i's at [i / 4][i % 4]: 12 vectors, of the 15 that are sure
flat out vec4 layer_bright[4];
flat out vec4 layer_mean[4];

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
    for (int k = 0; k < 4; k++)
        layer_dark[k] = layer_bright[k] = layer_mean[k] = vec4(0.0);
    for (int i = 0; i < MOST; i++) {
        if (i >= layer_count) break;
        if (layer_mode[i] != LUMEN_REVEAL) continue;
        vec4 m = measured(i);
        layer_dark[i / 4][i % 4] = m.x;
        layer_bright[i / 4][i % 4] = m.y;
        layer_mean[i / 4][i % 4] = m.z;
    }
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
