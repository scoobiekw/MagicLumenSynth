// Combine: the picture its output wire carries, for Viewers and thumbnails. The host's combine
// service (services.py, combine.py) tiles the wired Mappings' full-size outputs into
// combine_output at the Combine's own size (width x height, the splitter's input); this pass fits
// that into the canvas (the whole of it shown, centred, transparent black around it). What the
// Combine sends, and shows in its projector window, is the full-size output, not this wire.
uniform sampler2D combine_output;     // linear, premultiplied, width x height, highlights done
uniform vec2 combine_size;

layout(location = 0) out vec4 picture;

void main()
{
    float s = min(resolution.x / combine_size.x, resolution.y / combine_size.y);
    vec2 shown = combine_size * s;
    vec2 at = (gl_FragCoord.xy - 0.5 * (resolution - shown)) / shown;
    if (any(lessThan(at, vec2(0.0))) || any(greaterThan(at, vec2(1.0)))) {
        picture = vec4(0.0);
        return;
    }
    picture = texture(combine_output, at);
}
