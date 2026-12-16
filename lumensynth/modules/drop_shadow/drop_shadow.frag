// Drop shadow (scoobiekw/MagicLumenSynth#572): a shadow cast from the picture's alpha, in a colour
// at an opacity, fallen `distance` frame heights towards `angle` (0 right; positive turns
// clockwise, 90 down, as every renderer here: CODING_STANDARDS.md), its shape grown by Spread and
// softened by Blur (DropShadow.glsl has the passes), with the picture drawn over it, premultiplied
// (or, with shadow only, the shadow alone). The passes' targets are moved by the offset's whole
// pixels already; this pass moves the rest, between texels (bilinear), so a turning angle glides.
// Any kind reads as its picture.
layout(location = 0) out vec4 picture;

float bilinear_alpha(vec2 q)            // the picture's alpha at q (px)
{
    vec2 s = q - 0.5, f = fract(s);
    ivec2 i = ivec2(floor(s));
    return mix(mix(input_alpha(i), input_alpha(i + ivec2(1, 0)), f.x),
               mix(input_alpha(i + ivec2(0, 1)), input_alpha(i + ivec2(1, 1)), f.x), f.y);
}

float shadow_at(vec2 rest)              // the shadow here, the passes' targets moved by `rest` more
{
    vec2 q = gl_FragCoord.xy - rest;
    if (blur > 0.0) return linear_gauss(pass_blur_x, q, vec2(0.0, 1.0), blur_sigma(), blur_reach()).r;
    if (spread > 0.0) return texture(pass_spread_y, q / resolution).r;
    return bilinear_alpha(q - vec2(whole_shift()));     // no passes ran: the input, moved all the way
}

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    vec2 rest = shadow_offset() - vec2(whole_shift());     // what the passes haven't moved
    float s = clamp(opacity, 0.0, 1.0) * shadow_at(rest);
    vec4 shadow = vec4(color * s, s);
    if (shadow_only == 1) { picture = shadow; return; }
    vec4 front = lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture);
    picture = front + shadow * (1.0 - clamp(front.a, 0.0, 1.0));
}
