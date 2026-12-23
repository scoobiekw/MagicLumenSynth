// Edges' Flow DoG, first half (scoobiekw/MagicLumenSynth#292; Kang, Lee and Chui's coherent line
// drawing): at each pixel, the DoG across the edge flow only, along the gradient (pass_tensor): the
// luma (of the painted picture with Paint) blurred along that line by sigma r minus by sigma e, as
// edges.frag's DoG but in one dimension (sigma e = width / 4, sigma r = 1.6 sigma e, with
// smoothing). Signed: positive on the dark side. edges.frag then smooths it along the flow.
layout(location = 0) out vec4 across;

void main()
{
    vec2 p = gl_FragCoord.xy;
    vec2 gradient, tangent;
    float anisotropy;
    paint_flow(pass_tensor, p / resolution, gradient, tangent, anisotropy);
    float blur = smoothing * smoothing;
    float sigma_e = sqrt(pow(max(0.25 * width, 0.35), 2.0) + blur), sigma_r = sqrt(pow(1.6 * max(0.25 * width, 0.35), 2.0) + blur);
    int reach = int(ceil(2.5 * sigma_r));
    float e = 0.0, r = 0.0, we = 0.0, wr = 0.0;
    for (int i = -reach; i <= reach; i++) {
        float t = float(i);
        float l = luma(source_at(p + gradient * t));
        float ge = exp(-0.5 * t * t / (sigma_e * sigma_e)), gr = exp(-0.5 * t * t / (sigma_r * sigma_r));
        e += ge * l;
        r += gr * l;
        we += ge;
        wr += gr;
    }
    across = vec4(r / wr - e / we, 0.0, 0.0, 1.0);
}
