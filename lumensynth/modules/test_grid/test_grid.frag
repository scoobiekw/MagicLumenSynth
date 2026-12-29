// Test grid: a picture to set projectors up with, at the canvas's size, to wire into Mappings like
// any other. A flat ground, nothing else varying it, so an uneven blend shows as a band; a grid of
// true squares a sixteenth (or a thirty-second) of the canvas's height, with heavier lines through
// the center; circles a canvas height across, one in the middle and more side by side out to both
// edges, cut off where the canvas ends; and a border at the canvas's edge. Everything is measured
// in canvas px, so squares and circles are true at any canvas shape.
uniform vec3 color;             // the ground, linear
uniform vec3 line_color;        // linear
uniform int square_size;        // 0: a sixteenth of the height; 1: a thirty-second
uniform float line_width;       // px on a 1080-line canvas
uniform float lines;            // how strongly the lines, circles and border show, 0..1

layout(location = 0) out vec4 picture;      // linear, premultiplied, opaque

// How much of the pixel a line `width` px wide covers, its middle `d` px from the pixel's center.
float covered(float d, float width)
{
    return clamp(0.5 + 0.5 * width - d, 0.0, 1.0);
}

void main()
{
    vec2 p = gl_FragCoord.xy;                   // px; the picture is the same upside down
    vec2 from_center = p - 0.5 * resolution;
    float width = max(line_width * resolution.y / 1080.0, 1.0);

    // the grid: lines every `cell` from the center both ways. An even number of squares go down the
    // canvas, so its top and bottom edges are lines too
    float cell = resolution.y / (square_size == 1 ? 32.0 : 16.0);
    vec2 to_line = abs(mod(from_center + 0.5 * cell, cell) - 0.5 * cell);
    float a = covered(min(to_line.x, to_line.y), width);

    // the two center lines, and the border, wholly inside the canvas
    a = max(a, covered(min(abs(from_center.x), abs(from_center.y)), 2.0 * width));
    vec2 to_edge = min(p, resolution - p);
    a = max(a, clamp(0.5 + 4.0 * width - min(to_edge.x, to_edge.y), 0.0, 1.0));

    // the circles: their centers a height apart along the middle, the line's outer side a half
    // height from each, so the top and bottom of every one are on the canvas
    vec2 nearest = vec2(from_center.x - resolution.y * floor(from_center.x / resolution.y + 0.5), from_center.y);
    a = max(a, covered(abs(length(nearest) - 0.5 * (resolution.y - width)), width));

    picture = vec4(mix(color, line_color, a * lines), 1.0);
}
