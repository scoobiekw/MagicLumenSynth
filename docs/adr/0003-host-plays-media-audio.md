# 0003. The host plays media audio, to one device

Status: accepted (2026-12-10). Context: `docs/media-server.md`, section 3, "Media modules".

## Context

Media modules play video, stills and audio. No audio leaves the host today. Audio *in* is
planned as Measurements (modulation sources, step H, #123).

## Decision

- The host plays Media audio itself, to one output device. Each Media instance's level is a
  Parameter.
- The library is `sounddevice`, the one step H adopts for input, so there is one audio library.
- Audio is not a wire Kind: wires stay pictures and fields.
- When a Show has audio, the audio device's clock leads A/V sync, and video frames are picked to
  match it.

## Consequences

- Step H's choice of library must keep output streams possible (`sounddevice` does).
- A Media clip's soundtrack can also feed the audio Measurements.
- Packaging: `sounddevice` already needs its notices and build flags for step H.
