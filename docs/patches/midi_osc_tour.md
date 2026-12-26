# MIDI and OSC: the TouchOSC layout's tour

`patches/midi_osc_tour.json` · **File > Open patch > Control and timing > MIDI and OSC: the TouchOSC layout's tour** · [All guides](README.md)

## What it teaches

**Playing the app from a controller.** MagicLumenSynth ships a TouchOSC layout for a tablet
(README, "TouchOSC layout"). This patch is built for it: every control on the layout has something
to do, and the same addresses are what a MIDI controller learns with **MIDI Learn**.

What to look for: two Bus routers with three **Groups** each (built-in ones from the Group
library), a Mixer between them, and Video Out. On the tablet, the Program and Preview rows show
three buttons, the Take button lights while a Take waits for its beat or bar, and the Blackout
takes every Output to black while the Viewers keep playing.

## How it's built

```
Fringes, Rings, Grid    ──► Router A (Take on the beat) ──► Mixer A ┐
Spirals, Grid, Rings    ──► Router B (Take on the bar)  ──► Mixer B ┴─► Mixer ──► Video Out
```

| Control on the layout | Address | What it does here |
|---|---|---|
| Router A / B: Program, Preview | `/lumensynth/routera/program 2`, `/lumensynth/routera/preview 3` | which Group is on air, which is lined up next |
| Take | `/lumensynth/routera/take` | swap Program and Preview at the Router's Quantize: Router A on the beat, B on the bar |
| Quantize | `/lumensynth/routera/quantize next_bar` | Now, Beat or Bar |
| Mixer: crossfade, Auto, length, Mode | `/lumensynth/mixer/crossfade 0.5`, `/lumensynth/mixer/auto`, `/lumensynth/mixer/auto_length 8`, `/lumensynth/mixer/mode add` | A to B by hand, or Auto over 8 beats |
| Tap, clock source | `/lumensynth/tap`, `/lumensynth/clock_priority link` | the master clock's tempo, and which clock leads |
| FPS | `/lumensynth/frame_rate 60` | the frame rate, and what the app manages |
| Blackout | `/lumensynth/blackout` | every Output fades to black over 4 beats (File > Settings), and back on a second press |

## Why it's built that way

- **The starter rig's ids.** The layout addresses `routera`, `routerb` and `mixer`, so this patch
  keeps those ids; any patch with the same ids works with the layout.
- **Three Groups a Router.** The layout's input rows grow with the Router's inputs: three here, so
  you see a row grow. Each one comes from the Group library: `/lumensynth/group1/swap Spirals`
  replaces what Router A's input 1 shows, with no rewiring.
- **Two Quantizes.** Router A cuts on the beat and Router B on the bar, so you can feel the
  difference: press both Takes together and B lands later.
- **Blackout acts at the Outputs.** It fades what leaves the app, not the patch, so the Viewers
  and the tablet's feedback keep running and you can line up the next Group in the dark.
- **Presets aren't on the layout,** but any OSC sender reaches them:
  `/lumensynth/mixer/preset/save Wide` keeps the Mixer's settings, `/lumensynth/mixer/preset/recall Wide`
  brings them back, and `Default` resets a module.

## Try this

- Open the layout in TouchOSC (README, "Getting the layout"), point it at this computer, and play:
  line up Grid on Router A's Preview, Take it, then Auto the Mixer.
- MIDI Learn: in Router B's Parameters, click the **MIDI** button beside Take, then press a pad
  on your controller. The pad now takes on the bar. (View > MIDI Learn buttons shows or hides
  them; hidden, the page doesn't build them at all, so a big patch draws faster.)
- Turn **View > MIDI input** off and press the pad: nothing happens, and **MIDI IN OFF** shows at
  the top of every window. **View > OSC input** does the same for the tablet, and **View > DMX
  input** for a lighting console's mapped channels. Off, the controls
  move nothing, for safety or while you edit, but their lights and faders still follow the app,
  MIDI Learn still works, and TouchOSC can still fetch its layout. Click the badge to turn it on.
- Press **Blackout** on the tablet (or Ctrl+Shift+B in the app): Video Out fades to black over 4
  beats while the Viewers play on. Press again to fade back.
- Save a Mixer Preset over OSC, change the Mode, then recall the Preset.
- File > Export TouchOSC layout for this patch writes a layout for whatever you change this into.
