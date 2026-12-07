# What passes between plugins in Resolume

Research for issue #22 (map: #21, LumenSynth module architecture). Question: what can pass from one FFGL plugin to the next inside Resolume, and how faithfully?

Sources are tagged:

- **[SDK]** the FFGL SDK at the commit this repo pins (`5b6e07840277df9ec35a228b9eb067636316350f`, fetched into `build/resolume/_deps/ffgl-src`; upstream https://github.com/resolume/ffgl). Paths below are relative to the SDK root.
- **[Staff]** GitHub issue comments on `resolume/ffgl` by Resolume developers (MennoVink / ResolumeMenno, jorisdejong).
- **[Manual]** Resolume's official support pages at https://resolume.com/support.
- **[Repo]** this repository.
- **UNCONFIRMED** marks anything not settled by a primary source. Resolume's forum (resolume.com/forum) refused automated fetches (HTTP 403), so forum posts by staff could not be read directly; where only a search-result summary of a forum post was available, it is marked as such.

## 1. What crosses the seam at all

The only thing the host hands an effect each frame is textures plus its own parameter values. `ProcessOpenGLStruct` holds `numInputTextures`, an array of `FFGLTextureStruct*`, and the host's FBO handle. [SDK `source/lib/ffgl/FFGL.h` lines 557-569]

`FFGLTextureStruct` is just `Width, Height, HardwareWidth, HardwareHeight, Handle`. **There is no format, bit depth, colour space or alpha-mode field.** [SDK `source/lib/ffgl/FFGL.h` lines 549-555] A plugin that wants to know the format has to ask OpenGL about the texture handle itself (for example `glGetTexLevelParameteriv(..., GL_TEXTURE_INTERNAL_FORMAT, ...)`); the SDK does not do this anywhere. [SDK, searched `source/` for `GL_RGBA16F`, `internalformat`: only `FFGLFBO` matches]

`HardwareWidth/Height` can exceed `Width/Height` (padded textures); plugins scale UVs by `GetMaxGLTexCoords` = Width/HardwareWidth. [SDK `source/lib/ffgl/FFGLLib.h` line 63-71; every quickstart effect sets `maxUV` this way, `source/lib/ffglquickstart/FFGLEffect.cpp` lines 52-53]

There is no plugin-to-plugin data channel in the API. Besides textures, the host can push: parameter values, time (`FF_SET_TIME`), beat info (`bpm`, `barPhase`), host name/version, sample rate, and `FF_TYPE_BUFFER` parameters with usage `FF_USAGE_FFT` that the host fills with its FFT. [SDK `source/lib/ffgl/FFGL.h` lines 326-367, 442-443, 494-506; `FFGLPluginManager.h` line 101] All of these come from the host, not from another plugin.

UNCONFIRMED (not in any source, an inference): all plugin DLLs live in Resolume's process and share its GL context, so two modules could in principle share data through a common DLL or shared GL objects. Nothing in the spec supports or forbids this; it would be a private side channel that breaks if Resolume ever isolates plugins.

## 2. Texture format and bit depth between chained effects

- Resolume's composition has a **Bit Depth / Color Depth** setting: "switch between 8 bits per channel and 16 bits per channel rendering"; 8 bpc is the default. [Manual https://resolume.com/support/en/composition, https://resolume.com/support/en/10-bit-color-output]
- "Sources, both native and Wire-based, will run at the bit-depth set in the composition settings." [Manual 10-bit page] The page does not mention FFGL effects explicitly.
- The 10-bit page also says 16 bpc is "not HDR": you are "still working in a normal SDR color space". [Manual 10-bit page]
- The SDK's own sample says the engine is LDR: AddSubtract clamps its output "ensuring we aren't going out of the LDR the video engine is working in". [SDK `source/plugins/AddSubtract/AddSubtract.cpp` lines 56-58]
- A plugin's own intermediate FBOs default to `GL_RGBA8` unless the plugin asks for something else (`FFGLFBO::Initialise(w, h, internalColorFormat = GL_RGBA8)`; float formats are allowed, uploaded as `GL_FLOAT`). [SDK `source/lib/ffglex/FFGLFBO.h` line 79, `FFGLFBO.cpp` line 130] So inside one plugin, a module can use `GL_RGBA32F` for its own passes regardless of the composition.

**UNCONFIRMED:** whether the 16 bpc textures Resolume hands to effects are 16-bit unsigned normalized (`GL_RGBA16`, 65 536 levels) or half float (`GL_RGBA16F`, 11-bit mantissa). No primary source says. Whether values outside 0..1 survive between effects at 16 bpc is likewise unstated; the SDK comment above says to treat the engine as LDR. Both can be settled by a probe effect that queries `GL_TEXTURE_INTERNAL_FORMAT` and writes out-of-range values (see "Open questions").

## 3. Alpha: premultiplied or straight

Resolume's behaviour is keyed to the **FFGL API version the plugin reports**, per Menno Vink (Resolume developer) in [Staff https://github.com/resolume/ffgl/issues/65, 2021-05-14]:

- API **2.3+** (Resolume 7.4+): Resolume "will provide premultiplied inputs and treat outputs as premultiplied as well", for sources, effects and mixers alike. It also bypasses "an internal premultiplication pass" Resolume otherwise runs on sources.
- API **2.2 and earlier**: "when running in resolume as a source a plugin needs to output straight colors. When running as an effect or mixer however their inputs will be premultiplied and their output needs to be premultiplied as well."
- The issue asking for an explicit straight/premultiplied capability is still open; the API has no such flag. [Staff issue #65; no such capability in SDK `FFGL.h` lines 398-402]

The SDK sample agrees for effects: "The InputTexture contains premultiplied colors, so we need to unpremultiply first ... The plugin has to output premultiplied colors". [SDK `source/plugins/AddSubtract/AddSubtract.cpp` lines 50-58]

**The quickstart reports API 2.1.** `Plugin::CreatePlugin` hard-codes major 2, minor 1. [SDK `source/lib/ffglquickstart/FFGLPlugin.h` lines 229-242] Both of this repo's plugins use it (`resolume/MoirePattern.cpp` line 99, `resolume/MoireSynth.cpp` line 328), so Resolume treats them with the legacy rule: Moire Synth (source) should output straight, Moire Pattern (effect) gets premultiplied input and should output premultiplied.

**Discrepancy found [Repo]:** `resolume/MoirePattern.frag` line 29 reads the input as "straight colour and alpha" and line 31 un-premultiplies its result (`m.rgb / m.a`) before writing it. By the staff rule above, an effect's input and output are both premultiplied. The two agree only where alpha is 0 or 1; on partly transparent clips Moire Pattern would mis-handle colour. Not verified in Resolume; recorded here, not fixed.

Does alpha survive a chain? Yes as a channel: each effect reads and writes RGBA, and the host does not document any step that drops it. But every effect that un-premultiplies and re-premultiplies at 8 bpc loses colour precision where alpha is small (RGB is stored as colour x alpha, so at alpha 0.1 only about 26 of 256 levels remain). That is arithmetic, not a sourced claim.

## 4. Precision of a value encoded in a picture's channels

No primary source measures this; the following follows from sections 2 and 3.

- **8 bpc:** each pass stores to 8-bit, so each effect re-quantizes to 1/255 (a phase in 0..1 turns into steps of 1.4 degrees). Rounding error is up to half a step per pass and adds up over a chain of 2-3 effects that each transform the value: still about 1/255 to 3/255 at worst for pass-through, worse if an effect does arithmetic that amplifies differences (derivatives of a phase field, unpremultiply at low alpha).
- **16 bpc:** 1/65 535 steps if unorm, or roughly 1/2048 near 1.0 (finer near 0) if half float (UNCONFIRMED which, section 2). Either is enough for a phase or amplitude field through a few effects.
- **Range:** the engine is LDR [SDK AddSubtract comment], so a signed field (amplitude -1..1) must be encoded with an offset (0.5 + 0.5 x value), and HDR values should not be relied on between plugins.
- **What else touches the value:** anything Resolume does between effects. The clip's Transform (scale, position, rotation) resamples the picture; layer opacity and blend mode composite it with the layers below (default blend mode is Add [Manual https://resolume.com/support/en/layers]); the alpha rule above premultiplies RGB by A. A field survives only if it stays inside one clip's (or one layer's) effect chain, with alpha held at 1 and no transform between the modules that read it.
- **Packing tricks** (hi/lo bytes across two channels to get 16 bits at 8 bpc) survive only exact pass-through; any filtering, resampling or blending mixes the bytes and destroys the value.

Conclusion: a module **can** pass a field rather than colour (for example phase in R, amplitude in G, A = 1) along an effect chain, but faithfully only at 16 bpc, inside one clip or layer chain, and with every module in between agreeing on the encoding. At the default 8 bpc it is usable for display-grade fields, not for fields that later modules differentiate or accumulate.

## 5. Plugins with two or more inputs, routing, reading another layer

- FFGL has three plugin types: `FF_EFFECT`, `FF_SOURCE`, `FF_MIXER`. [SDK `FFGL.h` lines 394-396] Input counts are declared through `FF_CAP_MINIMUM_INPUT_FRAMES` / `FF_CAP_MAXIMUM_INPUT_FRAMES`; the quickstart effect uses 1/1, the mixer 2/2, the source 0/0. [SDK `FFGL.h` lines 400-401; `ffglquickstart/FFGLEffect.cpp` 11-12, `FFGLMixer.cpp` 12-13, `FFGLSource.cpp` 8-9]
- In Resolume a **mixer is used as a blend mode / transition**: "The first param is used as the transition phase" (Joris de Jong, Resolume). [Staff https://github.com/resolume/ffgl/issues/7] The two inputs are the layer and what is below it (the SDK sample names them `maxUVDest` / `maxUVSrc`). [SDK `ffglquickstart/FFGLMixer.cpp` lines 22-35, 63-67]
- **An effect cannot read another layer.** Joris de Jong (2018): "When we do get the time to do any work on FFGL, I would like to implement that plugins can receive more than one texture, without having to be a blend mode." [Staff https://github.com/resolume/ffgl/issues/8] Nothing in the pinned SDK adds this (only the input-count caps above).
- Resolume's own routing gives the multi-input workflows instead: the **Video Router** source "allows you take the output of a single layer or the layers below the router into another layer"; "On Arena, groups can also be used as input"; the preview output can be an input too. [Manual https://resolume.com/support/en/sources] So a module that needs two pictures either is a mixer (blend mode) with the second picture as the layer below, or is an effect on a layer whose clip is a Video Router.
- Mask layers can mask "all the layers below" or "just the layer right underneath". [Manual https://resolume.com/support/en/layers]

## 6. Resolution an effect sees

- Effects normally get composition-sized textures. Joris de Jong on the original movie texture: "in 6 the original texture is only available on the clip pass"; a user reports input texture and frame size were "always the same, equal to the composition size", even before the Transform. [Staff/user https://github.com/resolume/ffgl/issues/8, 2018] Current (Resolume 7) behaviour is UNCONFIRMED.
- The same effect instance can be called at different sizes in one frame: with the clip selected, `ProcessOpenGL` is called once for the main viewport and once for the preview viewport. [User report, staff reply, https://github.com/resolume/ffgl/issues/73, 2021] Modules with persistent state (feedback buffers, accumulated phase) must cope with that.
- Resolume renders top-left internally; plugins see OpenGL's bottom-left unless they opt into `FF_CAP_TOP_LEFT_TEXTURE_ORIENTATION` (Resolume 7.3.1+). [SDK `FFGL.h` lines 84-87, 402; Staff https://github.com/resolume/ffgl/issues/16]

## 7. Live inputs (NDI, Spout, webcam) before an effect sees them

- Live inputs are **sources** (capture devices; NDI/Spout/Syphon as "virtual video patch cables") played as clips, with "the regular options to Scale, Position and Blend the clip". [Manual https://resolume.com/support/en/sources] So an effect on such a clip sees the same composition-sized RGBA texture as for any clip (section 6), after Resolume has converted the input.
- Bit depth: NDI and Spout support **16-bit texture sharing**; Syphon does not. [Manual 10-bit page] DXV is 8-bit. [Manual 10-bit page]
- NDI: "Send video over a network, at any resolution, including alpha." [Manual https://resolume.com/support/en/composition-settings listing]
- NDI/Spout alpha type: forum results (not readable directly, search summary only) say Spout sources have an Alpha Type option defaulting to Premultiplied, and that staff said Resolume "only accept[s] premultiplied at the moment on NDI" (2018). UNCONFIRMED; https://resolume.com/forum/viewtopic.php?t=15552
- Colour space: Resolume says it works in "a normal SDR color space" [Manual 10-bit page]. How it converts YUV from webcams, capture cards and NDI (Rec.709 vs Rec.601, full vs limited range), and whether it linearizes anything, is **not documented** in any source found. UNCONFIRMED; treat inputs as gamma-encoded SDR RGB.
- Resolution: inputs arrive at their native size and are fitted by the clip's Transform into the composition (Manual sources page, Scale/Position); the effect sees composition size. Exact fit rules for live inputs are not documented beyond that. UNCONFIRMED.

## Open questions

1. Are 16 bpc textures `GL_RGBA16F` or `GL_RGBA16`, and do values outside 0..1 survive between effects? Answerable with a 20-line probe effect that reads `GL_TEXTURE_INTERNAL_FORMAT` of its input and writes a test ramp.
2. Is Moire Pattern's straight-alpha handling wrong in Resolume (section 3)? Test on a partly transparent clip; consider moving both plugins to API 2.3 (then everything is premultiplied, Resolume 7.4+).
3. Resolume 7's behaviour for effects on the clip pass: do they ever see the source's native resolution?
4. Colour conversion of live inputs (matrix, range); measurable with a known test pattern over NDI/Spout and a probe effect.
