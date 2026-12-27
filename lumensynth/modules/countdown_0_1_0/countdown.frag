// Countdown 0.1.0, kept unchanged so patches pinned to it render as they were made; new patches use
// the newest version, in modules/countdown (0.2.0 gave the message several lines and an entrance,
// added Test entrance and the Picture that fills the letters).
//
// Countdown: a countdown to a time, then an end message, as text over a transparent canvas
// (lumensynth/countdown.py; scoobiekw/MagicLumenSynth#571). The host draws the text's coverage
// only when it changes; this places, colours and pulses it every frame.
uniform sampler2D text_frame;   // coverage, R8, first row the top
uniform int text_live;
uniform vec2 text_tex_size;     // texture px
uniform vec2 text_box;          // the text's box, canvas px: advance width x line height
uniform float text_pad;         // the texture's margin round the box, canvas px
uniform float text_oversample;  // texture px per canvas px
uniform float text_scale;       // 1, more during a pulse
uniform float text_flash;       // 0, more during a pulse

uniform int align;              // left, center, right
uniform vec3 color;             // linear
uniform float opacity;
uniform float offset_x;         // -1 left .. 1 right
uniform float offset_y;         // -1 bottom .. 1 top

layout(location = 0) out vec4 picture;      // linear, premultiplied

void main()
{
    picture = vec4(0.0);
    if (text_live == 0)
        return;
    vec2 q = vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y);          // canvas px from the top-left
    vec2 anchor = vec2(0.5 + 0.5 * offset_x, 0.5 - 0.5 * offset_y) * resolution;
    vec2 origin = anchor - vec2(0.5 * float(align) * text_box.x, 0.5 * text_box.y);   // the box's top-left
    vec2 p = anchor + (q - anchor) / max(text_scale, 1e-3);               // grows about its anchor
    vec2 uv = (p - origin + text_pad) * text_oversample / text_tex_size;
    if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0))))
        return;
    float a = texture(text_frame, uv).r * opacity;
    vec3 c = mix(color, vec3(1.0), 0.5 * text_flash) * (1.0 + text_flash);
    picture = vec4(c * a, a);
}
