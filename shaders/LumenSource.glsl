// MagicLumenSynth's source modules (Texture In, NDI In, Camera In): the picture a host receiver
// gives (lumensynth/receives.py), placed on the canvas and turned into a Picture (linear light,
// premultiplied). The receiver's colour is sRGB 8-bit with straight alpha.
//
// Set by the host's source service (lumensynth/services.py):
uniform sampler2D source_frame;     // the latest frame received (1x1 black before the first)
uniform vec2 source_size;           // its width, height in px
uniform int source_live;            // 1 once a frame has come
uniform int source_top_first;       // 1 when the texture's first row is the picture's top
uniform int source_ycocg;           // 1 when its colour is scaled YCoCg (a HAP Q clip's: Media only), else 0
// The module's own:
uniform int fit;                    // fit (all of it, bars), fill (crops), stretch, native (1:1)

vec3 lumen_srgb_decode(vec3 c)
{
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
}

// HAP Q's texel, (Co, Cg, scale, Y), to RGB
vec3 lumen_source_rgb(vec4 s)
{
    vec2 c = (s.rg - 128.0 / 255.0) / (s.b * 255.0 / 8.0 + 1.0);
    return clamp(vec3(s.a + c.x - c.y, s.a + c.y, s.a - c.x - c.y), 0.0, 1.0);
}

// The picture at uv, sRGB with straight alpha. HAP Q's texels become RGB before they are blended, not after:
// each 4 x 4 block has a scale of its own, so a blend of two blocks' texels is no colour of either.
vec4 lumen_source_at(vec2 uv)
{
    if (source_ycocg == 0)
        return texture(source_frame, uv);
    vec2 at = uv * source_size - 0.5, n = floor(at) + 0.5, f = at - floor(at);
    vec3 a = lumen_source_rgb(texture(source_frame, n / source_size));
    vec3 b = lumen_source_rgb(texture(source_frame, (n + vec2(1.0, 0.0)) / source_size));
    vec3 c = lumen_source_rgb(texture(source_frame, (n + vec2(0.0, 1.0)) / source_size));
    vec3 d = lumen_source_rgb(texture(source_frame, (n + 1.0) / source_size));
    return vec4(mix(mix(a, b, f.x), mix(c, d, f.x), f.y), 1.0);
}

vec4 lumen_source(bool use_alpha)
{
    if (source_live == 0)
        return vec4(0.0);
    vec2 p = vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) / resolution;  // 0..1 from the top-left
    float canvas = resolution.x / resolution.y, picture = source_size.x / source_size.y;
    vec2 extent = vec2(1.0);                                    // the picture's size on the canvas, 0..1
    if (fit == 0)
        extent = picture > canvas ? vec2(1.0, canvas / picture) : vec2(picture / canvas, 1.0);
    else if (fit == 1)
        extent = picture > canvas ? vec2(picture / canvas, 1.0) : vec2(1.0, canvas / picture);
    else if (fit == 3)
        extent = source_size / resolution;
    vec2 uv = (p - 0.5) / extent + 0.5;                         // 0..1 across the picture, from its top-left
    if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0))))
        return vec4(0.0);
    if (source_top_first == 0)
        uv.y = 1.0 - uv.y;
    vec4 s = lumen_source_at(uv);
    float a = use_alpha ? s.a : 1.0;
    return vec4(lumen_srgb_decode(s.rgb) * a, a);
}
