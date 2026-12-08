// Pattern: one of Magic Moire Studio's patterns (shaders/MoireField.glsl, included unchanged
// in front of this file), drawn as the app draws a layer but sized relative to the canvas:
// spacing and offsets are in units of the canvas's long side, so a patch looks the same at
// any canvas size. Geometry as the app's: +x right, +y down, a positive angle turns clockwise.
//
// pattern: index into the manifest's choices, which follow MoireField.glsl's (and
// moire_studio.PATTERNS') order. spin: the accumulated turn in degrees (a rate parameter).

uniform int pattern;
uniform float spacing;
uniform float weight;
uniform float count;        // radial, spirals, polar grid: lines round the centre (rounded)
uniform float curl;         // spirals: how the arms bend, -1..1 (the app's bend)
uniform float zoom;
uniform float angle;
uniform float spin;
uniform float offset_x;
uniform float offset_y;
uniform vec3 color;         // linear
uniform float opacity;

layout(location = 0) out vec4 o_picture;    // linear, premultiplied

void main()
{
    float ref = max(resolution.x, resolution.y);
    vec2 p = vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) - resolution * 0.5;   // px, y down
    vec2 d = p - vec2(offset_x, offset_y) * ref;
    float a = radians(angle + spin);
    float c = cos(a), s = sin(a);
    vec2 q = vec2(c * d.x + s * d.y, -s * d.x + c * d.y);    // undo the clockwise turn
    float P = spacing * ref;
    Field f = patternField(pattern, q / zoom, P, floor(count + 0.5), ref, curl);
    float cover = shade(fieldSD(f, weight, P * zoom, 0.0), 0, 0.0) * opacity;   // dots: edges in output px
    o_picture = vec4(color * cover, cover);
}
