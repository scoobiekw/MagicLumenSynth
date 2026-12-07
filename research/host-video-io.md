# Video in and out of the host: Spout, Syphon and NDI

Research for issue #33 (parent map #21, decision #32). Researched 2026-12-07.

**Question:** how does the host get video in and out over Spout (Windows), Syphon (macOS) and NDI from
Python + moderngl, at 1080p60 and 4K60 on an RTX 2070 Super Max-Q laptop?

Every fact carries its source. **[Estimate]** marks my own arithmetic; **[Unconfirmed]** marks things
I could not find stated in a primary source. Nothing here was measured on the target laptop.

---

## 1. Summary

| | Spout (Windows) | Syphon (macOS) | NDI (both, over the network or loopback) |
|---|---|---|---|
| What moves | A shared DX11 texture on the GPU | A shared IOSurface on the GPU | Compressed frames (SpeedHQ) in system memory, over UDP |
| Python binding | SpoutGL (BSD-3), in the app already | syphon-python (MIT), in the app already | cyndilib (MIT) or ndi-python (MIT); both bundle the NDI runtime |
| Library license | Spout: BSD-2 | Syphon: BSD-style | NDI SDK: proprietary, royalty-free, with attribution rules |
| Formats | 8-bit BGRA by default; the SDK supports 10-bit, 16-bit and 16/32-bit float | 8-bit BGRA only (Metal and OpenGL) | Internally 4:2:2 YUV (8-bit, or 16-bit P216/PA16), optional alpha plane |
| Send cost | One GPU copy (Spout's own note: 0.45 ms at 4K60) | Today: CPU readback + upload; could be one GPU copy | GPU→CPU readback + CPU encode |
| Receive cost | One GPU copy into our texture | One GPU copy (OpenGL client) or readback (Metal client) | CPU decode + CPU→GPU upload |
| Discovery | Shared-memory list of sender names on this machine | Syphon server directory on this machine | mDNS on the LAN; names are `MACHINE (Name)`, groups |

**Recommended stack** (detail in section 8): keep SpoutGL and syphon-python; add **cyndilib** for NDI.
Keep fields float inside the host and convert at the edge: to 8-bit sRGB BGRA for Spout/Syphon, to
UYVY/UYVA (packed on the GPU) for NDI. Three gaps need work before this is real: SpoutGL does not bind
`SetSenderFormat`, all current NDI and SpoutGL wheels need Python 3.11+ (the app is on 3.10), and the
NDI cost at 4K60 on the laptop's CPU is unknown until measured.

---

## 2. What `live_output.py` does today, and what receiving adds

### Today (send only)

- A background thread owns its own OpenGL 3.3 core context: a hidden GLFW window on Windows, a
  standalone CGL context on macOS (`live_output.py`, `_make_context`).
- Each frame it draws both pattern layers into an FBO whose colour attachment is
  `ctx.texture(size, 4)`: **8-bit RGBA** (moderngl's default dtype `f1`), then calls `ctx.finish()` and
  publishes (`live_output.py`, `_run`).
- **Spout** (`_SpoutBackend`): `SpoutSender.sendTexture(fbo_tex.glo, GL_TEXTURE_2D, w, h, invert, 0)`, so
  the texture stays on the GPU; then `setFrameSync(name)` signals receivers that wait on frame sync.
  The invert flag defaults on because "GL textures are stored bottom-up and Spout's shared textures
  top-down" (`live_output.py`, line 38).
- **Syphon** (`_SyphonBackend`): `fbo.read()` copies the frame to the CPU, NumPy flips it, then
  `copy_image_to_mtl_texture` uploads it into an `MTLTexture` that `SyphonMetalServer` publishes. So
  every macOS frame makes a GPU→CPU→GPU round trip (`live_output.py`, lines 47–69).
- The sender is recreated when the name changes. The frame pacing is a sleep loop at the requested fps.
- Installed versions in `.venv`: SpoutGL 0.1.1, moderngl 5.13.0, glfw 2.11.0, Python 3.10.9
  (`.venv/Lib/site-packages`, `python --version`). `build_mac.sh` installs `syphon-python[numpy]`.

### Small faults found on the way (not in scope to fix)

- Spout gives a duplicate sender name a suffix (`Name_1`, `Name_2`, ...) when that name is already
  registered (`Spout.cpp`, `Spout::SetSenderName`, both upstream 2.007.018 and the 2.007.013 copy
  vendored in SpoutGL). `live_output.py` then calls `setFrameSync(self.name)` with the name it asked
  for, so the frame-sync event would carry the wrong name if a second copy of the app is running.
  **[Inferred from the source; not tested.]**
- SpoutGL binds `SpoutReceiver.getSenderName` to `GetSenderWidth`, so it returns an int
  (`src/PySpoutGL.cpp` line 208 in https://github.com/jlai/Python-SpoutGL; confirmed locally:
  `getSenderName(...) -> int`). A host listing inputs must use `getSenderList()` / `getSenderInfo()`.

### What receiving adds

- **A receiver per input**, owned by the GL thread that runs the module graph (Spout and Syphon
  receivers copy into a texture in the current GL context).
- **Size and format changes at run time**: Spout signals a sender change through `isUpdated()`, and
  the app must reallocate its texture (`Spout.cpp`, `Spout::ReceiveTexture` comment).
- **A source list for the UI**: Spout `getSenderList()`, Syphon `SyphonServerDirectory.servers`,
  NDI `Finder` (section 7).
- **Conversion into a float field**: decode sRGB 8-bit or YUV into linear float, and decide what
  alpha means (section 4).
- **Clocking**: inputs arrive on their own clocks. Spout and Syphon expose "new frame" checks; NDI has
  a frame-sync (time base corrector) that turns a push source into a pull source
  (https://docs.ndi.video/all/developing-with-ndi/sdk/ndi-recv.md, "Frame synchronization").
- **For NDI, a CPU stage the app does not have yet**: a readback/upload path and a worker thread.

---

## 3. Libraries, bindings and licenses

### Spout (Windows)

- **Spout SDK**: BSD 2-Clause, © Lynn Jarvis (https://github.com/leadedge/Spout2/blob/master/LICENSE).
  Latest release 2.007.018, 2026-10-10 (https://github.com/leadedge/Spout2/releases).
- **SpoutGL for Python** (https://github.com/jlai/Python-SpoutGL, https://pypi.org/project/SpoutGL/):
  BSD-3-Clause, pybind11 wrapper, bundles `Spout.dll` (seen in `.venv/Lib/site-packages/SpoutGL/`).
  Latest 0.1.2 (2026-11-22), which **requires Python ≥ 3.11** and ships Windows wheels for CPython
  3.11–3.15 (PyPI page; release note: "Python 3.14 and 3.15. Remove 3.9 and 3.10."). The app has 0.1.1.
  The vendored Spout source is 2.007.013 (`vendor/SpoutGL/SpoutGL.cpp` header), five releases behind.
- **Sending** is bound: `sendTexture`, `sendFbo`, `sendImage`, `setFrameSync`, `releaseSender`.
- **Receiving** is bound: `receiveTexture(texID, target, invert, hostFbo)`, `receiveImage`,
  `isUpdated`, `isFrameNew`, `getSenderList`, `getSenderInfo`, `getSenderFormat`, `waitFrameSync`
  (`src/PySpoutGL.cpp` lines 169–239; the repo's `examples/texture/receiver.py` shows the pattern).
- **Not bound: `SpoutSender::SetSenderFormat`** (present in the C++ SDK, `SpoutSender.cpp` line 160;
  absent from `src/PySpoutGL.cpp`; confirmed with `dir()` on the installed module). Without it a
  Python sender always uses the default 8-bit BGRA shared texture (section 4). Sending float over Spout
  from Python needs a small patch to SpoutGL (one `.def` line) or a fork.

### Syphon (macOS)

- **Syphon Framework**: BSD-style license, © 2010 Tom Butterworth and Anton Marini
  (https://github.com/Syphon/Syphon-Framework/blob/main/License.txt).
- **syphon-python** (https://github.com/cansik/syphon-python, https://pypi.org/project/syphon-python/):
  MIT, PyObjC-based, 0.2.0 (2026-10-07), Python ≥ 3.10, macOS 12+, wheels include the framework for
  Apple Silicon and Intel (README). It has Metal and OpenGL servers and clients, server discovery,
  frame callbacks and async waits (README "State of Development"). PyOpenGL is an optional extra
  needed only for the OpenGL backend (README).
- Headless apps must call `SyphonServerDirectory.update_run_loop()` regularly to stay discoverable
  (README). The app's pywebview window runs a Cocoa run loop, so this is probably already covered
  **[Unconfirmed]**.

### NDI (Windows and macOS)

- **NDI SDK**: proprietary, owned by Vizrt NDI AB. "The NDI SDK remains royalty-free, subject to the
  SDK terms and conditions" (https://docs.ndi.video/all/developing-with-ndi/sdk/licensing). The current
  SDK is 6.4 (release notes dated 2026-11-18,
  https://docs.ndi.video/all/developing-with-ndi/sdk/release-notes); the licensing page points to the
  6.3.2 SDK download for "a full explanation and updated list of exclusions".
- **Redistribution terms** (from the licensing and software-distribution pages; the binding text is the
  License Agreement inside the SDK download, which I could not read without downloading it, so
  **the exclusions list is [Unconfirmed]**):
  - Link to https://ndi.video "in a location close to all locations where NDI is used/selected within
    the product, on your website, and in its documentation."
  - Write "NDI®" on first use in a document, with "NDI® is a registered trademark of Vizrt NDI AB" nearby
    or in a footnote; the **About box** must carry the same statement.
  - Using "NDI" in the product's own name needs NDI's permission.
  - Do not distribute NDI Tools (link to ndi.video/tools instead).
  - Ship the NDI DLLs **in the application's own folder**, never the system path.
  - Ship `Processing.NDI.Lib.Licenses.txt` (third-party licenses) beside the binaries
    (https://docs.ndi.video/all/developing-with-ndi/sdk/3rd-party-rights).
  - Binaries (`BIN\*.*`) may be distributed "within your application if your EULA terms cover the
    specific requirements of the NDI SDK EULA"; headers may go in open-source projects under MIT;
    an alternative is to point users at the NDI redistributable and find it via `NDI_RUNTIME_DIR_V5`
    (https://docs.ndi.video/all/developing-with-ndi/sdk/software-distribution).
  - H.264/H.265/AAC (NDI HX) may need their own licenses; plain NDI (SpeedHQ) is not mentioned as
    needing one (licensing page).
  - The standard SDK can receive HDR but **cannot send content with HDR metadata**; the Advanced SDK
    can (https://docs.ndi.video/all/developing-with-ndi/sdk/hdr).
  - The Advanced SDK needs a vendor ID from licensing@ndi.video for commercial use; not needed here.
- **cyndilib** (https://github.com/cyndilib/cyndilib, https://pypi.org/project/cyndilib/): MIT,
  Cython wrapper. 0.1.4 (2026-11-29), Python ≥ 3.11, wheels for Windows x64, macOS arm64 **and**
  x86_64, Linux. Bundles the NDI runtime (`src/cyndilib/wrapper/bin/Processing.NDI.Lib.x64.dll`,
  `libndi.so.6.4.0`) and `Processing.NDI.Lib.Licenses.txt`. Covers send (`ndi_name`, `ndi_groups`,
  `clock_video`, async send), receive, finder, frame-sync and router (`src/cyndilib/*.pyx`), and the
  P216/PA16/UYVA FourCCs (`wrapper/ndi_structs.pxd`). Its README warns that distributors must follow
  the NDI licensing section themselves.
- **ndi-python** (https://github.com/buresu/ndi-python, https://pypi.org/project/ndi-python/): MIT,
  pybind11, a thin 1:1 port of the C API. 6.3.2.6 (2026-10-23), Python 3.11–3.15; wheels for Windows
  x64, **macOS arm64 only**, Linux. Its CMake install step copies `Processing.NDI.Lib.x64.dll` /
  `libndi.dylib` and the license file into the package (`CMakeLists.txt` lines 43–68).
- **Python version:** every current NDI wheel, and SpoutGL 0.1.2, needs Python ≥ 3.11. The app's
  venv is 3.10.9 and `pyproject.toml` targets py310. The host needs to move to 3.11+.

---

## 4. Formats: bit depth, alpha, colour space

### Spout

- The shared texture is a DX11 texture shared through `WGL_NV_DX_interop`. Supported formats listed in
  the SDK: `B8G8R8A8_UNORM` (**default**), `R8G8B8A8_UNORM`, `R10G10B10A2_UNORM`,
  `R16G16B16A16_UNORM/SNORM`, **`R16G16B16A16_FLOAT`** and **`R32G32B32A32_FLOAT`**
  (`SPOUTSDK/SpoutGL/SpoutGL.cpp`, `SetDX11format` and `DX11format`, lines 725–800).
- The sender's shared texture format is whatever `SetSenderFormat` set, defaulting to BGRA8
  (`Spout.cpp`, `Spout::SetSenderFormat`). Sending a float GL texture without it quantises to 8 bits
  in the GPU copy **[Inferred from the source]**.
- `sendImage` (CPU pixels) only supports RGBA/BGRA/RGB/BGR 8-bit (`Spout.cpp`, `Spout::SendImage`).
- Receiving into a GL texture is a framebuffer copy/blit (`spoutGL::CopyTexture`), so a float sender can
  be received into a `GL_RGBA16F` texture. **[Inferred from the source; not tested.]**
- **Colour space and alpha:** Spout carries no colour-space or premultiplication metadata; only width,
  height, format and share handle (`SenderInfo` in `src/PySpoutGL.cpp`). By convention 8-bit senders
  are display-referred sRGB **[Unconfirmed: no Spout document states it]**. Whether alpha is
  premultiplied is up to each app **[Unconfirmed]**; Resolume hands effects premultiplied alpha (#22).
- **Which receivers accept float Spout senders** (Resolume, TouchDesigner, OBS) is **[Unconfirmed]**.
  8-bit BGRA is the safe default.

### Syphon

- **8-bit BGRA only.** The Metal server renders into `MTLPixelFormatBGRA8Unorm`
  (`SyphonMetalServer.m` lines 56, 95), and the Metal client wraps the IOSurface as BGRA8
  (`SyphonMetalClient.m` line 98). The OpenGL client gives a `GL_TEXTURE_RECTANGLE` texture
  (`SyphonOpenGLImage.h`). No float, no colour metadata.

### NDI

- **Internally 4:2:2.** "Because data is internally all considered in 4:2:2 formats, image width values
  should be divisible by two" (https://docs.ndi.video/all/developing-with-ndi/sdk/frame-types).
- **Send formats** (same page): UYVY (8-bit 4:2:2), UYVA (UYVY + 8-bit alpha plane), P216 (16-bit 4:2:2),
  PA16 (P216 + 16-bit alpha), YV12/I420/NV12 (4:2:0), BGRA/BGRX/RGBA/RGBX (8-bit 4:4:4), and NA48,
  NB48, NA4G, NB4G (planar 4:4:4, 8- or 16-bit, with or without alpha).
- **RGBA alpha is straight, not premultiplied**: "This data is not pre-multiplied" (same page, BGRA and
  RGBA rows). The host's fields would need un-premultiplying before NDI if they are premultiplied.
- **The YUV path's colour space is fixed by resolution** (same page): SD → BT.601; HD
  (`xres>720 || yres>576`) → Rec.709; **UHD (`xres>1920 || yres>1080`) → Rec.2020**; alpha is full range.
  So a 3840×2160 RGBA frame is converted with the BT.2020 matrix, and a receiver that takes UYVY and
  decodes it as 709 shifts colours. Our own decoder must pick the matrix by resolution (or by
  `ndi_color_info` metadata when present).
- **Colour metadata**: frames may carry `<ndi_color_info primaries= transfer= matrix=>` XML (values
  bt_601, bt_709, bt_2020, bt_2100, bt_2100_hlg, bt_2100_pq). "The NDI SDK will not alter the content of
  the frame" (https://docs.ndi.video/all/developing-with-ndi/sdk/hdr). The standard SDK cannot send HDR
  metadata (section 3).
- **16-bit**: send P216/PA16, which must be **limited range** ("full-range signals are not supported by
  NDI Tools at this point", hdr page). Receive with `color_format_best` to get P216/PA16 back
  (https://docs.ndi.video/all/developing-with-ndi/sdk/ndi-recv). NDI does not carry float.
- **Compression**: NDI High Bandwidth is SpeedHQ, I-frame only. SpeedHQ2 is 8-bit 4:2:2; SpeedHQ7 adds
  alpha (8-bit 4:2:2:4). "PSNR exceeds 70dB for typical video content" and generations are stable
  (https://docs.ndi.video/all/getting-started/white-paper/encoding-and-decoding).
- **What the YUV path does to the host's output** **[Inferred]**: chroma is halved horizontally (fine
  moiré colour fringes soften), values are quantised to 8 bits (or 16-bit limited range), and alpha
  survives as a separate plane only if UYVA/PA16/RGBA is sent. Black-and-white moiré survives well
  because luma is kept at full resolution.

---

## 5. Latency and cost

None of this is measured on the RTX 2070 Super Max-Q. Figures marked **[Estimate]** are my
arithmetic; Spout's own figures are comments in its source.

### Spout

- Send: one GPU copy into the shared texture under a mutex. Spout's comment:
  "3840-2160 - 60fps (0.45 msec per frame)" (`Spout.cpp`, `Spout::SendTexture`).
- Receive: one GPU copy from the linked texture to ours, only when the sender has a new frame;
  "3840x2160 60 fps - 0.45 msec/frame" (`Spout.cpp`, `Spout::ReceiveTexture`; `spoutGL::ReadGLDXtexture`).
- If GL/DX interop fails, Spout falls back to a CPU copy: "3840-2160 47fps (6-7 msec per frame with
  PBOs)" to send and "33 fps - 5-7 msec/frame" to receive (same functions). So 4K60 over Spout depends on
  interop working.
- **Hybrid-graphics risk:** "It is possible that extensions for the GL/DX interop load OK but that the
  GL/DX interop functions fail. This has been noted on dual graphics machines with the NVIDIA Optimus
  driver" (`SpoutGL.cpp` line 1330). The Zephyrus Duo 15 is a dual-GPU laptop; whether it runs the
  app on the RTX with interop working is **[Unconfirmed]**. The existing Spout output already exercises
  this path, so a quick check of Spout's log on that machine answers it.
- Float costs more bandwidth: RGBA16F is twice the bytes of BGRA8 **[Estimate: copy time roughly
  doubles, still around 1 ms at 4K]**.
- Latency: same frame on the GPU, plus up to one frame if the receiver polls instead of waiting on
  frame sync **[Estimate]**.

### Syphon

- Today's path reads back every frame: 4K BGRA8 is 33.2 MB per frame, ~2 GB/s at 60 fps each way
  **[Estimate]**, plus a NumPy flip and copy. This is the heaviest part of the current Mac output.
- `SyphonOpenGLServer.publish_frame_texture(texture_id, ..., target=GL_TEXTURE_2D)` publishes a GL
  texture directly (syphon-python `syphon/server.py`), which would make Mac output a GPU copy like Spout.
  It needs PyOpenGL and the CGL context the texture lives in; whether moderngl's standalone CGL
  context can be passed in is **[Unconfirmed]**. Apple has deprecated OpenGL on macOS (the syphon-python
  README calls the OpenGL backend "deprecated").
- Receive: `SyphonOpenGLClient` gives a `GL_TEXTURE_RECTANGLE` in our context (a GPU copy/draw to
  reach a 2D float texture); `SyphonMetalClient` gives an `MTLTexture`, which needs a readback to reach
  moderngl.

### NDI

- Per frame the host must read back from the GPU, encode on the CPU, and send; a receiver must decode
  on the CPU (or GPU decoder for HX) and upload.
- Bytes to read back per frame **[Estimate]**: 1080p RGBA8 8.3 MB, UYVY 4.1 MB; 4K RGBA8 33.2 MB, UYVY
  16.6 MB. At 60 fps that is 0.25–2 GB/s, well under PCIe 3.0 x16's ~16 GB/s theoretical, so
  ~0.5–3 ms per frame with asynchronous (PBO) readback **[Estimate]**.
- NDI's advice: "Use UYVY or UYVA color, if possible, as this avoids internal color conversions ... If
  the data that you are sending to NDI is on the GPU, and you can have the GPU perform the color
  conversion before downloading it to system memory, you are likely to find that this has the best
  performance." "Sending BGRA or BGRX video will incur a performance penalty." "Using asynchronous
  frame submission almost always yields significant performance benefits." Receiving with
  `color_format_fastest` "will yield the best performance" and lower latency
  (https://docs.ndi.video/all/developing-with-ndi/sdk/performance-and-implementation).
- Encode cost: NDI is CPU SIMD code (minimum SSSE3, AVX2 used), limited "more [by] system memory
  bandwidth than CPU processing performance", and uses several cores for one high-resolution stream
  (same page; https://docs.ndi.video/all/developing-with-ndi/sdk/cpu-requirements). No published
  per-frame figure; **4K60 encode on the laptop's CPU must be measured**.
- Async send ownership: the buffer passed to `NDIlib_send_send_video_v2_async` stays in use until the
  next call, so ping-pong two buffers (https://docs.ndi.video/all/developing-with-ndi/sdk/ndi-send).
- Latency: "NDI has a technical latency of 16 video scan lines, although in practice, most
  implementations would be one field of latency" (encoding-and-decoding page), plus readback, network
  and receiver buffering **[Estimate: one to two frames end to end on one machine]**.
- Network bandwidth (maximum): 1080p60 132 Mbps, 4K60 250 Mbps (SpeedHQ2); with alpha 165 and 312 Mbps
  (SpeedHQ7) (https://docs.ndi.video/all/getting-started/white-paper/bandwidth). Loopback on one machine
  is fine; 4K60 to another machine needs gigabit Ethernet.
- Receivers keep a short queue; processing faster than real time keeps it empty and latency lowest
  (ndi-recv page).

---

## 6. Recommended conversions at the edge [Inferred design, not a source fact]

- **Out to Spout/Syphon:** a final shader pass from the float field to 8-bit sRGB-encoded BGRA (clamp
  or tone-map, encode, premultiply or not per a chosen convention), copied by Spout's interop or a
  Syphon GL server. Offer Spout float (`R16G16B16A16_FLOAT`) only as an opt-in once SpoutGL binds
  `SetSenderFormat` and a receiver is known to accept it.
- **Out to NDI:** the same pass packs UYVY (or UYVA with alpha) with the matrix NDI expects for that
  size (709 for HD, 2020 above 1920×1080), un-premultiplied; read back asynchronously; send async with
  `clock_video=False` (the host has its own clock). P216/PA16 for a high-precision option.
- **In from Spout:** `receiveTexture` into a texture we own, then a decode pass to linear float.
- **In from Syphon:** `SyphonOpenGLClient` → rectangle texture → decode pass; Metal client only if the
  OpenGL path fails.
- **In from NDI:** receive `fastest` (UYVY/UYVA) on a worker thread, upload, unpack in a shader with
  the matrix chosen by resolution or `ndi_color_info`; use NDI's frame-sync to pull frames on the
  host's clock.

---

## 7. Discovery and naming

- **Spout:** senders register a name (up to 256 chars) in a shared-memory list on this machine; an
  empty name defaults to the executable name; a name already taken gets `_1`, `_2`... appended
  (`Spout.cpp`, `Spout::SetSenderName`). Receivers list senders with `getSenderList()` and connect by
  name (`setReceiverName`) or to the "active sender". Local machine only.
- **Syphon:** servers have a name and an app name (`SyphonServerDescription.name` / `.app_name`);
  clients list them through `SyphonServerDirectory.servers` and `servers_matching_name`, with
  observers for servers appearing and leaving (syphon-python `syphon/server_directory.py`). Private
  servers can hide from discovery (`is_private`). Local machine only. How each client app formats the
  label (for example "App – Name") is up to that app **[Unconfirmed]**.
- **NDI:** a sender named "My Video" on machine "MyMachine" appears as **"MyMachine (My Video)"**;
  senders can join comma-separated **groups** (ndi-send page). Finding uses built-in peer-to-peer mDNS
  (no Bonjour needed on Windows/macOS), takes "a few seconds" to settle, can include local sources,
  and can also query extra IPs (https://docs.ndi.video/all/developing-with-ndi/sdk/ndi-find). Windows
  networks set to **Public** block discovery; they must be **Private**
  (https://docs.ndi.video/all/getting-started/white-paper/discovery-and-registration/mdns). A Discovery
  Server is an alternative for networks without multicast (same white paper section).
- **Naming for the host [Inferred]:** one name stem, used everywhere: Spout/Syphon sender
  "LumenSynth – Out 1", NDI "LumenSynth Out 1" (shown as "MACHINE (LumenSynth Out 1)"). Input lists
  merge all three sources, labelled by transport. The NDI attribution link must sit next to wherever
  NDI is chosen (section 3).

---

## 8. Recommended stack

1. **Spout:** keep SpoutGL. Move to 0.1.2 (Python 3.11+). Contribute or patch a `setSenderFormat`
   binding (and the `getSenderName` fix) upstream; until then the host sends 8-bit BGRA.
2. **Syphon:** keep syphon-python. Try `SyphonOpenGLServer` with moderngl's texture to drop the CPU
   round trip; keep the Metal readback path as a fallback.
3. **NDI:** **cyndilib** (MIT, Cython, bundles the 6.x runtime, Windows x64 and both Mac architectures,
   wraps finder/frame-sync). ndi-python is the fallback (closer to the C API but no Intel-Mac wheels).
   Meet the NDI attribution rules in the app UI, About box, website and docs, and ship the runtime and
   `Processing.NDI.Lib.Licenses.txt` in the app folder.
4. **Python 3.11+** for the host (all three bindings' current wheels).
5. **One GL thread** owns the graph, every Spout/Syphon receiver and sender, and the NDI readback;
   NDI encode/decode run on NDI's own threads via async send and a receive worker.

## 9. Open uncertainties

- Full NDI SDK License Agreement text (the "updated list of exclusions" in the 6.3.2 SDK download):
  not read. Read it before shipping NDI.
- NDI encode and decode CPU cost at 4K60 on the target laptop's CPU: unmeasured.
- Whether GL/DX interop works for the app on the Zephyrus Duo 15 (hybrid graphics): unconfirmed.
- Which receivers (Resolume, TouchDesigner, OBS) accept float or 16-bit Spout senders: unconfirmed.
- Whether syphon-python's OpenGL server works with moderngl's standalone CGL context: unconfirmed.
- Alpha convention (premultiplied or straight) expected by Spout/Syphon receivers such as Resolume:
  no source states it.
