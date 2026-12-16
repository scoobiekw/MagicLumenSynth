// Drop shadow (scoobiekw/MagicLumenSynth#572): a shadow cast from the picture's alpha, in a colour
// at an opacity, fallen `distance` frame heights towards `angle` (0 right; positive turns
// clockwise, 90 down, as every renderer here: CODING_STANDARDS.md), its shape grown by Spread and
// softened by Blur (DropShadow.glsl has the passes), with the picture drawn over it, premultiplied
// (or, with shadow only, the shadow alone). The shadow is read between texels (bilinear), so a
// moving angle glides. Any kind reads as its picture.
layout(location = 0) out vec4 picture;

float bilinear_r(sampler2D t, vec2 q)   // a target's first channel at q (px), filtered by the GPU;
{                                       // fading to 0 over the half texel outside the frame
    vec2 inside = clamp(min(q, resolution - q) + 0.5, 0.0, 1.0);
    return texture(t, q / resolution).r * inside.x * inside.y;
}

float bilinear_alpha(vec2 q)            // the picture's alpha at q (px), 0 outside the frame
{
    vec2 s = q - 0.5, f = fract(s);
    ivec2 i = ivec2(floor(s));
    return mix(mix(input_alpha(i), input_alpha(i + ivec2(1, 0)), f.x),
               mix(input_alpha(i + ivec2(0, 1)), input_alpha(i + ivec2(1, 1)), f.x), f.y);
}

float shadow_at(vec2 q)                 // the shadow at q, moved by the offset's whole px: grown, blurred
{
    if (blur > 0.0) {
        float sigma = blur_sigma(), sum = 0.0, total = 0.0;
        int n = blur_reach();
        for (int k = -n; k <= n; k++) {
            float w = gauss(float(k), sigma);
            sum += w * bilinear_r(pass_blur_x, q + vec2(0.0, float(k)));
            total += w;
        }
        return sum / total;
    }
    if (spread > 0.0) return bilinear_r(pass_spread_y, q);
    return bilinear_alpha(q - vec2(whole_shift()));     // the passes' targets are moved already
}

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    vec2 rest = shadow_offset() - vec2(whole_shift());     // what the passes haven't moved
    float s = clamp(opacity, 0.0, 1.0) * shadow_at(gl_FragCoord.xy - rest);
    vec4 shadow = vec4(color * s, s);
    if (shadow_only == 1) { picture = shadow; return; }
    vec4 front = lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture);
    picture = front + shadow * (1.0 - clamp(front.a, 0.0, 1.0));
}
