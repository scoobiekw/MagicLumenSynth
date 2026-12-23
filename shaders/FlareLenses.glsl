// The Flare module's ghosts: the brightest two-reflection ghosts of FLARE_LENSES published lens
// designs, to first order (Lee and Eisemann 2013), one colour each from single-layer coatings.
// Written by tools/flare_lenses.py from reference/flare_ghosts.py: change those and run it again
// (tests/test_flare_ghosts.py checks this file is current). docs/research/flare-ghosts.md says
// where each figure comes from and what it leaves out.
//
// Lengths are over the frame's half diagonal, from the frame's centre. For a light at L, ghost g
// of lens n is row r = n * FLARE_GHOSTS + g, g < FLARE_COUNT[n], brightest first:
//   FLARE_CUTS[r]    (place, size, place2, size2): the ghost is where two shapes overlap. The first
//                    is the iris's image, centre place * L, radius |size| * stop (stop 1: the
//                    design's full aperture), turned half a turn where size < 0. The second is
//                    centred place2 * L with radius |size2|: FLARE_FRINGE[r].z says which it is
//   FLARE_TINT[r]    rgb: its brightness wherever it is lit, linear Rec.709, against the light's own
//                    image as 1 over a disc of radius FLARE_LIGHT; times 1 / stop^2 stopped down.
//                    a: swell. The real ghost reaches swell times its first-order radius (the
//                    exact trace of a light on the axis), so scale both shapes by it and divide
//                    the brightness by swell^2; above 1 it is aberration's blur: fade the edge
//                    from the first-order radius out to swell times it
//   FLARE_FRINGE[r]  (place, size) of the first shape at 650 nm less those at 450 nm, for a colour
//                    fringe; z: 1 where the second shape is the image of an element's rim, a circle
//                    that stays as the iris closes, 0 where it is another image of the iris, which
//                    scales with stop and is turned where size2 < 0

// Lens 0, doublet: Two-lens landscape, f/9. US 1,643,865 (F. Weidert, C. P. Goerz; granted 1927-09-27, expired 1944), Example 3. 6 ghosts of 6.
// Lens 1, gauss: Double Gauss, f/2. US 4,123,144 (W. Mandler, G. Edwards, E. Wagner, Ernst Leitz; granted 1978-10-31, expired 1995), Example 1. 16 ghosts of 45.
// Lens 2, retrofocus: Retrofocus wide angle, f/2.5. US 2,649,022 (P. Angenieux; granted 1953-08-18, expired 1970), Table I. 16 ghosts of 55.
// Lens 3, zoom: Tele zoom at its wide end, 72 mm f/2.9. US 5,537,259 (H. Ogawa, Canon; filed 1995-04-21, granted 1996-07-16, expired 2015), First Numerical Embodiment at f = 72.10. 16 ghosts of 528.

const int FLARE_LENSES = 4;
const int FLARE_GHOSTS = 16;
const float FLARE_LIGHT = 0.0100;
const int FLARE_COUNT[4] = int[4](6, 16, 16, 16);

const vec4 FLARE_CUTS[64] = vec4[64](
    vec4(1.1051, -0.0573, 1.0043, 0.0718),     // doublet 0: surfaces 3, 2
    vec4(-5.0922, 3.8607, 0.8931, 0.9383),     // doublet 1: surfaces 4, 1
    vec4(0.2414, 0.4775, 1.6064, 2.7404),     // doublet 2: surfaces 4, 2
    vec4(0.2404, 0.4818, 1.6018, 2.7772),     // doublet 3: surfaces 4, 3
    vec4(-0.3126, 0.7129, 0.4342, 3.1604),     // doublet 4: surfaces 2, 1
    vec4(-0.3089, 0.7079, 0.4005, 3.1754),     // doublet 5: surfaces 3, 1
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(1.3483, -0.2163, 1.2682, 0.2651),     // gauss 0: surfaces 8, 6
    vec4(-1.0379, -0.1483, -1.0457, 0.1550),     // gauss 1: surfaces 6, 5
    vec4(0.9804, 0.2949, 2.1127, 0.3008),     // gauss 2: surfaces 9, 2
    vec4(0.9735, -0.7829, 0.6402, 0.7029),     // gauss 3: surfaces 5, 3
    vec4(-0.9825, -0.6410, -0.6888, 0.6136),     // gauss 4: surfaces 6, 3
    vec4(-1.3982, 0.1143, -1.3558, 0.1401),     // gauss 5: surfaces 8, 5
    vec4(-1.1601, 0.6700, -0.8626, 0.7891),     // gauss 6: surfaces 8, 3
    vec4(3.6900, -4.3661, 0.8460, 1.4164),     // gauss 7: surfaces 3, 1
    vec4(-3.2947, -1.5325, -0.5080, 1.2432),     // gauss 8: surfaces 9, 3
    vec4(-0.6303, 1.1064, -0.7098, 0.9625),     // gauss 9: surfaces 10, 5
    vec4(3.2091, 1.6907, 0.5494, 1.4832),     // gauss 10: surfaces 9, 6
    vec4(-0.2266, 1.6734, -0.5334, 1.2187),     // gauss 11: surfaces 10, 3
    vec4(-3.2066, -1.7356, -0.5576, 1.5453),     // gauss 12: surfaces 9, 5
    vec4(2.2033, 1.2282, 2.6582, 1.5052),     // gauss 13: surfaces 9, 8
    vec4(-1.4688, 1.8682, 0.4361, 1.3008),     // gauss 14: surfaces 8, 1
    vec4(-1.0752, 2.2012, 0.3867, 1.3591),     // gauss 15: surfaces 6, 1
    vec4(0.2652, -0.0316, 0.2645, 0.0343),     // retrofocus 0: surfaces 3, 1
    vec4(-0.1819, -0.0369, -0.1813, 0.0400),     // retrofocus 1: surfaces 11, 1
    vec4(1.2306, -0.1003, 1.1695, 0.0888),     // retrofocus 2: surfaces 6, 4
    vec4(-0.6844, 0.2857, -0.6540, 0.3064),     // retrofocus 3: surfaces 11, 5
    vec4(0.3082, -0.0603, 0.3066, 0.0653),     // retrofocus 4: surfaces 5, 1
    vec4(-0.2209, 0.0671, -0.2223, 0.0736),     // retrofocus 5: surfaces 7, 1
    vec4(-1.1878, 0.0689, -1.2567, 0.0693),     // retrofocus 6: surfaces 4, 2
    vec4(0.7900, -0.3364, 0.0220, -0.3421),     // retrofocus 7: surfaces 9, 1
    vec4(-0.5158, 0.2024, -0.4993, 0.2199),     // retrofocus 8: surfaces 6, 1
    vec4(-1.6007, -0.0859, -1.4833, 0.0585),     // retrofocus 9: surfaces 6, 2
    vec4(-0.4912, 0.2230, -0.4740, 0.2416),     // retrofocus 10: surfaces 4, 1
    vec4(0.2373, -0.1043, 0.2351, 0.1126),     // retrofocus 11: surfaces 8, 1
    vec4(0.6111, -0.3679, 0.5916, 0.3882),     // retrofocus 12: surfaces 8, 5
    vec4(0.3672, 0.2126, 0.3549, 0.2306),     // retrofocus 13: surfaces 2, 1
    vec4(1.0249, -0.3594, 0.9929, 0.3794),     // retrofocus 14: surfaces 5, 3
    vec4(-0.6692, -0.0731, -0.6648, 0.0792),     // retrofocus 15: surfaces 11, 3
    vec4(0.9204, -0.0310, 0.9183, -0.0311),     // zoom 0: surfaces 28, 24
    vec4(1.5155, -0.0042, 1.5155, 0.0044),     // zoom 1: surfaces 32, 13
    vec4(1.9113, -0.2948, 1.0628, 0.2970),     // zoom 2: surfaces 13, 6
    vec4(-3.0713, -0.1057, -3.0710, 0.1111),     // zoom 3: surfaces 33, 27
    vec4(-0.6001, 0.0834, -0.5999, 0.0877),     // zoom 4: surfaces 19, 5
    vec4(0.3741, -0.0305, 0.3741, 0.0321),     // zoom 5: surfaces 14, 8
    vec4(1.1342, -0.0661, 1.1344, 0.0695),     // zoom 6: surfaces 3, 2
    vec4(0.5823, 0.0343, 0.5823, 0.0361),     // zoom 7: surfaces 12, 8
    vec4(0.8093, 0.0788, 0.8091, 0.0828),     // zoom 8: surfaces 9, 7
    vec4(0.8960, 0.1376, 0.8956, 0.1446),     // zoom 9: surfaces 13, 4
    vec4(1.0944, 0.1211, 1.0940, 0.1273),     // zoom 10: surfaces 16, 10
    vec4(1.1170, -0.1049, 1.1173, 0.1103),     // zoom 11: surfaces 32, 6
    vec4(0.4688, -0.0491, 0.4688, 0.0516),     // zoom 12: surfaces 12, 5
    vec4(0.5616, 0.1296, 0.5614, 0.1362),     // zoom 13: surfaces 28, 6
    vec4(2.6443, 0.0939, 2.6440, 0.0988),     // zoom 14: surfaces 32, 4
    vec4(0.7189, -0.2139, 0.7194, 0.2250)     // zoom 15: surfaces 14, 12
);

const vec4 FLARE_TINT[64] = vec4[64](
    vec4(8.819e-05, 9.076e-05, 9.585e-05, 1.02),     // doublet 0: surfaces 3, 2
    vec4(4.119e-07, 4.239e-07, 4.477e-07, 1.13),     // doublet 1: surfaces 4, 1
    vec4(6.055e-08, 6.231e-08, 6.581e-08, 0.97),     // doublet 2: surfaces 4, 2
    vec4(5.236e-08, 5.412e-08, 5.763e-08, 0.98),     // doublet 3: surfaces 4, 3
    vec4(5.125e-08, 5.252e-08, 5.501e-08, 0.97),     // doublet 4: surfaces 2, 1
    vec4(4.510e-08, 4.641e-08, 4.901e-08, 0.99),     // doublet 5: surfaces 3, 1
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(0.0),
    vec4(1.461e-07, 1.251e-07, 7.748e-07, 1.07),     // gauss 0: surfaces 8, 6
    vec4(6.608e-07, 2.373e-07, 2.911e-07, 2.75),     // gauss 1: surfaces 6, 5
    vec4(1.305e-07, 5.192e-08, 1.006e-07, 1.32),     // gauss 2: surfaces 9, 2
    vec4(1.781e-08, 8.889e-09, 1.669e-08, 0.66),     // gauss 3: surfaces 5, 3
    vec4(2.366e-08, 1.919e-08, 8.120e-08, 0.98),     // gauss 4: surfaces 6, 3
    vec4(5.873e-07, 3.292e-07, 8.790e-07, 4.09),     // gauss 5: surfaces 8, 5
    vec4(1.263e-08, 1.281e-08, 1.310e-07, 1.04),     // gauss 6: surfaces 8, 3
    vec4(8.579e-09, 5.582e-09, 1.169e-08, 0.82),     // gauss 7: surfaces 3, 1
    vec4(5.114e-09, 3.327e-09, 6.970e-09, 0.88),     // gauss 8: surfaces 9, 3
    vec4(9.053e-09, 2.837e-09, 4.910e-09, 1.03),     // gauss 9: surfaces 10, 5
    vec4(5.401e-09, 2.462e-09, 3.433e-09, 0.89),     // gauss 10: surfaces 9, 6
    vec4(2.920e-09, 1.789e-09, 1.133e-08, 0.84),     // gauss 11: surfaces 10, 3
    vec4(5.719e-09, 1.569e-09, 8.983e-10, 0.82),     // gauss 12: surfaces 9, 5
    vec4(5.234e-09, 3.905e-09, 1.146e-08, 1.17),     // gauss 13: surfaces 9, 8
    vec4(2.262e-09, 1.688e-09, 4.953e-09, 0.84),     // gauss 14: surfaces 8, 1
    vec4(3.186e-09, 1.452e-09, 2.025e-09, 0.80),     // gauss 15: surfaces 6, 1
    vec4(6.288e-07, 4.597e-07, 1.246e-06, 0.93),     // retrofocus 0: surfaces 3, 1
    vec4(4.414e-07, 1.435e-07, 9.489e-08, 0.93),     // retrofocus 1: surfaces 11, 1
    vec4(1.347e-06, 9.375e-07, 2.444e-06, 2.23),     // retrofocus 2: surfaces 6, 4
    vec4(6.527e-08, 2.370e-08, 4.579e-08, 0.41),     // retrofocus 3: surfaces 11, 5
    vec4(3.087e-07, 1.240e-07, 2.456e-07, 1.00),     // retrofocus 4: surfaces 5, 1
    vec4(2.054e-07, 7.254e-08, 4.813e-08, 1.00),     // retrofocus 5: surfaces 7, 1
    vec4(3.589e-06, 1.428e-06, 2.596e-06, 5.12),     // retrofocus 6: surfaces 4, 2
    vec4(4.786e-08, 3.490e-08, 9.844e-08, 0.82),     // retrofocus 7: surfaces 9, 1
    vec4(5.858e-08, 4.285e-08, 1.144e-07, 0.98),     // retrofocus 8: surfaces 6, 1
    vec4(2.262e-06, 1.402e-06, 1.146e-05, 6.71),     // retrofocus 9: surfaces 6, 2
    vec4(9.016e-08, 3.088e-08, 2.063e-08, 0.97),     // retrofocus 10: surfaces 4, 1
    vec4(6.407e-08, 2.607e-08, 4.872e-08, 1.01),     // retrofocus 11: surfaces 8, 1
    vec4(2.254e-08, 8.343e-09, 4.915e-08, 0.80),     // retrofocus 12: surfaces 8, 5
    vec4(3.663e-08, 1.521e-08, 2.838e-08, 1.03),     // retrofocus 13: surfaces 2, 1
    vec4(5.150e-08, 2.911e-08, 2.661e-07, 1.62),     // retrofocus 14: surfaces 5, 3
    vec4(7.306e-07, 4.741e-07, 1.259e-06, 7.37),     // retrofocus 15: surfaces 11, 3
    vec4(1.918e-05, 3.983e-06, 1.696e-06, 0.52),     // zoom 0: surfaces 28, 24
    vec4(9.204e-05, 2.042e-05, 1.825e-04, 1.35),     // zoom 1: surfaces 32, 13
    vec4(1.114e-06, 1.003e-06, 1.446e-06, 0.30),     // zoom 2: surfaces 13, 6
    vec4(2.779e-07, 7.841e-08, 6.240e-06, 0.40),     // zoom 3: surfaces 33, 27
    vec4(2.523e-07, 3.857e-07, 2.420e-06, 0.52),     // zoom 4: surfaces 19, 5
    vec4(7.349e-07, 0.000e+00, 2.791e-06, 0.47),     // zoom 5: surfaces 14, 8
    vec4(2.367e-06, 2.274e-07, 8.453e-06, 0.96),     // zoom 6: surfaces 3, 2
    vec4(1.181e-06, 0.000e+00, 1.294e-05, 1.10),     // zoom 7: surfaces 12, 8
    vec4(2.248e-06, 4.940e-07, 4.021e-07, 0.94),     // zoom 8: surfaces 9, 7
    vec4(1.421e-06, 9.996e-07, 8.848e-07, 1.15),     // zoom 9: surfaces 13, 4
    vec4(2.694e-07, 6.474e-07, 3.400e-06, 1.17),     // zoom 10: surfaces 16, 10
    vec4(7.372e-07, 1.019e-07, 2.597e-06, 0.90),     // zoom 11: surfaces 32, 6
    vec4(5.955e-08, 4.377e-07, 5.032e-06, 1.19),     // zoom 12: surfaces 12, 5
    vec4(4.622e-07, 3.861e-07, 5.425e-07, 0.98),     // zoom 13: surfaces 28, 6
    vec4(1.015e-06, 2.201e-07, 1.983e-06, 1.14),     // zoom 14: surfaces 32, 4
    vec4(0.000e+00, 5.211e-08, 4.743e-07, 0.46)     // zoom 15: surfaces 14, 12
);

const vec3 FLARE_FRINGE[64] = vec3[64](
    vec3(-0.0024, 0.0007, 1.0),     // doublet 0: surfaces 3, 2
    vec3(-0.0679, 0.0455, 1.0),     // doublet 1: surfaces 4, 1
    vec3(0.0016, -0.0015, 1.0),     // doublet 2: surfaces 4, 2
    vec3(0.0015, -0.0015, 1.0),     // doublet 3: surfaces 4, 3
    vec3(-0.0030, 0.0007, 1.0),     // doublet 4: surfaces 2, 1
    vec3(-0.0029, 0.0007, 1.0),     // doublet 5: surfaces 3, 1
    vec3(0.0),
    vec3(0.0),
    vec3(0.0),
    vec3(0.0),
    vec3(0.0),
    vec3(0.0),
    vec3(0.0),
    vec3(0.0),
    vec3(0.0),
    vec3(0.0),
    vec3(-0.0056, -0.0119, 1.0),     // gauss 0: surfaces 8, 6
    vec3(0.0012, -0.0018, 0.0),     // gauss 1: surfaces 6, 5
    vec3(0.0416, -0.0271, 0.0),     // gauss 2: surfaces 9, 2
    vec3(0.0088, -0.0350, 1.0),     // gauss 3: surfaces 5, 3
    vec3(-0.0078, -0.0314, 1.0),     // gauss 4: surfaces 6, 3
    vec3(0.0053, 0.0115, 1.0),     // gauss 5: surfaces 8, 5
    vec3(0.0069, 0.0314, 1.0),     // gauss 6: surfaces 8, 3
    vec3(-0.3245, 0.4870, 1.0),     // gauss 7: surfaces 3, 1
    vec3(-0.0116, 0.0062, 1.0),     // gauss 8: surfaces 9, 3
    vec3(-0.0174, -0.0049, 1.0),     // gauss 9: surfaces 10, 5
    vec3(-0.0049, -0.0063, 1.0),     // gauss 10: surfaces 9, 6
    vec3(-0.0109, 0.0153, 1.0),     // gauss 11: surfaces 10, 3
    vec3(0.0044, 0.0057, 1.0),     // gauss 12: surfaces 9, 5
    vec3(-0.0068, -0.0020, 1.0),     // gauss 13: surfaces 9, 8
    vec3(0.0356, 0.0060, 1.0),     // gauss 14: surfaces 8, 1
    vec3(0.0169, -0.0108, 1.0),     // gauss 15: surfaces 6, 1
    vec3(0.0045, -0.0024, 1.0),     // retrofocus 0: surfaces 3, 1
    vec3(-0.0006, -0.0018, 1.0),     // retrofocus 1: surfaces 11, 1
    vec3(-0.0179, 0.0289, 1.0),     // retrofocus 2: surfaces 6, 4
    vec3(0.0003, -0.0119, 1.0),     // retrofocus 3: surfaces 11, 5
    vec3(-0.0009, -0.0008, 1.0),     // retrofocus 4: surfaces 5, 1
    vec3(-0.0037, -0.0003, 1.0),     // retrofocus 5: surfaces 7, 1
    vec3(0.0250, 0.0291, 1.0),     // retrofocus 6: surfaces 4, 2
    vec3(0.0157, -0.0075, 0.0),     // retrofocus 7: surfaces 9, 1
    vec3(-0.0264, 0.0077, 1.0),     // retrofocus 8: surfaces 6, 1
    vec3(0.1066, 0.0862, 1.0),     // retrofocus 9: surfaces 6, 2
    vec3(-0.0153, 0.0041, 1.0),     // retrofocus 10: surfaces 4, 1
    vec3(0.0004, -0.0019, 1.0),     // retrofocus 11: surfaces 8, 1
    vec3(0.0009, -0.0103, 1.0),     // retrofocus 12: surfaces 8, 5
    vec3(0.0008, -0.0006, 1.0),     // retrofocus 13: surfaces 2, 1
    vec3(-0.0106, 0.0296, 1.0),     // retrofocus 14: surfaces 5, 3
    vec3(0.0062, 0.0109, 1.0),     // retrofocus 15: surfaces 11, 3
    vec3(0.0080, -0.0481, 0.0),     // zoom 0: surfaces 28, 24
    vec3(0.1005, 0.0104, 1.0),     // zoom 1: surfaces 32, 13
    vec3(0.3185, -0.1074, 1.0),     // zoom 2: surfaces 13, 6
    vec3(-0.0064, 0.0017, 1.0),     // zoom 3: surfaces 33, 27
    vec3(-0.0098, 0.0124, 1.0),     // zoom 4: surfaces 19, 5
    vec3(0.0100, -0.0057, 1.0),     // zoom 5: surfaces 14, 8
    vec3(0.0029, 0.0016, 1.0),     // zoom 6: surfaces 3, 2
    vec3(0.0104, -0.0050, 1.0),     // zoom 7: surfaces 12, 8
    vec3(0.0096, -0.0041, 1.0),     // zoom 8: surfaces 9, 7
    vec3(0.0870, -0.0203, 1.0),     // zoom 9: surfaces 13, 4
    vec3(-0.0346, 0.0162, 1.0),     // zoom 10: surfaces 16, 10
    vec3(-0.0017, -0.0095, 1.0),     // zoom 11: surfaces 32, 6
    vec3(0.0079, -0.0025, 1.0),     // zoom 12: surfaces 12, 5
    vec3(0.0130, -0.0014, 1.0),     // zoom 13: surfaces 28, 6
    vec3(0.0202, -0.0160, 1.0),     // zoom 14: surfaces 32, 4
    vec3(0.0042, 0.0074, 1.0)     // zoom 15: surfaces 14, 12
);
