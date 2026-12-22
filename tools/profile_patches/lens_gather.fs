/*{
  "DESCRIPTION": "A throwaway Lens gather for timing (scoobiekw/MagicLumenSynth#11), not the Lens module (#761). One pass: Rays rays on a golden-angle spiral over the lens opening, each moved by the Seidel transverse ray aberration (the gradient of the wavefront: Focus, Spherical, Coma, Astigmatism, Field curvature, Distortion), each with its own wavelength. Colours: by default a cheap per-ray weight standing in for colours the CPU builds once per ray from Interference's spectral table (what the module would pass as a uniform array); Per-pixel colour 1 works each one out in every pixel with the Wyman-Sloan-Shirley fit to CIE 1931, to show what that costs. Each control is the smear at the frame's corner, as a share of the frame's height. Spin turns the spiral by a random angle (noise rather than rings); 0 reads the same spiral everywhere. Where the turn changes: Turn tile 0 gives each pixel its own (neighbouring pixels then read far apart, which the texture cache doesn't like); N gives each N x N tile one turn, which reads coherently; a tile bigger than the frame gives the whole frame one. Turn noise 1 draws the turns from interleaved gradient noise (blue-ish: neighbours differ more evenly) rather than a white hash. Turn per frame 1 moves every turn on by the golden ratio each frame, for a temporal blend to average. With every blur term at 0 it takes the fast path: Distortion and lateral colour only, 3 reads.",
  "CREDIT": "MagicLumenSynth",
  "CATEGORIES": ["Effect"],
  "INPUTS": [
    {"NAME": "inputImage", "TYPE": "image"},
    {"NAME": "rays", "TYPE": "float", "DEFAULT": 32, "MIN": 1, "MAX": 128, "LABEL": "Rays"},
    {"NAME": "focus", "TYPE": "float", "DEFAULT": 0.01, "MIN": 0.0, "MAX": 0.1, "LABEL": "Focus"},
    {"NAME": "spherical", "TYPE": "float", "DEFAULT": 0.005, "MIN": 0.0, "MAX": 0.1, "LABEL": "Spherical"},
    {"NAME": "coma", "TYPE": "float", "DEFAULT": 0.02, "MIN": 0.0, "MAX": 0.1, "LABEL": "Coma"},
    {"NAME": "astigmatism", "TYPE": "float", "DEFAULT": 0.01, "MIN": 0.0, "MAX": 0.1, "LABEL": "Astigmatism"},
    {"NAME": "field_curvature", "TYPE": "float", "DEFAULT": 0.01, "MIN": 0.0, "MAX": 0.1, "LABEL": "Field curvature"},
    {"NAME": "distortion", "TYPE": "float", "DEFAULT": 0.02, "MIN": -0.1, "MAX": 0.1, "LABEL": "Distortion"},
    {"NAME": "axial_colour", "TYPE": "float", "DEFAULT": 0.005, "MIN": 0.0, "MAX": 0.05, "LABEL": "Axial colour"},
    {"NAME": "lateral_colour", "TYPE": "float", "DEFAULT": 0.005, "MIN": 0.0, "MAX": 0.05, "LABEL": "Lateral colour"},
    {"NAME": "spin", "TYPE": "float", "DEFAULT": 1.0, "MIN": 0.0, "MAX": 1.0, "LABEL": "Spin"},
    {"NAME": "turn_tile", "TYPE": "float", "DEFAULT": 0.0, "MIN": 0.0, "MAX": 100000.0, "LABEL": "Turn tile"},
    {"NAME": "turn_noise", "TYPE": "float", "DEFAULT": 0.0, "MIN": 0.0, "MAX": 1.0, "LABEL": "Turn noise"},
    {"NAME": "turn_frame", "TYPE": "float", "DEFAULT": 0.0, "MIN": 0.0, "MAX": 1.0, "LABEL": "Turn per frame"},
    {"NAME": "per_pixel_colour", "TYPE": "float", "DEFAULT": 0.0, "MIN": 0.0, "MAX": 1.0, "LABEL": "Per-pixel colour"}
  ]
}*/
// Units: a displacement of 1 is the frame's height. h is the field position, 1 at the corner.

float lobe(float l, float mu, float s1, float s2)
{
    float t = (l - mu) / (l < mu ? s1 : s2);
    return exp(-0.5 * t * t);
}

vec3 spectral_rgb(float l)          // linear sRGB of one nm of an equal-energy spectrum (Wyman, Sloan, Shirley 2013)
{
    float x = 1.056 * lobe(l, 599.8, 37.9, 31.0) + 0.362 * lobe(l, 442.0, 16.0, 26.7) - 0.065 * lobe(l, 501.1, 20.4, 26.2);
    float y = 0.821 * lobe(l, 568.8, 46.9, 40.5) + 0.286 * lobe(l, 530.9, 16.3, 31.1);
    float z = 1.217 * lobe(l, 437.0, 11.8, 36.0) + 0.681 * lobe(l, 459.0, 26.0, 13.8);
    return max(vec3(3.2406 * x - 1.5372 * y - 0.4986 * z,
                    -0.9689 * x + 1.8758 * y + 0.0415 * z,
                    0.0557 * x - 0.2040 * y + 1.0570 * z), 0.0);
}

vec3 tabled_rgb(float l)            // as cheap as reading a per-ray colour the CPU built: a tent per primary
{
    return clamp(1.0 - abs((l - vec3(610.0, 550.0, 465.0)) / vec3(60.0, 50.0, 45.0)), 0.0, 1.0);
}

vec3 linear(vec3 c)                 // the input arrives as sRGB values: average light, not values
{
    return c * c;
}

float hash(vec2 p)
{
    vec3 q = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}

float ign(vec2 p)                   // interleaved gradient noise (Jimenez 2014): blue-ish
{
    return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715))));
}

void main()
{
    float aspect = RENDERSIZE.x / RENDERSIZE.y;
    vec2 p = (isf_FragNormCoord - 0.5) * vec2(aspect, 1.0);    // frame heights from the centre
    float corner = length(vec2(aspect, 1.0) * 0.5);
    vec2 hv = p / corner;
    float H = length(hv);
    vec2 dir = H > 1e-6 ? hv / H : vec2(1.0, 0.0);
    mat2 toFrame = mat2(dir.x, dir.y, -dir.y, dir.x);           // the meridional frame (u along h) to the frame's
    vec2 scale = vec2(1.0 / aspect, 1.0);                       // frame heights to texture coordinates

    vec2 chief = isf_FragNormCoord + toFrame * vec2(distortion * H * H * H, 0.0) * scale;

    float blur = focus + spherical + coma + astigmatism + field_curvature + axial_colour;
    if (blur <= 0.0) {
        // The fast path: Distortion and lateral colour only, a read per primary.
        vec2 lat = toFrame * vec2(lateral_colour * H, 0.0) * scale;
        float r = texture(inputImage, clamp(chief + lat, 0.0, 1.0)).r;
        vec4 g = texture(inputImage, clamp(chief, 0.0, 1.0));
        float b = texture(inputImage, clamp(chief - lat, 0.0, 1.0)).b;
        gl_FragColor = vec4(r, g.g, b, g.a);
        return;
    }

    // Seidel coefficients from each smear at the corner (rho = 1, H = 1).
    float a0 = 0.5 * focus;
    float a2 = 0.5 * field_curvature;
    float b = 0.25 * spherical;
    float c = coma / 3.0;
    float d = 0.5 * astigmatism;

    int n = int(rays);
    vec2 cell = turn_tile >= 1.0 ? floor(gl_FragCoord.xy / turn_tile) : floor(gl_FragCoord.xy);
    float pick = turn_noise > 0.5 ? ign(cell) : hash(cell);
    if (turn_frame > 0.5)
        pick = fract(pick + 0.6180340 * float(FRAMEINDEX));
    float turned = 6.2831853 * spin * pick;                     // a turn of the spiral per cell: noise, not rings
    vec2 turn = vec2(cos(turned + 1.1999816), sin(turned + 1.1999816));    // the first ray's angle (golden angle x 0.5)
    const vec2 golden = vec2(-0.7373688, 0.6754903);           // cos, sin of the golden angle: each ray turns by it
    bool spectral = per_pixel_colour > 0.5;
    vec3 sum = vec3(0.0);
    vec3 weight = vec3(0.0);
    float alpha = 0.0;
    for (int i = 0; i < n; i++) {
        float fi = float(i) + 0.5;
        float r = sqrt(fi / float(n));
        float u = r * turn.x, v = r * turn.y;
        turn = vec2(turn.x * golden.x - turn.y * golden.y, turn.x * golden.y + turn.y * golden.x);
        float rho2 = r * r;
        float lambda = 400.0 + 300.0 * fract(fi * 0.6180340 + 0.5);
        float dl = (lambda - 550.0) / 150.0;
        float a = a0 + a2 * H * H + 0.5 * axial_colour * dl;
        // The gradient of W = a rho^2 + b rho^4 + c H rho^2 u + d H^2 u^2 over the pupil (u, v).
        vec2 grad = vec2(2.0 * a * u + 4.0 * b * rho2 * u + c * H * (rho2 + 2.0 * u * u) + 2.0 * d * H * H * u,
                         2.0 * a * v + 4.0 * b * rho2 * v + c * H * 2.0 * u * v);
        grad.x += lateral_colour * dl * H;
        vec2 at = clamp(chief + toFrame * grad * scale, 0.0, 1.0);
        vec4 s = texture(inputImage, at);
        vec3 w = spectral ? spectral_rgb(lambda) : tabled_rgb(lambda);
        sum += linear(s.rgb) * w;
        weight += w;
        alpha += s.a;
    }
    gl_FragColor = vec4(sqrt(sum / max(weight, vec3(1e-6))), alpha / float(n));
}
