# Modulation sources: camera tracking, DMX in and audio

Status: **agreed design, partly built** (2026-12-09). The decisions were settled with the user,
question by question, on PR #111; the build is tracked in #114, one issue a step. Steps A
(Measurements and the Follower, #115) and B (the Tracker, #116) are built. `lumensynth/dmx.py`
is still a spike that nothing in the app uses.

Today the only **Modulator** is the LFO (`lumensynth/modulators.py`), following the **Master
clock**. This adds three kinds of input that drive parameters, and pictures where that fits:

1. **Camera tracking** (first). Oil, dye, ferrofluid and dry ice in a petri dish under a macro
   camera, for liquid light shows. The same module also watches the artist or the audience
   through a PTZ camera.
2. **DMX in**: Art-Net and sACN from a lighting console, for venues that have one.
3. **Audio**: level and three bands, from an input or from what an output device plays.

The rule throughout: input runs on threads of its own and writes to shared state. The frame
thread reads that state once a frame and never waits on I/O.

The user's rig, for reference:
- **Show computer:** Windows. The design covers macOS too, since many performers use Macs.
- **Cameras:** two oil cameras over dishes, and an NDI PTZ that can be aimed at the screen, the
  artist or the audience.
- **Audio:** sound goes through VoiceMeeter Banana, a software mixer used to set levels and add
  a highpass.

## 0. Measurements and the Follower

### Measurement

A **Measurement** is one number an input keeps up to date between frames. Each has a name, a
label and a polarity: unipolar (0..1) or bipolar (-1..+1). Examples: `audio/low`,
`Tracker 1/x`, `dmx/artnet/0/37`.

How it works:
- `lumensynth/measurements.py` holds a `Measurements` store with a lock of its own, never
  `Host.lock`. Input threads `offer(name, label, polarity)` what they can measure, then
  `publish({name: value, ...})` as values arrive.
- `Host.set_time` calls `take()` once a frame, beside `clock.reading()`, and gets a frozen
  snapshot. `graph.advance` hands it to every `params.Values`, as it hands the clock reading.
  Every modulator in a frame sees the same values, and the frame thread never waits.
- Where an input asks for it (audio does), `take()` gives the **peak since the last take**, so a
  hit that falls between two frames is not lost.

### Follower

A **Follower** is a Modulator that follows one Measurement. A parameter has **at most one
Modulator**, either an LFO or a Follower; stacking them stays out of scope.

| setting  | meaning |
|----------|---------|
| `source` | `lfo` (the default, so older patches load as they are) or a Measurement's name |
| `gain`   | multiplies the Measurement, 0..4; there is no automatic gain |
| `attack` | seconds to rise: a one-pole filter's time constant on the way up |
| `release`| seconds to fall: the same on the way down |
| `depth`  | -1..+1, as the LFO's |
| `min`, `max` | 0..1 along the parameter's curve, as the LFO's: the Window (default 0 and 1) |

- The applied value is `clamp(curve(norm(base) + depth x shaped))`, as an LFO's is, rescaled
  onto the modulator's Min..Max: `curve(min + (max - min) x clamp01(norm(base) + depth x
  shaped))`. With the defaults (0 and 1) that is the same; with Min 0.2 and Max 0.6 the value
  stays within 0.2..0.6 of the range, depth still scaling the swing inside it. A patch writes
  `min` and `max` only when they aren't the defaults, so older patches load and save as they were. A unipolar
  Measurement pushes the parameter one way from its base; a bipolar one swings it both ways.
  For example, Geometry's `position_x` (range -1..1), with base 0 and depth 0.5, follows a
  Tracker's `x` one-to-one.
- The filters run in `Values.advance` with the frame's `dt`, so each Follower shapes its own
  copy: one parameter can follow a band tightly while another follows it lazily.
- A missing Measurement reads 0. That covers a deleted Tracker, a library Group placed or swapped in
  where its Tracker isn't, or no audio device. The page shows the source as missing, and the setting is kept for
  when the input returns.
- A Follower names a Tracker by its **instance name**, not its id. So a library Group that carries one
  finds whichever Tracker of that name the patch has, and renaming a Tracker updates the
  Followers that follow it.
- **Saving and control** work as they do for LFOs:
  - In a patch: `mods: {"position_x": {"source": "Tracker 1/x", "gain": 1, "attack": 0.02,
    "release": 0.3, "depth": 0.5}}`. The patch format goes up by one, and older patches have
    no `source`.
  - Over OSC: `/lumensynth/<inst>/<param>/mod/source <name>` and the other `/mod/<setting>`
    addresses.
  - MIDI learn takes `gain`, `attack`, `release` and `depth`.
- **In the page:** the `~` panel gets a **Source** select. It lists LFO, then each input's
  Measurements grouped by input (Tracker 1, Audio, DMX), with their live values, from
  `/api/state`.

### Measurements out over OSC

Any Measurement can be switched on to be **sent out over OSC** on the existing feedback port, at
most 30 times a second, as `/lumensynth/measure/<name> <value>`. Resolume, TouchOSC or anything
else listening can then follow the liquid as well.

Built (#117): each Measurement on an input's panel has an **OSC out** switch, which sends
`/lumensynth/measure/send <name> <1|0>`. The patch keeps the switches by name in `measures_out`,
and an input's rename takes them with it. An OSC address can't hold a space, so a space (or any
of `#*,?[]{}`) in the name goes out as `_`: "Tracker 1/x" is sent as
`/lumensynth/measure/Tracker_1/x`. Values go out as of the last frame, through the feedback
sender's per-target cap, to the same targets as the parameter feedback.

### Triggers from Measurements

A Measurement crossing a level can **fire a Trigger**, such as a Take, a Group's Swap or an Auto. It
fires on the way up past `level`, and re-arms only once the Measurement falls back below
`level - gap`, so it doesn't chatter. Examples: the red dye covering 40% of the dish fires a
Take; the artist walking into the PTZ's view swaps a Group. Each such Trigger is a
host-level mapping, kept in the patch, beside the MIDI ones.

Built (#120): each Measurement's row on an input's panel has a **+ Trigger…** picker listing every
Trigger in the patch (a Group's Swap once per library Group; the deprecated Router look once per input and
library Group). Each mapping shows under the row
with its level and gap, and ✕ removes it; a new one starts at level 0.5, gap 0.05. A mapping
starts disarmed, so a Measurement already above its level when the patch loads or the mapping
is made fires only after it has fallen below `level - gap` and risen again: loading a patch
never fires anything. One Measurement can fire several Triggers, each at its own level.
A mapping also arms only on a settled Measurement (#190): after the patch loads or the mapping is
made, and again whenever a source in its Tracker's picture opens or reopens, the Measurement must
hold within `gap` of one value for a second before the mapping can arm (or, for one that never
holds still, such as an audio level, five seconds pass). So a camera starting up in a bright room,
or dark while its exposure settles, fires nothing, and a source that never sends (an NDI In with
no sender) doesn't stop its Tracker measuring the rest of its picture.
A mapping with **falls** ticked (#218) fires the other way: on the way down past `level`, re-arming
above `level + gap`. A Media's `remaining` falling past 5 fires a Take 5 s before its end. A Media's
Measurements are *clocked* (a play head, not a sensor), so a mapping on one needs no settling time;
opening a file restarts them, and a loop back to the start re-arms a falling mapping for the next pass.
A **Countdown**'s (scoobiekw/MagicLumenSynth#571) are clocked too: `<name>/pulse` is 1 for half a
second as each of its last ten numbers appears (with its `pulse_trigger` on), so a mapping on it at 0.5 fires ten
times, as 10 .. 1 appear: a flash, a Take or a once modulator's `mod/start`; `<name>/ended` rises
to 1 at zero, firing once; `<name>/remaining` is the seconds left. All three follow the real clock: its
**Test entrance** moves none of them.
Controllers reach the same through `/lumensynth/measure/trigger/add <name> <Trigger's address>
[<args>...]`, `.../set <index> <level> <gap> [<falls 1|0>]` and `.../remove <index>`. The patch keeps them as
`measure_triggers`, and renaming an input moves its mappings with it (`measure_triggers.py`).

### Glossary

GLOSSARY.md gains these two entries; "signal" stays on its avoid lists:
- **Measurement**: a number an input keeps up to date, such as a Tracker's x, an audio band or a
  DMX channel.
- **Follower**: a Modulator that follows one Measurement, with gain, attack and release.

### Tests

- `tests/test_lumensynth_modulators.py`: `Values` with a hand-made snapshot.
  - Step responses against worked examples: after one time constant, 63% of the way.
  - A missing source reads 0.
  - Polarity: a unipolar and a bipolar source each move the value as their polarity says.
  - Patches round-trip, and older patches still load.
- The Trigger mapping's gap, on a ramp up and down.
- The OSC send's rate cap, over loopback UDP (the OSC tests' way).

## 1. Tracker

### What it is

The **Tracker** is a module with a **Picture input**: whatever is wired into it, whether Camera
In (an oil camera), NDI In (the PTZ) or Texture In, or a picture prepared first (Geometry
cropping to the dish, Color lifting the dyes). Two Trackers on one camera simply take the same
wire. The CPU work is a host service, `"services": ["tracker"]`, since modules have no Python.

Its **key** says what counts as active:

| key | active pixels | for |
|-----|---------------|-----|
| `brightness` | over (or, with `invert`, under) the `threshold`; `auto` uses Otsu's threshold | a backlit dish; dark ferrofluid on a light table |
| `color` | within `tolerance` of a hue picked by clicking the dye in a Viewer showing the Tracker's picture; pixels with too little colour (the white backlight, greys) never match | one Tracker per dye |
| `motion` | luminance that changed from the frame before by over the `threshold` (`auto`: Otsu's; with `invert`, what stayed still); the analysis is always handed consecutive frames, so a slow analysis doesn't exaggerate it | the PTZ on the artist or the audience |

### Measurements

Each Tracker publishes these, named `<instance name>/<what>`:

| name | range | what |
|------|-------|------|
| `x`, `y` | -1..+1 | the active pixels' centroid (moments m10/m00, m01/m00), +x right, +y down (the shared contract) |
| `area` | 0..1 | the active share of the dish; across one Tracker per dye, which dye dominates |
| `luminance` | 0..1 | the mean luminance inside the dish |
| `spread` | 0..1 | the active pixels' RMS distance from their centroid, over the dish's radius |
| `blobs` | 0..1 | separate blobs, over a "most" parameter (step C) |
| `flow_x`, `flow_y`, `swirl` | -1..+1 | mean optical flow over the dish (Farneback at 160 px) and its curl: which way and how fast the liquid moves and turns, whatever the key. 2% of the frame's width a frame reads 1 on `flow_x` and `flow_y` (+y down); 0.02 radians a frame, clockwise on screen, reads 1 on `swirl`. 0 without OpenCV |

### Outputs

Shaders reach the tracking **only through wires and Followers**. No module gets new uniforms,
which keeps #15's rule that modules see only time, the beat, BPM and the bar.

- `picture` (Picture): what the `view` choice shows. One choice is the input; another is an
  overlay with the keyed area, the dish's circle and a crosshair at the centroid, which is what
  the performer tunes against.
- `mask` (Picture, step C): **the dye's own colour, with the keyed area as alpha** (edges
  feathered by `soften`: the key averaged over a disc of that radius, so the fringe takes the
  dye's colour, not the backlight's). It works as a matte in the Mixer, laying the liquid over a pattern. Its
  scalar reading also drives a **Field-driven parameter**, so the liquid pushes Interference's
  `path_offset` pixel by pixel.
- `around` (Coordinates, step C): each pixel's position relative to the centroid. Its scalar
  reading is the distance from the blob. Wired into `path_offset`, it bends the fringes into
  rings that follow the blob around the dish.

Inside its own pass the Tracker's service sets `vec2 track_centre`, `float track_area`,
`float track_luminance`, `float track_spread`, `float track_threshold` (the threshold in use:
Otsu's, with `auto`), `sampler2D track_plate` and `int track_plated` (the clean plate), and `sampler2D track_previous`
and `int track_has_previous` (the frame before, copied after each pass while the key is motion). The pass
keys the mask itself, at full resolution, with the same key the analysis uses: sharper than a
mask uploaded from the 320 px analysis, and nothing to hand back but numbers.

### Threading and hand-off

1. **Reading the wire back.** Each frame the Tracker's pass draws its input small, at most
   320 px wide, into an RGBA8 texture. The host reads it into a pixel buffer object
   asynchronously and maps it on the next frame, so `run_frame` never stalls on the GPU. That
   adds one frame of delay. A Tracker counts as **watched** (`on_air.py`), so its chain runs
   even when nothing on air shows it.
2. **Analysis runs on a thread per Tracker.** The frame thread hands over the newest small frame
   (latest only, behind a `threading.Condition`). The analysis thread measures it with
   `tracking.measure`. A slow analysis skips frames; it never queues them.
3. **Hand-off back.** The analysis thread publishes its Measurements to the store, and the
   frame thread reads the latest (with Otsu's threshold, for the shader) behind the Tracker's
   condition. The Tracker's settings are a frozen `Settings`, replaced whole by the frame thread when a
   parameter changes. Neither thread holds a lock across I/O, and the analysis thread never
   takes `Host.lock`.

**Cost:** the spike measures in NumPy alone in about **1.3 ms a frame** on the dev PC. Colour
keying is the same, in hue. Motion is a difference from the last frame. Blob counts
(`connectedComponentsWithStats`) and flow (`calcOpticalFlowFarneback` at 160 px) use OpenCV,
which the app already bundles.

**Latency:** the camera's own buffer (1 to 3 frames), plus one frame of readback, plus about
2 ms of analysis. That is around 60 to 90 ms in all, which suits liquids, and attack and release
smooth the jitter.

### Parameters

| parameter | what it does |
|-----------|--------------|
| `key` | brightness, color or motion |
| `threshold`, `auto` | the brightness level, or Otsu's automatic threshold |
| `invert` | active pixels are the dark ones |
| `hue`, `tolerance` | the colour key (set by clicking the dye in a Viewer showing the Tracker's picture, which sends `/lumensynth/<tracker>/pick x y`, or by hand) |
| `dish_x`, `dish_y`, `dish_radius` | leave out the rim and its glare |
| `soften` | feathers the mask's edge, a radius in half the picture's height (Measurements stay hard-keyed) |
| `most` | the blob count that reads 1 on `blobs` |
| `lost` | when nothing is active, x and y hold, or drift back to the center (`center`) |
| `view` | what the `picture` output shows |
| `clean_plate`, `clear_plate` | Triggers: keep the current frame as the background, so the brightness key measures the difference from it (dry-ice fog, uneven light), and forget it. The colour key ignores the plate: hue already ignores how bright the light is, and a dye that stays still is still there. The plate isn't kept in the patch |

### How a performer sets it up

1. **Add a Tracker.** In the node graph, wire a Camera In (or the PTZ's NDI In) into a new
   **Tracker** box. Add one Tracker per dye, all on the same wire.
2. **Tune it against the overlay.** Set `view` to overlay. Raise `threshold` until only the
   liquid lights up (or turn on `auto`), or set `key` to `color` and click the dye in a Viewer
   showing the Tracker. Drag `dish_radius` in until the
   rim's glare is gone; the crosshair then follows the blob.
3. **Drive parameters.** On any parameter, click `~` and set Source to **Tracker 1 · x**; give it
   depth and a lazy release. Or wire the Tracker's `mask` or `around` output into the Mixer or a
   parameter that takes a wire.
4. **Save the patch.** The Trackers and their keys are kept in it.

### Dependencies and packaging

- **No new package for the app.** OpenCV (`opencv-python-headless`) and NumPy are already
  bundled on both platforms for Camera In.
- **CI** adds `opencv-python-headless` to `requirements/ci.txt`, so blob counts, flow and the
  colour key are tested on every runner, not skipped.
- **macOS** needs `NSCameraUsageDescription` for Camera In, which a Tracker reads from. That is
  PR #112.

### Tests (no camera)

- `measure()` on synthetic frames: a disc at a known pixel gives its centroid, area as a share of
  the dish, dark-on-light with invert, the dish leaving out a corner glare, and spread growing
  with the disc. These are in the spike, `tests/test_lumensynth_tracking.py`.
- Then: a colour key separates two coloured discs; motion finds a moving disc and ignores a still
  one; flow on a shifted texture gives its direction.
- Through the headless Host:
  - a Tracker wired from a test pattern publishes its Measurements;
  - a Follower moves a parameter;
  - the `mask` and `around` outputs read as expected;
  - a slow stand-in analysis never holds up `run_frame`, and frames are skipped, not queued.

## 2. DMX in (Art-Net and sACN)

There is no console at the user's shows yet; this is for future venues. It comes after the
Tracker steps.

### Where it fits

- **Followers** on any channel, `dmx/<protocol>/<universe>/<channel>`, 0..1, with a `fine` option
  that reads a 16-bit pair. Channels can fire Triggers too (section 0).
- **A DMX In module.** Its service binds the watched universes as one `R8` texture, 512 wide and
  one row per universe, read with `texelFetch`:
  - It is not a 1D texture, because moderngl has no 1D textures.
  - It is not a UBO, because std140 pads a `float[512]` array to 8 KB a universe.
  - The texture is uploaded only on frames where something changed.

  The module's own pass maps channels to pixels: a `start` channel, 1, 3 or 4 channels a pixel,
  and columns and rows. A console's pixel-mapped effect becomes a Picture.

### Threading and hand-off (spiked in `lumensynth/dmx.py`)

- **Receiving.** One thread per protocol, each with a UDP socket on `0.0.0.0`, `SO_REUSEADDR`
  and a timeout so it can stop. Packets are parsed with `parse_artnet`/`parse_sacn`, which take
  the slots with `numpy.frombuffer`, and land in `Universes.put`.
- **Hand-off.** `Universes` keeps one 512-byte row per watched universe behind its own lock. The
  frame thread calls `take()` once a frame and gets a copy plus whether anything changed.
- **Listening only, by default.** The host takes broadcast, multicast (sACN joins
  `239.255.<hi>.<lo>` for each watched universe) and anything sent straight to it. An **Answer
  ArtPoll** switch, off by default, makes it reply to consoles looking for nodes, so they send
  Art-Net straight to it.
- **A sender that goes quiet:** the host **holds its last values**, and the monitor shows it as
  quiet, so a pulled cable never blacks out the show.
- **Merging:** for the same universe, sACN takes the highest priority and Art-Net takes the
  latest packet.
- Spiked and tested:
  - Art-Net's Port-Address (Net, Sub-Net and Universe).
  - sACN preview, stream-terminated and non-zero start codes are ignored.
  - A short packet keeps the channels it didn't carry.
  - A reader never sees half of one packet and half of another.

### How a performer sets it up

The **DMX** settings are host-wide, kept with the host's settings like the MIDI port, not in
the patch. They hold:
- the protocol: Art-Net, sACN or both;
- the network interface;
- the universes to watch;
- Answer ArtPoll;
- a **monitor**: a universe's 512 channels live, each sender's name or IP, and its packet rate.

Then, on any parameter, `~` → **DMX · Art-Net 0 · ch 37**, or add a **DMX In** box.

Built (#121): `DmxIn` in `dmx.py` listens, `settings.read_dmx`/`write_dmx` keep `dmx.json`, and
the app serves `/api/dmx`. Decisions made while building it:
- **Every channel of a watched universe** is a Measurement: `dmx/<protocol>/<universe>/<channel>`,
  and `.../fine` for the channel and the next as one 16-bit value (a Measurement of its own, so
  Followers and Triggers need nothing new). That is 1023 a universe, so `/api/state` lists the
  watched universes rather than their Measurements, and the Follower's Source list offers
  **DMX Art-Net 0: channel…**, then a Channel number and a **fine** switch.
- **Nothing listens while no universe is watched**: a show with no console never opens 6454 or
  5568, nor sees a firewall prompt for them.
- **The DMX pane** is in every layout, hidden until shown from the Window menu (it opens below
  the Master clock). Its monitor shows a universe's 512 channels 32 a row, brighter for more,
  with each sender's name (sACN's source name, else its IP), packets a second, and "quiet,
  holding its last values" once nothing has come for 2.5 s.
- **sACN merging** keys senders by their CID: the highest priority among senders not quiet wins.
- `--artnet-port` and `--sacn-port` listen elsewhere for one run (0: any free port), so a copy
  started by `tools/own_copy.ps1` never shares the user's copy's ports.
- `tools/dmx_send.py` stands in for a console when checking DMX in by hand.
- Not built here: firing Triggers from a DMX channel on the page (the OSC address
  `/lumensynth/measure/trigger/add` takes a DMX channel's name already).

Built (#596): **DMX learn**. A parameter's **MIDI** learn button learns a console's fader as it
learns a CC: click it, move the fader (about 4/255 or more; for a toggle, Trigger or button value,
push it up past half), and that channel drives the parameter. The mappings are the host's, kept
with the MIDI mappings in `midi_mappings.json` (`midimap.py`, `"port": "artnet"` or `"sacn"`,
`"message": "dmx"`), by target address, never in the patch, Presets or Looks.
- **Values**: a channel sets the parameter's `/norm` as a CC does (its curve, Range and glide), 0..255
  as 0..1, or with **16-bit** that channel (coarse) and the next (fine). A toggle is on above half
  and off below; a Trigger fires, and a button's value is set, as the channel crosses up past half.
  No min, max or invert of its own: the console scales.
- **Only changes apply.** Consoles resend every channel all the time, so a mapping sets its
  parameter only when its channel's value changes, and the first value heard is only recorded: at
  app start, when a quiet sender comes back, and just after a learn or a typed change. Opening the
  app or a console reconnecting never yanks the rig. No pickup: an LD's cue jumps the control.
- **One of each**: a parameter has one MIDI-or-game-controller control and one DMX channel; learning
  one kind replaces only that kind. One channel drives one parameter. The learn button shows both
  ("CC 7 · Art-Net 0/12") and its × clears both.
- **The DMX pane's Mappings** list each DMX mapping (target, protocol, universe, channel, 16-bit, ×),
  each editable, and a last row adds one by typing, for channels an LD gives over comms.
- **Watching**: learn hears the universes the pane watches; a mapping's universe stays heard even
  once taken off the pane's list (it isn't offered as Measurements then).
- **View > DMX input** (beside MIDI input and OSC input, kept in `inputs.json`): off, DMX mappings
  and DMX learn do nothing and **DMX IN OFF** shows in every window's header. Followers and DMX In
  boxes keep reading DMX: they are the patch's own wiring.
- No feedback goes to the console; TouchOSC follows a DMX change through OSC feedback. The OSC
  monitor lists each mapped change as "DMX Art-Net 0".

Built (#122): the **DMX In** module (`modules/dmx_in`, a Source) and its `dmx_in` service. Its
parameters: `protocol` and `universe`; `start` (1..512); `channels` (`mono`, `rgb`, `rgbw`, white
added to each); `columns` and `rows` (1..64); `order` (`rows`, or `snake`: every other row right to
left); `smoothing` (blend between pixel centres instead of sharp blocks; not `smooth`, a GLSL
keyword). Decisions made while building it:
- A map running past channel 512 carries on at channel 1 of the next universe, never splitting a
  pixel (170 RGB pixels a universe, as consoles' pixel mappers do), up to 32 universes; one that
  isn't watched reads black.
- Levels are display values (sRGB), decoded to linear light like any 8-bit colour coming in, so
  DMX 128 shows as mid-grey.
- The app hands its `DmxIn` to the host (`Host.dmx`); `DmxIn.take()` gives every watched
  universe's channels and a version, and the texture is written only when the version moves.

### Dependencies and packaging

- **No new package:** only the standard library's `socket` and NumPy.
- **Windows:** asks about the firewall on first listen, as it does for OSC.
- **macOS 15:** local network privacy may need `NSLocalNetworkUsageDescription` for multicast;
  to be checked on a Mac.
- **Port sharing:** another app on the same computer may hold 6454. Broadcast reaches both, but a
  packet sent straight to the computer reaches only one socket, and the monitor says when
  nothing arrives.

### Tests (no network)

- The parsers on packets built byte by byte, and `Universes`: 8 tests in the spike,
  `tests/test_lumensynth_dmx.py`.
- The listener over loopback UDP on an ephemeral port.
- The multicast group addresses, as a pure function.
- The ArtPoll reply's bytes.
- DMX In's pixel map through the headless Host.

## 3. Audio

### Where it fits

- **Measurements:**
  - `audio/level`, plus three bands: `audio/low`, `audio/mid` and `audio/high`.
  - Each is 0..1 on a fixed scale of -60 to 0 dBFS, with **no automatic gain** (#15).
  - Each Follower has its own gain, attack and release (#15).
  - The **band edges are host settings**, in the Audio panel. They default to 20–250 Hz,
    250 Hz–4 kHz and 4–16 kHz.
- **Audio In modules** (below) each have a device and band edges of their own, and draw the
  analysis as pictures for shaders that expect audio.

### Devices

**One list**: inputs, and output devices marked "(what it plays)".
- **Inputs come first.** On the user's rig, VoiceMeeter Banana's buses B1 and B2 appear as
  recording devices ("Voicemeeter Out B1"), so the mix as shaped in VoiceMeeter, highpass and
  all, is an input. That still needs confirming on that PC.
- **Output devices come after them** (scoobiekw/MagicLumenSynth#124):
  - On Windows, through WASAPI loopback, with `soundcard` (see "As built" below).
  - On macOS, through a virtual device such as BlackHole, which the performer installs. The
    macOS's own audio capture (macOS 13 and later, behind the screen-recording permission) is
    not used.

### Threading and hand-off

- **Capture.** The audio callback runs on the audio library's own thread and never blocks. It
  copies each block into a preallocated NumPy ring buffer and sets an event.
- **Analysis.** An analysis thread takes windows of 2048 samples with a Hann window, hopping 512
  (about 94 times a second at 48 kHz). It runs `numpy.fft.rfft`, sums the energy in each band
  and the RMS, converts to dB and then 0..1, and publishes the result as peak since the last
  take.

### How a performer sets it up

The **Audio** settings are host-wide. They hold:
- the device;
- an input trim;
- the three band edges;
- four live meters.

Then, on any parameter, `~` → **Audio · Low**.

**As built** (scoobiekw/MagicLumenSynth#123; `lumensynth/audio.py`, `settings.check_audio`):
- The **Audio pane** (Window menu; hidden until shown) holds the settings, kept in `audio.json`
  in the settings folder, and the four meters.
- The device starts as **None**: nothing captures, and macOS asks for the microphone only once a
  device is chosen. A device is kept by its name and PortAudio host API, since its index changes
  as devices come and go.
- **The list** has each input once per host API that offers it, best first: WASAPI (full names,
  the device's own rate), then DirectSound, MME and WDM-KS on Windows, and Core Audio on macOS.
  The stream opens at the device's own rate, on its first two channels, kept apart as left
  and right.
- **The left channel is the one heard** (#853): the Measurements, the pictures, MilkDrop presets,
  FFGL plugins and hosted shaders all read it, so a sound only on the right moves nothing. A mono
  device's one channel is both. (Before #853 the two were mixed to mono.)
- **Output devices** (Windows; scoobiekw/MagicLumenSynth#124) follow the inputs in a group of their own, each marked
  "(what it plays)", and are kept with `"kind": "output"` in `audio.json` (an older file without
  it reads as an input). What one plays is read through WASAPI loopback at the device's own rate
  (48 kHz where PortAudio doesn't list it; WASAPI converts), its first two channels as left and
  right, so it reads the sound after Windows' volume for that device. An output another program
  holds in exclusive mode won't open ("can't open ...: Error 0x8889000a"): VoiceMeeter can hold its
  A1 device that way (it did on the show PC), so free it there, or choose a VoiceMeeter bus
  input (B1, B2) instead.
- **macOS: BlackHole.** Install BlackHole (https://existential.audio/blackhole/; 2ch is
  enough), then in Audio MIDI Setup make a **Multi-Output Device** of your speakers and BlackHole
  and choose it as the Mac's output (or as the playing app's). BlackHole 2ch then appears in the
  Audio pane as an input under Core Audio, carrying what the Mac plays; choose it there. macOS
  asks for the microphone the first time, as for any input. Not yet tried on a Mac.
- **dBFS is sine-referenced** (AES17): a full-scale sine is 0 dBFS, so its level reads 1, and so
  does the band it is in (the band power is scaled by Parseval to match). The input trim, -24 to
  +24 dB, is added before the scale.

### Audio In modules

**As built** (scoobiekw/MagicLumenSynth#384; `lumensynth/audio_host.py`, `modules/audio_in`):
- **Audio In** is a Source with a device of its own, so two of them can listen to two devices.
  Its `device` names one as the list beside it shows it: an input by name, an output device
  with "(what it plays)" after it. `settings`, as it comes, listens to the device chosen in the
  Audio settings; empty is none.
- **Measurements** `<instance name>/level`, `low`, `mid` and `high`, as the Audio settings' are
  (the same fixed scale, peak since the last take), and its waveform as `<name>/wave`. Its band
  edges are its parameters `edge_1` .. `edge_4` (kept in order) and its trim is `trim`.
- **Pictures**: Bands (red low, green mid, blue high, alpha level); Spectrum, the first 512 bins
  of each 2048-sample window across (0 to about 12 kHz at 48 kHz), each bin on the same fixed
  scale, peak since the last frame; Wave, the latest 512 samples across, 0.5 silence. Each is
  drawn at the canvas's size with every row the same; a hosted shader's audio input reads its
  own size (shader_host.py).
- **FFGL plugins**: a plugin's FFT buffer (an FFGL buffer parameter for audio) is an audio input
  on its module, "<name> (Spectrum)". Wired from an Audio In it gets every bin of the window,
  0 Hz to half the device's rate, spread over the buffer's elements (each the loudest bin in its
  stretch), on the same 0..1 scale as Spectrum, and the plugin is told the sample rate; wired
  from Wave, the Wave's samples; from any other picture, its middle row's red across; unwired,
  silence. Only elements that changed are sent each frame (ffgl_host.py).
- The Audio settings and their `audio/*` Measurements are unchanged, so patches from before
  open as they did.

**The raw sample tap.** Each Audio In's `AudioIn` (`audio_host.AudioInService.audio`) keeps the
last 2^18 samples of each channel (about 5.5 s at 48 kHz) at its device's rate, for features such as audio
embeddings that need the sound itself (nothing in the graph reads it yet):
- `samplerate`: the device's rate (None while it captures nothing);
- `read(n)`: the left channel's latest `n` samples, oldest first, float, full scale ±1;
- `read_stereo(n)`: the left's and the right's latest `n` together, a (2, n) array, for a host
  service that needs both;
- `subscribe(fn)`: `fn(samples, samplerate)` on the analysis thread with each 512 new samples of the
  left channel (a copy); it returns the function that unsubscribes. Keep `fn` short: it holds up the analysis.

### Dependencies and packaging

- **`sounddevice`** (PortAudio; MIT), whose Windows and macOS wheels bundle PortAudio. Each build
  needs `--collect-all sounddevice`, the package in both `requirements/app-*` files, and its
  section in THIRD_PARTY_NOTICES.md (a test checks).
- **`soundcard`** (BSD-3-Clause; Windows only) for WASAPI loopback (scoobiekw/MagicLumenSynth#124): `--collect-all
  soundcard` in the Windows build (its cffi declarations are data files), the package in
  `requirements/app-windows.txt`, and its notices section.
  - **Why `soundcard`.** The spike on 2026-12-10: `sounddevice`'s PortAudio lists no loopback
    devices. `soundcard` and `PyAudioWPatch` both read each output's loopback, and both read a
    -20 dBFS tone played to an output as -20.0 dB. `soundcard` is pure Python (cffi, which
    `sounddevice` already brings), by `sounddevice`'s author, with its own PyInstaller hook, and
    gives zeros while an output plays nothing (WASAPI sends no packets then: PyAudioWPatch's
    callback stops, so the meters would freeze). `PyAudioWPatch` is a second, compiled fork of
    PortAudio. `soundcard` reads by polling, so LoopbackStream reads every 5 ms from a 50 ms
    buffer: a few percent of one core.
  - **COM.** `soundcard` enters COM's multithreaded apartment when imported, and its import
    fails on a thread already in it, so `audio.py` imports it on a fresh thread, and every
    thread that calls it (listing, reading) enters the apartment itself: on a thread that
    hasn't, its calls fail with CO_E_NOTINITIALIZED (0x800401f0).
- **macOS:** `NSMicrophoneUsageDescription` in the bundle, as PR #112 does for the camera.

### Tests

- The analysis is a pure function, tested on synthetic buffers:
  - a 100 Hz sine lights low, not high, and a 6 kHz sine lights high, not low;
  - moved band edges move what lights;
  - silence reads 0, and a full-scale sine's level reads 1;
  - peak since the last take keeps a one-block click.
- A stand-in stream feeds blocks to the analysis thread.
- Device tests skip where there is no library or device, as the MIDI tests do.

## Order and rough size

| step | what | size |
|------|------|------|
| A | Measurements and the Follower: store, `Values`, patch format, OSC and MIDI, the `~` panel's Source, glossary | M |
| B | Tracker: Picture input and asynchronous readback, the analysis thread, brightness key, x, y, area, luminance and spread, overlay, dish | M |
| B+ | Measurements out over OSC | S |
| C | Tracker: colour key (pick a dye in the overlay), `mask` in the dye's colour, `around`, `soften`, clean plate, Otsu, blob counts; `opencv-python-headless` in CI | M |
| D | Tracker: motion key and optical flow (`flow_x`, `flow_y`, `swirl`), for the PTZ | S–M |
| E | Triggers from Measurements crossing a level | S |
| F | DMX in: listeners, Answer ArtPoll, hold on silence, the settings panel and monitor, Followers | M |
| G | DMX In module: the texture service and pixel map | S–M |
| H | Audio from inputs: `sounddevice`, analysis, band edges in settings, the panel | M |
| I | Audio from output devices: the WASAPI loopback spike, then the build (MagicLumenSynth#124: `soundcard`; BlackHole on macOS) | S–M |

A and B together give the first thing to try at a show: the blob moves the picture. The macOS
camera permission is PR #112.

## Ideas for later

- The dish's **dominant colours** as Measurements, with a Follower for colour parameters (a
  Color tint following the oil's palette).
- A 64-band audio spectrum for shaders.
