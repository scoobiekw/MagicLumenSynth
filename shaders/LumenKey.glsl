// LumenKey.glsl: the key definitions the Tracker (tracker.frag, which keys to measure) and the
// Key (key.frag and its service, key_host.py, which key to make a matte) share, so the same
// settings key the same pixels in both. Each reads a colour c as sRGB-encoded values 0..1 (what a
// camera's 8-bit frame holds: lumen_encode_srgb of the picture over black), as tracking.py does.
//
//   luminance      Rec.709's weights on the encoded values (tracking.luminance)
//   over, under    a level against a threshold, as a ramp `soft` wide centred on it (0 on one
//                  side, 1 on the other, 0.5 at the threshold); with soft 0 the hard key: 1
//                  exactly where level > at (over) or level < at (under), as the Tracker keys
//   band           a luma key: keep the levels between low and high (inside, each edge with its
//                  own softness), or those under low and over high (outside). Low = threshold
//                  and high = 1 with no softness is the Tracker's brightness key (outside: its
//                  invert)
//   hue            the Tracker's colour key: the hue within tolerance of hue round the HSV circle,
//                  for a pixel with at least LUMEN_KEY_MIN_CHROMA of colour (tracking.colour_key)
//   plate_level    the Tracker's clean-plate level: the luminance's difference from the plate's,
//                  brighter (or with darker, darker), 0..1
//   cbcr, rgb      Rec.709 Y'CbCr: the chroma plane a chroma key measures in, and back
//   chroma_distance  how far c is from the key colour in that plane: a colour and a darker or
//                  lighter one of the same chroma are as near as each other
//   despill        spill suppression: the share `amount` of c's chroma toward the key colour's
//                  taken out, its luminance kept, so a green fringe turns grey
const vec3 LUMEN_KEY_REC709 = vec3(0.2126, 0.7152, 0.0722);
const float LUMEN_KEY_MIN_CHROMA = 0.15;    // tracking.MIN_CHROMA
const float LUMEN_KEY_CB = 1.8556;          // Rec.709: Cb = (B - Y) / 1.8556
const float LUMEN_KEY_CR = 1.5748;          //          Cr = (R - Y) / 1.5748

float lumen_key_luminance(vec3 c)
{
    return dot(c, LUMEN_KEY_REC709);
}

float lumen_key_over(float level, float at, float soft)
{
    if (soft <= 0.0) return level > at ? 1.0 : 0.0;
    return clamp((level - at) / soft + 0.5, 0.0, 1.0);
}

float lumen_key_under(float level, float at, float soft)
{
    if (soft <= 0.0) return level < at ? 1.0 : 0.0;
    return clamp((at - level) / soft + 0.5, 0.0, 1.0);
}

float lumen_key_band(float y, float low, float high, float low_soft, float high_soft, bool outside)
{
    if (outside) return max(lumen_key_under(y, low, low_soft), lumen_key_over(y, high, high_soft));
    return lumen_key_over(y, low, low_soft) * (1.0 - lumen_key_over(y, high, high_soft));
}

bool lumen_key_hue(vec3 c, float hue, float tolerance)
{
    float mx = max(c.r, max(c.g, c.b)), chroma = mx - min(c.r, min(c.g, c.b));
    if (chroma < LUMEN_KEY_MIN_CHROMA) return false;
    float h = mx == c.r ? mod((c.g - c.b) / chroma, 6.0)
            : mx == c.g ? (c.b - c.r) / chroma + 2.0 : (c.r - c.g) / chroma + 4.0;
    float d = abs(h / 6.0 - fract(hue));
    return min(d, 1.0 - d) <= tolerance;
}

float lumen_key_plate_level(vec3 c, vec3 plate, bool darker)
{
    float y = lumen_key_luminance(c), was = lumen_key_luminance(plate);
    return clamp(darker ? was - y : y - was, 0.0, 1.0);
}

vec2 lumen_key_cbcr(vec3 c)
{
    float y = lumen_key_luminance(c);
    return vec2((c.b - y) / LUMEN_KEY_CB, (c.r - y) / LUMEN_KEY_CR);
}

vec3 lumen_key_rgb(float y, vec2 cbcr)
{
    float r = y + LUMEN_KEY_CR * cbcr.y, b = y + LUMEN_KEY_CB * cbcr.x;
    return vec3(r, (y - LUMEN_KEY_REC709.r * r - LUMEN_KEY_REC709.b * b) / LUMEN_KEY_REC709.g, b);
}

float lumen_key_chroma_distance(vec3 c, vec3 key)
{
    return length(lumen_key_cbcr(c) - lumen_key_cbcr(key));
}

vec3 lumen_key_despill(vec3 c, vec3 key, float amount)
{
    vec2 k = lumen_key_cbcr(key);
    float n = length(k);
    if (n <= 0.0 || amount <= 0.0) return c;
    k /= n;
    vec2 cc = lumen_key_cbcr(c);
    float toward = max(dot(cc, k), 0.0);
    return lumen_key_rgb(lumen_key_luminance(c), cc - amount * toward * k);
}
