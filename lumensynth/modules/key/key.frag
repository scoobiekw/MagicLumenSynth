// Key (#219): keys its picture, making a matte (white = kept) and the picture with the keyed-out
// area transparent. Its service (key_host.py) draws the matte before this pass, in the
// definitions the Key shares with the Tracker (shaders/LumenKey.glsl), on the picture over
// black, sRGB-encoded: the key, then clip black and white, then grow or choke, then blur. This
// pass inverts it (invert) and draws the two outputs:
//   picture  what `view` shows: the result (the picture, its key colour's spill taken out with
//            a chroma key, times the matte: linear, premultiplied), the matte (opaque grey), or
//            the result over a checkerboard (opaque)
//   matte    the picture's alpha after keying: the matte times the input's own alpha, as an
//            opaque grey (as a scalar, its luminance); Mix blends only the picture, so the matte
//            is the whole key whatever Mix is
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;
uniform int invert;
uniform int view;                   // 0 result, 1 matte, 2 checkerboard
uniform float spill;
uniform sampler2D key_matte;        // the service's matte, before invert
uniform vec3 key_rgb;               // the key colour in use, sRGB-encoded
uniform int key_despills;           // 1 for a chroma key

layout(location = 0) out vec4 picture;
layout(location = 1) out vec4 matte;

const float CHECKS = 16.0;          // the checkerboard's squares down the canvas
const vec3 LIGHT = vec3(0.6), DARK = vec3(0.3);     // its greys, linear

vec3 decode_srgb(vec3 c)
{
    c = clamp(c, 0.0, 1.0);
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
}

void main()
{
    ivec2 here = ivec2(gl_FragCoord.xy);
    vec4 v = plug_picture == 1 ? lumen_picture(texelFetch(in_picture, here, 0), kind_picture) : vec4(0.0);
    float m = texelFetch(key_matte, here, 0).r;
    if (invert == 1) m = 1.0 - m;
    m = clamp(m, 0.0, 1.0);
    vec3 rgb = v.rgb;
    if (key_despills == 1 && spill > 0.0)
        rgb = decode_srgb(lumen_key_despill(lumen_encode_srgb(rgb), key_rgb, spill));
    vec4 keyed = vec4(rgb, v.a) * m;
    matte = vec4(vec3(keyed.a), 1.0);
    if (view == 1) {
        picture = matte;
    } else if (view == 2) {
        ivec2 square = ivec2(floor(gl_FragCoord.xy * CHECKS / resolution.y));
        vec3 board = (square.x + square.y) % 2 == 0 ? LIGHT : DARK;
        picture = vec4(keyed.rgb + board * (1.0 - keyed.a), 1.0);
    } else {
        picture = keyed;
    }
}
