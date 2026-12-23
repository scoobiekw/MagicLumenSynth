// Flow (scoobiekw/MagicLumenSynth#874): where its picture is moving, at each pixel, as wires.
//   picture  what View shows: the input as it is (any kind as its picture), or the flow as colour,
//            its hue the direction (right red, down yellow-green, left cyan, up violet) and its
//            brightness the speed
//   x, y     the motion as signed grey pictures (opaque): +x right, +y down, in frame heights a
//            second times Gain
//   speed    how fast, as a grey picture from 0: their length
//   flow     x and y as one coordinates wire, its coverage 1
// The passes before this one measure the motion (FlowCommon.glsl) and keep it at an eighth of
// the canvas's size, in small texels a second; this one reads it between those texels, turns it
// into frame heights a second with +y down, lets through only what is faster than Floor (all of
// it from twice Floor up, so camera noise reads 0 and real motion its own speed) and multiplies
// by Gain.
// It measures brightness, so a light that changes reads as motion along the slopes, and motion
// faster than a few small texels a frame (on a 1080p canvas about 1% of the frame's height a
// frame; twice that at Half size) reads slower than it is, or as nothing. The few small texels
// at the frame's edge take their reading from those further in. Run a second time in one frame
// (the host's first read of an output nothing read before), it measures a still picture for that
// run.
// Unplugged, every output is transparent black.
layout(location = 0) out vec4 picture;
layout(location = 1) out vec4 x;
layout(location = 2) out vec4 y;
layout(location = 3) out vec4 speed;
layout(location = 4) out vec4 flow;

vec3 hue_colour(float turns)        // full colour round the wheel: 0 red, 1/3 green, 2/3 blue
{
    return clamp(abs(mod(turns * 6.0 + vec3(0.0, 4.0, 2.0), 6.0) - 3.0) - 1.0, 0.0, 1.0);
}

void main()
{
    if (plug_picture == 0) {
        picture = x = y = speed = flow = vec4(0.0);
        return;
    }
    vec2 at = gl_FragCoord.xy / resolution;
    vec2 v = texture(pass_motion, at).rg;
    v *= resolution / small_size() / resolution.y;      // small texels to frame heights
    v.y = -v.y;                                         // GL's y runs up
    float fast = length(v);
    v *= gain * (noise_floor > 0.0 ? smoothstep(noise_floor, 2.0 * noise_floor, fast) : 1.0);
    fast = length(v);

    x = vec4(vec3(v.x), 1.0);
    y = vec4(vec3(v.y), 1.0);
    speed = vec4(vec3(fast), 1.0);
    flow = vec4(v, 0.0, 1.0);
    if (view == 1)
        picture = vec4(fast > 0.0 ? hue_colour(atan(v.y, v.x) / 6.28318530718) * fast : vec3(0.0), 1.0);
    else
        picture = lumen_picture(texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0), kind_picture);
}
