// Test grid: test patterns to set projectors up with, at the canvas's size, to wire into Mappings
// like any other picture, so one pattern runs across the whole blend.
//
// The grid: a flat background, nothing else varying it, so an uneven blend shows as a band; true
// squares, `squares` of them down the canvas's height, with heavier lines through the center;
// circles a canvas height across, one in the middle and more side by side out to both edges, cut
// off where the canvas ends; and a border at the canvas's edge. Everything is measured in canvas
// px, so squares and circles are true at any canvas shape.
//
// The others: eight color bars at full strength; a gray ramp in eleven steps, rising across the top
// half and falling across the bottom (a stepped X on a waveform monitor), even in the signal that is
// sent; full red, green and blue; and a checkerboard with lines and a name on every square, for LED
// walls. The checkerboard alone is measured in canvas px, as a wall's panels are: its tiles, lines
// and names are the same size whatever the canvas's height.
uniform int pattern;            // 0 grid, 1 color bars, 2 gray ramp, 3 red, 4 green, 5 blue, 6 checkerboard
uniform vec3 background;        // the grid's, linear
uniform vec3 line_color;        // linear
uniform vec3 checker_1;         // the checkerboard's two, linear
uniform vec3 checker_2;
uniform int labels;             // the checkerboard squares' names: 0 "A1", 1 "1.1", 2 none
uniform float tile_width;       // whole canvas px: one tile of the checkerboard
uniform float tile_height;
uniform float squares;          // whole: how many grid squares go down the height
uniform float line_width;       // px: on a 1080-line canvas for the grid, as they are for the checkerboard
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
    float v = floor(11.0 * gl_FragCoord.x / resolution.x) / 10.0;          // 0, 10 .. 100 %
    bool top = gl_FragCoord.y > 0.5 * resolution.y;                         // y goes up
    return vec3(linear_light(top ? v : 1.0 - v));
}

// A 5 x 7 font: 0 .. 9, A .. Z and a full stop. A glyph is five columns of seven bits, the lowest
// the top; the first four are packed in x.
const ivec2 GLYPHS[37] = ivec2[37](
    ivec2(0x8B268BE, 0x3E), ivec2(0x81FE100, 0x00), ivec2(0x93264F2, 0x46), ivec2(0x9B260A1, 0x33),
    ivec2(0xFE48A18, 0x10), ivec2(0x8B162A7, 0x39), ivec2(0x932653C, 0x31), ivec2(0x12450C1, 0x07),
    ivec2(0x93264B6, 0x36), ivec2(0x53264C6, 0x1E), ivec2(0x244497C, 0x7C), ivec2(0x93264FF, 0x36),
    ivec2(0x83060BE, 0x22), ivec2(0x83060FF, 0x3E), ivec2(0x93264FF, 0x41), ivec2(0x12244FF, 0x01),
    ivec2(0xA3060BE, 0x73), ivec2(0x102047F, 0x7F), ivec2(0x83FE080, 0x00), ivec2(0x7F06020, 0x01),
    ivec2(0x445047F, 0x41), ivec2(0x810207F, 0x40), ivec2(0x047017F, 0x7F), ivec2(0x202027F, 0x7F),
    ivec2(0x83060BE, 0x3E), ivec2(0x12244FF, 0x06), ivec2(0x43460BE, 0x5E), ivec2(0x52644FF, 0x46),
    ivec2(0x93264A6, 0x32), ivec2(0x03FC083, 0x03), ivec2(0x810203F, 0x3F), ivec2(0x410101F, 0x1F),
    ivec2(0x80E203F, 0x3F), ivec2(0x2820A63, 0x63), ivec2(0x09E0203, 0x03), ivec2(0x9B26CE1, 0x43),
    ivec2(0x0183000, 0x00));

// Whether font pixel (`col` 0..4, `row` 0..6, from the top) of glyph `g` is on.
bool glyph(int g, int col, int row)
{
    int bits = col < 4 ? GLYPHS[g].x >> (7 * col) : GLYPHS[g].y;
    return ((bits >> row) & 1) == 1;
}

int digits(int n) { return n < 10 ? 1 : n < 100 ? 2 : n < 1000 ? 3 : 4; }
int letters(int n) { return n < 26 ? 1 : n < 702 ? 2 : 3; }     // of column n, from 0

// The `k`th digit of `n` from the left, of its `count`.
int digit(int n, int count, int k)
{
    for (int j = k + 1; j < count; j++) n /= 10;
    return n % 10;
}

// The `k`th letter of column `n`'s name from the left, of its `count`: A .. Z, then AA, AB ..
int letter(int n, int count, int k)
{
    for (int j = k + 1; j < count; j++) n = n / 26 - 1;
    return n % 26;
}

// Whether the pixel `px` (from the top left) is on the name of the tile at column and row `i`.
bool label(vec2 px, ivec2 i, ivec2 tile)
{
    bool a1 = labels == 0;
    ivec2 size = ivec2(resolution), tiles = (size + tile - 1) / tile;          // the cut off ones too
    int longest = a1 ? letters(tiles.x - 1) + digits(tiles.y) : digits(tiles.x) + 1 + digits(tiles.y);
    int across = 6 * longest - 1;                                              // font px

    // in from the left and the bottom a tenth of the tile: less, down to 4 px, where the longest name
    // needs the room. A font px is 4 canvas px, so a name is 28 tall; less where it still doesn't
    // fit, and there are no names where even 1 doesn't. One size for all
    int pad = int(floor(0.1 * float(min(tile.x, tile.y)) + 0.5));
    pad = min(pad, max((tile.x - 4 * across) / 2, 4));
    int s = min(4, min((tile.x - 2 * pad) / across, (tile.y - 2 * pad) / 7));
    if (tile.x < 2 * pad || tile.y < 2 * pad || s < 1) return false;

    int head = a1 ? letters(i.x) : digits(i.x + 1);             // the column's part of the name
    int dot = a1 ? 0 : 1;
    int count = head + dot + digits(i.y + 1);
    ivec2 box = s * ivec2(6 * count - 1, 7);
    ivec2 start = i * tile + ivec2(pad, tile.y - pad - box.y);
    if (any(greaterThan(start + box, size))) return false;      // half a name would read as another
    ivec2 at = ivec2(px) - start;
    if (any(lessThan(at, ivec2(0))) || any(greaterThanEqual(at, box))) return false;
    ivec2 u = at / s;                                           // font px
    int k = u.x / 6, col = u.x % 6;
    if (col == 5) return false;                                 // between two glyphs
    int g;
    if (k < head) g = a1 ? 10 + letter(i.x, head, k) : digit(i.x + 1, head, k);
    else if (k < head + dot) g = 36;
    else g = digit(i.y + 1, count - head - dot, k - head - dot);
    return glyph(g, col, u.y);
}

// Tiles counted from the top left corner, as an LED wall's panels are, with a line on every tile's
// edge and round the canvas, and each tile's name in its bottom left. All whole canvas px: no pixel
// is in between, and a wall shows each one as it is.
vec3 checkerboard()
{
    vec2 p = vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y);           // px from the top left
    ivec2 px = ivec2(p), tile = ivec2(tile_width, tile_height);
    ivec2 i = px / tile;
    vec3 c = (i.x + i.y) % 2 == 0 ? checker_1 : checker_2;

    // the line, `n` whole px of it, round the first pixel of the nearest tile
    int n = int(floor(line_width + 0.5));
    ivec2 offset = px - (px + tile / 2) / tile * tile + n / 2;
    bool on = (offset.x >= 0 && offset.x < n) || (offset.y >= 0 && offset.y < n);
    // the right and bottom edges, as wide as the top and left ones
    bool edge = any(greaterThanEqual(px, ivec2(resolution) - (n + 1) / 2));
    c = mix(c, line_color, on || edge ? lines : 0.0);
    return labels != 2 && label(p, i, tile) ? line_color : c;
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
    else if (pattern == 6) c = checkerboard();
    else c = vec3(pattern == 3, pattern == 4, pattern == 5);
    picture = vec4(c, 1.0);
}
