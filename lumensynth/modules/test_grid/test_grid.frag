// Test grid: a picture to set projectors up with, at the canvas's size, to wire into Mappings like
// any other. A flat ground, nothing else varying it, so an uneven blend shows as a band; a grid of
// true squares, `squares` of them down the height, symmetric about the canvas's center, with heavier
// lines through the center; a line on the canvas's edge; one large circle in the middle, and three
// rows of circles an eighth of the height across, touching, at a quarter, half and three quarters
// of the way down, so that any stretch of a row a quarter of the height wide has a whole one to
// judge geometry by, for projectors side by side or stacked up to three high. Everything is
// measured in canvas px, so squares and circles are true at any canvas shape.
uniform vec3 color;             // the ground, linear
uniform vec3 line_color;        // linear
uniform float squares;
uniform float line_width;       // px on a 1080-line canvas
uniform float lines;            // how strongly the lines and circles show, 0..1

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

    // the grid: lines every `cell` from the center, or from half a cell off it for an odd count,
    // so the top and bottom edges are lines
    float cell = resolution.y / squares;
    float offset = 0.5 * mod(squares, 2.0) * cell;
    vec2 to_line = abs(mod(from_center - offset + 0.5 * cell, cell) - 0.5 * cell);
    float a = covered(min(to_line.x, to_line.y), width);

    // the two center lines, and the edge's line, wholly inside it
    a = max(a, covered(min(abs(from_center.x), abs(from_center.y)), 2.0 * width));
    vec2 to_edge = min(p, resolution - p);
    a = max(a, clamp(0.5 + width - min(to_edge.x, to_edge.y), 0.0, 1.0));

    // the circles
    float side = min(resolution.x, resolution.y);
    a = max(a, covered(abs(length(from_center) - 0.4375 * side), width));
    float across = side / 8.0;
    float apart = 0.25 * resolution.y;          // between the rows
    float row = clamp(floor(from_center.y / apart + 0.5), -1.0, 1.0);
    vec2 nearest = vec2(from_center.x - across * floor(from_center.x / across + 0.5), from_center.y - row * apart);
    a = max(a, covered(abs(length(nearest) - 0.5 * across), width));

    picture = vec4(mix(color, line_color, a * lines), 1.0);
}
