// Blur's own pass (Blur.glsl): the blurred half- or quarter-size picture read back at full size,
// and under SHARP_UNDER px of sigma crossfaded with the picture itself.
layout(location = 0) out vec4 picture;

void main()
{
    if (plug_picture == 0) { picture = vec4(0.0); return; }
    picture = quartered() ? texture(pass_quarter_blurred, gl_FragCoord.xy / (4.0 * quarter_size()))
                          : texture(pass_blurred, gl_FragCoord.xy / (2.0 * half_size()));
    float s = sigma_px();
    if (s < SHARP_UNDER) {
        vec4 sharp = lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture);
        picture = mix(sharp, picture, smoothstep(0.0, SHARP_UNDER, s));
    }
}
