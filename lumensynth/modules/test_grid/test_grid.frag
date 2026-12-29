// Test grid: test patterns to set projectors up with, at the canvas's size, to wire into Mappings
// like any other picture, so one pattern runs across the whole blend.
//
// The grid: a flat background, nothing else varying it, so an uneven blend shows as a band; true
// squares, `squares` of them down the canvas's height, with heavier lines through the center;
// circles a canvas height across, one in the middle and more side by side out to both edges, cut
// off where the canvas ends; and a border at the canvas's edge. Everything is measured in canvas
// px, so squares and circles are true at any canvas shape.
//
// The others: eight color bars at full strength; a gray ramp, smooth on top and in eleven steps
// below, even in the signal the projector is sent; and full red, green and blue.
uniform int pattern;            // 0 grid, 1 color bars, 2 gray ramp, 3 red, 4 green, 5 blue
uniform vec3 background;        // the grid's, linear
uniform vec3 line_color;        // linear
uniform float squares;          // whole: how many grid squares go down the height
uniform float line_width;       // px on a 1080-line canvas
uniform int circles;            // 1: draw them
uniform float lines;            // how strongly the lines, circles and border show, 0..1

layout(location = 0) out vec4 picture;      // linear, premultiplied, opaque

// How much of the pixel a line `width` px wide covers, its middle `d` px from the pixel's center.
float covered(float d, float width)
{
    return clamp(0.5 + 0.5 * width - d, 0.0, 1.0);
}

// A signal value 0..1 (sRGB) as linear light.
float linear_light(float v)
{
    return v <= 0.04045 ? v / 12.92 : pow((v + 0.055) / 1.055, 2.4);
}

// White, yellow, cyan, green, magenta, red, blue, black, left to right.
vec3 color_bars()
{
    int i = int(8.0 * gl_FragCoord.x / resolution.x);
    return vec3((i / 2) % 2 == 0, i < 4, i % 2 == 0);
}

vec3 gray_ramp()
{
    vec2 p = gl_FragCoord.xy;
    float v = p.y > 0.5 * resolution.y                        // y goes up: the top half
        ? (p.x - 0.5) / (resolution.x - 1.0)                    // smooth: first column black, last white
        : floor(11.0 * p.x / resolution.x) / 10.0;              // 0, 10 .. 100 %
    return vec3(linear_light(v));
}

vec3 grid()
{
    vec2 p = gl_FragCoord.xy;                   // px; the grid is the same upside down
    vec2 from_center = p - 0.5 * resolution;
    float width = max(line_width * resolution.y / 1080.0, 1.0);

    // the lines, every `cell` from the center both ways
    float cell = resolution.y / squares;
    vec2 to_line = abs(mod(from_center + 0.5 * cell, cell) - 0.5 * cell);
    float a = covered(min(to_line.x, to_line.y), width);

    // the two center lines, and the border, wholly inside the canvas
    a = max(a, covered(min(abs(from_center.x), abs(from_center.y)), 2.0 * width));
    vec2 to_edge = min(p, resolution - p);
    a = max(a, clamp(0.5 + 4.0 * width - min(to_edge.x, to_edge.y), 0.0, 1.0));

    // the circles: their centers a height apart along the middle, the line's outer side a half
    // height from each, so the top and bottom of every one are on the canvas
    if (circles == 1) {
        vec2 nearest = vec2(from_center.x - resolution.y * floor(from_center.x / resolution.y + 0.5),
                            from_center.y);
        a = max(a, covered(abs(length(nearest) - 0.5 * (resolution.y - width)), width));
    }
    return mix(background, line_color, a * lines);
}

void main()
{
    vec3 c;
    if (pattern == 0) c = grid();
    else if (pattern == 1) c = color_bars();
    else if (pattern == 2) c = gray_ramp();
    else c = vec3(pattern == 3, pattern == 4, pattern == 5);
    picture = vec4(c, 1.0);
}
