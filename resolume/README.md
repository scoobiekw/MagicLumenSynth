# Resolume plugins: Moire Pattern and Moire Synth

Two Resolume plugins (FFGL 2) that draw on the GPU at the composition's resolution, so they stay sharp at any size:

- **Moire Pattern** (an **effect**): one pattern layer drawn over the clip it's on, blended with the app's blend modes. Effects stack, so put two (or more) on one clip and each adds a layer to the moiré.
- **Moire Synth** (a **source**): two patterns (carriers A and B) interfering in one clip, with mixes that layer blending can't do. See [Moire Synth](#moire-synth).

## Install

- **Windows:** copy `MoirePattern.dll` and/or `MoireSynth.dll` into `Documents\Resolume Arena\Extra Effects` (or `Resolume Avenue`), then restart Resolume.
- **macOS:** unzip `MoirePattern-FFGL-osx-universal.zip` / `MoireSynth-FFGL-osx-universal.zip` and put the `.bundle` into `~/Documents/Resolume Arena/Extra Effects`, then restart Resolume. They're universal builds (Apple Silicon and Intel). They aren't signed: if Resolume can't load one, run `xattr -dr com.apple.quarantine ~/Documents/Resolume\ Arena/Extra\ Effects/MoireSynth.bundle` (or `MoirePattern.bundle`) once.

Build them with `python tools/build_ffgl.py` (Windows: `build/ffgl/moire/Release/`). The last published builds are attached to [Magic Moire Studio's releases](https://github.com/scoobiekw/MagicMoireStudio/releases/latest), from before it was folded into MagicLumenSynth. Resolume 7.4 or later is needed for the parameter names, 7.3 for Moire Synth's parameter groups.

**Other hosts.** These are FFGL **2** plugins. Resolume Arena, Avenue and Wire load them. Hosts that only support FFGL 1.x can't. The parameter groups, display names and beat clock are FFGL 2 features: a host without them still draws, but shows the raw names, and "Per beat" rates follow a fixed 120 BPM.

## Make a moiré

1. Make a clip to draw on: a black **Solid Color** source, say (or any video: the pattern goes over it).
2. In **Effects**, drag **Moire Pattern** onto the clip twice. The first is the app's layer A, the second its layer B.
3. Give them different **Spin** values or **Offsets**, e.g. A: Radial lines, Spin 4; B: Radial lines, Spin -6, Offset X 0.1.
4. Set the second one's **Blend** to **Difference**: white lines cancel where they cross, which is the moiré. A third or fourth effect adds more layers in the same way.

Moire Pattern used to be a source (up to 1.5.0-rc.1). It's a new plugin ID now, so a composition saved with the old source shows it missing: add the effect again.

## Moire Pattern parameters

| Parameter | What it does |
|---|---|
| **Pattern** | One of the app's 17 patterns. |
| **Spacing (px)** | Distance between lines, in composition pixels (6–600). |
| **Line weight** | How much of each spacing is line (0.05–0.95). |
| **Count (rays/arms)** | Rays, spiral arms or spokes, for the patterns that use it (1–180). |
| **Spin (deg/s)** | Rotation speed; + turns clockwise (−90–90). Changing it never makes the pattern jump. |
| **Start angle** | Rotation added on top of the spin (−180–180°). Animate this for a beat-synced turn. |
| **Offset X / Y** | Moves the pattern's centre: −1 to 1 goes from one edge of the composition to the other. |
| **Color red / green / blue** | The line colour (white by default). |
| **Blend (over the clip)** | How the pattern meets the picture under it, as in the app (the picture is layer A, the pattern layer B): **Alpha (over)**, **Add**, **Difference**, **Difference inverted**, **Mask: XOR** (holes where both), **Mask: intersect** (the pattern only where the picture is). On a transparent clip it's the pattern alone. |
| **Zoom** | Scales the whole pattern about its centre (0.1–10, 1 = as drawn). |
| **Opacity** | How strongly the lines are drawn (0–1, 1 by default), as the alpha of a line colour in the app: 0.5 draws them as half-transparent lines would be, in every blend mode. |
| **Spiral curl** | Spirals only. *Follow spin* trails the arms behind the turn, half a turn at the frame's edge (as the app does). When Spin changes sign, the spiral slows, stops as its arms straighten and comes back the other way, over 5 s on an S-curve. *Clockwise* / *Counterclockwise* fix the curl as if turning that way, with the pattern's full winding. |

Patterns, spacing and line weight match the app exactly, so a look made in the app can be rebuilt here (the app's Offset in px ÷ half the width or height gives the plugin's Offset).

## Moire Synth

Carriers A and B are each a full pattern (any of the 17, with its own spacing, weight, count, spin, angle, drift and offset). The **Mix** decides how they meet. Because the mix happens on the patterns' *phases* (where each pixel sits between two lines) rather than on finished pictures, it can do things two blended layers can't:

| Mode | What you see |
|---|---|
| Over / Multiply / Difference | The usual: A and B both, only where both, either but not both. One clip, no layer blending needed. |
| **Moire (beat only)** | Only the moiré: lines where A's and B's phases agree, without the fine lines that make it. The beat of two gratings, the hyperbolas of two offset ring sets, the petals of radial lines with different counts. |
| **Phase shift (B moves A)** | Inside B's lines, A's lines move on by **Depth** of a cycle. Depth 0.5 reveals B as a hidden image in A's lines, like a moiré magnifier. |
| **Warp (B bends A)** | B's phase pushes A's space around in a circle, up to **Depth** × A's spacing. |
| A only / B only | One carrier, e.g. to set it up. |

**Every live change is seamless.** Nothing you touch cuts the picture:

- **Choices morph.** Changing a Pattern or Count melts the old shape into the new one (the two shapes' distance fields are blended, so lines bend into circles, spokes twist into a spiral). Mode, Style, Palette, Colour cycles and Background crossfade. **Morph time** sets how long that takes (0 = cut), in seconds, or beats when Rates is *Per beat*. A change made during a morph waits for it to finish, then the next morph goes straight to the newest value, so you can sweep a knob through all 17 patterns.
- **Values ease.** Offsets, Angle, Spacing, Line weight, Depth, Softness and Colour follow their parameter through **Smoothing** (seconds), so a jump sent by OSC or a MIDI button glides instead of snapping. Angle takes the short way round, and spacing eases evenly at any size. Set Smoothing to 0 when a Resolume LFO or BPM sync should hit exactly.
- **Rates glide.** Spin (degrees), Drift (lines; + flows outward on rings and spirals) and Colour drift (palette cycles) are *rates*. The plugin adds them up frame by frame, so turning a rate knob or flipping its direction never makes the picture jump, and **Glide** gives every rate momentum: a change eases in over that many seconds. Set **Rates** to *Per beat* and the same numbers become per beat of Resolume's clock, so tempo changes, tap and nudge carry the motion with them (4 beats to a bar). Use Resolume's own LFOs, BPM sync and audio analysis on any parameter as usual: positions (Angle, Offset, Depth...) for wobble and sync, rates for continuous motion.

**Looks.** Style draws the lines Solid, Outline, Glow or Neon; **Softness** fades solid edges (up to smooth sine bands), thickens outlines and widens glows. The palette is chosen by the interference: **Colour cycles** is how many times it goes round across each beat between A and B (0 = one colour everywhere, moved by Colour drift).

### Parameters and OSC addresses

Resolume shows these in collapsible groups. Each parameter's name (left column) is fixed: compositions save it, and Resolume builds the parameter's OSC address from it, word for word, after the plugin's name lowercased:

```
/composition/layers/2/clips/7/video/source/moiresynth/a_spacing
```

The groups don't appear in the address, so the names carry them as a prefix, `group_name`, and a controller layout can follow the same structure. Resolume also offers each control's address for the selected or playing clip instead of a fixed one (hover it with OSC shortcuts open): that's the one to use when busking, so one controller page follows whatever clip you trigger.

| Group | Name | Shown as | Range |
|---|---|---|---|
| Carrier A | `a_pattern` | Pattern | the 17 patterns |
| | `a_spacing` | Spacing (px) | 6–600 |
| | `a_weight` | Line weight | 0.05–0.95 |
| | `a_count` | Count (rays/arms) | 1–180 |
| | `a_spin` | Spin (deg) | −90–90 per second or beat |
| | `a_angle` | Angle | −180–180° |
| | `a_drift` | Drift (lines) | −4–4 per second or beat |
| | `a_x`, `a_y` | Offset X, Offset Y | −1–1 (edge to edge) |
| | `a_zoom` | Zoom | 0.1–10 (smoothed, evenly at any size) |
| | `a_curl` | Spiral curl | Follow spin, Clockwise, Counterclockwise |
| Carrier B | `b_pattern` … `b_y`, `b_zoom`, `b_curl` | the same for B | |
| Mix | `mix_mode` | Mode | the modes above |
| | `mix_depth` | Depth (shift/warp) | 0–1 |
| Motion | `motion_slew` | Glide (s) | 0–5 |
| | `motion_sync` | Rates | Per second, Per beat |
| | `motion_morph` | Morph time | 0–8 seconds or beats |
| | `motion_smooth` | Smoothing (s) | 0–2 |
| Look | `look_style` | Style | Solid, Outline, Glow, Neon |
| | `look_soft` | Softness | 0–1 |
| | `look_palette` | Palette | Solid colour, Rainbow, Thin film, Fire, Ice, Tinted |
| | `look_cycles` | Colour cycles | 0–8 |
| | `look_drift` | Colour drift | −2–2 per second or beat |
| | `look_color` (+ `_green`, `_blue`) | Look Color red, green, blue (Solid, Tinted) | The Solid colour palette's colour, and Tinted's tint. The other palettes ignore it. |
| | `look_bg` | Background | Transparent, Black, White |

The default clip is two ring sets, B a little to the right and flowing outward, mixed by Difference.

## Build it yourself

Needs CMake 3.20+ and Visual Studio 2019+ (Windows) or Xcode command line tools (macOS). The FFGL SDK is downloaded at a pinned commit. On Windows, `python tools/build_ffgl.py` builds both, with the host's test plugin, into `build/ffgl/moire/Release/`, where the tests (`tests/test_resolume_*.py`) look for them. By hand, on either system:

```
cmake -S resolume -B build/ffgl/moire
cmake --build build/ffgl/moire --config Release
```

Windows output: `build/ffgl/moire/Release/MoirePattern.dll` and `MoireSynth.dll`. macOS: `build/ffgl/moire/MoirePattern.bundle` and `MoireSynth.bundle`. Nothing publishes new builds of the plugins yet: the release zips named under Install are Magic Moire Studio's last ones.

## Files

| File | What it is |
|---|---|
| `../shaders/MoireField.glsl` | The 17 patterns as phase fields, and how to draw them (styles, softness); shared by both plugins |
| `MoirePattern.frag`, `MoirePattern.cpp` | Moire Pattern (effect): one field drawn and blended over the clip; parameters, Spin turned into a rotation each frame |
| `MoireSynth.frag`, `MoireSynth.cpp` | Moire Synth: the mixes, palettes and morphs; parameters, and what's on screen each frame (rates, morphs, smoothing, beat clock) |
| `CMakeLists.txt` | Build; embeds `shaders/MoireField.glsl` + each `.frag` into its plugin (the FFGL quickstart adds the uniforms) |
| `MoirePattern.def`, `Info.plist.in` | Windows export list, macOS bundle info (used by both) |

Tests: `tests/test_resolume_shader.py` and `tests/test_resolume_synth_shader.py` compare the shaders with the app's renderer for every pattern and check the mixes against their definitions and the physics of moiré; `tests/test_resolume_plugin.py` and `tests/test_resolume_synth_plugin.py` load the built plugins the way Resolume does: parameter names and groups, frames, and rates driven by a beat clock. They need a GPU, so they skip on CI.
