# 0014. VISCA has priority over NDI for PTZ control; NDI is the fallback

Status: accepted (2026-12-20). Context: scoobiekw/MagicLumenSynth#676 (follow-up to #668, #672);
measured with `tools/ptz_latency.py` on the Tongveo (ScoobieCam) at 172.16.104.69.

## Context

A PTZ camera can be moved two ways: over VISCA over IP by the PTZ module (`lumensynth/ptz.py`), or
over NDI by NDI In, when its source takes PTZ (`lumensynth/ndi_ptz.py`). The Tongveo takes both. The
performance instrument's NDI PTZ Group holds an NDI In and a PTZ head, and its Pan, Tilt, PTZ zoom
and preset Controls (and the TouchOSC joystick on them) drive the head. The head's address starts as
`none` and its profile as Sony, so out of the box the controls moved nothing. With the address set
and the default profile left on a Tongveo, only down and left worked: the Tongveo's middle reads as
pan 5.5, tilt 7.3 under Sony's ranges, past Max, so a drive right or up counted as being at the
limit. The question was which path a control should use when a camera takes both.

Some PTZ cameras have no NDI at all, only HDMI or SDI into a capture device. For those, VISCA is the
only way to move them (a Camera In for the picture, a PTZ head with its address for the moves).

## Measurements

The same observer timed both paths: the camera's VISCA readback, pipelined two inquiries at a time
(a reading every ~30 ms), plus the NDI picture as NDI In receives it (35 frames a second), whose
"seen" times include the video's own delay. Medians of 3 trials per direction. VISCA drives used
speed byte 8, NDI drives 0.5.

| | start (readback) | stop (readback) | start (seen) | stop (seen) |
|---|---|---|---|---|
| VISCA right / left | 227 / 219 ms | 348 / 336 ms | 275 / 264 ms | 441 / 427 ms |
| VISCA up / down | 237 / 231 ms | 336 / 306 ms | 274 / 295 ms | 438 / 406 ms |
| NDI right / left | 156 / 203 ms | 312 / 327 ms | 228 / 233 ms | 409 / 542 ms |
| NDI up / down | 189 / 208 ms | 282 / 302 ms | 222 / 269 ms | 370 / 409 ms |

- A command's own cost: VISCA's acknowledgement in ~1 ms, an NDI call returning in under 1 ms.
- Speed range (pan, steady): VISCA byte 1 → 536 counts/s, 2 → 1057, 4 → 1903, 8 → 2791,
  16 → 3900, 24 → 5358; NDI 0.01 → 0 (doesn't move), 0.02 → 534, 0.05 → 1060, 0.1 → 1594,
  0.25 → 2208, 0.5 → 3417, 1.0 → 5345. Both paths have the same slowest and fastest speeds.
- Continuous moves: both follow a speed change mid-move, up and down, to the same levels
  (VISCA bytes 2/12 → 1065-1172/3370-3411 counts/s; NDI 0.05/0.6 → 1055-1186/3706-3750), reaching
  halfway to a new speed in 129-246 ms (VISCA) and 211-274 ms (NDI). Re-sending a VISCA drive every
  50, 100, 200 or 500 ms moves the head as one drive does.

NDI starts the head ~30-50 ms sooner. Stops, the speed range and following a stick are the same
within the spread. Responsiveness doesn't choose between them.

## Decision

**VISCA has priority. NDI is the fallback.**

- A PTZ head whose camera answers over VISCA drives it, and an NDI In beside it is left alone.
  VISCA brings readback: the Range (Min/Max) holds a drive in speed mode, controllers are shown
  where the camera is, and position mode and presets work on the Tongveo, which ignores NDI's
  absolute moves. It is also the only path for HDMI/SDI cameras on a capture device.
- While the head's camera doesn't answer (no address, or not answering), the head hands what is
  done to it to the NDI In in its Group (`ptz.Handover`), which moves the camera over NDI. Only
  changes go over, as they happen, so handing over never moves the camera by itself. The frame the
  camera answers over VISCA, NDI In's speeds go back to 0 and it is left alone.
- A reading far outside the head's profile (`ptz.fits`) places no limit on a drive, so a wrong
  profile no longer blocks two directions. The page already says the profile looks wrong.

## Consequences

- The instrument's controls move a camera that takes NDI PTZ with no setup, and a VISCA address
  makes them use VISCA, with no change to the patch or to the TouchOSC layout.
- The VISCA address needn't be typed: a head's `address` is `auto` unless set, the IP address of the source its
  Group's NDI In receives. A source that isn't a camera doesn't answer VISCA, so NDI stays the fallback.
- An NDI In used on its own (not in a Group with a PTZ head) is unchanged.
- While the head's camera answers, the NDI In in its Group sends no PTZ commands of its own, only Stop (2026-12-24:
  speeds left on there drove a Tongveo's pan and focus against their ends while VISCA drove it too, and its zoom and
  focus stopped moving until it was turned off and on; the cause isn't proven).
- The zoom and focus wheels (#865) play positions, which the Tongveo ignores over NDI, so NDI In runs them there by
  speed for the time a turn takes (`ndi_ptz.RUN_RATES`). With no readback they land near, not exactly, and focus is
  slow: ~11 units/s, the one NDI speed that moves it, where VISCA reaches ~49.
- The head's exposure, iris, gain and shutter go over too. NDI has no shutter or iris priority, so those go as auto,
  and the Tongveo's iris opens to 13 of its 15 steps there. So do white balance, red and blue gain; one push
  waits for its button as over VISCA, but NDI has no mode for it, so until then the camera keeps the balance it had.
- Over NDI, a joystick's small pushes multiplied by `max_speed` (0.25) fall below 0.02, where the
  Tongveo doesn't move. This is a feel issue for NDI In's speed scaling, taken up in #729.
- The Tongveo profile's drive table (byte 1 → 110, byte 24 → 2850 counts/s) is well below what the
  camera measured here (536 and 5358), so VISCA drives run faster than `max_speed` says: re-measured
  and updated in #731.
