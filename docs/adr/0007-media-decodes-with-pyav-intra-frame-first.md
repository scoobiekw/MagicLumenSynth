# 0007. Media decodes with PyAV, intra-frame codecs first

Status: accepted (2026-12-11), amended 2027-01-01 (HAP goes to the card compressed: the last section).
Context: scoobiekw/MagicLumenSynth#218 (the Media module), ADR 0003.

## Context

Media plays video, audio and still files. The user's priority is video "that doesn't use look
ahead encoding (plays backwards as well)": Motion JPEG and Resolume's DXV. Backwards play,
scrubbing and jumps need any frame to be decodable on its own. Intra-frame codecs give that.
Long-GOP codecs such as H.264 store most frames as changes from others, so they don't.

PyAV (FFmpeg) is already bundled for Camera In, with its licence in THIRD_PARTY_NOTICES.md. Its
FFmpeg 9 decodes `mjpeg`, `dxv` (Resolume DXV 3: LZ-compressed DXT/BCn), `hap` (Hap, Hap Alpha,
Hap Q), `prores`, `dnxhd`, `cfhd`, `png`, `qoi` and `exr`, as well as the long-GOP codecs and
the audio ones (WAV, FLAC, MP3, AAC, Vorbis, Opus). These are FFmpeg's own LGPL decoders, inside
the libraries already listed.

## Options considered

1. **PyAV for everything** (chosen). One library that is already bundled and licensed. HAP and
   DXV are decoded to RGBA on the CPU, which for these codecs is a Snappy or LZ4 unpack plus a
   DXT decode: cheap.
2. **Our own HAP and DXV decoders that upload BCn textures compressed** (no CPU decode, a
   quarter of the upload). Faster at 4K, but it needs a Snappy decoder and per-format chunk
   parsing, and DXV's format is not published. Left as a later step, if 4K HAP or DXV turns out
   to be CPU-bound.
3. **OpenCV's VideoCapture** (already bundled). It can't seek to a frame reliably, has no audio,
   and hides the codec, so it can't tell intra-frame from long-GOP.

## Decision

- Media decodes with PyAV. At open, a demux pass (packets only, no decode) indexes every frame's
  timestamp and keyframe flag. A decode thread fills a small cache of frames around the play
  head, in the direction of play. The frame thread never waits for it.
- A stream whose packets are all keyframes is **intra-frame**: any frame is one seek and one
  decode, so backwards play and jumps are instant. Otherwise it is **long-GOP**: forwards play
  decodes in order, and any other frame decodes from the keyframe before it. That works, but it
  is slow, and the instance's status says so.
- Image sequences (a folder of numbered images) are intra-frame by nature and are read with
  Pillow, one file a frame. Stills are a one-frame clip. Audio files are decoded whole into memory
  and played with `sounddevice` (ADR 0003).

## Consequences

- No new package and no new licence section.
- HAP and DXV cost a CPU decode per frame. That is fine at 1080p; 4K is the case for option 2.
- The macOS build bundles PyAV too (scoobiekw/MagicLumenSynth#225), so Media plays video and audio
  there as on Windows; Camera In still uses it only on Windows. PyAV's Apple Silicon wheel needs
  macOS 14, so the Mac app needs macOS 14 or later, on Intel too (`LSMinimumSystemVersion`).
  Running from source without PyAV, Media plays stills, image sequences and 16-bit WAV, its status
  asking for PyAV for anything else.

## Amendment, 2027-01-01: HAP frames go to the card as they are

Option 2, for HAP alone. The show of 2026-12-31 dropped frames at 1080p, not 4K, and the review after
it (`docs/research/performance-review.md`, choice G) measured the cost of handing the card 8.3 MB of
RGBA a frame for every clip on show.

- A HAP, HAP Alpha or HAP Q frame is read with PyAV's demuxer, its Snappy undone on the decode thread,
  and its BC1 or BC3 blocks uploaded as they are (`lumensynth/hap.py`, `pixel_upload.Blocks`). HAP Q's
  colour is turned into RGB in `shaders/LumenSource.glsl`, texel by texel before they are blended: each block
  has a colour scale of its own.
- Measured on a show patch crossfading 1080p HAP clips (`tools/fader_sweep.py`, RTX 2080 Ti, at 30 frames a
  second): a frame in the sweep takes 7 ms in place of 13 to 16, the whole process 21 ms of CPU a frame in
  place of 62. The card's own time in the sweep is the same either way, 4.4 to 4.8 ms (at 120 a second, where
  its clock stayed the same).
- Snappy comes from `cramjam` (MIT; 1.8 MB, wheels for Windows, macOS and Linux), which lets the
  interpreter go while it unpacks. Without it, HAP is FFmpeg's again.
- FFmpeg still decodes everything else, and HAP wherever the card can't take it: a card or driver without
  S3TC textures (tried once with a block of each format), HAP Q Alpha (its alpha is a second texture),
  and a frame that doesn't read. HAP R and HAP HDR don't open, as before: FFmpeg has no decoder for them.
- DXV stays on FFmpeg: its format isn't published.
- The picture is the card's decode, not FFmpeg's. Each block stores two colours, and the two between them
  are worked out by whoever decodes it. An NVIDIA card's weights for those are about a fiftieth of the way
  off the format's thirds, so a block whose two colours are far apart differs most: 6 levels of 255 at
  most on random bits (RTX 2080 Ti). FFmpeg rounds down, and is 0.2 of a level dark on average. Over the
  clips compared the two differ by 0.03 to 0.9 levels on average, and by 6 at most in single pixels (HAP Q: 0.4
  and 7). Any player that leaves HAP to the card shows the same picture as this.
