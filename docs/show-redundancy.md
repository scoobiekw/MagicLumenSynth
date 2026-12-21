# Show redundancy: Primary, Backup and a video router

Status: roadmap only, nothing built, **not urgent** (the maintainer, 2026-12-21). The plan is a
wayfinder map, scoobiekw/MagicLumenSynth#770, with tickets #771 to #784. This page holds what they
rest on.

## What the maintainer wants

A second machine runs the app as **Backup** and follows **Primary**, so it can take over at
once; Primary's clips and imported shaders are copied to it; and a video router (Blackmagic
Videohub, Lightware LW2/LW3) switches the projectors' source from Primary to Backup.

## What exists to build on

| Need | Exists | Where |
|---|---|---|
| Control in | OSC on UDP 9010: every parameter at `/lumensynth/<instance>/<param>`, Triggers, Groups' Controls, `transport/...`, `sync` | `osc.py` |
| State out | OSC feedback on 9011; OSCQuery tree on TCP 9012 with values streamed over a WebSocket (read-only) | `control_feedback.py`, `oscquery.py` |
| Another client | Web controller on TCP 9013: WebSocket, pairing code, its own sender thread | `web_controller.py` |
| Finding peers | mDNS/DNS-SD advertiser (`_osc._udp`, `_oscjson._tcp`, `_lxeditor._tcp`), no dependencies | `advertise.py` |
| Time | Master clock with Link, Pulse and Resolume sources; Transport beside host time (ADR 0002); a show controller runs the show (ADR 0009) | `clock.py`, `link_clock.py`, `osc_clock.py`, `transport.py` |
| Patches | A saved graph with its Layout (ADR 0008); the Groups library (what Looks became) as files in the settings folder | `patch.py`, `store.py`, `group_library.py`, `looks.py` |
| Media | Clips by path; a relative path is also looked for in the bundled patches folder | `media.py`, `media_host.py`, `missing.py` |
| Shaders | One folder per kind under the Shaders folder (ADR 0005); File > Scan and Import copies them in | `shader_folders.py`, `shader_import.py` |
| Outputs | Mapping, Combine, Full Screen, NDI Out, Video Out: one projector per Mapping | `mapping.py`, `combine.py`, `projectors.py` |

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
| 771 | grilling | Sync model, roles, failover trigger | |
| 772 | grilling | The rig: routers, projectors, who flips | |
| 773 | research | Router protocols from vendor documents | |
| 774 | prototype | Backup follows Primary's OSC, clock, values | |
| 775 | task | Role and peer link | 771, 774 |
| 776 | task | Mirror patch edits, parameters, Groups, Transport | 771, 774, 775 |
| 777 | research | Files a patch uses; compare and send | 771 |
| 778 | task | Send clips to Backup | 775, 777 |
| 779 | task | Send shaders to Backup | 775, 777 |
| 780 | task | Router client: Videohub | 772, 773 |
| 781 | task | Router client: Lightware LW3 | 772, 773, 780 |
| 782 | task | Router client: Lightware LW2 (if owned) | 772, 773, 780 |
| 783 | task | Router control surface (OSC, TouchOSC, Web controller) | 780 |
| 784 | task | Show-day checks | 776, 778, 779, 783 |

The router chain (772, 773, 780 to 783) does not depend on the Backup chain, so it can go
first or alone: the router also serves a single machine feeding two projector sets.

## Open questions for the maintainer

1. **Sync model:** mirror Primary's state (a snapshot on join, then values at a rate: easy to
   rejoin) or replay its commands (cheap, but Backup drifts if it misses one)? A hybrid is
   the likely answer. (#771)
2. Does Backup render the same patch live (hot, uses a GPU) or sit loaded and idle (warm)?
   It decides what "at once" costs. (#771)
3. **Discovery:** an mDNS peer service like `advertise.py`, or a typed address (show networks
   often have no mDNS)? (#775)
4. Who decides to fail over: the performer's button, or Backup on seeing Primary lost? Should
   the router ever switch by itself? (#771)
5. **Which router models** do you own or plan to (Videohub size, Lightware MX2 or MMX; LW2 or
   LW3 firmware), how many projectors, and does each have its own output? (#772)
6. Clips are large: is the show network fast enough, or is the copy done on the bench and only
   checked on show day? (#777)
7. Should Backup follow the Transport and Master clock over the same feed, or take Link for
   tempo and a Transport feed? (#774)
8. May Backup be edited, or is it read-only while following?
