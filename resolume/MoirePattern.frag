// Magic Moire Studio pattern generator, one layer, for Resolume (FFGL effect).
//
// The same 17 patterns as moire_studio.render_pattern(), drawn procedurally so it
// stays sharp at any composition size, over the clip's picture: the picture is the app's
// layer A and the pattern its layer B, blended by the app's modes (blendLayers). Stack two
// on one clip and you have the app's two layers. The patterns and blending live in
// shaders/MoireField.glsl, which CMake puts in front of this file; the FFGL quickstart prepends its
// header before that: #version 410 core, out vec4 fragColor, uniform vec2 resolution,
// in vec2 i_uv, uniform sampler2D inputTexture, and one uniform per parameter: Pattern,
// Spacing, Weight, Count, Spin, Angle, OffsetX, OffsetY, Color (vec3), Blend, Zoom, Curl,
// Opacity (the app's colour alpha: it scales the lines' coverage before blending).
// Rotation (radians, Angle + accumulated Spin) and Bend (the spirals' curl, -1..1, eased
// as the app's blend.bend_at does) are set by the plugin each frame.

uniform float Rotation;
uniform float Bend;

void main()
{
    // pixel coordinates: origin at the frame centre, y pointing down
    vec2 p = vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) - resolution * 0.5;
    vec2 d = p - vec2(OffsetX, OffsetY) * resolution * 0.5;   // offsets: -1..1 = edge to edge
    float c = cos(Rotation), s = sin(Rotation);
    vec2 q = vec2(c * d.x + s * d.y, -s * d.x + c * d.y);    // undo the clockwise turn
    float ref = max(resolution.x, resolution.y);
    Field f = patternField(int(Pattern + 0.5), q / Zoom, Spacing, floor(Count + 0.5), ref, Bend);
    float lines = shade(fieldSD(f, Weight, Spacing * Zoom, 0.0), 0, 0.0) * Opacity;

    vec4 clip = texture(inputTexture, i_uv);                 // straight colour and alpha
    vec4 m = blendLayers(clip.rgb, clip.a, Color, lines, int(Blend + 0.5));
    fragColor = vec4(m.a > 0.0 ? m.rgb / m.a : vec3(0.0), m.a);
}
