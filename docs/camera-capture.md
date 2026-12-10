# Camera capture at UHD 60

Status: **proposed, nothing built** (2026-12-10). For review before any code.

Camera In should take a USB camera's UHD picture at 60 frames a second. Today it gets 20 at
UHD, and costs a whole CPU core plus a third of each frame's time on the frame thread. This plan
says where that time goes, what was measured, and what to build. The decoder question is shared
with the media server's decode spike (`docs/media-server.md`, step 1); one answer serves both.

## 1. What was measured

On the maintainer's PC (16 cores, RTX 2080 Ti) with an HDMI USB Camera (32e4:3415, a camera with
its HDMI-to-USB converter built in).

**What the camera offers** (DirectShow, `ffmpeg -list_options`): MJPG and H.264 at 640x480 up to
3840x2160, each at 30 to 60 fps; uncompressed YUY2 up to 1080p60 and 1440p30, UHD at 15 only.

**What it sends** (ffmpeg copying the stream, no decoding):

| Asked for | Sent |
|---|---|
| MJPG 3840x2160 or 1920x1080 @ 60 | 25 fps |
| MJPG 1920x1080 @ 30 | 25 fps |
| YUY2 1920x1080 @ 60 | 11 fps (about 45 MB/s) |
| YUY2 3840x2160 @ 15 | 2.7 fps (about 45 MB/s) |
| H.264 3840x2160 @ 60 | no frames (ffmpeg hung) |

Two things outside MagicLumenSynth hold this camera back today, on two different USB ports:
25 fps even when 30 is asked for means the camera's output is set to 25p (50 Hz); both
uncompressed modes stopping at 45 MB/s means a USB 2 link (most likely the cable). The rest of
this plan assumes they are fixed and the camera sends MJPG at UHD 60.

**Camera In today** (with PR #152's fix: size and frame rate set before the format):

| Size | Frames | CPU a frame |
|---|---|---|
| 720p, 1080p | 25 fps (all the camera sends) | - |
| 2160p | 20 fps | 55 ms (OpenCV decodes inside `cap.read()`, on Camera In's one thread) |

**Decoding one UHD MJPG frame** (a 6 s recording from the camera, 151 frames, about 185 KB each):

| Decoder | UHD frames a second |
|---|---|
| `cv2.imdecode`, 1 thread | 36-44 |
| `cv2.imdecode`, 2 / 3 / 4 / 6 threads | 59 / 78 / 87 / 113 |
| FFmpeg's `mjpeg` (CPU), to BGR | 84 |
| FFmpeg's `mjpeg_cuvid` (NVDEC), to BGR | 98 |
| FFmpeg's `mjpeg_cuvid`, left as NV12 | about 144, little CPU |

**Uploading one UHD frame to the GPU** (moderngl, on the frame thread, as `CpuReceiver` does):

| Layout | Bytes | Time |
|---|---|---|
| BGR, 3 channels (today) | 24.9 MB | 5.3 ms |
| BGRA, 4 channels | 33.2 MB | 1.8 ms |
| YUV 4:2:0 / NV12 planes | 12.4 MB | 1.0 ms |

## 2. Where the time goes

1. **Decoding, on one thread.** OpenCV decodes each MJPG frame inside `cap.read()`, about
   23 ms of work for a UHD frame, plus its conversion to BGR. One thread can't pass about 40 fps,
   and it costs a core.
2. **Uploading BGR.** 3-channel rows are the GPU's slow case: 5.3 ms a frame on the frame thread,
   a third of a 60 fps frame's 16.7 ms.

Decoding on several threads fixes the first, but needs each frame's MJPG bytes, and **OpenCV's
DirectShow capture won't give them**: with `CAP_PROP_CONVERT_RGB` off it still returns a decoded
picture. So the bytes have to come from somewhere else.

## 3. Options

| | How | For | Against |
|---|---|---|---|
| **A. PyAV** (recommended) | `av.open("video=<name>", format="dshow")` (`avfoundation` on macOS) with the MJPG mode; read packets; decode them on a pool of codec contexts, or with a hardware decoder | Raw packets and decoded YUV planes from one library; hardware decoding (NVDEC, D3D11, VideoToolbox) in reach; the same library the media server's video playback needs | A new package: size and licence (PyAV is BSD; its wheels bundle FFmpeg under the LGPL) to check, and a THIRD_PARTY_NOTICES section |
| B. ffmpeg.exe beside the app | run ffmpeg with `-c copy` into a pipe; split the JPEGs; `cv2.imdecode` on a thread pool | No Python binding | Bundles a large executable per platform; a child process to start, watch and stop; GPL unless an LGPL build is chosen |
| C. Media Foundation directly | Windows' own capture and MJPEG decoder, through COM | Built into Windows, possibly hardware | Much new platform code; OpenCV's Media Foundation backend wouldn't open this camera; Windows only |
| D. Stay with OpenCV | smaller sizes, or `IMREAD_REDUCED_*` | No change | Doesn't reach UHD 60 |

## 4. What to build (with option A)

**Keep today's path as the fallback.** Cameras that don't send MJPG at the size asked, NDI
Webcam (UYVY), Auto size and Macs until step 5 keep using OpenCV as now. So does any computer
without PyAV, with the reason in the source's status.

**A capture thread and a decode pool.**
- The capture thread reads MJPG packets and hands each to a free decoder. When every decoder is
  busy, it drops the oldest packet waiting, so a slow computer shows fewer frames, never late
  ones.
- The pool has K decoders, each with its own codec context, K = 3 to start (78 fps measured with
  three `cv2.imdecode` threads). A frame carries its packet's number, and `latest()` never goes
  backwards: a frame older than the last one handed over is dropped.
- The frame thread never waits, as today: `latest()` gives the newest finished frame or None.

**Upload YUV, convert on the GPU.**
- The decoder's own output, YUV 4:2:0 planes, goes up as three one-channel textures (or two for
  NV12): 12.4 MB and 1.0 ms instead of 24.9 MB and 5.3 ms. No BGR conversion on the CPU.
- `shaders/LumenSource.glsl` gains the YUV-to-RGB step: BT.601 full range for MJPG (as the camera
  labels it), BT.709 where a stream says so. The sRGB decode and `fit` stay as they are.
- `CpuReceiver` learns a second frame layout (planes) beside today's (h, w, c) array, so Spout,
  NDI and the OpenCV path are untouched.

**Show what it's doing.** The source's status gains the frames it actually receives a second
and the frames dropped, beside its size, so a camera sending 25 or a slow decoder shows on the
page.

**Hardware decoding, later and optional.** NVDEC, D3D11 or VideoToolbox through PyAV, chosen
in Camera In's settings, once the CPU path works. NVDEC measured about 144 UHD frames a second as
NV12 with little CPU; the show laptop's GPU decides whether it's worth it.

**Frame rates.** Camera In offers auto, 30 and 60. PAL-region cameras send 25 or 50: add those,
so a camera set to 50p can be asked for 50.

## 5. Tests

PyAV opens a recorded MJPG file the same way as a camera, so the tests need no camera:
- the pool hands frames over in order, never going backwards, newest first when it falls behind;
- packets are dropped, not queued, when every decoder is busy;
- YUV planes through `LumenSource.glsl` match `cv2.imdecode`'s colours (BT.601 full range, within
  a step of 8-bit);
- without PyAV, Camera In falls back to OpenCV and says why;
- a camera that doesn't offer MJPG at the size asked uses the OpenCV path.
Plus a timing check on the maintainer's PC: UHD MJPG at 60 from a recording, frame-thread upload
under 1.5 ms.

## 6. Steps

| # | Step | Size |
|---|---|---|
| 1 | Spike (shared with the media server's step 1): install PyAV in a scratch venv; measure the decode pool and NVDEC at UHD on this PC and the show laptop; check the wheel's size, its FFmpeg build's licence, and PyInstaller bundling on Windows and macOS | S |
| 2 | YUV planes in `CpuReceiver` and `LumenSource.glsl`, with the colour test | S |
| 3 | The PyAV MJPG path in Camera In: capture thread, decode pool, fallback, status | M |
| 4 | 25 and 50 fps choices | XS |
| 5 | macOS: `avfoundation` through the same path | S |
| 6 | Optional hardware decoding | S |

## 7. Open questions

1. Is a new package acceptable for this (PyAV, with FFmpeg inside it), given the media server
   will likely need it too?
2. How much CPU may Camera In use on the show laptop? It decides K, and whether hardware
   decoding comes first.
3. Is UHD 60 needed live, or is UHD 30 / 1080p 60 enough? 1080p already decodes fast enough on
   one thread, so steps 2 and 4 alone would cover 1080p60.
