# Outputs: Full Screen and Video Out side by side

`patches/outputs_side_by_side.json` · **File > Open patch > Routing and outputs > Outputs: Full Screen and Video Out side by side** · [All guides](README.md)

## What it teaches

**Two kinds of Output at once**, fed different pictures by one **Matrix**. A **Full Screen**
Output puts its picture in a borderless window on a display (a projector on a second output of
the graphics card). A **Video Out** shares its picture with other apps on the same computer: as a
Spout sender on Windows, a Syphon server on macOS. A show often needs both: the projector shows
one thing while a streaming or recording app takes another.

What to look for: the **Projector** Viewer shows the Fringes, the **Other apps** Viewer the
Spiral. Each Viewer follows its Output, so it shows exactly what that Output sends.

## How it's built

```
Fringes (Interference) ──► input 1 ┐            output 1 ──► Projector (Full Screen)
Spiral (Pattern)       ──► input 2 ├─► Matrix
Wedge (Polarizer)      ──► input 3 ┘            output 2 ──► To other apps (Video Out)
```

| Module | Settings that matter |
|---|---|
| **Matrix** | Output 1 = 1, Output 2 = 2; Quantize next beat |
| **Projector** (Full Screen) | On; Display none (choose yours); Scaling fit |
| **To other apps** (Video Out) | Sender "Magic LumenSynth" |
| **Projector**, **Other apps** (Viewers) | Follows output: the Output each is named for |

## Why it's built that way

- **A Matrix, not two chains.** Each Output's crosspoint is one number, so which picture goes
  where can change live, from the grid, OSC or MIDI, without touching a wire.
- **Display none.** A Full Screen window would cover whatever display it names, so the patch opens
  with none chosen: pick the projector's display in the Full Screen's Parameters, and its window
  opens there.
- **Viewers that follow Outputs.** A Viewer following an Output shows what is wired into it, so
  if you put an effect before the Full Screen, its Viewer shows that too.
- **Another app takes the Video Out.** On Windows a receiver also lists "Magic LumenSynth Full Screen projector",
  which carries the picture to the app's own window: another app would get only every second frame of it. To
  share what the projector shows, wire a second Video Out to Matrix output 1.

## Try this

- Choose a display in **Projector**'s Display, then press Ctrl+Shift+D: every projector goes
  off and on again (the "disable outputs" key).
- Send `/lumensynth/matrix/output1 3` over OSC: on the next beat the projector shows the Wedge
  while the other apps keep the Spiral.
- Open the Spout or Syphon receiver of another app (Resolume, OBS, TouchDesigner) and pick "Magic
  LumenSynth".
- Add an **NDI Out** and wire Matrix output 2 into it too: the same picture to another computer on
  the network.
