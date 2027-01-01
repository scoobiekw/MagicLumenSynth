# Media server: a canvas, a timeline and media, on top of the patch

Status: **direction agreed, nothing built** (2026-12-10). This is for a later major version.
The user settled the direction question by question; the decisions are ADRs 0001-0004 in
`docs/adr/`, and section 7 lists them. What it asks of the next few releases is small: see
"Plumbing worth laying soon".

**The timeline is deferred to a show controller** (2026-12-13, ADR 0009, #324). Chataigne (or
another show controller) runs the show: its sequences and cues drive the Transport and the
patch over OSC, and it reads the patch through OSCQuery. Steps 5, 6 and 9 below are deferred.
The `show` name stays reserved in the patch. The rest of this plan (the Compositor, Media,
the Transport, input regions) stands.

Today MagicLumenSynth is a modular live instrument. A **Patch** of **Instances** joined by
**Wires** makes the **Composition**, which goes out through **Outputs** in time with the **Master
clock**. The user wants an optional second way of working, the way a media server works:

1. **A canvas with objects in Z order.** Several objects sit on the canvas, each placed, and they
   are drawn back to front.
2. **Outputs smaller than the canvas.** An Output covers part of the canvas, and the Outputs
   window shows which part. This is how projectors and LED walls are mapped.
3. **A timeline** whose layers match the Z order.
4. **Media modules** that play video, audio or stills. Each has a total run time (TRT), and so
   does the show.

The media-server mode is a way of *using* the host, not a second host. A show built on the
timeline must still be a patch that OSC, MIDI, Modulators, Groups and the node graph can reach.

## 1. How things work today, and where it would pinch

| today | file | what it means here |
|-------|------|--------------------|
| Every wire is one RGBA32F texture at the canvas size; each instance is one full-canvas pass; shaders read inputs with `texelFetch` at `gl_FragCoord` | `graph.py` | The module contract assumes every picture is the canvas, pixel for pixel. An object is a full-canvas picture with transparent black round it. At 4K one wire is 127 MiB (32 MiB at 1080p), so twenty layers of 4K is 2.5 GB of wires. |
| Source modules (Texture In, NDI In, Camera In) receive a frame of any size on a thread and sample it into the canvas with `fit` | `receives.py`, `services.py` | The pattern for media playback is already here: a thread delivers the newest frame, the frame thread never waits, and the module places it. |
| Placement is an Effect: Geometry has `position_x/y`, `scale`, `rotate`, `pivot` | `modules/geometry` | An object's placement can be expressed today, but as one more full-canvas pass per object. |
| Combining is the Mixer (two pictures, `blendLayers()` from Magic Moire Studio) and the Routers (pick one) | `mixer`, `routers.py` | There is no "N pictures over each other in order". Z order today is the shape of a chain of Mixers. |
| Outputs (Video Out, Full Screen) are modules that send their wired picture at the canvas size, or a Mapping's or Combine's own size when wired straight from one (scoobiekw/MagicLumenSynth#427); Full Screen scales it to the display (`fit`, `fill`…) | `sends.py`, `screens.py`, `services.py` | An Output sends the whole picture it is given. The **Mapping** spec (#64, build #65-#72) already adds an Output at the projector's own resolution, whose surfaces each take an *input region* of the canvas. That is idea 2. |
| `Host.time` is seconds that only move forward. The master clock gives a continuous beat, BPM and beats per bar. Rate parameters, glides and LFOs *accumulate* on that time | `host.py`, `clock.py`, `params.py` | There is no show position, play/pause, locate or cue point. Because rates and glides accumulate, the picture at a moment depends on its history, so a timeline cannot "jump to 2:30" and reconstruct the picture by setting values alone. |
| Only what is on air or watched runs; the rest idles, soon without a picture of its own (ADR 0018), while its time moves on | `on_air.py` | Very useful for a timeline: a clip that isn't on the timeline right now isn't on air, so it costs no GPU. |
| A patch is JSON; the host keeps fields it doesn't know and writes them back. Instances keep unknown fields too (the node graph's `position`, the planned `mapping`) | `host.py`, `patch.py` (format 5) | There is room for a timeline section now, without a format bump. |
| No audio leaves the host. Audio *in* is planned as Measurements (modulation sources, step H, #123), with `sounddevice` | `docs/modulation-sources.md` | Media audio needs an audio output path that doesn't exist. Step H's library choice can serve both. |
| "Scenes: no; Looks, Takes and patches cover them" | #15 | A timeline with cues is a form of scenes. That decision was made for live performing; a timeline mode reopens it for shows. |

## 2. Prior art, briefly

- **Watchout**: a large *stage* with *displays* placed on it as rectangles. That is idea 2
  exactly. A main timeline with layers; media cues with their own durations; auxiliary timelines
  started by cues; control cues (pause, jump).
- **disguise**: a timeline of tracks, each a stack of layers. Content is mapped to *screens* (3D
  surfaces) and the screens to projectors. It has sections, cue points, and can chase timecode.
  Generative layers keep running while the timeline is stopped.
- **Millumin**: a dashboard of layers (like Resolume) where any column can open as a timeline.
  Layers are placed on a canvas larger than the outputs, and outputs take parts of it.
- **Resolume Arena**: layers drawn bottom to top; clips with their own transport, synced to BPM
  or not. No show timeline. Advanced Output's slices take an *input selection* of the
  composition, which is where #64's input region came from.
- **QLab**: a cue list with a Go button, not a free-running timeline. Video cues have a layer
  number (Z) and geometry on a *stage*; fade cues change them over time; audio is first-class.
- **TouchDesigner**: one network; Composite TOP stacks layers. A global timeline gives
  play/pause/range. Movie File In plays files with an index that can be driven from anywhere.

What they share:
- Z order is **one ordered list** of layers. Placement belongs to the layer, not the content.
- Outputs **take a region** of a canvas that can be larger than any one of them.
- A show has a **transport position separate from wall time**. Generative content keeps running
  from wall time while the transport stops or jumps.
- Media is decoded on threads to the position the transport asks for. Show systems favour
  GPU-friendly codecs: HAP, or the server's own (DXV, NotchLC).

## 3. Candidate architectures

The four ideas split into **space** (1, 2) and **time** (3, 4). Space has two real candidates.
Time has two, and either combines with either.

### Space A: a Stage compositor after the patch

A host-level **Stage**, outside the graph, holds an ordered list of layers. Each layer names a
picture (an instance's output, or a media file played by the Stage itself) and has a placement:
rectangle, rotation, opacity, blend mode and visible. The Stage draws them into a stage-sized
picture, back to front. Outputs and Mappings take regions of the Stage.

- **For:**
  - A layer can sample its source at the source's own size, so a 4K clip in a small rectangle
    costs no canvas-sized wire.
  - The UI model matches Watchout and Millumin directly.
  - Many media layers stay cheap.
- **Against:**
  - It is a second rendering model beside the graph, with its own control path, its own
    parameters and its own idle rules.
  - Layer properties would not be Parameters, so OSC, MIDI learn, Modulators, glide, Presets and
    Groups don't reach them, unless all of that is built a second time.
  - Effects on the whole stage need the Stage back in the graph as a source, which creates a
    loop between the two models.
  - Blend modes must still agree with `blend.py`, a second place to keep in step.

### Space B: layers as a Compositor module in the graph (recommended)

A new module in the Router and Mixer family, the **Compositor** (name to settle). Its picture
inputs grow (as the Matrix router's do). Input *n* is layer *n*. Z order is the Compositor's
own order, starting as input order (the higher the number, the nearer the front; ADR 0001 as
amended by #202). Each input has per-port parameters:
- `x`, `y`, `width`, `height` (canvas-relative, 0..1, +y down) and `rotate`;
- `opacity`, `blend` (Magic Moire Studio's `blendLayers()` modes) and `visible`.

One pass samples each visible input through its transform and composites them in order, in
premultiplied linear light, as wires already carry. The canvas view is an *editor pane* over a
Compositor instance, as the Mapping editor (#66) is over a Mapping. Media modules are source
modules, and an Output or Mapping takes regions of the Compositor's output.

- **For:**
  - One model. Every layer property is a Parameter, so OSC addresses, MIDI learn, Modulators,
    Followers, glide, Presets, Groups and TouchOSC come for free.
  - The node graph still shows the truth: the media-server view is another window onto the same
    patch.
  - Idle rules fall out of `on_air.py`: a hidden layer reads nothing, so its chain idles.
  - Z order is one list kept with the instance; reordering changes it in place and compiles nothing.
  - Effects after compositing are ordinary Effects wired after it.
- **Against:**
  - Each layer still arrives as a canvas-sized wire, so memory grows with layer count (the
    127 MiB-at-4K figure). Media modules soften this: they sample the file's frame straight into
    place, so a clip needs one canvas pass, not two. A cheaper wire format (RGBA16F, half the
    memory) may be needed for big shows. That is a graph-wide change worth a spike of its own,
    not part of this.
  - Per-port parameters exist only on *growing outputs* (the Matrix's `output<n>`). Growing
    *inputs* need them too. That is a moderate change to `manifest.py` and `graph.py`.
  - Twenty layers means 140 or more parameters on one instance. The Parameters pane needs to
    show one layer at a time.

The difference between A and B is mostly the parameter system. B keeps one. A trades it for
native-size sampling, which B can get back later with a cheaper wire format.

### Time T1: the timeline owns the clips (Watchout, disguise)

Tracks hold clips with a start and a length. A clip *is* content: a media file or a Group, which
the timeline creates and destroys as the playhead moves. Track order is Z order.

- **For:** it is the mental model of a media server; TRT falls out.
- **Against:** the patch becomes something the timeline generates. Instances appear and vanish
  by time, so live edits, MIDI mappings by instance name and the node graph all have to cope
  with a patch that changes shape every few seconds.

### Time T2: the timeline drives a fixed patch (recommended)

The patch holds every instance the show needs, and the timeline only *drives* them. A **Show**
section in the patch has:
- a transport;
- tracks that map one to one to a Compositor's inputs (so layers match Z order, as asked);
- per track, clips. A clip is a span of time during which one chain feeds that layer. The track
  is in effect a Bus router whose Program the timeline sets, so a clip off the timeline is idle;
- per track, lanes of keyframes on any parameter (by its OSC address) and cue points that fire
  Triggers (Take, a Group's Swap, play a media module).

- **For:**
  - Everything the timeline does is something the control path already does: set a value, fire
    a Trigger. It can be tested headless through `Host`, as everything else is.
  - Live performance and the timeline mix. A performer can ride a fader over a running show, and
    a Follower can still move a layer.
  - The patch keeps its shape, so MIDI maps and OSC addresses stay put.
- **Against:**
  - A long show has many instances in one patch. Idle costs no GPU, but every instance's
    compiled program and wires stay allocated.
  - A clip becomes "an instance plus a span", which is less direct than dragging a file onto a
    track. The UI has to hide that: dropping a file on a track adds a Media instance and wires
    it in.

### Time underneath both: a Transport beside the Master clock

Either way, time needs a second axis:

- **Host time** (`Host.time`, seconds) keeps moving forward and never jumps. Glides, rate
  parameters, LFOs, Followers and generative content run on it, exactly as now.
- The **Master clock** stays the music: beat, BPM, bar.
- A new **Transport** (a show position) can stop, play, locate, loop and run at a rate. Media
  positions and the timeline's keyframes follow it. It may also follow the Master clock, or an
  external timecode.

Seeking only sets **absolute** things: keyframed values, which clip is on, and media positions.
Accumulated things carry on from where they are, as disguise does with generative layers. That
keeps the patch's rule "a patch loaded at t runs as if it had run since 0 s" true for host time.
It also avoids the impossible job of replaying history on a seek.

### Media modules

A **Media** module (video and stills; and audio, if that is in scope) is a source module with a
`media` service, as Camera In has `camera`:
- A decode thread produces the frame for the position it is asked for, and the frame thread
  takes the newest one ready, never waiting. This is `receives.py`'s pattern.
- **Host-owned state**, not shader state:
  - the file, its duration (its TRT), in and out points, loop mode and speed;
  - its *position*, advanced on the Transport (or on host time when it is free-running, like a
    Resolume clip).
  A locate on the Transport sets the position, and Triggers play, pause and cue it.
- It publishes `position`, `remaining` and `duration` as **Measurements**, so a Follower can
  follow a clip's progress, and a Trigger from a Measurement (step E, #120) can fire when a clip
  ends.
- **Decoding** options: PyAV (FFmpeg; licence and packaging to check), OpenCV's `VideoCapture`
  (already optional for Camera In, but poor at seeking), or HAP decoded on the GPU (DXT
  textures) for big files. A spike decides, measured on the show laptop as #17 and #37 were.
- **Audio** has no path out today. The likely route is `sounddevice` output streams (the
  library step H, #123, adopts for input) to one device, with each Media instance's level as a
  parameter. Audio would not become a wire Kind: wires stay pictures and fields. Media audio
  could also feed the audio Measurements, so a clip's soundtrack drives the visuals.
  - A/V sync needs one clock. With audio, the audio device's clock usually leads and video
    frames are picked to match it. Without audio, the Transport is the clock.

### Outputs smaller than the canvas

This is **#64's input region**, and nothing new is needed for it as a concept. In a media-server
show:
- the canvas (`"canvas"` in the patch) is the whole stage, for example 5760×1080 for three
  projectors;
- each Mapping takes its part with a surface's input region;
- the Outputs window draws every Output's region over the canvas, as Watchout draws its displays.

Two questions remain:
- whether plain Video Out and Full Screen also get an input region (a one-surface Mapping with
  no warp), so an LED processor fed over Spout needs no Mapping;
- how much a big canvas costs. A 5760×1080 RGBA32F wire is 95 MiB, so the cheaper wire format
  comes up again.

## 4. Direction (agreed)

**Space B with Time T2, on a Transport** (ADRs 0001 and 0002). In short, the media server is a *view* of a patch:
- a Compositor module holds the layers;
- a Show section in the patch holds a timeline that drives them (deferred: a show controller
  runs the show instead, ADR 0009);
- Media modules are sources whose position follows the Transport;
- Mappings take regions of the canvas.

It keeps one model, one control path and one test seam (`Host`). Its cost is wire memory, which
is a known lever.

## 5. Plumbing worth laying soon

Each of these is small and useful on its own, and each keeps a door open.

| what | why now | size |
|------|---------|------|
| **Keep `time` as host time.** Document in `graph.py`'s shader contract that `time` never jumps or stops, and that a show position, when it comes, is a separate uniform. | Stops a future module from using `time` as a playhead, which would break on the first locate. | XS |
| **A Transport object beside `MasterClock`**: position (s), playing, rate, and `locate`. Free-running by default, not yet in shaders or the UI. OSC under `/lumensynth/transport/…`. **Built (#327):** `transport.py`, with loop and length; a Media follows it with `follow` and `start_at`. | Media modules and cue points need it. Building it first lets it be tested headless and gives the clock pane a home for a TRT readout. | S |
| **Patch room for a `"show"` section.** Unknown top-level fields already survive a save, so this is only reserving the name, and a load test that a `show` section round-trips. **Done (#332):** `tests/test_lumensynth_patches.py`. The name stays reserved while the timeline is deferred (ADR 0009). | So no one claims the name for something else. | XS |
| **#65's input region as a shared idea** (ADR 0004). Spell the region (`from`, frame-relative 0..1, +y down) once, and give Video Out and Full Screen it as an optional instance field. Make `SendService`'s texture size per Output, not `graph.size`. | #65 is being built. If its region is Mapping-only, idea 2 later means a second, different region. | S, inside #65 |
| **Per-port parameters on growing inputs**, not only outputs. | The Compositor needs it; so might a Mapping's per-input settings. It is generic graph work, best done when the first module asks for it. | M, when needed |
| **Pick step H's audio library (#123) with output in mind** (ADR 0003). `sounddevice` does both; a loopback-only choice would not. | Avoids a second audio library later. | XS (a note on #123) |
| **Media position and duration as host-owned state, published as Measurements.** Design the Media module's state this way from the first spike, even before a timeline exists. | A free-running clip module is useful live, and it needs no timeline to ship. | M (the module) |

Not now: the Compositor itself, the canvas editor, audio output and a cheaper wire format.
Each is its own spec when the major version starts. The timeline is deferred to a show
controller (ADR 0009).

## 6. Order and rough size, when the time comes

| step | what | size |
|------|------|------|
| 0 | Plumbing above (Transport, `time` contract, `show` name, shared input region) | S |
| 1 | Spike: video decode on the show laptop (PyAV vs OpenCV vs HAP), 4K and 1080p, seeking | S |
| 2 | Media module (video and stills): decode thread, host-owned position, Measurements, Triggers | M |
| 3 | Per-port parameters on growing inputs; the Compositor module | M |
| 4 | Canvas editor pane: layers on the canvas, Output regions drawn over it | M–L |
| 5 | ~~Show section and timeline model: tracks to Compositor inputs, clips as spans, keyframes, cue points, Transport-driven~~ deferred: Chataigne (or another show controller) drives the Transport and the patch over OSC and OSCQuery (ADR 0009) | ~~L~~ |
| 6 | ~~Timeline pane~~ deferred: Chataigne (or another show controller) drives the Transport and the patch over OSC and OSCQuery (ADR 0009) | ~~L~~ |
| 7 | Audio output: device, Media audio, sync | M |
| 8 | Spike: RGBA16F wires (memory and precision against the Pattern and Mixer tests) | S–M |
| 9 | ~~Timecode chase (LTC; MTC is out of scope) and following the Master clock in bars~~ deferred: Chataigne (or another show controller) drives the Transport and the patch over OSC and OSCQuery (ADR 0009). Chataigne chases LTC and joins Link | ~~S–M~~ |

## 7. Decisions (2026-12-10)

Put to the user as questions and answered:

| question | decision | ADR |
|----------|----------|-----|
| Layers: a Compositor in the graph, or a Stage outside it? | Compositor in the graph | 0001 |
| Does the timeline drive a fixed patch, or own the clips? | It drives a fixed patch | 0001 |
| Scenes (#15 said no)? | Still no: Cues fire existing Triggers, keyframes set values | 0001 |
| Time base | Seconds by default; a Show can lay out in bars on the Master clock instead | 0002 |
| Playback style | A free-running timeline whose Cues can hold until Go | 0002 |
| Audio | The host plays Media audio to one device, through `sounddevice` | 0003 |
| Outputs smaller than the canvas | One input region, shared by Mapping, Video Out and Full Screen | 0004 |
| Glossary | Compositor, Transport, Show, Cue, Media and Clip are added | - |
| A Compositor's inputs in the UI | Layers; Magic Moire Studio's sense becomes **Pattern layer** (#202) | - |
| Build the timeline, its pane and timecode chase in the app? (2026-12-13, #324) | No: a show controller (Chataigne) runs the show over OSC and OSCQuery; the `show` name stays reserved | 0009 |

Still open:
- the video decoder (spike, step 1).
