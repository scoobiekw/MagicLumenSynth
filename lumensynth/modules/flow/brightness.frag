// Flow's brightness, at a quarter of the canvas's size, in runs (pass_index) into one target:
//   0     each small texel the mean of the 4 x 4 canvas px it covers, of the picture's brightness
//         (Rec.709 luma of its sRGB-encoded light over black, so dark and light parts weigh alike)
//   1 ..  blurred, each run by a binomial 5 x 5 (sigma 1 small texel; 3 x 3 bilinear reads)
// The blur is what lets a slope say where the picture went: a slope is only good for about as far
// as it is wide. NaN and Inf read as black, so a bad frame can't stick in the eased sums.
// Unplugged, black.
layout(location = 0) out vec4 small;

float brightness(vec4 v)
{
    vec3 c = lumen_picture(v, kind_picture).rgb;
    if (any(isnan(c)) || any(isinf(c)) || any(notEqual(c, c))) return 0.0;     // c != c: NaN where isnan is folded away
    return dot(lumen_encode_srgb(c), vec3(0.2126, 0.7152, 0.0722));
}

void main()
{
    if (plug_picture == 0) { small = vec4(0.0, 0.0, 0.0, 1.0); return; }
    if (pass_index == 0) {
        ivec2 corner = 4 * ivec2(gl_FragCoord.xy), last = ivec2(resolution) - 1;
        float sum = 0.0;
        for (int j = 0; j < 4; j++)
            for (int i = 0; i < 4; i++)
                sum += brightness(texelFetch(in_picture, min(corner + ivec2(i, j), last), 0));
        small = vec4(sum / 16.0, 0.0, 0.0, 1.0);
        return;
    }
    // 1 4 6 4 1 each way as three reads: the middle texel (6), and the two each side (4 + 1) in one
    // read 1.2 texels out
    vec2 size = small_size();
    float sum = 0.0;
    for (int j = -1; j <= 1; j++)
        for (int i = -1; i <= 1; i++) {
            float w = (i == 0 ? 6.0 : 5.0) * (j == 0 ? 6.0 : 5.0);
            sum += w * texture(pass_brightness, (gl_FragCoord.xy + 1.2 * vec2(i, j)) / size).r;
        }
    small = vec4(sum / 256.0, 0.0, 0.0, 1.0);
}
