# PTZ camera calibration: test plan for a new camera

Status: **plan**. Written from the first camera measured by hand, the Tongveo (#274, comments of
2026-12-12), whose numbers are the reference column below. The PTZ module's **Learn** (#274) and
the mapping scans (#309, stage 3) automate parts of it: Learn finds the raw ranges (step 5, by its
sweep or by jog and mark) into the camera's **profile**, and the profile's angles and focal-length
table hold steps 7 and 8's results (set by hand on the module, or in the profile's JSON in
settings, `ptz_profiles/`). The rest is still done with a probe script.

A new PTZ camera can't be trusted to follow Sony's VISCA ranges, to slow down when asked, or to
report a move finished when it is. The Tongveo did none of those. This plan finds out what a
camera really does, in an order that starts read-only and moves the camera only once it is
understood.

## 1. What you get

A profile with, per camera model:

- **Protocol**: VISCA flavour and port, which inquiries and commands work, reply timing.
- **Ranges**: raw pan and tilt end stops, zoom and focus ranges.
- **Angles**: counts per degree for pan and tilt; focal length (and field of view) against raw zoom.
- **Behaviour**: whether "completed" means finished, whether absolute moves honour speed, minimum
  step, drive speeds, backlash, and repeatability with and without a same-side approach.
- **Timing**: command → readback change → picture change, for the capture path used.

## 2. Before you start

- **It's show gear.** Write down the start state first: pan, tilt, zoom, focus and their modes,
  AE mode, WB mode. Don't store or recall presets, or change network or other saved settings,
  without the owner's say-so. Exposure, white balance and focus locks are changed only in step 10,
  with permission, and restored.
- **Clear the sweep.** The end-stop step (5) turns the head through its whole range: check cables,
  the mount and anything within reach.
- **Restore in a `finally`.** Every script records the start position once, at the top, and puts
  the camera back there whatever happens. A run that crashes and leaves the camera moved must not
  let the next run treat that as home: keep the start position in a file, not re-read from the
  camera. (This happened on the Tongveo.)
- **Scene**: a lit, textured room with a target of known width at a measured distance, about
  3 m away (a 22" board did). Feature matching needs detail at the centre of the picture at every
  zoom, so aim the tele steps at something patterned, not at the blank target. A ChArUco board
  is better still, and also gives lens distortion.
- **Picture**: NDI In (cyndilib) is enough for steps 6–8. For step 9, measure the capture path the
  scans will use (HDMI/SDI → UVC through Camera In, or NDI|HX).
- **Network**: the PC on the camera's subnet; check ping first.

## 3. Identify (read-only)

1. Port scan, TCP: 23, 80, 443, 554, 1259, 5678, 5960–5961, 8080, 52380, 52381.
2. Sony VISCA over IP: UDP 52381, 8-byte header (`01 10` inquiry, `01 00` command, `02 00 01`
   resets the sequence; expect `02 01`). Try raw VISCA too, on UDP 52381, TCP 52381, 1259 and 5678.
3. `81 09 00 02 FF` (version inquiry), and the web UI and its API for model and firmware.
4. The NDI source name, and whether cyndilib's `Receiver.is_ptz_supported()` is true.

## 4. Inquiries and replies

1. Send each inquiry and record its reply and time: pan/tilt `06 12`, zoom `04 47`, focus `04 48`,
   focus mode `04 38`, AE `04 39`, shutter `04 4A`, iris `04 4B`, gain `04 4C`, brightness `04 4D`,
   exposure compensation `04 3E`, WB `04 35`, R/B gain `04 43`/`04 44`, backlight `04 33`,
   WDR `04 3D`, NR `04 53`, aperture `04 42`, digital zoom `04 06`, flip `04 66`, mirror `04 61`,
   power `04 00`, block inquiry `7E 7E 00`. A syntax error (`90 60 02`) means not supported.
2. Decode pan, tilt, zoom and focus, and note whether they're signed.
3. Back-to-back rate for pan/tilt, and whether pipelining three inquiries works (send all, then
   read). This decides how a 5 Hz readback is done.

## 5. Ranges

1. **Pan and tilt end stops**: drive (`06 01`) at speed 08 each way from the start position, until
   readback is still for four reads; Stop; record; go back to the start. Cap each drive's time.
2. Absolute move past each end: does it clamp at the end stop or refuse?
3. **Zoom**: absolute zoom to 0 and past the expected top (e.g. 0x4000); record where it stops.
4. **Focus**: read only, at both zoom ends (zoom tracking moves it). Set it only with permission.

## 6. Command behaviour

1. Ack and completion times for an absolute pan/tilt move: does completion come with the ack
   (before the move) or at the end? If early, stillness must come from readback.
2. Is readback live during a move?
3. The same move at absolute speeds 01 and 18: does the speed change the motion?
4. Drive speeds 01 to 18 (tilt's top may be 17), pan and tilt, both ways: steady counts per second,
   the readback's slope from 0.6 s to 1.5 s into a 1.6 s drive (the start accelerates for about
   half a second, so shorter bursts read slow).
5. Minimum step: absolute moves of 1, 2, 3, 4, 5, 8 counts in pan and tilt.
6. Zoom: start delay and rate of an absolute zoom.

## 7. Angles at wide

1. Zoom 0. From the start position, pan −900, −600, +600, +900 counts and tilt −450, −300, +300,
   +450, returning between steps.
2. For each pair (reference, moved), match SIFT features and fit a homography H with RANSAC.
3. Fit the focal length f for which K⁻¹HK is closest to a rotation, separately over the pan pairs
   and over the tilt pairs. Read each rotation's angle and fit counts per degree for each axis.
4. Check: the two f values should agree within a few percent; the target's width in pixels at f
   should give its measured distance; and the end-stop span in degrees should match the spec
   sheet, if there is one.

## 8. Focal length against zoom

1. Zoom steps of about 200 raw units, wide to tele, aimed at a patterned part of the scene.
2. At each step, pan and tilt ± a count chosen so the picture moves about 250 px (from the
   previous step's f), match features, and take f = shift / tan(counts ÷ counts per degree).
3. Record f, horizontal and vertical field of view. Interpolate between steps in ln f: f grows
   faster towards tele.
4. If the tele end finds no matches, check focus first: at tele the closest focus distance may be
   beyond nearby targets (the Tongveo's was about 3 m or more), so aim at something farther and
   brighter. Check with a second method: the scale between the last measured zoom and tele at the
   same aim, through a homography (f_tele = f_previous × scale). If neither matches, record it as
   not measured rather than guessing.

## 9. Repeatability and timing

1. Reference: approach the position from one fixed side (e.g. from −200, −200), settle, capture.
2. **Direct returns**: from ±300 pan, ±200 tilt and the diagonals, go straight back; capture;
   error = where the reference's centre lands (homography).
3. **Same-side returns**: from the same places, go via the fixed approach point first.
4. Do both at zoom 0 and at a mid zoom. Report max and RMS in px and in degrees.
5. Timing: command → first readback change → first picture change (frame difference against the
   last frame before the command), four moves each way, on the scan's capture path.

## 10. Locks (with permission)

**Ends of the picture settings.** With the exposure mode Manual, send each of shutter, iris and gain
values from 0 past the expected top and read each back; with WB Manual, the same for R and B gain.
Then step each through what it took and watch the picture (its mean brightness or colour over NDI):
a camera may take values that change nothing (the Tongveo's iris takes and reads back 0..255, and
nothing changes above 15). The profile holds the part that changes the picture.

Set and read back: AE Manual with fixed shutter, iris and gain; WB Manual with R/B gains; focus
Manual at the position autofocus found. Then restore the recorded start state. Note any mode
value outside Sony's set (the Tongveo's WB inquiry replies `EE`).

## 11. Results

Post the table on the camera's issue (or the PTZ module's, #274) and add the profile.

| | Tongveo (2026-12-12) | New camera |
|---|---|---|
| Protocol, port | Sony VISCA over IP, UDP 52381; raw VISCA on UDP and TCP 52381 also accepted | |
| Model via VISCA | no (version inquiry: syntax error) | |
| Inquiry time | 50–150 ms (50 ms tick); 8/s back to back; 3 pipelined in ~80 ms | |
| Pan range (raw) | 0 – 25100 (≈260°); absolute moves past an end are clamped | |
| Tilt range (raw) | 0 – 12480 (≈137°); start view 6291, near the middle | |
| Pan sign | + right | |
| Tilt sign | + up | |
| Zoom range (raw) | 0 – 1437 | |
| Focus (raw) | signed 16-bit around 0; a direct position is acknowledged and ignored, so the app drives to `focus` by readback (#865); at top speed it drives ~50 units/s at wide, ~100 at tele, near 724 to far -4152 at any zoom (2026-12-23), so end to end takes 100 s and 50 s | |
| Focus mode | any zoom turns autofocus on and leaves it on; a focus drive turns it off (2026-12-22). In manual the app asks for manual again after each zoom | |
| Zoom drive speeds 0 – 7 | 117, 135, 152, 177, 210, 260, 370, 570 units/s; about 0.45 s to start and 0.4 s to stop; a drive the other way is ignored unless a stop goes first; small absolute moves stop and start the lens (2026-12-22) | |
| Gain | 0 – 99 (2026-12-21), little change above 90 | |
| Shutter | 7 – 27; 7 and 8 look the same as 9, so the profile has 9 – 27 | |
| Iris | takes 0 – 255; 0 closed, nothing changes above 15, so the profile has 0 – 15 | |
| R and B gain | 0 – 99 (WB Manual) | |
| Completion | with the ack, before the move | |
| Absolute speed | ignored (~2000 counts/s peak) | |
| Drive speed 01 / 08 / 18 | pan ~530 / 2760 / 5360, tilt ~210 / 960 / 2230 (17h, its top; flat from 14h) counts/s, steady (re-measured on #676; #274's 0.6 s bursts read ~110 / 1550 / 2850, the start's acceleration included) | |
| Minimum step | 3 counts; moves in 2-count steps | |
| Pan counts per degree | 96.5 (±3%) | |
| Tilt counts per degree | 90.9 (±3%) | |
| f at wide (1080p) | ~3700 px, HFOV 29° | |
| f at tele | ~56 500 px at zoom 1437 (HFOV 1.95°, ~15× wide); 26 600 at 1198 | |
| Closest focus at tele | about 3 m or more (things at 2–3 m stay blurred) | |
| Return error, direct | 6–14 px (0.07–0.1°) | |
| Return error, same side | 2–4 px (0.05° wide, 0.02° at zoom 800) | |
| Backlash | pan ~5–6 counts, tilt ~2–3 counts | |
| Command → readback | 0.2–0.33 s | |
| Readback → picture (NDI\|HX) | +0.03–0.13 s | |

## 12. Pass criteria for mapping (#309)

- Readback answers, and is live during moves.
- Same-side return error under ~5 px at 1080p at the zoom scans use.
- Counts per degree known to within ~3% (image refinement corrects the rest).
- A capture path with steady latency, measured.

A camera that fails the first can still be used for mapping, as #309's "Without a PTZ" describes:
angles come from the pictures alone.
