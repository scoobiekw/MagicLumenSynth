// The line found.frag found at p, for the passes that draw it (edges.frag, glow_lines.frag) or seed
// the Outline from it (outline.frag), so all have exactly the same lines; and its colour.
// EdgesCommon.glsl comes first.
void found_line(vec2 p, out float line, out vec2 gradient, out float response)
{
    vec4 f = texelFetch(pass_found, ivec2(p), 0);
    gradient = f.xy;
    response = f.z;
    line = f.w;
}

// -- colour -------------------------------------------------------------------------------------

vec3 linear_srgb(vec3 lab)          // OKLab (Björn Ottosson's) to linear sRGB
{
    vec3 lms = mat3(1.0, 1.0, 1.0,
                    0.3963377774, -0.1055613458, -0.0894841775,
                    0.2158037573, -0.0638541728, -1.2914855480) * lab;
    return mat3(4.0767416621, -1.2684380046, -0.0041960863,
                -3.3077115913, 2.6097574011, -0.7034186147,
                0.2309699292, -0.3413193965, 1.7076147010) * (lms * lms * lms);
}

float colour_reach()                // px to the light side of a line, where Input's colour is read
{
    if (from_wire()) return 1.0;
    if (operator == 1 || operator == 2) return 3.2 * max(0.25 * width, 0.35) + smoothing;
    if (operator == 3) return 1.5 + max(smoothing, 1.0);
    return max(0.5 * width, 0.5) + 0.5 + smoothing;
}

vec3 line_colour(vec2 p, vec2 gradient)
{
    if (colour_mode == 1) {         // the picture's own colour, a little way to the light side
        vec2 n = length(gradient) > 1e-6 ? normalize(gradient) : vec2(0.0);
        vec4 v = source_at(p + n * colour_reach());
        vec3 c = v.a > 1e-6 ? v.rgb / v.a : vec3(0.0);
        return mix(c, c / max(max(c.r, max(c.g, c.b)), 1e-3), vivid);
    }
    if (colour_mode == 2) {         // a hue from which way the edge faces, turned by the rotation
        float h = (length(gradient) > 1e-6 ? atan(gradient.y, gradient.x) : 0.0) + radians(rotation);   // atan(0, 0) is undefined
        return clamp(linear_srgb(vec3(DIRECTION_L, DIRECTION_C * cos(h), DIRECTION_C * sin(h))), 0.0, 1.0);
    }
    return color;
}
