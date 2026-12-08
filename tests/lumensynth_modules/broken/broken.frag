// A test module whose shader doesn't compile: the host passes its main input through.
layout(location = 0) out vec4 picture;
layout(location = 1) out vec4 extra;

void main()
{
    picture = vec4(no_such_variable);
    extra = vec4(1.0);
}
