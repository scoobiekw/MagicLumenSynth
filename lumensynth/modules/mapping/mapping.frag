// Mapping: the picture its output wire carries, for Viewers and thumbnails. The host's mapping
// service (services.py) draws the surfaces at the Mapping's own size (width x height, the
// projector's) into mapping_output; this pass fits that into the canvas (the whole of it shown,
// centred, transparent black around it), with highlights as Video Out treats them. What the
// Mapping sends is the full-size output, not this wire, and so is what an Output (Video Out, NDI
// Out, Full Screen) wired straight from it sends (services.py, SendService).
uniform sampler2D mapping_output;     // linear, premultiplied, width x height
uniform vec2 mapping_size;
uniform int highlights;

layout(location = 0) out vec4 picture;

const float KNEE = 0.5;

void main()
{
    float s = min(resolution.x / mapping_size.x, resolution.y / mapping_size.y);
    vec2 shown = mapping_size * s;
    vec2 at = (gl_FragCoord.xy - 0.5 * (resolution - shown)) / shown;
    if (any(lessThan(at, vec2(0.0))) || any(greaterThan(at, vec2(1.0)))) {
        picture = vec4(0.0);
        return;
    }
    vec4 v = texture(mapping_output, at);
    float a = clamp(v.a, 0.0, 1.0);
    vec3 c = a > 0.0 ? max(v.rgb / a, 0.0) : vec3(0.0);
    if (highlights == 1) {
        vec3 e = max(c - KNEE, 0.0);
        c = mix(c, KNEE + (1.0 - KNEE) * e / (e + 1.0 - KNEE), step(KNEE, c));
    }
    picture = vec4(min(c, 1.0) * a, a);
}
