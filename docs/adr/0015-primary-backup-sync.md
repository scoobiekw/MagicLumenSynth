# 0015. Backup follows Primary by a snapshot, then ordered forwarding

Status: accepted (2026-12-21). Context: scoobiekw/MagicLumenSynth#771, `docs/show-redundancy.md`.
Not urgent: nothing is built. (0013 was taken on main by another ADR, so this is 0015.)

## Context

A second machine, **Backup**, should follow **Primary** so it can take over at once, with a
video router switching the projectors on the operator's word. The maintainer and a design
session settled how Backup follows. The OSC server, OSCQuery, the Web controller's WebSocket and
the mDNS advertiser already exist; none of them carries patch edits.

## Decision

- **A hybrid.** When Backup joins, Primary sends a **snapshot** (the patch and every current
  value). After that it forwards each edit and control message it applies, **in the order it
  applied them**. Undo on Primary is forwarded as the edits it produced.
- **Control comes only from Primary.** Controllers (TouchOSC, the web controller, MIDI) talk to
  Primary alone; Backup applies what Primary applied. At failover the controllers are pointed at
  the new Primary (#789).
- **Close is enough.** Patch, values and timing match. State that builds frame by frame
  (Feedback trails, module history, MilkDrop's randomness and equations) may differ.
- **Mirrored:** the patch (Mapping surfaces, masks, keystone), every parameter value, Groups,
  Looks and the Group library's swaps, Transport and tempo. **Not mirrored:** app settings,
  ports, window and pane layout, which screen each Full Screen goes to, audio and MIDI device
  choices, Key bindings.
- **Clock:** both machines follow the same external clock (Link or Pulse) themselves; Primary
  also forwards Transport and tempo, which covers Tap tempo.
- **Audio:** Backup has its own split of the same feed and always uses it. MIDI and DMX that
  drive Followers come through Primary as forwarded values until failover.
- **Standby is hot by default** (Backup renders the same patch to its outputs). Warm (loaded,
  not drawing) is a setting for a weaker machine and may hitch on its first frame (#701).
- **The link:** one TCP connection (a WebSocket) on its own port: ordered, reliable. A wired
  network is recommended.
- **Pairing:** Backup picks its Primary once, from an mDNS list or a typed address, confirms
  with a short code shown on Primary, and remembers the pairing.
- **Drift:** every few seconds Backup compares a checksum of its patch and values with
  Primary's; on a mismatch it asks for a fresh snapshot. This only reads from Primary and is
  never a file sync. Backup's status shows when they last matched.
- **A dropped link:** Backup keeps drawing its last state, shows "Not following Primary",
  retries and takes a snapshot on reconnecting. It never unlocks or takes over by itself.
- **A file Backup lacks:** the edit applies, the box shows as Missing (as `missing.py` does),
  and the operator gets a notice. Nothing is copied during a show.
- **Versions:** Backup follows only a Primary running the same MagicLumenSynth version;
  otherwise it refuses, with a notice naming both versions.
- **Timing:** each change is applied as it arrives, with no delay correction. Quantised actions
  (Swap, a quantised Look) are forwarded with the beat they are aimed at, so both machines land
  on the same beat.
- **One Backup** for now; the design does not rule out a second.
- Already settled beside this: failover is manual, by the operator on Backup; the router never
  switches by itself; Backup is read-only until a deliberate unlock; on promotion the roles
  swap and the old Primary follows the new one (#789).

## Consequences

- The peer link is a new service beside OSC, OSCQuery and the Web controller; patch-level edits
  need change events the app lacks today (#776).
- Failover is a visible cut, so exact frame state is not worth chasing.
- Asset copying stays off-show (#777 to #779).
