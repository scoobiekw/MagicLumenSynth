// The Shape mask Effect: a second picture (Fill) shown inside a shape, a logo or a still with
// transparent parts, and never outside it. It does in one box what a Luma key and two Compositors
// do: the fill masked by the shape's light parts, then multiplied onto the shape.
//
//   light   how light a part of the shape is, 0 .. 1: its brightness (Rec.709's luminance of its own
//           sRGB-encoded colour) from threshold, 0, to threshold + softness, 1; softness 0 is a hard
//           edge. A soft edge of the shape has the colour of the part it ends, so it fills as that
//           part does, at its own alpha, with no dark or light rim
//   fills   where the fill goes: the light parts (0), the whole shape (1) or the dark parts (2)
//   shading of the light parts alone: the fill times their linear brightness, by this share. By
//           brightness and not by colour, so a coloured logo dims the fill and never tints it
//   rest    what isn't filled, and what shows through a fill that is itself see-through: the shape
//           as it is (0), or nothing (1)
//
// With nothing wired into Fill the shape shows as it is. Any kind reads as its picture.
uniform sampler2D in_picture, in_fill;
uniform int plug_picture, plug_fill;
uniform int kind_picture, kind_fill;
uniform int fills, rest;
uniform float shading, threshold, softness;

layout(location = 0) out vec4 picture;

void main()
{
    ivec2 here = ivec2(gl_FragCoord.xy);
    vec4 shape = plug_picture == 1 ? lumen_picture(texelFetch(in_picture, here, 0), kind_picture) : vec4(0.0);
    picture = shape;
    if (plug_fill == 0 || shape.a <= 0.0) return;

    vec3 own = shape.rgb / shape.a;
    float y = lumen_key_luminance(lumen_encode_srgb(own));
    float light = softness <= 0.0 ? (y > threshold ? 1.0 : 0.0) : clamp((y - threshold) / softness, 0.0, 1.0);
    float filled = fills == 0 ? light : fills == 1 ? 1.0 : 1.0 - light;
    float shade = fills == 0 ? mix(1.0, dot(own, LUMEN_KEY_REC709), shading) : 1.0;

    vec4 fill = lumen_picture(texelFetch(in_fill, here, 0), kind_fill) * filled;
    fill.rgb *= shade;
    vec4 under = rest == 0 ? vec4(own, 1.0) * (1.0 - fill.a) : vec4(0.0);
    picture = (fill + under) * shape.a;
}
