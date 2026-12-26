# Clip show: four clips on a Chataigne timeline

`patches/clip_show.json` · **File > Open patch > Control and timing > Clip show: four clips on a Chataigne timeline** · [All guides](README.md)

## What it teaches

**A show run from outside the app.** MagicLumenSynth has no timeline of its own: a show
controller holds the show and drives the app over OSC. This patch is the app's half of a
90-second demo whose other half is a Chataigne project, [the clip show](../chataigne.md#the-clip-show-a-timeline-chased-by-ltc).
Chataigne chases LTC from an audio file and, as its sequence plays, its **cues** fire Takes,
Preset recalls and the **Transport**, and its **curves** move Effects frame by frame.

What to look for: the **Show** Viewer in the middle, between the two decks it mixes. Each Effect
comes in for its turn and goes out again, and the clips stay in step with the timecode: start the
LTC file from the middle and the show picks up there.

On its own, without Chataigne, the clips loop and the Effects wait at Mix 0.

## How it's built

```
Clip 1 (plasma), Clip 2 (rings) ──► Deck A (Bus Router) ┐
Clip 3 (moire),  Clip 4 (cells) ──► Deck B (Bus Router) ┴─► Mixer ─► Geometry ─► Kaleidoscope ─► Twirl ─► RGB Shift ─► Blur ─► Colour ─► Show (Viewer)
```

- **Four Media**, each a 6-second loop the patch carries (`patches/media/`), named by a path
  relative to the bundled patches, so they open wherever the app is installed.
- **Deck A** and **Deck B** are Bus routers, Quantize immediate: a cue's Take cuts at once, as
  the timeline says, not on a beat.
- **The Mixer** crossfades from Deck A to Deck B; **Geometry** zooms and turns; **Colour** fades
  the whole show in and out (its Value) and shifts its hue.
- **Kaleidoscope, Twirl and RGB Shift** start at **Mix** 0, **Blur** at Amount 0.

In the show (times in seconds):

| Time | Cue or curve |
|---|---|
| 2 | Start: the Transport plays, the clips follow it |
| 2–5 | fade in |
| 14 | Take: Deck A to the rings |
| 20–26 | crossfade to Deck B |
| 24–44 | Kaleidoscope in, turning, out |
| 34 | Take: Deck B to the cells |
| 44–60 | Twirl in, winding one way then the other, out |
| 46 | Take: Deck A back to the plasma, off air |
| 46–52 | crossfade back to Deck A |
| 58–72 | RGB Shift in, turning, out |
| 64 | Geometry's Default Preset: the zoom and turn snap back (and the cue sets the edge back to mirror) |
| 68–74 | crossfade to Deck B |
| 73 | Colour's Default Preset: the hue snaps back |
| 76–88.5 | Blur in, with the fade out |
| 89 | End: the Transport pauses, and the clips loop on their own again |

## Why it's built that way

- **Effects at Mix 0 cost nothing.** An Effect at rest has no pass at all, so the timeline brings
  each in only for its turn. At most two of the four run at once, besides Geometry and Colour, so
  the patch runs well on a laptop.
- **Curves go to `/now` addresses.** A plain address glides to each new value; a curve sent 50
  times a second would arrive smoothed and late. `/now` lands each value as drawn.
- **Every cue carries the whole show.** A jump in the timecode skips the cues it passes, and
  Chataigne sends a curve only when its value changes. So every cue first sends everything as it
  is at its time: the Transport there and playing, the clips following it, each deck's Program and
  Preview, and every curve's value. The next cue after a jump, at most 12 seconds on, puts the
  whole show right, however the patch was left.
- **Clips that loop without a seam.** Each is made from formulas that repeat every 6 seconds, so
  following the Transport they never jump at the loop.
- **Zoomed in as far as the turn needs.** A turned picture's corners leave the frame, and
  Geometry's edge would show there as a wedge. The Zoom curve is worked out from the Rotate curve so
  it is never less than the turn needs (the tool's `cover()`): 1.78 at 90 degrees, 2.04 at 120.
- **A Take off air.** The second Take on Deck A happens while the crossfade is on Deck B, so
  nobody sees the cut: the plasma is simply there when the crossfade comes back.
- **A Preset as a cue.** Recalling a module's Default Preset puts every parameter back at once:
  one message instead of one per parameter.

## Try this

- Raise the Kaleidoscope's **Mix** by hand: it costs nothing until you do.
- Swap a clip: set a Media's **file** to a video of your own. With **follow** on (the show's
  Start cue turns it on), it plays where the show is.
- Run the show from Chataigne ([the clip show](../chataigne.md#the-clip-show-a-timeline-chased-by-ltc)), then start the
  LTC file from the middle: the sequence jumps there and the next cue brings the clips along.
- In Chataigne, drag a key of the **Twirl angle** curve while the show plays: the change shows at
  once.
