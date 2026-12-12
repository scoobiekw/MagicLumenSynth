// A test module with a history of its input, as long as `length`: `late` is its input `age`
// frames ago, `count` how many frames the history holds, `moved` the last frame read one
// pixel to the left of here.
uniform float age;

layout(location = 0) out vec4 late;
layout(location = 1) out vec4 count;
layout(location = 2) out vec4 moved;

void main()
{
    late = history_past(age);
    count = vec4(float(history_past_count));
    moved = history_past(1.0, gl_FragCoord.xy - vec2(1.0, 0.0));
}
