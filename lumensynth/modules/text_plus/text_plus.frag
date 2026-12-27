// TextPlus: lines of marked-up text over a transparent canvas (lumensynth/text_plus.py). The host
// draws the block only when it changes; this places and fades it every frame.
uniform sampler2D text_frame;   // sRGB, premultiplied, first row the top
uniform int text_live;
uniform vec2 text_tex_size;     // px, drawn 1:1 with the canvas
uniform vec2 text_box;          // the block's box, canvas px
uniform float text_pad;         // the texture's margin round the box, px

uniform int align;              // left, center, right
uniform float opacity;
uniform float offset_x;         // -1 left .. 1 right
uniform float offset_y;         // -1 bottom .. 1 top

layout(location = 0) out vec4 picture;      // linear, premultiplied

vec3 decode(vec3 c)             // sRGB's transfer, undone
{
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
}

void main()
{
    picture = vec4(0.0);
    if (text_live == 0)
        return;
    vec2 q = vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y);          // canvas px from the top-left
    vec2 anchor = vec2(0.5 + 0.5 * offset_x, 0.5 - 0.5 * offset_y) * resolution;
    vec2 origin = floor(anchor - vec2(0.5 * float(align) * text_box.x, 0.5 * text_box.y) + 0.5);  // whole px: sharp
    vec2 uv = (q - origin + text_pad) / text_tex_size;
    if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0))))
        return;
    vec4 s = texture(text_frame, uv);
    if (s.a <= 0.0)
        return;
    float a = s.a * opacity;
    picture = vec4(decode(min(s.rgb / s.a, 1.0)) * a, a);
}
