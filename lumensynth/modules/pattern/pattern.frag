// Pattern: one of Magic Moire Studio's patterns (shaders/MoireField.glsl, included unchanged
// in front of this file), drawn as the app draws a layer but sized relative to the canvas:
// spacing and offsets are in units of the canvas's long side, so a patch looks the same at
// any canvas size. Geometry as the app's: +x right, +y down, a positive angle turns clockwise.
//
// pattern: index into the manifest's choices, which follow MoireField.glsl's (and
// moire_studio.PATTERNS') order. spin, flow: the accumulated turn in degrees and the
// accumulated flow in cycles (rate parameters).
//
// follow_spin (#139): the host gives curl as Magic Moire Studio's bend_at, -1..1 (params.py, the
// manifest's "bend"), and the spin eased with it; here it is scaled to curl_trail turns at the
// frame's edge as a share of the spiral's own winding (blend.curl_reach, which ignores zoom).
//
// Phase: R, G the pattern's line sets in cycles, unwrapped (one cycle per line), moved on by
// the flow; G is 0 unless the pattern is a grid (the manifest's pair flag). The triangle
// grid's third set follows from the other two, so it isn't sent. B = amplitude (the
// opacity), alpha = coverage (everywhere).
//
// Coordinates in: where a Coordinates wire has coverage, the pattern is drawn at those
// coordinates instead of the canvas's (so another module can warp it); elsewhere, and from
// wires of other kinds, it uses the canvas's. Coordinates out: the coordinates it was drawn
// in, before its own offset, turn and zoom (the canvas's when nothing is plugged in).

uniform sampler2D in_coordinates;
uniform int plug_coordinates;
uniform int kind_coordinates;

uniform int pattern;
uniform float spacing;
uniform float weight;
uniform float count;        // radial, spirals, polar grid: lines round the centre (rounded)
uniform float curl;         // spirals: how the arms bend, -1..1 (the app's bend)
uniform int follow_spin;    // 1: curl is bend_at, scaled here by curl_trail
uniform float curl_trail;   // follow spin: turns the frame's edge lags behind the centre
uniform float zoom;
uniform float angle;
uniform float spin;
uniform float flow;
uniform float offset_x;
uniform float offset_y;
uniform vec3 color;         // linear
uniform float opacity;
uniform vec3 background;    // linear: behind the lines, at its own opacity
uniform float background_opacity;

layout(location = 0) out vec4 o_picture;    // linear, premultiplied
layout(location = 1) out vec4 o_phase;
layout(location = 2) out vec4 o_coordinates;  // where it was drawn: origin centre, y down, long side 1

void main()
{
    float ref = max(resolution.x, resolution.y);
    vec2 cn = (vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) - resolution * 0.5) / ref;
    if (plug_coordinates == 1 && kind_coordinates == KIND_COORDINATES) {
        vec4 given = texelFetch(in_coordinates, ivec2(gl_FragCoord.xy), 0);
        if (given.a > 0.0) cn = given.xy;
    }
    vec2 p = cn * ref;                                        // px from the centre, y down
    vec2 d = p - vec2(offset_x, offset_y) * ref;
    float a = radians(angle + spin);
    float c = cos(a), s = sin(a);
    vec2 q = vec2(c * d.x + s * d.y, -s * d.x + c * d.y);    // undo the clockwise turn
    float P = spacing * ref;
    float n = floor(count + 0.5);
    float bend = curl;
    if (follow_spin == 1 && (pattern == 5 || pattern == 6)) {     // spiral, log_spiral: curl_reach
        float edge = ref * 0.5;
        float winding = (pattern == 5 ? edge / P : log(edge + 1.0) * ref / (8.0 * P)) / max(n, 1.0);
        if (winding > 0.0) bend *= min(1.0, curl_trail / winding);
    }
    Field f = patternField(pattern, q / zoom, P, n, ref, bend);
    float cover = shade(fieldSD(f, weight, P * zoom, flow), 0, 0.0) * opacity;   // dots: edges in output px
    float behind = background_opacity * (1.0 - cover);
    o_picture = vec4(color * cover + background * behind, cover + behind);
    vec3 ph = f.ph - flow;
    o_phase = vec4(ph.x, f.sets > 1 ? ph.y : 0.0, opacity, 1.0);
    o_coordinates = vec4(cn, 0.0, 1.0);
}
