# Show redundancy: Primary, Backup and a video router

Status: roadmap only, nothing built, **not urgent** (the maintainer, 2026-12-21). The plan is a
wayfinder map, scoobiekw/MagicLumenSynth#770, with tickets #771 to #784 and #789. This page holds what they
rest on.

## What the maintainer wants

A second machine runs the app as **Backup** and follows **Primary**, so it can take over at
once; Primary's clips and imported shaders are copied to it; and a video router (Blackmagic
Videohub, Lightware LW2/LW3) switches the projectors' source from Primary to Backup.

## What exists to build on

| Need | Exists | Where |
|---|---|---|
| Control in | OSC on UDP 9010: every parameter at `/lumensynth/<instance>/<param>`, Triggers, Groups' Controls, `transport/...`, `sync` | `osc.py` |
| State out | OSC feedback on 9011; OSCQuery tree on TCP 9109 with values streamed over a WebSocket (read-only) | `control_feedback.py`, `oscquery.py` |
| Another client | Web controller on TCP 9110: WebSocket, pairing code, its own sender thread | `web_controller.py` |
| Finding peers | mDNS/DNS-SD advertiser (`_osc._udp`, `_oscjson._tcp`, `_lxeditor._tcp`), no dependencies | `advertise.py` |
| Time | Master clock with Link, Pulse and Resolume sources; Transport beside host time (ADR 0002); a show controller runs the show (ADR 0009) | `clock.py`, `link_clock.py`, `osc_clock.py`, `transport.py` |
| Patches | A saved graph with its Layout (ADR 0008); the Groups library (what Looks became) as files in the settings folder | `patch.py`, `store.py`, `group_library.py`, `looks.py` |
| Media | Clips by path; a relative path is also looked for in the bundled patches folder | `media.py`, `media_host.py`, `missing.py` |
| Shaders | One folder per kind under the Shaders folder (ADR 0005); File > Scan and Import copies them in | `shader_folders.py`, `shader_import.py` |
| Outputs | Viewport Out, Combine, Full Screen, NDI Out, Video Out: one projector per Viewport Out | `mapping.py`, `combine.py`, `projectors.py` |

Nothing exists yet for: a role (Primary or Backup), a peer link, patch-level change events
(only parameter values stream), an inventory of the files a patch uses, a file transfer, or a
router client.

## Companion's router modules, as a reference

Read 2026-12-21 from GitHub. **All three are MIT** (Copyright Bitfocus AS, William Viker,
Håkon Nessjøen): `companion-module-bmd-videohub` (TypeScript), `companion-module-lightware-lw2`
and `-lw3` (JavaScript). MIT would let code be copied into this GPL-3.0 project with the
notice kept, but they are Node and the app is Python, so the use is behaviour, not code. The
vendors' own protocol documents could not be fetched (Blackmagic's is not linked from its
developer page; the Lightware links are 404), so ticket #773 gets them first.

- **Videohub** (TCP; Blackmagic's usual port is 9990, not verified in the module): text blocks,
  a header line ending `:`, body lines, a blank line ends the block. The device dumps its whole
  state on connect (routing, labels, locks, status, device info) and later sends changes
  unasked as the same blocks, so the client's table is whatever the device last said. A route
  is `VIDEO OUTPUT ROUTING:` then `<output> <input>` lines (zero-based). Each command is
  answered `ACK` or `NAK` in order. The module allows 4 in flight, times an ACK out at 2 s and
  then reconnects, and treats an ACK as "accepted": the status blocks that follow are the
  truth. A `PING:` every 15 s; 30 s of silence means reconnect. It skips a route to a locked
  output.
- **Lightware LW3** (TCP 6107): `<id>#GET|SET|CALL|OPEN <path>`, replies in `{id` ... `}`
  blocks, notifications start `CHG`. A route is `CALL /MEDIA/VIDEO/XP:switch(I1:O2)`
  (`/MEDIA/XP/VIDEO` on MX2); `OPEN` subscribes. The module has no ping, retry or timeout, so
  a request with no reply stays pending for ever: a gap to fill.
- **Lightware LW2** (TCP 10001): `{1@2}` is a crosspoint, `{%n}` loads a preset; replies are
  `(O2 I1)` lines; `{iname#n=?}` asks names. No keepalive.
- **Lessons:** keep a state table the device overwrites; believe a command only when the status
  says so; queue and window commands; time out and reconnect; show Connecting, Connected and
  Lost; after a reconnect, compare the table with what was asked before acting.

## The map

Every ticket carries `priority:lowest`. Blocking edges are GitHub dependencies on the issues.

| # | Type | Ticket | Blocked by |
|---|---|---|---|
| 771 | grilling | Sync model, roles, failover trigger (settled, ADR 0015) | |
| 772 | grilling | The rig: routers, projectors, who flips | |
| 773 | research | Router protocols from vendor documents | |
| 774 | prototype | Backup follows Primary's OSC, clock, values | |
| 775 | task | Role and peer link | 771, 774 |
| 776 | task | Mirror patch edits, parameters, Groups, Transport | 771, 774, 775 |
| 777 | research | Files a patch uses; copy off-show with a check | |
| 778 | task | Send clips to Backup | 775, 777 |
| 779 | task | Send shaders to Backup | 775, 777 |
| 780 | task | Router client: Videohub | 772, 773 |
| 781 | task | Router client: Lightware LW3 | 772, 773, 780 |
| 782 | task | Router client: Lightware LW2 | 772, 773, 780 |
| 783 | task | Router control surface (OSC, TouchOSC, Web controller) | 780 |
| 789 | task | Promote Backup to Primary: unlock, swap roles, router on the operator's word | 775, 776, 783 |
| 784 | task | Show-day checks | 776, 778, 779, 783, 789 |

The router chain (772, 773, 780 to 783) does not depend on the Backup chain, so it can go
first or alone: the router also serves a single machine feeding two projector sets.

## Decided by the maintainer (2026-12-21)

- **Discovery:** either way works; mDNS is welcome as it is cheap (#775).
- **Failover is manual:** the operator triggers it on Backup. The router never switches on its
  own.
- **Both LW2 and LW3 will be supported** (#781, #782); neither is dropped.
- **Router:** one older 8x8 Lightware HDMI router, 1080p. Whether it speaks LW2 or LW3 is not
  known: Companion's LW3 module lists only MX2-8x8-HDMI20, MMX8x8-HDMI-4K and OPTC as tested,
  its LW2 module says "legacy", and no source read names the older 8x8s' protocol. Find the
  model label and firmware and see which port answers (LW2 10001, LW3 6107); then it is the first of
  #781 and #782 to be built and tested (#772).
- **Transfer is off-show only:** clips, shaders and patches are copied on the bench or between
  sets, never over the show network. #777 to #779 stay simple: a copy and a check.
- **Backup starts read-only.** A deliberate unlock allows a live edit in a show or rehearsal;
  then the operator promotes Backup to Primary, and the router switch follows the operator's
  instruction, as a physical router change is not frame-clean (#789).
- **Roles swap:** when Backup becomes Primary, the old Primary becomes Backup and follows the
  new Primary. If the new Backup's clips, shaders or patches are out of date it shows the
  operator a notice; the operator chooses when to sync, nothing syncs by itself during a show,
  and a sync must not disturb the new Primary's performance (#775, #776, #777 to #779, #789).

## Sync model (settled 2026-12-21)

Recorded in `docs/adr/0015-primary-backup-sync.md` (#771): a snapshot on join, then ordered
forwarding of every edit and control message over one TCP/WebSocket link; controllers talk to
Primary only and are repointed at failover; hot standby by default; checksum every few seconds
with a fresh snapshot on mismatch; a missing file shows as Missing with a notice; same app
version only; quantised actions carry their beat; one Backup; pairing by mDNS list or typed
address, confirmed by a code.

## Open questions for the maintainer

1. The exact model label and firmware of the Lightware router, and its protocol. (#772)
2. How many projectors, and does each have its own router output? (#772)
