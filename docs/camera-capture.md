# Camera capture at UHD 60

Status: **steps 1–4 built** (#155, in 0.2.8, 2026-12-10), **step 6 built** (NVIDIA hardware
decoding, section 9); step 5 (macOS) and the show laptop's measurements are still to do. Where the build differs from this plan, section 4 says so (**Built:**).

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
| **A. PyAV** (recommended; spiked, section 8) | `av.open("video=<name>", format="dshow")` (`avfoundation` on macOS) with the MJPG mode; read packets; decode them on a pool of codec contexts, or with a hardware decoder | Raw packets and decoded YUV planes from one library; hardware decoding (NVDEC, D3D11, VideoToolbox) in reach; the same library the media server's video playback needs | A new package: size and licence (PyAV is BSD; its wheels bundle FFmpeg under the LGPL) to check, and a THIRD_PARTY_NOTICES section |
| B. ffmpeg.exe beside the app | run ffmpeg with `-c copy` into a pipe; split the JPEGs; `cv2.imdecode` on a thread pool | No Python binding | Bundles a large executable per platform; a child process to start, watch and stop; GPL unless an LGPL build is chosen |
| C. Media Foundation directly | Windows' own capture and MJPEG decoder, through COM | Built into Windows, possibly hardware | Much new platform code; OpenCV's Media Foundation backend wouldn't open this camera; Windows only |
| D. Stay with OpenCV | smaller sizes, or `IMREAD_REDUCED_*` | No change | Doesn't reach UHD 60 |

## 4. What to build (with option A)

Built in #155 (`lumensynth/receives.py`: `open_camera`, `PyavCameraReceiver`, `DecodePool`,
`YuvUpload`), except hardware decoding. On Windows, Camera In reads with PyAV at 720p, 1080p and
2160p; Auto size and the Mac read with OpenCV as before.

**Keep today's path as the fallback.** Cameras that don't send MJPG at the size asked, NDI
Webcam (UYVY), Auto size and Macs until step 5 keep using OpenCV as now. So does any computer
without PyAV, with the reason in the source's status. **Built:** as planned; the status reads
`OpenCV (not PyAV: <why>)`.

**A capture thread and a decode pool.**
- The capture thread reads MJPG packets and hands each to a free decoder. When every decoder is
  busy, it drops the oldest packet waiting, so a slow computer shows fewer frames, never late
  ones.
- The pool has K decoders, each with its own codec context. K = 2 to start: PyAV decodes UHD
  MJPG to YUV at 73 fps on one thread and 118 on two (section 8), so two leave headroom. A frame carries its packet's number, and `latest()` never goes
  backwards: a frame older than the last one handed over is dropped.
- The frame thread never waits, as today: `latest()` gives the newest finished frame or None.
- **Built:** as planned (`DecodePool`, K = `DECODERS` = 2). A newer frame finishing before the
  last was taken counts as dropped too. At start-up the camera's buffered frames arrive at once,
  so about 20 show as dropped; none after.

**Upload YUV, convert on the GPU.**
- The decoder's own output, YUV 4:2:0 planes, goes up as three one-channel textures (or two for
  NV12): 12.4 MB and 1.0 ms instead of 24.9 MB and 5.3 ms. No BGR conversion on the CPU.
- `shaders/LumenSource.glsl` gains the YUV-to-RGB step: BT.601 full range for MJPG (as the camera
  labels it), BT.709 where a stream says so. The sRGB decode and `fit` stay as they are.
- `CpuReceiver` learns a second frame layout (planes) beside today's (h, w, c) array, so Spout,
  NDI and the OpenCV path are untouched.
- **Built differently:** the conversion is a pass of its own in the receiver (`YuvUpload`), not
  in `LumenSource.glsl`: it uploads the Y, U and V planes and renders an RGBA texture, which the
  source modules then read as any other. So `LumenSource.glsl` and `CpuReceiver` are unchanged,
  and the PyAV receiver is a `Receiver` of its own. It takes 4:2:0, 4:2:2 and 4:4:4, and video
  range with BT.709 where the frame says so. With the HDMI camera at UHD, taking the frame,
  uploading and converting it costs about 2 ms on the frame thread (was 55 ms of CPU through
  OpenCV).

**Show what it's doing.** The source's status gains the frames it actually receives a second
and the frames dropped, beside its size, so a camera sending 25 or a slow decoder shows on the
page. **Built:** every source's status has `rate` (frames a second), `dropped` (None where
the receiver can't tell) and `via` (how it receives), shown after its size on the page.

**Hardware decoding, later and optional.** NVDEC, D3D11 or VideoToolbox through PyAV, chosen
in Camera In's settings, once the CPU path works. Through PyAV, NVIDIA's (`cuda`) gave 137 UHD frames a
second as NV12 at half the CPU of software decoding; `d3d11va` and `dxva2` fell back to software
for MJPG on this PC. The show laptop's GPU decides whether it's worth it. Spiked: section 9.

**Frame rates.** Camera In offers auto, 30 and 60. PAL-region cameras send 25 or 50: add those,
so a camera set to 50p can be asked for 50. **Built:** 25 and 50 come after 30 and 60, so a
choice's number over OSC stays what it was.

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

**Built** (`tests/test_lumensynth_camera_pyav.py`): the tests make JPEGs with OpenCV and decode
them with PyAV, so they need no recording. They cover the pool's order and dropping, a source
that stops, YUV against `cv2.imdecode` at 4:2:0, 4:2:2 and 4:4:4 and odd sizes (mean within 1
step), when PyAV is tried and the fallback, and the rate. The timing check isn't a test: it was
measured by hand with the camera (about 2 ms, above).

## 6. Steps

| # | Step | Size |
|---|---|---|
| 1 | Spike (shared with the media server's step 1): PyAV in a scratch venv. **Done on this PC** (section 8); the show laptop and macOS still to measure | S |
| 2 | YUV planes, with the colour test. **Built** (#155), as a pass in the receiver | S |
| 3 | The PyAV MJPG path in Camera In: capture thread, decode pool, fallback, status. **Built** (#155) | M |
| 4 | 25 and 50 fps choices. **Built** (#155) | XS |
| 5 | macOS: `avfoundation` through the same path | S |
| 6 | Optional hardware decoding. **Built** (section 9): NVIDIA only, half the CPU | S |

## 7. Open questions

1. ~~Is a new package acceptable?~~ Yes (2026-12-10). PyAV is in the Windows app from 0.2.8: it
   adds about 28 MB, and its licences are in THIRD_PARTY_NOTICES.md.
2. How much CPU may Camera In use on the show laptop? It decides K, and whether hardware
   decoding comes first. Its GPU is NVIDIA, so hardware decoding is open to it (section 9).
3. Is UHD 60 needed live, or is UHD 30 / 1080p 60 enough? 1080p already decodes fast enough on
   one thread, so steps 2 and 4 alone would cover 1080p60.

## 8. PyAV spike (2026-12-10)

PyAV 19.0.2 (FFmpeg 9.0.2) from PyPI, in a scratch venv on the maintainer's PC (16 cores, RTX
2080 Ti), with the HDMI USB Camera and a 6 s UHD MJPG recording from it (151 frames, ~185 KB).

**The camera through PyAV.** `av.open("video=HDMI USB Camera ", format="dshow", options={
"video_size": "3840x2160", "framerate": "60", "vcodec": "mjpeg"})` opens it in about 1.3 s and
hands over raw MJPG packets (each starts with a JPEG's `ffd8`), 158 KB each at UHD, at the 25 a
second the camera sends. No decoding happens until we ask.

**Decoding UHD MJPG** (frames a second; PyAV leaves YUV 4:2:0, `yuvj420p`):

| Threads | PyAV, YUV planes | `cv2.imdecode`, BGR |
|---|---|---|
| 1 | 73 | 39 |
| 2 | 118 | 48 |
| 3 | 151 | 81 |
| 4 | 182 | 77 |
| 6 | 228 | 90 |

PyAV on one thread already passes 60: most of OpenCV's cost was its conversion to BGR.

**Hardware decoding through PyAV:**

| Device | UHD fps | Out | CPU a frame |
|---|---|---|---|
| software, 1 thread | 73 | yuvj420p | about 14 ms |
| `cuda` (NVDEC) | 137 | nv12 | 6.7 ms |
| `d3d11va`, `dxva2` | 91-94 | yuvj420p | 10-11 ms: these fell back to software for MJPG |

**Bundling.** A one-file PyInstaller exe with `--collect-all av` runs and decodes (92 fps). The
wheel is 28 MB to download and 70 MB installed (FFmpeg's DLLs are 65 MB); the test exe was
49 MB against about 15 MB for Python and numpy alone, so the app (84 MB today) would grow by
about 35 MB. Built, it grew by 28 MB: 0.2.8's exe is 112 MB.

**Licence.** PyAV is BSD-3-Clause. Its FFmpeg reports "LGPL version 3 or later"
(`--enable-version3`), but the wheel's build also links libx264 and libx265 (GPL v2 or later)
and ships their DLLs, plus BSD/MIT/LGPL libraries (dav1d, libvpx, opus, SVT-AV1, vmaf, webp,
libvpl, zlib, libiconv, LAME) and the MinGW runtime. MagicLumenSynth is GPL v3, which is
compatible with all of these; it means THIRD_PARTY_NOTICES sections for each, and their source
offered as for the app's own. The x264/x265 encoders are only linked, never used here.

**Not measured yet:** the show laptop (its CPU and GPU decide K and whether `cuda` is worth it),
macOS (`avfoundation` isn't in the Windows build; the Mac wheel's is untested), and the camera
at 60, which waits on its output setting and a USB 3 link.

## 9. Hardware decoding spike (2026-12-10)

PyAV 19.0.2 as bundled in 0.2.8, on this PC (RTX 2080 Ti), with the 6-second UHD MJPG recording
from section 8 and then the HDMI camera live. Scripts outside the repo; nothing in the app
changed.

**Only NVIDIA decodes MJPG in hardware.** FFmpeg's MJPG decoder lists one hardware config,
`cuda`. PyAV offers six devices here (`cuda`, `d3d11va`, `d3d12va`, `dxva2`, `qsv`, `amf`), and
the other five open without complaint and then decode in software, even with
`allow_software_fallback=False`: their frames come out as software's `yuvj420p` at software's
speed. So a "hardware" setting can't trust the device it asked for: it has to check for `nv12`
frames. On a Mac, VideoToolbox would need its own check (not measured).

UHD frames, one decoder each unless said:

| Decoder | Frames a second | CPU a frame | Output |
|---|---|---|---|
| software (today's path) | 73 | 13.8 ms | yuvj420p |
| software, 2 decoders (today's `DECODERS`) | 164 | 12.0 ms | yuvj420p |
| `cuda`, downloaded to memory | 120 | 7.2 ms | nv12 |
| `cuda`, 2 decoders | 241 | 7.0 ms | nv12 |
| `cuda`, 3 decoders | 316 | 8.8 ms | nv12 |
| `cuda`, frames kept on the GPU (`is_hw_owned`) | 241 | 4.1 ms | cuda |

**Live with the HDMI camera** (UHD, 25 fps as it sends): `cuda` took 5.6 ms a frame and 14% of
a core; software 10.1 ms and 27%. At 60 fps that would be about a third of a core against two
thirds.

**Colours match.** `cuda`'s NV12 and software's planes differ by at most 1 step (mean 0.06 on Y,
0.11 on U), both labelled full range, BT.601 (`colorspace` 5), so `YuvUpload`'s choices hold.

**What building it would take** (step 6, small):
- In `PyavCameraReceiver`, each decoder tries `HWAccel("cuda", allow_software_fallback=False)`
  and falls back to software if creating it raises (no NVIDIA GPU or driver: PyAV raises
  `ExternalError`) or the first frame isn't `nv12`. `via` says which, e.g. "PyAV, MJPG, NVIDIA,
  2 decoders".
- `YuvUpload` learns NV12: Y as today, U and V interleaved in one two-channel texture. Without
  it, every frame is converted to `yuvj420p` on the CPU first, 1.9 ms at UHD, which gives back
  much of the gain.
- Keeping frames on the GPU (`is_hw_owned`) halves the CPU again, but getting a CUDA frame into
  a GL texture needs CUDA-GL interop through another package (CuPy or PyCUDA, hundreds of MB);
  not worth it for this.
- A choice in Camera In (or the Settings dialog): Auto (NVIDIA when there is one), Software.

**Verdict.** Not needed on this PC: two software decoders already reach 164 UHD frames a second,
well past 60, for about two thirds of a core at 60 fps. Hardware decoding halves that CPU, so
it's worth building only if the show laptop has an NVIDIA GPU and its CPU is tight with a UHD
camera at 60 (open question 2). Intel and AMD GPUs give nothing for MJPG through this FFmpeg.
The show laptop has an NVIDIA GPU (2026-12-10), so step 6 would help there; a laptop's CPU is
usually the tighter one.

**Built** (2026-12-10), as above:
- Camera In has a **decoder** choice: auto (NVIDIA's where there is one) or software. Changing
  it reopens the camera.
- `Decoders` in `receives.py` makes each decoder. With auto it tries `cuda`, and goes over to
  software for every decoder the first time one can't be made, fails, or gives frames that
  aren't NV12. The status's `via` says which: "PyAV, MJPG, NVIDIA, 2 decoders", or
  "software (<why>)".
- `YuvUpload` takes NV12 as it comes (U and V in one two-channel texture): no CPU conversion.
- Live with the HDMI camera at UHD, the whole app took 40% of a core with NVIDIA's decoder and
  71% with software, both at the camera's 25 fps with the app holding 60.
- Tests: NV12 against OpenCV's colours, the fallback rules (with a stand-in for PyAV), and, where
  there's an NVIDIA GPU, `cuda`'s picture against software's.

## 10. Uncompressed, for camera-mapping scans (#344)

Camera In's **format** chooses what it asks the camera for:
- **auto** (as before): MJPG at HD sizes, read with PyAV on Windows; otherwise the camera's own
  format, with UYVY asked for on Windows (section 2).
- **mjpg**: MJPG at any size, "auto" size included.
- **uncompressed**: UYVY, then YUY2 (YUY2 first on Linux; on macOS AVFoundation picks), never MJPG; always read with OpenCV.
  Pick it for a camera-mapping scan (#309): MJPG compresses each frame on its own, mildly, but
  still smears the finest Gray code stripes, and a scan reads luma only, so 4:2:2 loses nothing
  it needs. 1080p uncompressed needs USB 3 (a converter on USB 2 refuses it, or offers it at
  5–10 fps only); a lower frame rate is fine for a scan, which holds each pattern anyway.

The status's "via" says what the camera gave: "OpenCV, UYVY", or "OpenCV, MJPG (asked for
uncompressed: the camera refused)". Changing the format reopens the camera.
