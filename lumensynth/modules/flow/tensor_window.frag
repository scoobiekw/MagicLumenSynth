// Flow's slopes summed over the window (FlowWindow.glsl).
layout(location = 0) out vec4 summed;

void main()
{
    summed = window_sum(pass_tensor, pass_tensor_window);
}
