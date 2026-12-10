// Full Screen: the picture this Output shows over the whole of a display, as a Picture (linear,
// premultiplied). The host's full screen service (services.py) encodes it as sRGB RGBA8 and its
// window shows it (screens.py), placed by `scaling`. As Video Out's shader, highlights and all.
//
// Values above 1.0 clip (highlights = clip) or roll off softly towards 1.0 above a knee
// (roll_off): y = k + (1 - k) e / (e + 1 - k), e = x - k, k = 0.5, which leaves the straight line
// at the knee with the same slope. Applied to the straight colour, per channel.
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;
uniform int highlights;

layout(location = 0) out vec4 picture;

const float KNEE = 0.5;

void main()
{
    vec4 v = plug_picture == 1
        ? lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture) : vec4(0.0);
    float a = clamp(v.a, 0.0, 1.0);
    vec3 c = a > 0.0 ? max(v.rgb / a, 0.0) : vec3(0.0);
    if (highlights == 1) {
        vec3 e = max(c - KNEE, 0.0);
        c = mix(c, KNEE + (1.0 - KNEE) * e / (e + 1.0 - KNEE), step(KNEE, c));
    }
    picture = vec4(min(c, 1.0) * a, a);
}
