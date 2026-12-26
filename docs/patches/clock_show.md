# Clock: a show synced to the beat

`patches/clock_show.json` · **File > Open patch > Control and timing > Clock: a show synced to the beat** · [All guides](README.md)

## What it teaches

**The master clock's divisions**, all of them in one show. Every synced LFO lasts a division of
the clock: 1/16 of a beat up to 16 bars. This patch puts one LFO on each, from a flicker to a
slow drift, so the whole show repeats every 16 bars and follows any tempo you tap or Link. Its
cuts follow the clock too: the Routers' Takes and the Mixer's Auto wait for the next bar.

What to look for: tap a tempo and everything speeds up or slows down together. Press a Take or
Auto just after a downbeat: it waits for the next one.

## How it's built

```
Rings, Spiral (Patterns)          ──► Deck A (Bus Router) ──► Mixer A ┐
Grid (Pattern), Fringes (laser)   ──► Deck B (Bus Router) ──► Mixer B ┴─► Mixer (add) ─► Colour ─► Kaleidoscope ─► Video Out
```

| Division | LFO on |
|---|---|
| 1/16 | Rings' weight |
| 1/8 | Rings' zoom |
| 1/4 | Spiral's angle (a rising saw) |
| 1/2 | Spiral's weight |
| 1 (a beat) | Grid's angle |
| 2 beats | Grid's zoom |
| 1 bar | Colour's hue (a rising saw: round the wheel each bar) |
| 2 bars | Colour's saturation |
| 4 bars | the Kaleidoscope's rotation (a rising saw) |
| 8 bars | the Kaleidoscope's zoom |
| 16 bars | the laser Fringes' path offset |

**Deck A** and **Deck B** take on the next bar. The **Mixer** adds them; its **Auto** has
Quantize next bar and a length of 4 beats: press it and it waits for the bar, then fades over it.
While it waits its button shows armed, as a Take's does; press it again, or move the crossfade, to
call it off.

## Why it's built that way

- **Nothing runs free.** No Spin, Flow or Drift: those run in seconds, not beats, and would drift
  against the music. With every movement on the clock, the show at bar 17 is the show at bar 1.
- **The fast divisions get small depths.** A 1/16 LFO at a big depth is a strobe; small depths
  make the fast ones a shimmer and leave the big moves to the bars.
- **Saws for things that go round.** A hue or a rotation that should keep turning uses a rising
  saw: it climbs and wraps back where it started.
- **Quantize on the bar.** A cut that lands on the downbeat looks played, even if the hand was a
  little early. Auto's Quantize starts its fade there too.
- **A laser for the slowest.** Only a laser's fringes keep their contrast however far the path
  moves, so the 16-bar path offset never fades out.

## Try this

- Tap a tempo (the Clock pane's **Tap**, or `/lumensynth/tap` four times): everything follows.
- Press Deck A's **Take** and the Mixer's **Auto** together just after a bar starts: both wait,
  then land on the next bar together.
- Set the Mixer's Auto **Quantize** to immediate and press Auto mid-bar: the fade starts at once.
- Change the 1/8 LFO's rate (Rings' zoom) to 1/8 triplet: three swings in the time of two,
  a swung feel against the other fast LFOs.
- Link with another app (Ableton Live, Resolume) in the Clock pane: the show locks to its tempo
  and its bars.
