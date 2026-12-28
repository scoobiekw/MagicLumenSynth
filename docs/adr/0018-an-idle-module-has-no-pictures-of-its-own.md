# 0018. An idle module has no pictures of its own

Status: accepted (2026-12-27). Context: scoobiekw/MagicLumenSynth#893, measured in
`docs/research/render-performance.md` (the addendum on idle modules); adds to 0017.

## Context

Only what is on air or previewed runs (`lumensynth/on_air.py`), but every module held its wires'
textures, running or not. The show patch (NYEE) has 104 modules, of which about half run at a time;
at 1080p its pictures took 2.2 GB at Quality Medium and twice that at High. A live edit builds the
patch's graph a second time (0017), so on the 8 GB show PC an edit at High asked for more than the card
had free: the driver moved pictures out to the computer's memory and back, and the picture stopped for
1.5 to 2 seconds. Building only what an edit touches was tried first and fell short
(`docs/research/live-edit-cost.md`).

## Decision

- **A module that isn't running is bare** (`Graph.bare`): its wires carry one black picture all bare
  modules share, and nothing shows it. It gets its own from the pool (0017) at the start of the frame it
  runs on, before any pass. A module on air reads only modules that run, and each draws its whole
  picture every frame, so a cut to a hidden chain shows it on the first frame, as before.
- **Going idle, it keeps them for `KEEP_IDLE` (120) frames**, so cutting back and forth takes and gives
  nothing. Then they go back to the pool, as spares for the next chain or the next edit.
- **What a pass keeps from frame to frame stays**: Delay's frames, a history, a pass target, a camera's
  receiver. Bare is about pictures that would be drawn again anyway.
- **Feedback loops are left alone.** The modules a feedback wire comes into or leaves are never bare, nor
  is what a Router can put on such a wire (an FX return's chains): a loop's memory is a picture, read a
  frame late, so one that wasn't kept would show as a black frame at the cut. On NYEE that is 13 modules.
  Where such a wire comes to show a bare module all the same (behind a bypass, an Effect at rest or a
  Mixer's cut that nothing showed before), it keeps the last picture it carried for that one frame.
- **In the warm-up** every module still draws once, so its programs are compiled before it is needed.
  Those that won't run on the first frame draw into a few textures they share.
- **`LUMENSYNTH_KEEP_PICTURES=1`** gives every module its own pictures again, for comparing, and as the way
  back at a show.

## Considered

- **Smaller pictures for hidden modules.** Nothing reads them, so none is simpler than small ones, and a
  small one would still have to be replaced before the first frame.
- **Not warming hidden modules up again on each edit**, since their programs have drawn before. It was
  tried: it saved little next to the pictures themselves, and made what an edit has compiled harder to say.
- **Freeing their histories and pass targets too.** A Delay would come back empty and a filter would start over.

## Consequences

On NYEE at 1920x1080 an edit at High takes about 125 ms where it took 1.6 to 2 seconds, and at most 5.2 GB
of pictures where it took 8.2. **It still drops frames**, as an edit at Medium does, where little is gained but
memory: 2.9 GB at most in place of 4.5.

A cut to a hidden chain now needs textures. With spares in the pool they cost nothing to speak of;
without, each one is made on that frame, and a whole Side B at High can take one frame past its time.
If another program has filled the card in the meantime, the cut is where that shows, not the patch load.
