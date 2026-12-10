# Patches

## `magic_moire_studio.json`: Magic Moire Studio 1.6 as a patch

Magic Moire Studio's default screen, built from MagicLumenSynth modules: two Patterns (**Layer A**
and **Layer B**) into a **Mixer** (**Blend**), sent by a **Video Out** (**Live output**, sender
"Magic Moire Studio") at 2160 × 2160. It draws the Studio's default look frame for frame:
`tests/test_lumensynth_patches.py` checks it against the Studio's own `render_frame`.

```
python -m lumensynth --patch patches/magic_moire_studio.json
```

### From the Studio to the patch

| Magic Moire Studio | In the patch |
|---|---|
| Layer A / B: pattern, weight, count, zoom, spin, start angle | `layer_a` / `layer_b`: `pattern`, `weight`, `count`, `zoom`, `spin`, `angle` (same units) |
| Spacing (px at the output size) | `spacing`: px ÷ the canvas's long side (84 px at 2160 = 0.0389) |
| Offset X / Y (px) | `offset_x` / `offset_y`: px ÷ the canvas's long side |
| Colour `#rrggbbaa` | `color` `#rrggbb` and `opacity` 0..1 |
| Spiral curl: clockwise / counterclockwise | `curl` -1 / 1. The Studio's default, follow spin, has no equivalent yet: the patch sets each layer's curl to where follow spin settles for its spin (A turns clockwise, so -1) |
| Blend mode | `blend`'s `mode`: the same six modes, the same maths (MoireField.glsl) |
| Show layer B off | `blend`'s `crossfade` 0 (A alone); 0.5 shows both at full |
| Sender name | `live`'s `sender` |
| Flip vertically | a Geometry module with `flip_v` between `blend` and `live` |
| Width, height | the patch's `canvas` (or `--size`) |
| FPS | File > Settings > frame rate |
| Look presets | Patches (File > Save), or a Preset per Pattern |

### OSC

The OSC layer is the host's, not the Studio's: `/lumensynth/<instance>/<parameter>`, with
`/norm` and `/depth` as in `host.py`. For example:

| Magic Moire Studio | MagicLumenSynth |
|---|---|
| `/moire/a/spin 12` | `/lumensynth/layer_a/spin 12` |
| `/moire/b/pattern spiral` | `/lumensynth/layer_b/pattern spiral` |
| `/moire/a/spacing/norm 0.3` | `/lumensynth/layer_a/spacing/norm 0.3` |
| `/moire/mode difference` | `/lumensynth/blend/mode difference` |
| `/moire/b/on 0` | `/lumensynth/blend/crossfade 0` |
| `/moire/live/name Stage` | `/lumensynth/live/sender Stage` |
