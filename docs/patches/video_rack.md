# Video effects rack: another app's picture

`patches/video_rack.json` · **File > Open patch > Live input > Video effects rack: another app's picture** · [All guides](README.md)

Needs another app sending video: over Spout (Windows) or Syphon (macOS), such as Resolume, OBS
with a Spout plugin, or TouchDesigner; or over NDI, from any computer on the network. With
nothing sending, the Viewers stay black until a source appears.

## What it teaches

**Live inputs through Effects.** MagicLumenSynth doesn't only make pictures; it can take another
app's video and process it. Two input modules bring it in:

- **Texture In** takes a Spout sender (Windows) or a Syphon server (macOS): video shared on the
  same computer, on the GPU, with no delay to speak of;
- **NDI In** takes an NDI source: video over the network, from this computer or another.

A Bus router picks which one goes on; **Grade** (Color) and **Mirror** (Geometry) process it.

What to look for: **Texture In** and **NDI In** each show their source as it arrives;
**Graded** shows it saturated and posterized, its hues turning every 4 bars; **Mirrored (on
air)** shows the graded picture folded left to right, breathing in and out.

## How it's built

```
Texture In (Spout, Syphon) ──► input 1 ┐
NDI In                     ──► input 2 ┴► Source (Bus Router, immediate) ── program ──► Grade (Color) ──► Mirror (Geometry)
```

| Module | Settings that matter |
|---|---|
| **Texture In** | source any, Fit fill |
| **NDI In** | source any, Fit fill |
| **Source** (Bus Router) | Program 1 (Texture In), Preview 2 (NDI In), **Quantize immediate** |
| **Grade** (Color) | Saturation 1.6, Posterize 6, Contrast 1.2; Hue shift on a synced rising saw over 4 bars, Depth 0.5 (once round) |
| **Mirror** (Geometry) | Mirror left to right, Scale 1.2, Edge mirror; Scale on a synced sine over 8 bars, Depth 0.026 |

There is no Video Out: see below.

## Why it's built that way

- **`source` any**: each input takes the first sender it finds, so the patch works with
  whatever is sending. Type a sender's name into `source` to choose one.
- **Fit fill**: another app's picture may not be the canvas's shape; fill scales it to cover
  the canvas (cropping the overhang), so there are no black bars for the mirror to fold in.
- **A Bus router, cutting immediately**, to choose between the two inputs. It's a source
  choice, not a musical cut, so it doesn't wait for a beat. Over OSC,
  `/lumensynth/source/program 2` puts NDI on.
- **Grade, then Mirror.** Posterize and strong saturation make any video look like a graphic,
  and the hue walk makes it move even when the source is still. The mirror comes last so the
  fold is the final shape, with both halves graded alike.
- **Scale 1.2 with Edge mirror** zooms in a little, so the Scale LFO's breathing never shows the
  picture's edge, and anything past it is a reflection.
- **No Video Out.** To send the result back, add one after Mirror. But first type the other
  app's sender name into Texture In's `source`: on "any", Texture In could pick up the Video
  Out's own picture and make a feedback loop.

## Try this

- In OBS or Resolume, send a picture over Spout (or Syphon), and watch it arrive in **Texture
  In**, graded and mirrored.
- Set Source's **Program** to 2 to use NDI instead.
- Turn Grade's **Mix** down to 0.3: a little of the grade over the original.
- Wire a **Kaleidoscope** after Mirror: any video becomes a kaleidoscope.

## With what's new

- **The built-in Layer FX Group** is a Key, a Color and a Geometry in a chain, with Controls
  (Key, Hue, Saturation, X, Y, Scale) already chosen: the same rack plus a key. Placing it after
  the Source would replace Grade and Mirror with one box whose Controls are the ones to play.
- **Racks in the Group library.** Grade and Mirror as a Group could be saved as one rack, and
  Swapped live for other racks (a duotone, a kaleidoscope) on the same source.
- **Feedback** after Mirror is a classic video-rack effect: Trails of moving video, or Copies
  zooming into the picture.
