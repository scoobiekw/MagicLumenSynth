# Audio In: sound into light

`patches/audio_in.json` · **File > Open patch > Live input > Audio In: sound into light** · [All guides](README.md)

## What it teaches

**Audio In**: a source module that listens to one audio device and gives what it hears two ways:

- as **Measurements**, `Audio In/level`, `low`, `mid` and `high`, that **Followers** turn into
  movement, as the Tracker's do in the Modulation patch;
- as pictures in the layouts audio-reactive shaders read: **Spectrum** and **Wave** wired into an
  ISF shader's `audioFFT` and `audio` inputs (a Shadertoy shader's music channel takes one too).

What to look for, with music playing: **Spectrum** shows the sound's frequencies left to right,
bright where it is loud. **Grid** breathes with the bass, twitches with the highs and changes
colour with the mids. **Audio rings** pushes a ring outwards where the spectrum is loud, low notes
at the bottom and high ones at the top, with the waveform across the middle. **Output** adds the
two.

## How it's built

```
Audio In ──► (Measurements: Audio In/level, low, mid, high)
   │                │ Followers
   │      Grid (Pattern, polar grid) ◄── low: Zoom, high: Angle, level: Weight
   │                │
   │      Colour ◄── mid: Hue shift ─────────────────────► Mixer A ┐
   ├─ Spectrum ─► Audio rings (ISF: spectrum) ─────────────► Mixer B ┴► Output (Mixer, add) ──► Video Out
   └─ Wave ─────► Audio rings (ISF: wave)
```

| Module | Settings that matter | Modulators |
|---|---|---|
| **Audio In** | Device `settings`: the one chosen in the Audio settings; band edges 20, 250, 4000, 16000 Hz | publishes `Audio In/level`, `low`, `mid`, `high` |
| **Grid** (Pattern) | polar grid, Spacing 0.08, Weight 0.25, Count 12 | Followers: `low` → Zoom (Depth 0.15), `high` → Angle (Depth 0.08), `level` → Weight (Depth 0.3) |
| **Colour** (Color) | Saturation 1.5 | Follower: `mid` → Hue shift (Depth 0.4) |
| **Audio rings** (ISF, carried in the patch) | Gain 1.5, Radius 0.3 | its `spectrum` and `wave` inputs wired from Audio In |
| **Mixer** | mode add | |

## Why it's built that way

- **A device of its own.** Audio In listens to its own device, so two of them can listen to two
  (a band's mix and a microphone, say). `settings` follows the device in the Audio settings, so
  the patch hears something as soon as one is chosen there.
- **The left channel.** Of a stereo device it hears the left channel, not a mix of both, so a sound
  only on the right moves nothing. A mono device sounds the same on both.
- **Three bands, four edges.** The bands' edges are Audio In's parameters, kept in order: move
  edge 2 down to 120 Hz and only the kick drum moves **Grid**'s zoom.
- **A fixed scale, no automatic gain.** Each Measurement is 0..1 from -60 to 0 dBFS, so quiet
  music moves things less; the Followers' gain and Audio In's trim make up for a quiet input.
- **Short attacks, longer releases.** The bass and highs jump at once (attack 0.01 to 0.02 s) and
  fall back slowly, so a beat reads as a hit, not a flicker.
- **The shader reads the sound as data.** Spectrum and Wave are drawn across the canvas, a
  column a bin or a sample. An ISF `audioFFT` input reads the spectrum as a row of 512 bins and
  an `audio` input the waveform, 0.5 for silence, as ISF hosts give them; the patch carries the
  shader's text, so it opens on any machine. An FFGL plugin with an audio input takes Spectrum
  the same way.

## Try this

- Choose another device on **Audio In** (the list beside its Device), such as an output device
  "(what it plays)": then it hears what the computer plays.
- Add a second **Audio In** on another device and point **Colour**'s Follower at its `mid`.
- Wire **Wave** into a **Viewer** to see the waveform as the shader reads it.
- Open a MilkDrop or NestDrop preset (File > Add shader): it follows the patch's first Audio In,
  or the one its **Audio In** parameter names.
