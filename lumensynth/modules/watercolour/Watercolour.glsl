// Watercolour (scoobiekw/MagicLumenSynth#875): its picture as a watercolour, in the two steps of
// Bousseau, Kaplan, Thollot and Sillion, "Interactive watercolor rendering with temporal coherence
// and abstraction" (NPAR 2006): the picture is abstracted into washes of even colour, then filtered
// with watercolour's effects, each a change of pigment density (watercolour.frag has those).
// Passes, the washes at half the canvas's size (they are soft, and cost a quarter there):
//   small        the picture shrunk to half size: each texel the mean of the four it covers
//   wash         Wash: Quick    quick.frag: a blur that snaps to the colours nearest it (the
//                               manifest's "when" picks the pass: no shader reads the choice)
//                Wash: Painted  painted.frag: shaders/LumenPaint.glsl's anisotropic Kuwahara
//                               filter, which Edges' Paint shares, steered by the edge flow that
//                               structure.frag, across.frag and tensor.frag find (they run only
//                               while Painted is chosen; three targets, not one drawn three times,
//                               so no pass reads its own target and the module may hold)
//   watercolour.frag   the wash read back at full size, with the effects
// Brush, the wash's size, is in frame heights, so the picture looks the same at any canvas size.
// This file is in every pass, so it names no target (a pass that names its own never holds).
uniform sampler2D in_picture;
uniform int plug_picture;
uniform int kind_picture;
uniform float brush, wobble, rim, granulation, pooling, drift, grain, dry_brush, paper;

vec2 wash_size() { return ceil(resolution / 2.0); }        // the washes' targets: half the canvas, rounded up
float brush_px() { return 0.5 * brush * resolution.y; }    // Brush in the washes' px
