// Mixer: Pictures A and B blended by one of blend.py's modes (mode: index into blend.MODES,
// which the manifest's choices follow), with MoireField.glsl's blendLayers(), included unchanged
// in front of this file, so the Mixer agrees with Magic Moire Studio and the plugins. A is the
// backdrop and B is drawn on top. A Picture is linear and premultiplied: its straight colour is
// the layer colour and its alpha the coverage, which the side's crossfade level scales (as a
// layer colour's alpha does in blend.py).
//
// The crossfade levels follow Resolume's curve: each side's level is min(1, 2 x its share), so 0
// is A alone, 1 is B alone and the middle shows both at full (intersect, which keeps only where
// both are, shows nothing at either end). An unplugged input is transparent black. Auto (a
// Trigger) is the host's: it moves the crossfade over beats (the manifest's "fade").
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
    float level_a = min(1.0, 2.0 * (1.0 - crossfade));
    float level_b = min(1.0, 2.0 * crossfade);
    picture = blendLayers(straight(a), a.a * level_a, straight(b), b.a * level_b, mode);
}
