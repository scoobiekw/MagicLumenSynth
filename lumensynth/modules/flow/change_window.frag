// Flow's changes summed over the window (FlowWindow.glsl).
layout(location = 0) out vec4 summed;

void main()
{
    summed = window_sum(pass_change, pass_change_window);
}
