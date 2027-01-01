# 0009. A show controller runs the show; the in-app timeline is deferred

Status: accepted (2026-12-13), amended by 0020 (the app has a cue list). Context: #324 (Chataigne as show controller), `docs/media-server.md`
section 6, steps 5, 6 and 9. Amends 0001 and 0002 where they assume the Show is built in the app.

## Context

`docs/media-server.md` planned a timeline inside the app: a Show section in the patch (step 5),
a timeline pane (step 6) and timecode chase (step 9). Each is large. A timeline editor with
automation curves, a cue list with Go and hold, and LTC chase already exist in show
controllers.

#324 studied [Chataigne](https://benjamin.kuperberg.fr/chataigne/), which is open source and,
like the app, GPL-3.0. It has sequences with Mapping (automation) and Trigger (cue) layers, a
cue list, LTC chase and send, Ableton Link, a state machine, and a generic OSCQuery module.
A Chataigne sequence drove the app over plain OSC on the first try. Measured since then, with
both programs on one PC:
- the Transport followed a Chataigne sequence within a frame (#327);
- 10 minutes showed no drift: a steady 7.5 ms offset (#327);
- 500 messages a second cost no frames (#329).

## Decision

- **A show controller runs the show.** Chataigne is the one we document and test against.
  It drives the Transport and the patch over OSC, and reads the patch through OSCQuery (#326).
  Others that speak OSC and OSCQuery could stand in, such as ossia score, QLab or TouchDesigner.
  Nothing in the app depends on Chataigne.
- **Deferred:** the Show timeline model (step 5), the timeline pane (step 6) and timecode chase
  (step 9). Reopen them only if a real show finds something a show controller can't do.
  Timecode means LTC into the show controller; MTC is out of scope (the maintainer, on #332).
- **The `show` name stays reserved** in the patch: a top-level `show` section is kept and
  written back, so nothing else claims it (a test checks).
- **What stays in the app:** everything that must land on a frame or a beat, or that a
  performer plays by hand:
  - the **Transport** (0002), which a show controller drives;
  - **quantize**: quantized Triggers, Takes and Router cuts land on the Master clock's beat or
    bar;
  - **glides** and **fades** (Autos);
  - **Modulators** (LFOs and Followers);
  - **Media play heads**: the controller sends play and locate, and the app runs each play head
    frame-accurately on the Transport;
  - Presets, Groups, Swap and Salvos, as named things to recall;
  - the Master clock and Link, and MIDI learn and feedback.
- **What the app builds instead is the bridge:**
  - the OSCQuery server (#326);
  - the Transport's OSC (#327);
  - setting a value without its glide (#328);
  - OSC under a timeline's load (#329);
  - a how-to page with an example project (#330).

  A Chataigne custom module for multi-argument verbs (#331) comes only if OSCQuery leaves real
  gaps.

## Consequences

- No timeline editor, cue list or timecode decoder to build and keep up. The app's work on
  shows is its OSC and OSCQuery surface, which every controller uses.
- Cues from outside land within about a frame, not on the frame. What must land exactly is
  quantized in the app: a cue fires a quantized Trigger, and the app lands it on the beat.
- A show is two files: the patch, and the controller's project (a Chataigne `.noisette`).
  The show machine runs both. Chataigne starts headless with its project
  (`Chataigne -headless <project>.noisette`). The patch still plays on its own if the
  controller stops.
- With Chataigne on a second computer, the two clocks drift apart by tens of ppm. Cues that
  re-send `locate`, or LTC into Chataigne, correct it (#327).
- 0001 and 0002 still hold for the patch's model, the Compositor, Media and the Transport.
  Their Show, Clip and Cue are now the show controller's: a sequence, a span on a layer and a
  cue there. The terms stay in GLOSSARY.md for the reserved `show` section.
- Users who want a timeline inside the app don't get one. The example Chataigne project and the
  how-to page (#330) cover most of that need.
