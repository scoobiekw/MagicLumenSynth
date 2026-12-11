// DMX In (#122; docs/modulation-sources.md, "DMX in"): a console's pixel-mapped effect as a
// Picture. The dmx_in service binds the watched universes as one R8 texture, 512 wide and a row
// each, and says which row holds this map's universe and each one after it (dmx_row; -1: not
// watched, so black). From channel `start` of `universe`, each pixel takes 1 (grey), 3 (RGB) or
// 4 (RGBW: white added to each) channels, filling `columns` x `rows` left to right from the top
// row ("snake": every other row right to left). A pixel that wouldn't fit before channel 512 starts
// the next universe at channel 1, as consoles' pixel mappers do. Levels are display values
// (sRGB), decoded to linear light. Each map pixel is a sharp block, or with `smoothing` the blocks
// blend between their centres.
uniform sampler2D dmx_rows;
uniform int dmx_row[32];                // SPAN (services.DmxInService.SPAN)

uniform int channels;                   // mono, rgb, rgbw
uniform float start, columns, rows;
uniform int order;                      // rows, snake
uniform int smoothing;                 // not "smooth": a GLSL keyword

layout(location = 0) out vec4 picture;

const int SPAN = 32;
const int WIDTH[3] = int[3](1, 3, 4);

float level(int universe, int channel)      // universe: from the map's own; channel from 0
{
    if (universe < 0 || universe >= SPAN || dmx_row[universe] < 0)
        return 0.0;
    return texelFetch(dmx_rows, ivec2(channel, dmx_row[universe]), 0).r;
}

vec3 pixel(ivec2 cell)                      // a map pixel's colour as displayed
{
    int cols = int(columns);
    int x = (order == 1 && cell.y % 2 == 1) ? cols - 1 - cell.x : cell.x;
    int i = cell.y * cols + x;
    int width = WIDTH[channels];
    int first = int(start) - 1;
    int in_first = (512 - first) / width;   // pixels in the map's own universe
    int universe = 0, channel;
    if (i < in_first) {
        channel = first + i * width;
    } else {
        int per = 512 / width, j = i - in_first;
        universe = 1 + j / per;
        channel = (j % per) * width;
    }
    if (width == 1)
        return vec3(level(universe, channel));
    vec3 c = vec3(level(universe, channel), level(universe, channel + 1), level(universe, channel + 2));
    if (width == 4)
        c += level(universe, channel + 3);
    return min(c, 1.0);
}

vec3 decode(vec3 c)                         // sRGB -> linear
{
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
}

void main()
{
    vec2 grid = vec2(columns, rows);
    vec2 at = vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) / resolution * grid;   // top row first
    vec3 c;
    if (smoothing == 0) {
        c = pixel(ivec2(min(floor(at), grid - 1.0)));
    } else {                                // between the four nearest centres, clamped to the edge
        vec2 p = clamp(at - 0.5, vec2(0.0), grid - 1.0);
        ivec2 a = ivec2(floor(p)), b = min(a + 1, ivec2(grid) - 1);
        vec2 f = p - vec2(a);
        c = mix(mix(pixel(a), pixel(ivec2(b.x, a.y)), f.x), mix(pixel(ivec2(a.x, b.y)), pixel(b), f.x), f.y);
    }
    picture = vec4(decode(c), 1.0);
}
