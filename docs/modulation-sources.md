# Proposal: new modulation sources (camera tracking, DMX in, audio)

Status: **draft for discussion** (2026-12-09). Nothing here is built except two small spikes,
`lumensynth/tracking.py` and `lumensynth/dmx.py`, which nothing in the app uses yet.

Today the only **Modulator** is the LFO (`lumensynth/modulators.py`), following the **Master
clock**. This proposal adds three inputs that drive parameters, and shaders where that fits:

1. **Optical tracking** (top priority: it fits the liquid light shows). A macro camera over a
   petri dish of ferrofluid, oil and water or dry ice. The host measures the active area's centre,
   size and brightness, and the movement where it helps.
2. **DMX in**: listening for Art-Net (UDP 6454) and sACN (UDP 5568) from a lighting console.
3. **Audio**: level and low/mid/high bands from an input device. This was already decided in
   scoobiekw/MagicLumenSynth#15 and deferred from #38.

All three rest on one shared piece, described first: **Measurements** and a **Follower**
modulator. The user's rule holds throughout: input runs on threads of its own and writes to
shared state. The frame thread reads that state once a frame and never waits on I/O.

## 0. The shared piece: Measurements and the Follower

### What exists today

- `Host.set_time` reads the master clock once a frame (`clock.reading()`) and hands the reading
  to `graph.advance`. Each instance's `params.Values` then evaluates its LFOs against that one
  reading, so every LFO in a frame sees the same beat.
- An LFO's value goes into `params.Values.modulated` as `clamp(curve(norm(base) + depth x lfo))`.
- Input threads follow two patterns. Control messages (OSC, MIDI) take `Host.lock` and change
  values. `receives.CameraReceiver` keeps only the newest frame behind a small lock of its own,
  and the frame thread takes that frame when it draws.

### Proposal

**Measurement** (a new glossary term): one number that an input keeps up to date between frames,
with a name, a label and a polarity. Examples:
`audio/low` (0..1), `tracker1/x` (-1..+1), `dmx/artnet/0/37` (0..1).

- `lumensynth/measurements.py` holds a `Measurements` store. Input threads call
  `publish({name: value, ...})` under the store's own lock, never under `Host.lock`. They also
  declare what they offer (`offer(name, label, polarity)`), so the page can list it.
- `Host.set_time` calls `take()` once a frame, beside `clock.reading()`. `take()` returns a
  frozen snapshot (a dict), and `graph.advance` hands the snapshot to every `Values`, just as it
  hands the clock reading. Every modulator in a frame then sees the same values, and nothing on
  the frame thread waits.
- `take()` returns each value's **peak since the last take** where the input asks for it (audio
  bands do). A kick drum that lands between two frames is never lost.
- *Avoid* "signal": GLOSSARY.md already avoids it for both Field and Modulator.

**Follower**: a second kind of Modulator beside the LFO. It follows one measurement and has its
own shaping, as #15 decided for audio:

| setting  | meaning |
|----------|---------|
| `source` | `lfo` (the default, so older patches load unchanged) or a measurement's name |
| `gain`   | multiplies the measurement (0..4; no automatic gain, as #15 decided) |
| `attack` | seconds to rise: a one-pole filter's time constant on the way up |
| `release`| seconds to fall: the same on the way down |
| `depth`  | -1..+1, as the LFO's |

- A unipolar measurement (0..1) swings the parameter from its base towards one end. A bipolar
  one (-1..+1) swings it both ways around the base, as an LFO does. For example, Geometry's
  `position_x` (range -1..1) at base 0 with depth 0.5 follows a tracked blob's `x` one-to-one.
- The filters run in `Values.advance` with the frame's `dt`, so each modulated parameter has its
  own smoothing. Three parameters can follow the same band, one snappy and two lazy.
- A measurement that is missing (its Tracker deleted, no audio device) reads as 0. The page shows
  the source as missing, and the patch keeps the setting so it works again when the input returns.
- **Saved and sent the way LFOs are.** In a patch, `mods: {"position_x": {"source": "tracker1/x",
  "gain": 1, "attack": 0.02, "release": 0.3, "depth": 0.5}}` (a patch format bump; older patches
  have no `source`). Over OSC, `/lumensynth/<inst>/<param>/mod/source tracker1/x`, through the
  existing `/mod/<setting>` path. MIDI learn takes `gain`, `attack`, `release` and `depth`.
- **In the page.** The `~` panel gets a **Source** select: LFO, then one group per input
  (Audio, Tracker 1, DMX). The groups come from `/api/state`'s list of measurements, with each
  one's live value. The panel shows the LFO's settings or the Follower's, and its track shows the
  base value and the live value as it does now.
- **Tests (no hardware).** In `tests/test_lumensynth_modulators.py`, `Values` gets a hand-made
  snapshot. Step responses are checked against worked examples (after one time constant, 63% of
  the way). A missing source reads 0. Patches round-trip, and older patches still load.

### Questions this raises

- Is one modulator per parameter still enough (#38 put stacking out of scope)? A performer may
  want an LFO *and* a tracker on the same parameter. This proposal keeps one per parameter.
- A Tracker's measurements are named by its instance id, so a rename must update the Followers
  that use it (`Host.rename_instance`). A Follower inside a Look points at a Tracker by id, and
  that Tracker may not be in the Look's chain. Audio and DMX are host-wide, so neither question
  arises for them.

## 1. Optical tracking (first)

### Where it fits

**A new source module, Tracker**, plus measurements for Followers. A module is a manifest and
GLSL. The camera work is a host service (`"services": ["tracker"]`), as Camera In's receive is
the `camera` service.

- **Measurements** (published by each Tracker instance, named `<instance>/<what>`):

  | name | range | what |
  |------|-------|------|
  | `x`, `y` | -1..+1 | the active pixels' centroid (from the image moments m10/m00, m01/m00), +x right, +y down (the shared contract) |
  | `area` | 0..1 | the active share of the dish (m00 over the dish's pixels) |
  | `luminance` | 0..1 | the mean luminance inside the dish |
  | `spread` | 0..1 | how far the active pixels lie from their centroid (RMS, over the dish's radius): gathered versus scattered |
  | `blobs` | 0..1 | the number of separate blobs, over a "most" parameter (needs OpenCV, below) |
  | `flow_x`, `flow_y`, `swirl` | -1..+1 | later: mean optical flow and its curl; how fast the liquid moves and turns |

- **Outputs**, so shaders get the tracking through wires. Modules then see nothing new, which
  keeps #15's rule from "What a module is": modules see only time, beat, BPM and the bar.
  - `picture` (Picture): the camera, the threshold mask, or an overlay that draws the mask, the
    dish's circle and a crosshair at the centroid (a `view` choice). The overlay is what the
    performer tunes against.
  - `mask` (Picture): the active pixels, white with alpha = active and the edges smoothed. Its
    scalar reading drives a **Field-driven parameter**: the liquid itself pushes Interference's
    `path_offset`, pixel by pixel.
  - `around` (Coordinates): each pixel's position relative to the centroid. Its scalar reading is
    the distance from the blob, so wired into `path_offset` it bends the fringes into rings that
    follow the blob around the dish. This is the user's UV distortion, done with today's kinds.
- **Uniforms in other modules' shaders**: not proposed for now (see the open questions). Inside
  the Tracker's own pass the service sets `vec2 track_centre`, `float track_area`,
  `float track_luminance` and `float track_spread`, plus `sampler2D track_mask` (the small mask)
  and the usual `source_*` for the camera frame.

### Threading and hand-off

1. **The camera is shared.** On Windows, DirectShow lets one process open a camera only once.
   So the Tracker opens it through `Receives`, keyed by the same `(system, name, options)` as
   Camera In. A Camera In and a Tracker on the same camera then share one `CameraReceiver` and
   one reader thread.
2. **Analysis runs on a thread of its own, per Tracker.** `CameraReceiver` gets a `subscribe()`
   that wakes the Tracker on each new frame (a `threading.Condition`, latest frame only). Capture
   then keeps its own pace even if the analysis is slow, and a slow analysis skips frames rather
   than queueing them.
3. **Measuring** (the spike, `tracking.measure`): shrink the frame to at most 320 px wide (whole
   steps), take luminance, limit it to the dish, threshold it (or invert the threshold), then
   take the moments. **The spike measured about 1.3 ms per frame**, at 720p and 1080p alike
   (since it shrinks first), in NumPy alone on this PC. OpenCV adds `connectedComponentsWithStats`
   for blob counts, `calcOpticalFlowFarneback` on a 160 px frame for flow, and optionally Otsu's
   automatic threshold.
4. **Hand-off.** The analysis thread publishes its numbers to `Measurements` and swaps in a small
   mask (uint8, about 320x180) behind the service's lock. The frame thread uploads the mask only
   when it is new. The Tracker's settings (threshold, invert, dish) are a frozen `Settings` that
   the frame thread replaces whole when a parameter changes; the analysis thread reads the
   reference once per frame. No lock is held across I/O, and the analysis thread never takes
   `Host.lock`.
5. **An idle Tracker keeps measuring.** Followers need its numbers whether or not its picture is
   on air. Only its GPU pass idles (`on_air.py`), as an idle Camera In keeps its receiver open.

Latency: the camera's own buffer (1 to 3 frames), plus about 2 ms of analysis, plus at most a
frame until the next `take()`. That is roughly 50 to 80 ms in all, which suits liquids, and the
Follower's attack and release smooth the jitter.

### Parameters (the Tracker's manifest)

`device`, `size` and `fps` (as Camera In); `view` (camera / mask / overlay); `threshold` (0..1)
and `auto` (Otsu); `invert` (for dark ferrofluid on a light table); `dish_x`, `dish_y` and
`dish_radius` (to leave out the rim and its reflections); `soften` (blurs the mask's edge for
the field outputs); `lost` (what x and y do when nothing is active: hold, or drift back to the
centre); and a **clean plate** Trigger. The clean plate keeps the current frame as a background
and measures the difference from it, for dry-ice fog over a dish lit unevenly.

### How a performer sets it up

1. In the node graph, add a **Tracker** box. Pick the camera; the list is Camera In's.
2. Set `view` to overlay. Raise `threshold` until only the liquid lights up, and tick `invert`
   for dark fluid. Drag `dish_radius` in until the rim's glare is gone. The crosshair follows the
   blob.
3. On any parameter, click `~`, set Source to **Tracker 1 · x**, then set the depth and give it
   a lazy release. Or wire the Tracker's **around** or **mask** output into a field-driven
   parameter.
4. Save the patch. The Tracker and its settings travel with it, and the camera is found again by
   name.

### Dependencies and packaging

**Nothing new.** `opencv-python-headless` and `numpy` are already bundled on Windows and macOS
for Camera In (`--collect-all cv2` in both build scripts).

A gap was found on the way, and it affects Camera In today: `build_lumensynth_mac.sh` sets no
`NSCameraUsageDescription`. Without it, macOS denies or kills a bundled app that opens a camera.
It needs adding (through a `.spec`'s `info_plist`, or PlistBuddy after the build) and checking
on the Mac.

### Tests (no camera, no OpenCV in CI)

- `measure()` on synthetic frames: a disc at a known pixel gives its centroid in -1..+1, its
  area as a share of the dish, dark-on-light with invert, the dish leaving out a corner glare,
  and spread growing with the disc. These are in the spike, `tests/test_lumensynth_tracking.py`.
- The Tracker service with a stand-in receiver. `Receives` already takes `open_receiver` for
  tests (`tests/test_lumensynth_sources.py`). The test feeds frames, waits for the measurements,
  and checks the overlay and mask outputs through the headless Host.
- The thread hand-off: a slow stand-in analysis never holds up `run_frame`, and frames are
  skipped, not queued.
- The OpenCV-only parts (blob counts, flow) skip without `cv2`, as the camera tests do. Or CI adds
  `opencv-python-headless` to `requirements/ci.txt` (a question below).

## 2. DMX in (Art-Net and sACN)

### Where it fits

- **Measurements for Followers**: any channel, `dmx/<protocol>/<universe>/<channel>`, 0..1, with
  a `fine` option that reads a 16-bit pair. A console's fader or a fixture's dimmer channel then
  drives any parameter. The lighting operator "plays" the visuals from their desk.
- **A DMX In source module** for shaders. Its service binds the universes as a texture, and its
  own pass turns channels into a picture: a pixel map (`start` channel; 1, 3 or 4 channels a
  pixel; columns and rows). A console's pixel-mapped effect then becomes a Picture to mix with,
  or a field that drives parameters region by region.
- **The texture**: one `R8` texture, 512 wide and one row per watched universe, sampled with
  `texelFetch` (a channel reads as 0..1). moderngl has no 1D textures, so it is a 2D texture one
  row per universe. A UBO is not worth it: std140 pads a `float[512]` array to 16 bytes an
  element, 8 KB a universe, and GL guarantees only 16 KB of UBO. The texture is uploaded only on
  frames where something changed (about 512 bytes a universe).
- Later: a channel crossing a threshold fires a **Trigger** (a Take or a Look on a console cue).

### Threading and hand-off (the spike, `lumensynth/dmx.py`)

- One receiving thread per protocol, each with a UDP socket bound to `0.0.0.0` with
  `SO_REUSEADDR` and a timeout, so it can stop. It parses each packet with
  `parse_artnet`/`parse_sacn`, which read the slots with `numpy.frombuffer` (no copy), and calls
  `Universes.put`.
- `Universes` keeps one 512-byte row per watched universe behind its own lock. `put` copies a
  packet's slots in and marks the row changed only when it differs. The frame thread calls
  `take()` once a frame and gets a copy of every row, plus whether anything changed, so it
  uploads the texture only then. Followers read their channels from the same snapshot.
- Done in the spike and tested: Art-Net's Port-Address (Net, Sub-Net, Universe) is parsed.
  sACN packets that are previews or stream-terminated are ignored, and so are packets with a
  non-zero start code (per-address priority, RDM). A short packet keeps the channels it didn't
  carry. A test checks that a reader on another thread never sees half of one packet and half of
  another.
- Still to build: **sACN multicast** needs the socket to join `239.255.<hi>.<lo>` for each watched
  universe (`IP_ADD_MEMBERSHIP`, on the chosen interface). **Merging**: when two consoles send the
  same universe, sACN takes the highest priority and Art-Net takes the latest packet. A source
  that goes silent holds its last values (a question below).

### How a performer sets it up

- A **DMX** panel in the app's settings (host-wide, like the MIDI port; not in the patch). It has
  the protocol (Art-Net, sACN or both), the network interface, the universes to watch, and a
  monitor that shows a universe's 512 channels live, with each sender's name or IP and its
  packet rate. That monitor is the thing that saves the evening at a venue.
- Then it works like the Tracker: on any parameter, `~` → Source → **DMX · Art-Net 0 · ch 37**,
  or add a **DMX In** box and set its pixel map.

### Dependencies and packaging

- Standard library `socket` and `numpy`: **nothing new**.
- Windows asks about the firewall the first time it listens on a port, as it does for OSC on
  9010.
- macOS 15's local network privacy may need `NSLocalNetworkUsageDescription` before multicast
  sACN arrives. This needs checking on the Mac.
- Port sharing: other software on the same computer (Resolume, a visualiser, a node app) may hold
  6454. With `SO_REUSEADDR`, broadcast packets reach both, but a **unicast** packet goes to only
  one socket. The monitor should say when nothing arrives.

### Tests (no network, no console)

- The parsers, on packets built byte by byte from the protocols' layouts, plus `Universes`.
  These are in the spike, `tests/test_lumensynth_dmx.py`, 8 tests.
- The listener over loopback UDP to 127.0.0.1 on an ephemeral port (the OSC tests already do
  this). Multicast is not tested in CI, but the group addresses are, as a pure function.
- The DMX In module's pixel map through the headless Host, with a hand-made `Universes`.

## 3. Audio (level and bands)

### Where it fits

- **Measurements for Followers**: `audio/level`, `audio/low` (20 to 250 Hz), `audio/mid`
  (250 Hz to 4 kHz) and `audio/high` (4 to 16 kHz), each 0..1 on a fixed dBFS scale (-60..0),
  with no automatic gain, as #15 decided. Each Follower has its own gain, attack and release, as
  #15 decided.
- Later, for shaders: an `audio` service that a module opts into, giving `vec4 audio_bands` and a
  64-band log spectrum as a 64x1 texture, for a spectrum-driven module.

### Threading and hand-off

- The PortAudio callback runs on PortAudio's own thread and must never block. It copies each
  block into a preallocated NumPy ring buffer and sets an event.
- An analysis thread takes windows of 2048 samples with a Hann window, hopping 512 (about 94
  analyses a second at 48 kHz). It runs `numpy.fft.rfft`, sums the band energies and RMS, turns
  them into dB and then 0..1, and publishes them as peak-since-last-take. A kick between two
  frames reaches the Follower, and the Follower's attack and release shape it.

### Dependencies and packaging (the riskiest of the three)

- `sounddevice` (PortAudio; MIT). Its wheels for Windows and macOS bundle PortAudio. The builds
  need `--collect-all sounddevice` (its `_sounddevice_data`), a line in both `requirements/app-*`
  files, and a section in THIRD_PARTY_NOTICES.md (a test checks).
- **Loopback** ("what the computer is playing", which #15 asked for). On Windows it needs WASAPI
  loopback. Standard PortAudio builds may not offer it; `soundcard` or `PyAudioWPatch` do. On
  macOS it needs a virtual device such as BlackHole, whichever library is used. **This needs a
  spike before choosing the library.**
- macOS: `NSMicrophoneUsageDescription` in the bundle (the same gap as the camera's).

### How a performer sets it up

An **Audio** panel in the app's settings (host-wide): the input device (loopback where there is
one), an input trim, and four live meters. Then `~` → Source → **Audio · Low**.

### Tests

The analysis is a pure function, tested on synthetic buffers: a 100 Hz sine lights low and not
high, a 6 kHz sine the reverse, silence reads 0, and a full-scale sine's level reads 1. Peak since
last take keeps a one-block click. A stand-in stream feeds blocks to the analysis thread. Tests of
the real device skip without `sounddevice` or an input, as the MIDI tests skip without
`python-rtmidi`.

## Suggested order and rough size

| # | piece | size | why here |
|---|-------|------|----------|
| A | Measurements + Follower modulator (store, `Values`, patch format, OSC/MIDI, `~` panel source picker) | M (one PR) | everything else feeds it |
| B | **Tracker**: receiver sharing and subscribe, analysis thread, measurements, `view` overlay, dish, invert (NumPy only) | M | top priority; with A it already drives any parameter |
| C | Tracker outputs `mask` and `around` for field-driven parameters, the clean plate, Otsu, blob count (OpenCV) | S–M | the per-pixel liquid look |
| D | macOS camera (and later microphone) usage descriptions | S | Camera In needs it today; check on the Mac |
| E | DMX listener (Art-Net, sACN unicast and multicast), settings panel with monitor, DMX Followers | M | no new dependency, parser already spiked |
| F | DMX In module (texture service and pixel map) | S–M | when a show needs console pixel maps |
| G | Loopback spike, then audio input, analysis and panel | M–L | new dependency, permissions, loopback |
| H | Optical flow (`flow_x`, `flow_y`, `swirl`) for the Tracker | S–M | after the liquid rig has been tried |

A and B together give the first thing to try at a liquid light show: the blob moves the picture.

## Open questions for the user

1. **The Tracker's measurements first?** Are x, y, area, luminance and spread the right first
   set for the dish, or is movement (optical flow: how fast and which way the liquid swirls) more
   important than position for liquid light?
2. **The camera's view**: is the camera usually looking at the dish directly, or at the
   overhead projection the audience sees? Projected colour changes what "active" means (a hue
   key rather than a luminance threshold).
3. **Shaders in other modules**: are wires (`mask`, `around`) into field-driven parameters
   enough? Or should any module's shader be able to ask for tracker, DMX or audio uniforms, a
   `measurements` service its manifest opts into? That would reopen #15's rule that modules see
   only time and the beat.
4. **One modulator per parameter**: keep it, or allow an LFO and a Follower together (#38 put
   stacking out of scope)?
5. **A Follower in a Look** that points at a Tracker outside the Look's chain: follow it by
   instance id, by instance name, or drop it?
6. **DMX**: should the host answer ArtPoll (show up as a node, so consoles that send unicast
   find it), or only listen passively to broadcast and multicast? And when a sender goes
   silent: hold the last values, or fade to zero?
7. **Audio loopback**: is "what this computer plays" needed on both Windows and macOS, or is a
   line or microphone input enough to start? This decides the library.
8. **CI**: add `opencv-python-headless` to `requirements/ci.txt` so blob counts and flow are
   tested on Linux and Windows CI, or let those tests skip there?
9. **Words**: may GLOSSARY.md gain **Measurement** (a number an input keeps up to date) and
   **Follower** (a Modulator that follows one)?
