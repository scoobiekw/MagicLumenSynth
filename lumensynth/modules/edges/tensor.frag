// Edges' edge flow (scoobiekw/MagicLumenSynth#292), for Flow DoG and Paint: the structure tensor of
// the input's luma, smoothed, in three runs (pass_index):
//   0  (E, F, G) = (gx^2, gx gy, gy^2), the gradient by Sobel's 3x3 taps 1 px apart (a step of 1
//      in luma reads 1), of the input (not the painted picture: Paint itself is steered by it)
//   1  that blurred across by a Gaussian of sigma TENSOR_SIGMA px
//   2  and down
// so neighbouring pixels agree on which way an edge runs (Kyprianidis, Kang and Döllner's).
layout(location = 0) out vec4 tensor;

const float TENSOR_SIGMA = 2.0;

float input_luma(vec2 q)
{
    return luma(input_at(q));
}

void main()
{
    vec2 p = gl_FragCoord.xy;
    if (pass_index == 0) {
        float a = input_luma(p + vec2(-1, 1)), b = input_luma(p + vec2(0, 1)), c = input_luma(p + vec2(1, 1));
        float d = input_luma(p + vec2(-1, 0)), f = input_luma(p + vec2(1, 0));
        float g = input_luma(p + vec2(-1, -1)), k = input_luma(p + vec2(0, -1)), m = input_luma(p + vec2(1, -1));
        vec2 grad = vec2((c + 2.0 * f + m) - (a + 2.0 * d + g), (a + 2.0 * b + c) - (g + 2.0 * k + m)) * 0.25;
        tensor = vec4(grad.x * grad.x, grad.x * grad.y, grad.y * grad.y, 1.0);
        return;
    }
    vec2 step = pass_index == 1 ? vec2(1.0, 0.0) : vec2(0.0, 1.0);
    vec3 sum = vec3(0.0);
    float weights = 0.0;
    for (int i = -6; i <= 6; i++) {
        float w = exp(-0.5 * float(i * i) / (TENSOR_SIGMA * TENSOR_SIGMA));
        sum += w * texelFetch(pass_tensor, clamp(ivec2(p + step * float(i)), ivec2(0), ivec2(resolution) - 1), 0).rgb;
        weights += w;
    }
    tensor = vec4(sum / weights, 1.0);
}
