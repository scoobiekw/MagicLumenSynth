// Luma key: makes the dark (black), the bright (white) or both of its picture transparent (each a
// toggle; with neither, nothing is keyed), with two levels, for a source laid over others (the performance instrument's A1/A2/B1/B2). The
// Key module's luma key keeps a band with a softness at each edge; this is the simple case of it,
// in the same definitions (shaders/LumenKey.glsl): brightness is Rec.709's luminance of the
// picture over black, sRGB-encoded, as the Key and the Tracker read it.
//   black   keyed out wholly at or under threshold, kept wholly from threshold + softness,
//           partly between (linearly); softness 0 keys exactly what is at or under threshold
//   white   the same from white down: keyed out wholly at or over 1 - threshold, kept wholly
//           from 1 - threshold - softness. It reads the pixel's own colour, not over black, so the
//           edge of a white picture that was cropped, turned or scaled, where white covers part of
//           a pixel, is keyed out with the rest of the white and leaves no grey line (#984)
//   both on each: the less kept of the two
// Its outputs:
//   picture  the picture times the matte (linear, premultiplied): keyed out is transparent
//   matte    the picture's alpha after keying (the matte times the input's own alpha), as an
//            opaque grey; Mix blends only the picture, so the matte is the whole key whatever
//            Mix is
// Any kind reads as its picture.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;
uniform int black, white;           // which are keyed out (toggles: 1 on)
uniform float threshold, softness;

layout(location = 0) out vec4 picture;
layout(location = 1) out vec4 matte;

float kept_over(float y, float at)  // 0 at or under at, 1 from at + softness
{
    if (softness <= 0.0) return y > at ? 1.0 : 0.0;
    return clamp((y - at) / softness, 0.0, 1.0);
}

void main()
{
    ivec2 here = ivec2(gl_FragCoord.xy);
    vec4 v = plug_picture == 1 ? lumen_picture(texelFetch(in_picture, here, 0), kind_picture) : vec4(0.0);
    float m = 1.0;
    if (black == 1) m = min(m, kept_over(lumen_key_luminance(lumen_encode_srgb(v.rgb)), threshold));
    if (white == 1) {
        vec3 own = v.a > 0.0 ? v.rgb / v.a : v.rgb;
        m = min(m, kept_over(1.0 - lumen_key_luminance(lumen_encode_srgb(own)), threshold));
    }
    picture = v * m;
    matte = vec4(vec3(picture.a), 1.0);
}
