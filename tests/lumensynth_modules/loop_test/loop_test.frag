// A test module with a one-frame history of its second output, `loop`, which nothing need read:
// each frame `loop` is its last plus `add` (it counts frames); the main output is a fixed 0.5.
uniform float add;

layout(location = 0) out vec4 out_;
layout(location = 1) out vec4 loop;

void main()
{
    out_ = vec4(0.5);
    loop = history_kept(1.0) + vec4(add);
}
