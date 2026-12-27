// Countdown: a countdown to a time, then an end message, as text over a transparent canvas
// (lumensynth/countdown.py; scoobiekw/MagicLumenSynth#571). The host draws the text's coverage
// only when it changes; this places, colors and pulses it every frame, fills its letters with the
// Picture wired in, and brings the message in: grown about the middle of its box, and flipped
// about that box's upright middle line, seen in perspective. Places are canvas px from the
// top-left, +y down. Picture unplugged, the letters show Color.
//
// A message standing (text_grow 1, text_turn (1, 0)) samples the text at level 0, the same
// whatever its entrance was. On its way in it samples with gradients worked out here, so the
// mipmaps keep the letters' edges clean as the flip squeezes them.
uniform sampler2D text_frame;   // coverage, R8, first row the top
uniform int text_live;
uniform vec2 text_tex_size;     // texture px
uniform vec2 text_box;          // the text's box, canvas px: widest advance x lines' height
uniform float text_pad;         // the texture's margin round the box, canvas px
uniform float text_oversample;  // texture px per canvas px
uniform float text_scale;       // 1, more during a pulse
uniform float text_flash;       // 0, more during a pulse
uniform int text_message;       // 1 while it shows the message, 0 the numbers
uniform float text_grow;        // the entrance's size, 1 standing
uniform vec2 text_turn;         // the entrance's flip: cos, sin of its angle, (1, 0) standing
uniform float text_camera;      // how far the camera is from the standing text, canvas px

uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;

uniform int align;              // left, center, right
uniform vec3 color;             // linear
uniform float opacity;
uniform float offset_x;         // -1 left .. 1 right
uniform float offset_y;         // -1 bottom .. 1 top
uniform int fill_message;
uniform int fill_numbers;

layout(location = 0) out vec4 picture;      // linear, premultiplied

vec4 tap(ivec2 i, ivec2 size)               // one texel of the Picture, clamped at the edges
{
    return lumen_picture(texelFetch(in_picture, clamp(i, ivec2(0), size - 1), 0), kind_picture);
}

// The Picture at `d` from the middle of the text's box (canvas px, +y down): fitted to cover the
// box, its middle on the box's, cropped and never stretched.
vec4 filled(vec2 d)
{
    ivec2 size = textureSize(in_picture, 0);
    float zoom = max(text_box.x / float(size.x), text_box.y / float(size.y));   // canvas px per Picture px
    vec2 t = 0.5 * vec2(size) + vec2(d.x, -d.y) / zoom - 0.5;                   // GL's y runs up
    ivec2 i = ivec2(floor(t));
    vec2 f = t - floor(t);
    return mix(mix(tap(i, size), tap(i + ivec2(1, 0), size), f.x),
               mix(tap(i + ivec2(0, 1), size), tap(i + ivec2(1, 1), size), f.x), f.y);
}

void main()
{
    picture = vec4(0.0);
    if (text_live == 0)
        return;
    vec2 q = vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y);          // canvas px from the top-left
    vec2 anchor = vec2(0.5 + 0.5 * offset_x, 0.5 - 0.5 * offset_y) * resolution;
    vec2 origin = anchor - vec2(0.5 * float(align) * text_box.x, 0.5 * text_box.y);   // the box's top-left
    vec2 middle = origin + 0.5 * text_box;
    bool standing = text_grow == 1.0 && text_turn == vec2(1.0, 0.0);
    vec2 p;                                             // the place on the standing text this pixel shows
    vec2 across = vec2(0.0), down = vec2(0.0);          // how far p moves a pixel to the right, and down
    if (standing) {
        p = anchor + (q - anchor) / max(text_scale, 1e-3);               // a pulse grows about its anchor
    } else {
        // the line of sight through this pixel meets the flipped text's plane at p
        float grow = max(text_grow, 1e-3);
        vec2 s = (q - middle) / grow;
        float c = text_turn.x, n = text_turn.y;
        float d = text_camera * c - s.x * n;
        if (c * d <= 0.0)                               // edge on, or past where the plane runs out of sight
            return;
        float k = text_camera / d;
        p = middle + vec2(s.x, s.y * c) * k;
        across = vec2(text_camera * c, s.y * c * n) * (k / d / grow);
        down = vec2(0.0, c * k / grow);
    }
    vec2 uv = (p - origin + text_pad) * text_oversample / text_tex_size;
    if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0))))
        return;
    // texture px per canvas px; a text drawn larger than it shows counts as 1, as standing does (level 0)
    float detail = min(text_oversample, 1.0);
    float covered = standing ? textureLod(text_frame, uv, 0.0).r
                             : textureGrad(text_frame, uv, detail * across / text_tex_size,
                                           detail * down / text_tex_size).r;
    float a = covered * opacity;
    if (a <= 0.0)
        return;
    vec3 fill = color;
    if (plug_picture == 1 && (text_message == 1 ? fill_message : fill_numbers) == 1) {
        vec4 v = filled(p - middle);
        fill = v.rgb + color * (1.0 - v.a);             // the Picture laid over Color
    }
    vec3 c = mix(fill, vec3(1.0), 0.5 * text_flash) * (1.0 + text_flash);
    picture = vec4(c * a, a);
}
