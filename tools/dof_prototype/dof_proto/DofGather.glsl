// THROWAWAY (#799): the two gathers. Before it, DofHalf.glsl or DofFull.glsl: tap_colour(p, area)
// and tap_coc(p), lengths in this pass's pixels.
//
// Both are adapted from Stoatworks Labs' (MIT, Copyright (c) 2026 Stoatworks Labs): gaffer's
// near/same/far gather with every weight an area over an area (source/Shaders.cpp @ 9c7328f), and
// hyacinth's front/back gather (source/Shaders.cpp @ 2fce194).

struct Gathered
{
    vec4 colour;        // premultiplied
    vec3 near;          // what lies in front, alone
    float front;        // how much of the reach it covers, 0 .. 1
};

Gathered sharp_only(vec4 centre)
{
    return Gathered(centre, centre.rgb, 0.0);
}

// gaffer's. cc: this pixel's signed CoC; R: how far to reach; margin: how much nearer or farther
// (in CoC) a sample is before it is another layer.
Gathered gaffer_gather(vec2 p, vec4 centre, float cc, float R, int n, float margin)
{
    const float MIN_R2 = 1.0 / LUMEN_IRIS_PI;       // one pixel's area as a radius squared
    float centreCoc = abs(cc);
    R = max(R, centreCoc);
    if (R <= 0.5) return sharp_only(centre);
    float inner = clamp(centreCoc, sqrt(MIN_R2), R);
    bool split = inner < R * 0.995;
    int inTaps = n / 2;
    float innerA = LUMEN_IRIS_PI * inner * inner;
    float outerA = LUMEN_IRIS_PI * (R * R - inner * inner);
    vec4 nearSum = vec4(0.0), farSum = vec4(0.0);
    float nearW = 0.0, nearCov = 0.0, farW = 0.0, totalArea = 0.0;
    float sameW = MIN_R2 / max(centreCoc * centreCoc, MIN_R2);
    vec4 sameSum = vec4(to_power(centre.rgb), centre.a) * sameW;
    for (int i = 0; i < n; ++i) {
        float fi = float(i) + 0.5;
        float ang = irisSpiralAngle(i);
        float place = irisSpiralRadius(ang);
        float rr, area;
        if (!split) {
            rr = sqrt(fi / float(n)) * R;
            area = LUMEN_IRIS_PI * R * R / float(n);
        } else if (i < inTaps) {
            rr = sqrt(fi / float(inTaps)) * inner;
            area = innerA / float(inTaps);
        } else {
            float u = (float(i - inTaps) + 0.5) / float(n - inTaps);
            rr = sqrt(inner * inner + u * (R * R - inner * inner));
            area = outerA / float(n - inTaps);
        }
        area *= place * place;
        totalArea += area;
        float dist = rr * place;
        vec2 sp = p + vec2(cos(ang), sin(ang)) * dist;
        float s = tap_coc(sp);
        float rad = abs(s);
        float cov = clamp(rad * irisScatterRadius(ang, s) - dist, 0.0, 1.0);
        if (cov <= 0.0) continue;
        vec4 c = tap_colour(sp, area);
        float w = cov * area / (LUMEN_IRIS_PI * max(rad * rad, MIN_R2));
        c.rgb = to_power(c.rgb);
        if (s > cc + margin) {
            nearSum += c * w;
            nearW += w;
            nearCov += cov * area;
        } else if (s < cc - margin) {
            farSum += c * w;
            farW += w;
        } else {
            sameSum += c * w;
            sameW += w;
        }
    }
    vec4 same = sameSum / sameW;
    vec4 result = farW > 0.0 ? mix(farSum / farW, same, clamp(sameW, 0.0, 1.0)) : same;
    vec4 near = nearW > 0.0 ? nearSum / nearW : result;
    float alpha = nearW > 0.0 && totalArea > 0.0 ? clamp(nearCov / totalArea, 0.0, 1.0) : 0.0;
    result = mix(result, near, alpha);
    return Gathered(vec4(from_power(result.rgb), result.a), from_power(near.rgb), alpha);
}

// hyacinth's: n samples over G (the tile's reach), in front over, at or behind averaged and
// reaching no further than about twice this pixel's own disc.
Gathered hyacinth_gather(vec2 p, vec4 centre, float cc, float G, int n)
{
    if (G < 0.5) return sharp_only(centre);
    float own = abs(cc);
    float wc = 1.0 / (LUMEN_IRIS_PI * max(own * own, 0.25));
    vec3 back = to_power(centre.rgb) * wc;
    float backW = wc;
    vec3 front = vec3(0.0);
    float frontW = 0.0;
    float ahead = 1.0 + 0.05 * own;
    for (int i = 0; i < n; ++i) {
        float ang = irisSpiralAngle(i);
        float place = irisSpiralRadius(ang);
        float d = sqrt((float(i) + 0.5) / float(n)) * G * place;
        float area = LUMEN_IRIS_PI * G * G / float(n) * place * place;
        vec2 sp = p + vec2(cos(ang), sin(ang)) * d;
        float s = tap_coc(sp);
        float cs = abs(s);
        float shape = irisScatterRadius(ang, s);
        if (s > cc + ahead) {
            float w = clamp(cs * shape - d + 0.5, 0.0, 1.0) * area / (LUMEN_IRIS_PI * max(cs * cs, 0.25));
            if (w > 0.0) {
                front += to_power(tap_colour(sp, area).rgb) * w;
                frontW += w;
            }
        } else {
            float r = min(cs, 2.0 * own + 0.5);
            float w = clamp(r * shape - d + 0.5, 0.0, 1.0) * area / (LUMEN_IRIS_PI * max(r * r, 0.25));
            if (w > 0.0) {
                back += to_power(tap_colour(sp, area).rgb) * w;
                backW += w;
            }
        }
    }
    vec3 b = back / backW;
    float alpha = clamp(frontW, 0.0, 1.0);
    vec3 f = frontW > 0.0 ? front / frontW : b;
    return Gathered(vec4(from_power(mix(b, f, alpha)), centre.a), from_power(f), alpha);
}
