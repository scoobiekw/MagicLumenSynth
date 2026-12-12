// A test module with a one-frame history of its own output: each frame it draws its last
// frame plus `add`, so it counts frames; `count` is how many frames its history holds.
uniform float add;

layout(location = 0) out vec4 out_;
layout(location = 1) out vec4 count;

void main()
{
    out_ = history_last(1.0) + vec4(add);
    count = vec4(float(history_last_count));
}
