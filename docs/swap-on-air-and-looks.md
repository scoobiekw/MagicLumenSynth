# Swap on air and Looks: design

A design for #525 (a Swap that starts on the beat or bar and crossfades from the old chain to the
new) and #528 (Looks: 8 per side, recalled on the bar, gliding over beats, carrying the FX chain).
Nothing here is built. It is to be built after the show of 2026-12-30. Written 2026-12-23 against
main at `1f256dc`.

Words are GLOSSARY.md's. A bare `#N` is an issue of this repo. Three words are new here and would go
into the glossary when built: **standby** (the second Group beside a swappable Group), **swap Mixer**
(the Mixer between the two) and **Look** (with a new meaning, see choice 3).

Every number says where it comes from: *measured* (by an earlier ticket, in the docs), *counted* (by
a script over the patch file, no graphics), *timed under load* (Python only, on this PC while the CI
runner was busy and the CPU at 100 %, so rough) or *guess*. Section 9 lists what must be measured
before the gate is called.

## 1. Choices for the maintainer

**Decided by the maintainer, 2026-12-23: all seven as recommended.** The rest of the document assumes them.

1. **How a Swap crossfades.** Recommended: a **standby** Group beside the Group, with a Mixer between
   them that is always in the patch. A Swap loads the new chain into the standby, where nothing is on
   air, and on the bar the Mixer fades across (section 4). The other ways (two live edits on air; all
   chains kept in the patch; Groups inside Groups first) are compared in section 3.
2. **The FX chain leaves the side's Group.** Today the instrument's FX chain (Edges, Delay, Feedback,
   Twirl, RGB shift) is inside `side_a` with the sources. To swap it alone it becomes a Group of its
   own beside the side. Its 18 Controls then answer at `/lumensynth/side_a_chain/<control>` instead of
   `/lumensynth/side_a/<control>` (the same on B). The controller pages look as they do now; anything
   mapped to the old addresses by MIDI or another program has to be mapped again. Recommended: yes.
   This is what makes #543's nesting unnecessary (section 2).
3. **The word "Look".** The glossary retired it (it was a saved chain on a Bus router input). #528
   and the performance instrument use it for a side's saved state. Recommended: give "Look" the new
   meaning, and remove the deprecated alias `/lumensynth/<router>/look <n> <name>` in the same
   change, so one word has one meaning.
4. **What a Look holds.** Recommended: every parameter of the side's Group (levels, blend, source
   geometry, kaleido, blur, the FX level), their modulators and Bypass, the FX chain's name and the
   values of its Controls. Not the source picks (a Look then lies over whatever plays) and not the
   crossfader or the strip. Sources can become a setting later.
5. **Controls across a Swap.** Today they take the library Group's values. Recommended: keep that for
   a Swap by hand; a Look sets them to its own values. Whether a fader should keep its place across a
   Swap is #527's question and stays there.
6. **Where the Looks buttons go on the iPad.** The strip's room once kept for them went to the levels.
   Recommended: a "Looks" tab with both sides' rows of 8 as large buttons, each side's chain picker
   (#755) under its row, and the two settings (bar or beat, beats to glide). The other places: a row at
   the top of A1 and B1, or on the FX tabs.
7. **The fallback, if the gate fails.** #525 says: swaps lock to a side that is off air, Looks recall
   settings only. This design allows a softer one, in three rungs (section 8). Recommended: accept
   the rungs.

Smaller rules chosen here, to change if they play badly:

- Defaults: a Group given a standby waits for the next bar and fades over 4 beats (a Group without
  one swaps at once, as today, until it is set to wait); a Look waits for the next bar and glides
  over 4 beats. A Look's glide length is also its chain's fade length.
- The incoming chain's Feedback and Delay start empty and fill under the fade (no pre-roll).
- A second Swap or Look while one waits replaces it; tapping the waiting one again calls it off, as
  a Take does. A second one during a fade waits for the fade to land.
- A save during a fade saves where the fade is going.

## 2. What of #543 is needed: none

#525 and #528 are marked blocked by #543 (Groups inside Groups, and a Group refusing a Bus router fed
from outside it). Neither needs it.

- **Nesting.** The FX chain can be a Group beside the side instead of inside it. Tried on the shipped
  patch with today's edit operations (dictionaries only, no graphics): ungroup `side_a`, group its
  eleven other members again as `side_a` (same id, name, ports, 50 Controls), group the five FX
  modules as `side_a_chain` (18 Controls). The instances and wires come out identical to the shipped
  patch, so the picture and the compiled programs are the same. `side_a_chain` gets an input port at
  Edges and an output port at RGB shift; `side_a` gains a port at the FX Mixer's `b` and one at the
  blend's output. Today's `swap.swap_edits` then swaps `side_a_chain` for the library's Layer FX and
  keeps both wires, the dry wire and the Group's id. #523's own comment already named this way out
  ("the FX slot as its own Group beside the side").
- **The outside-fed Bus router.** It matters only if a Look should recall the source picks, whose
  routers sit outside the side. Choice 4 leaves them out. If they come in later, a Look can list
  instances outside its Group ("covers") without any change to what a Group may hold.

What nesting would still give, and why #543 stays open on its own: one box per side in the node
graph, and the FX Controls under the side's own address. Neither is worth holding these two tickets
for.

## 3. Approaches compared

What the code does today: a Swap is one live edit. `Host.apply_edits` builds a whole new graph for
the whole patch beside the running one, warms it up off air and swaps it in on a frame boundary
(ADR 0013); sent from OSC it is staged over two frames (ADR 0017). Programs are compiled at launch
(`Host.precompile`) and textures come from a pool. The new chain's instances have fresh ids, so
their Feedback and Delay start empty.

| | A. Two live edits | **B. Standby (recommended)** | C. Chains kept in the patch | D. Nesting first |
|---|---|---|---|---|
| What happens | On the bar an edit adds the new chain and a fade Mixer; after the fade an edit removes the old chain and the Mixer | The new chain is loaded into the standby at once; on the bar the Mixer, always there, fades across | Every chain is in the patch behind two Matrices (#719) or a Router | #543's ADR and build, then A or B inside the side |
| Live edits on air per Swap | 2, the first on the bar | 1, not on the bar and not on the picture's path | 0 | as A or B |
| Work on the bar | A whole graph swapped in | Two Group records trade places and a fade starts: values only | A route changes | as A or B |
| The fade | host-made, temporary | Mixer and `fades.py`, as the crossfader's Auto | none: a Router cuts | as A or B |
| Patch during the fade | two chains in one Group, a hidden Mixer: Controls collide, a save needs hiding rules | always a valid patch | always valid | as A or B |
| Graphics memory | the second chain only during the fade | the standby's chain always | every chain always | as A or B |
| Any library Group at show time | yes | yes | no, only what was placed | yes |
| New code | most | little: a pending queue, the trade, feedback | least | a refactor of ids, addresses, library, copy and paste, undo and the patch format before any of it plays |

Why B:

- **Nothing structural happens on the bar.** The one live edit lands when the request arrives, in a
  chain that is idle, so the picture's path is not rebuilt at the moment that has to be on time. On the
  bar the host changes two records and starts a fade.
- **It is made of parts that exist and are played already**: Swap, the Mixer with its landing zones
  (what feeds the unread side goes idle), Auto's fade in beats, quantize and its armed feedback. A
  performer can do it by hand today: two Groups into a Mixer, Swap the idle one, fire Auto on the bar.
  What is missing is one gesture for both, and the Controls following.
- **The patch is a plain patch at every moment**, so saving, Undo and the page need few special rules.
- **A's cost falls where it hurts.** On the instrument patch a Swap's Python work alone was about
  20 to 30 ms *timed under load* (section 7). A does that twice per Swap, once on the bar.

What B costs: one more Mixer pass per swappable Group at all times, the standby chain's textures held
at all times, and two more boxes per side in the node graph.

A fifth way, noted for the memory it saves: **dip through dry**. Where the chain already sits behind
a wet/dry Mixer (the instrument's FX level), fade the level to 0, Swap the now idle chain, fade back
up. No standby and never two chains at once, but it is a dip, not a dissolve, the live edit must land
inside the dip, and a chain with no dry path (a MilkDrop deck, #535) dips to black. Not recommended
as the main way; it is there if 4K memory forces it (section 7).

## 4. Swap on air

### 4.1 The parts

A Group that swaps with a fade has a **standby**: a second Group beside it, wired to the same inputs,
and a **swap Mixer** (mode Alpha, curve Linear) that takes the Group on one input and the standby on
the other and feeds whatever the Group fed before. At rest the Mixer is fully on the Group's side, in
its landing zone, so the standby is idle: no graphics time.

In the page: right-click a Group > **Swap with a fade**. It makes the standby (a copy of the Group as
it is) and the swap Mixer in one live edit, at setup time. It is refused, with the reason, unless the
Group has exactly one picture output. **Swap with a cut** takes them away again. A Group without a
standby swaps as today (a cut), and can still wait for the beat or bar.

For the instrument patch per side: `side_a_chain` (named "A FX"), `side_a_chain_standby`,
`side_a_chain_swap`. The existing wet/dry Mixer `side_a_fx` stays as the FX level and takes the swap
Mixer on its `b`.

### 4.2 What the performer does and sees

- **Page**: as today, the Group library pane's Swap button, or a library Group dragged onto the Group.
  The Group's panel gains: Wait for (Now, Beat, Bar), Fade (0, 1, 2, 4, 8, 16 beats), and while a Swap
  waits a line "Tunnel at the next bar" with a cancel button. The standby's box is dimmed and labelled
  "standby".
- **Controllers** (web controller and TouchOSC alike, from the Layout document): the chain picker
  (#755's `group_picker`) on the FX tab. Tap a chain: its button blinks until the bar, as an armed
  Take does. On the bar the faders take the new chain's labels and values, the picture dissolves over
  the fade length, and the chain's button is lit. Tap the blinking one again to call it off.
- A Swap with fade 0 cuts on the bar.

### 4.3 OSC

| Address | Arguments | What |
|---|---|---|
| `/lumensynth/<group>/swap` | `<name>` `[immediate\|next_beat\|next_bar]` `[<beats>]` | Swap to the library Group. The two options override the Group's settings for this one; without them an existing sender works as before, except that it now waits as the Group is set (a Group never set keeps "immediate") |
| `/lumensynth/<group>/swap/quantize` | `immediate\|next_beat\|next_bar` | the Group's setting, saved in the patch |
| `/lumensynth/<group>/swap/fade` | `<beats>` 0 to 64 | the Group's setting; used only with a standby |
| `/lumensynth/<group>/swap/cancel` | | call off a waiting Swap |

Feedback, sent on change and on `/lumensynth/sync`:

| Address | Value | When |
|---|---|---|
| `/lumensynth/<group>/swap/pending` | the name, or `""` | a Swap waits; cleared when it starts or is called off |
| `/lumensynth/<group>/swap/on` | the playing chain's library name, or `""` | changes on the bar, when the Swap starts: "when it lands" in #525's words |
| the Controls' `/label`s and values | | re-sent on the bar, as a Swap does today |
| the swap Mixer's `crossfade` | | moves through the fade as any Auto's does (`Host.moving_controls`) |

A refused Swap (no such library Group, a file that doesn't read) changes nothing and is reported as a
refused Swap is today (`Host._swap_message`); `swap/pending` stays `""`.

### 4.4 Data in the patch

On the Group's record, beside `library`:

```json
{"id": "side_a_chain", "name": "A FX", "members": ["..."], "ports": ["..."], "controls": ["..."],
 "library": {"name": "Layers/Tunnel", "revision": 3},
 "standby": {"group": "side_a_chain_standby", "mixer": "side_a_chain_swap", "on": "a",
             "quantize": "next_bar", "fade": 4}}
```

The standby's record carries `"standby_of": "side_a_chain"`, so the page dims it and the controller
generator leaves it out. A Group without a standby keeps `quantize` alone, as `"swap": {"quantize":
"next_bar"}`. A waiting Swap is not saved: it is the host's, like a queued Trigger.

`on` says which Mixer input the Group is on. **The swap Mixer's crossfade belongs to the host**: when
a patch opens, when Undo restores one, and when a fade lands, the host sets it to the end `on` names.
That one rule answers saving and Undo below.

The patch format number does not change: these are new optional fields on a Group, which an older
build ignores (it would see two Groups and a Mixer and play the one the Mixer was saved on).

### 4.5 The sequence

1. **Request** (any time). The host reads the library Group. If that fails: refused, nothing changes.
2. **Load**, at once: today's Swap, but of the *standby* (`swap.swap_edits` with the standby's id),
   one live edit, staged over two frames as ADR 0017 has it, warmed up off air. The standby is idle,
   so no pixel on air changes. `swap/pending` goes to the name. For a Look, the chain's Controls are
   set now, to the Look's values, with no glide (nobody sees them move).
3. **Point**: the first beat or bar (as set) after the load is in. With `immediate`, the frame after.
   The host does three things in that frame, before it draws:
   - **The trade.** The two records exchange `members`, `ports`, `controls` and `library`, and `on`
     flips. The Group keeps its id, name, position and settings, so its Controls' addresses, MIDI maps
     and the controllers keep working, exactly as after a Swap today. No graph is built: Groups are a
     view, and no instance or wire changed.
   - **The fade.** A `fades.Fade` on the swap Mixer's crossfade to the other end, over the fade's
     beats. The Mixer leaves its landing zone, so the new chain is on air from this frame. Fade 0: the
     crossfade is set to the other end and the old chain is idle from this frame.
   - **Feedback**: `swap/pending` `""`, `swap/on`, labels and values.
4. **Fade.** Both chains run. Linear in beats of the Master clock; with the Mixer's landing zones the
   mix itself runs over the middle nine tenths of the time.
5. **Landed.** The Mixer is fully on the new chain, the old one (now the standby) is idle. It stays
   loaded: its textures are reused by the next load, and Undo can bring it back without a live edit.

### 4.6 What happens to

- **Feedback and Delay memory.** The new chain's instances are new, so their memory starts empty and
  fills while it fades in: the dissolve hides the cold start. The old chain's memory keeps running to
  the end of the fade. A MilkDrop deck (#535) gets the blend from preset to preset it needs. Pre-roll
  (running the standby as a preview from the load to the bar so it arrives with its trails) is left
  out: it costs a second chain's graphics time for up to a bar before every Swap.
- **Modulators.** `Graph.advance` moves every instance's glides, rates and modulators each frame, idle
  or not, so the new chain's LFOs are in step with the Master clock when it comes on. A modulator
  whose shape is Once is started at the point (performance instrument 4.5). The old chain's
  modulators run through the fade and after.
- **Bypass.** Per instance, as ever, and it comes with the library Group. The swap Mixer is left off
  the controllers; a Swap clears its Bypass, since a bypassed Mixer passes its `a` whatever is playing.
- **Wires in and out.** The standby is wired to the same sources as the Group and to the Mixer's
  other input. A load keeps them as a Swap does today: by port id, else in order (#719). One thing to
  guard in the build: as I read `swap.py`, a library Group with fewer ports than the one it replaces
  drops the wire of the port it lacks, and the next Swap doesn't get it back. For a pair, the load
  should wire the standby's inputs as the Group's are wired, not as the standby's last chain was.
- **Undo.** One step per Swap, made at the request ("Swap A FX to Tunnel"). Undone before the point:
  the Swap is called off and the standby holds what it held. Undone during or after the fade: the old
  chain plays again at once, a cut. `graph_history.restore` keeps the current values of instances both
  patches have, which would leave the Mixer on the wrong side; the rule in 4.4 (the host sets the
  Mixer from `on` after a restore) puts it right. Redo is the Swap again, as a cut.
- **Saving mid-fade.** Before the point the patch is saved as it plays, with the new chain loaded in
  the standby and no memory of the wait. After the point `on` already names the new chain, and the
  host writes the Mixer's crossfade at that end, not its moving value: the file is the patch as it
  will be when the fade lands.
- **A second Swap while one waits.** It replaces it: the standby is loaded again and the point is
  worked out again. The same name again calls it off (the standby keeps the chain, which harms
  nothing).
- **A second Swap during a fade.** The standby is then the outgoing chain and still on air, so it
  can't be loaded without a jump in the picture. The request waits (one deep, the latest wins,
  `swap/pending` shows it), loads when the fade lands and goes at the next point after that. The other
  rule, cutting the fade short, is easy to switch to if waiting plays badly.
- **A Look during a Swap's fade, or a Swap during a Look's**: the same rule, since a Look's chain
  change is a Swap.
- **A missing or failing Group file.** Found at the request: refused, the old chain plays on. A chain
  that fails to build is found at the load, off air, and the load is dropped whole (a live edit
  either lands or doesn't). Nothing can fail on the bar, because nothing is built there.
- **A tempo change.** The wait and the fade are in beats of the Master clock, so both follow the
  tempo. `resync` moves the beat count by whole beats: a waiting Swap lands sooner or later with it,
  and a running fade jumps by those beats. That is what a Take and an Auto do today.
- **A hand on the swap Mixer** (in the page): stops the fade, as on any Auto, and leaves a mix. The
  next Swap fades from there; opening the patch puts it on its side.
- **A live edit by hand during the wait or the fade.** Waits are kept by Group id and fades by the
  instance's values, both of which a live edit carries over (as `_queued` and `Fades` do today). If
  the edit removes the Group, the standby or the Mixer, the wait is dropped.
- **Other Groups and the Look alias.** A Group without a standby is untouched but for the wait.

## 5. Looks

### 5.1 What the performer does and sees

Eight Looks per side. A row of eight buttons: **tap recalls** on the next bar, **hold (0.6 s) saves**,
the **lit** one is the last recalled, a **blinking** one waits for its bar, a **dim** one is empty.
From the bar the side's faders glide to the Look's values over the set beats (they move on the
controllers, as an Auto's fader does), switches and choices change on the bar, and if the Look's FX
chain is not the one playing it dissolves in over the same beats. A hand on a fader during the glide
takes that fader over; the others carry on.

In the page the Group's panel has the same row (click recalls, shift-click saves, right-click:
Save here, Clear, Rename) and the two settings: Wait for (Now, Beat, Bar) and Glide (beats).

### 5.2 OSC

`<group>` is the Group that owns the Looks: the side (`side_a`, `side_b`). `<n>` is 1 to 8.

| Address | Arguments | What |
|---|---|---|
| `/lumensynth/<group>/look/<n>` | none, or 1 | recall (a 0, a button's release, is ignored) |
| `/lumensynth/<group>/look/<n>/save` | | save what the side is set to now |
| `/lumensynth/<group>/look/<n>/clear` | | empty it |
| `/lumensynth/<group>/look/<n>/name` | `<text>` | name it (its button's label) |
| `/lumensynth/<group>/look/quantize` | `immediate\|next_beat\|next_bar` | saved in the patch |
| `/lumensynth/<group>/look/glide` | `<beats>` 0 to 64 | saved in the patch; 0 uses each parameter's own Glide |
| `/lumensynth/<group>/look/cancel` | | call off a waiting recall |

Feedback, on change and on `/lumensynth/sync`:

| Address | Value |
|---|---|
| `/lumensynth/<group>/look/recalled` | `<n>`, or 0 for none since the patch opened (not saved, as a Matrix's `salvo/loaded`) |
| `/lumensynth/<group>/look/pending` | `<n>`, or 0 |
| `/lumensynth/<group>/look/<n>` | 1 on the last recalled, 0 on the others: lights a TouchOSC button on its own address |
| `/lumensynth/<group>/look/<n>/saved` | 1 or 0 |
| `/lumensynth/<group>/look/<n>/label` | its name, or the number |

These follow #528's addresses. The exact feedback shape should copy what the `preset` and `salvo`
widgets already read, where that differs from this table.

### 5.3 Data in the patch

On the owning Group's record, so it is saved with the patch and copied with it:

```json
"looks": {"quantize": "next_bar", "beats": 4, "covers": ["side_a_chain"],
          "saved": [null,
                    {"name": "Slow rings",
                     "states": {"side_a_s1_geo": {"params": {"zoom": 1.4}, "depth": {}, "per_beat": {}, "mods": {}},
                                "side_a_blend": {"params": {"opacity2": 0.6}}},
                     "bypass": ["side_a_blur"],
                     "chains": {"side_a_chain": {"library": "Layers/Tunnel",
                                                 "controls": {"feedback": {"value": 0.4, "depth": 0.0, "mod": null}}}}},
                    null, null, null, null, null, null]}
```

- `states`: for each member of the Group, and of a covered Group that has no standby, what
  `Host._state` gives today: every parameter, depth, per beat and modulator settings. It is what a
  Preset carries, so never Triggers, text, Ranges, glide times, names or wires.
- `bypass`: the members that were bypassed. A Preset never carries Bypass; a Look does, because it is
  part of how the side looks.
- `chains`: for each covered Group with a standby, the library Group's name and its Controls' values
  by **Control id**. Not by instance id, because every load gives the chain's instances new ids;
  Control ids come from the library file and stay. Parameters of the chain that are not Controls are
  the library Group's own. If the chain was edited by hand since it was loaded (no `library` mark),
  the Look saves `"library": null`: recalling it leaves the chain alone and sets the Controls it has.
- `covers`: other Groups these Looks take in. For the instrument, the side's FX chain.

One Look of a side is about 5 kB of JSON *counted* (249 parameters in a side's 16 instances); 16 Looks
about 75 kB, against the patch's 112 kB. Looks are left out of what the served layout is made from
(`touchosc_serve.patch_signature`), or every save would make the controller layout again.

### 5.4 Recall

At the request: if the Look's chain is not the one playing, the Swap's load starts at once (4.5 step
2) and the Look's Control values are put on the loaded chain. The recall then waits for its point,
which is the Swap's too.

At the point, in one frame:

1. **Floats**: each parameter whose value differs gets a `fades.Fade` from where it is to the Look's
   value over the Look's beats. That is Auto's machinery: linear in beats, it follows the tempo,
   lands on the beat, shows on the controllers through `Host.moving_controls`, and a hand on that
   parameter stops its fade (`_stop_fade`). With glide 0 the values are set as a hand would, with each
   parameter's own Glide.
2. **Choices, toggles, whole numbers, Bypass, modulator settings, depth and per beat**: set on the bar.
3. **The chain**: the trade and the fade of 4.5, over the same beats. If the same chain is playing,
   its Controls glide as in 1.
4. A modulator whose shape is Once, in anything the Look covers, is started (`mod/start`).
5. Feedback: `look/recalled`, `look/pending` 0.

Values are landed directly, not through a parameter's own quantize: a Bus router's Program set at the
bar would otherwise wait for the bar after.

An instance the Look names that is gone, or a parameter its module no longer has, is skipped, as a
Preset's recall does. A library Group that is gone: the settings are recalled, the chain stays, and
the refusal is reported as a Swap's is.

### 5.5 What happens to

- **Undo.** A recall is one step, with the states before and after (`_record_states`, as a Preset's
  recall) and the Swap's step folded into it. Undo sets the values back as a hand move and brings the
  old chain back as a cut. A save or a clear is one step too, so a Look overwritten by a slip of the
  finger on stage comes back with Undo. That needs a small new kind of history step (a Group's
  field), since today's steps are structure, values or states.
- **Saving a Look mid-glide or mid-fade** saves where things are going: `_state` reads targets.
- **Saving the patch** mid-glide: targets too, as now.
- **A second Look while one waits** replaces it; the same one again calls it off. During a chain's
  fade a new Look's settings start at their own point, and its chain waits for the fade (4.6).
- **Tempo**: as for the Swap.
- **The Looks of a Group that is swapped or ungrouped**: a Swap of the owning Group drops its Looks'
  `states` for instances that are gone (they are skipped at recall); ungrouping drops the Looks with
  the record, and Undo brings them back.

## 6. Controllers

Both controllers are made from the Layout document (ADR 0016), so each new thing is a widget kind once:

- **`look`**: `{"kind": "look", "group": "side_a", "slot": 3}`. Tap sends `/look/3`, hold (0.6 s, as
  the saved colours) sends `/look/3/save`; lit by `/look/3`, blinking by `look/pending`, dim by
  `/look/3/saved`, labelled by `/look/3/label`. It is close to the `preset` kind with `slot` and
  `store_on_hold`; widen that one instead if it fits.
- **`group_picker`** (#755) gains the blink for `swap/pending` and is lit by `swap/on`.
- The generator makes the "Looks" tab of choice 6 for a patch whose Groups have Looks, and leaves a
  standby and its swap Mixer off every page. The FX chain's Controls stay on the A FX and B FX tabs:
  a Control of another Group already goes on a page with `"touchosc_page"` (#654), and PR #826 keeps
  a page's design when at least half the Controls match after a Swap.
- Touch targets stay at 44 px or more: eight buttons across a tab of the iPad fit with room.

Nothing here edits a layout during a performance: a Look's save changes the patch's Looks, not its
Layout document.

## 7. Cost

### 7.1 The live edit (the load)

This is the part of a Swap that can drop a frame, in any approach.

- *Measured* (performance instrument 4.2, #735): a warm Swap's worst frame is 17 to 19 ms, split over
  two frames, against 9 to 10 ms steady, on `tools/swap_bench.py`'s patch of a few modules, while CI
  ran. Whether it stays under 16.7 ms on an idle card was left open there.
- *Timed under load*, new: the same Swap's Python work on the instrument patch (107 instances) is far
  more than on the bench's patch. `swap.swap_edits` about 4.5 ms; `edits.apply` about 20 ms, of which
  six tenths is `copy.deepcopy` of the whole patch; `graph_history.structure` and the graph's patch
  about 2 ms each; and `Host.patch()` is built several times per edit. Halve these for an idle PC as
  a *guess*: still most of a frame, on the frame thread.
- *Read in the code, not timed*: after a Swap the served controller layout is made again
  (`ServedLayout.refresh`), and `App.served_touchosc_layout` runs the generator inside `host.read`,
  which holds the lock `run_frame` takes. `touchosc_serve.py` says a layout takes about 0.1 s under
  that lock. If that is so on the instrument with an iPad connected, every Swap today stalls the
  frames for several frames, whatever else is done.

So before any fade is built: measure a Swap on the instrument patch, idle, with and without a
controller connected, and cut what is found (tickets 1 to 3).

With the standby, the load changes no pixel and need not be on time, but a frame it makes late is
still a dropped frame.

### 7.2 The fade

For the fade's beats two chains run instead of one. An Effect at rest (Mix 0) costs nothing, so the
extra is what is turned up in the incoming chain.

- *Measured* on the show PC (RTX 2070 Super Max-Q, docs/research/render-performance.md) at 4K, while
  CI ran: a Feedback pass about 6 ms, Edges about 4 ms. A heavy incoming chain adds 10 ms or more at
  4K: over a 60 fps frame together with the rest. At 1080p, a quarter of the pixels: 2.5 to 3 ms as a
  *guess*, which should fit.
- At rest: one swap Mixer pass per swappable Group. *Guess*: 0.1 to 0.3 ms at 4K. If it shows, a
  Mixer fully on one side could pass that side through with no pass, as an Effect at rest does.
- The standby chain's five instances add to `Graph.advance` each frame: a *guess* of well under
  0.1 ms.
- A Look's glide: up to a few hundred `Fade`s stepped per frame in Python for the glide's beats.
  *Guess*: 0.2 to 0.5 ms a frame; only parameters that differ get one.

### 7.3 Memory

Textures are made when a graph is built, idle or not, so the standby holds its chain's textures.

- *Counted* (wire and pass textures at medium quality, no histories): the shipped FX chain is about
  0.37 GiB at 1080p and 1.5 GiB at 4K, of which Edges alone is about 0.28 and 1.1 GiB (20 textures).
  One standby per side doubles that: about 0.75 GiB more at 1080p, 3 GiB at 4K.
- Histories on top: Delay with `max_length` 32 is about 0.55 GB at 1080p and 2.2 GB at 4K, over the
  2 GB history budget at 4K, where it is refused already.
- *Counted*, and worth its own look: the whole instrument is about 2.5 GiB at 1080p and about 9.9 GiB
  at 4K, on a card with 8 GB. The instrument at 4K may already not fit, before any standby.

At 1080p the standby fits easily. At 4K it likely does not on this card; the dip through dry (section
3) or a lighter chain is the answer there, once measured.

## 8. The gate and its fallback

#525's gate: measured with `tools/frame_profile.py`, the CI runner idle, a Swap on air at 1080p and
4K drops no frame, numbers before and after in the pull request. If it fails: swaps lock to a side
that is off air, and Looks recall settings only.

The standby gives three rungs, checked per canvas size, and the pull request says which was reached:

1. **Dissolve.** The load and the fade drop no frame: all of this design.
2. **Cut on the bar.** The load is clean but two chains at once cost frames (likely at 4K): the fade
   is held at 0 at that size. Swaps and Looks still change the chain on air, on the bar, as a cut.
   No extra graphics time at all.
3. **The ticket's fallback, softened.** The load itself drops a frame on air even after tickets 1 to
   3: a load waits until the side is off air (idle by `on_air.py`, the crossfader fully on the other
   side). A chain already in the standby can still be traded on air, since the trade builds nothing.
   A Look recalls its settings always, and its chain only if it is the standby's or the side is off
   air.

Looks' settings recall never builds a graph, so it is outside the gate.

## 9. Guesses that need measuring

All with ROGER idle (`gh api .../actions/runners`), on the show PC, at 1080p and 4K:

1. A Swap's frames on the instrument patch (not the bench's patch): worst frame, and where the time
   goes. `tools/swap_bench.py` has no `--patch` yet.
2. The same with a web controller and TouchOSC connected: does the layout being made again stall the
   frame thread?
3. The same after the patch work is cut (ticket 2): is a load under one frame?
4. Graphics time of a fade between two heavy chains, and of the swap Mixer at rest.
5. Graphics memory in use with the instrument at 4K, with and without the standbys.
6. The first frames of an incoming chain: does anything still compile or allocate (#756, #758 are the
   known gaps: a library Group with shader text of its own, and the MilkDrop renderer's programs)?
7. A Look's glide of every parameter of a side at once: the frame thread's Python time.
8. Whether depth and per beat stepping on the bar is visible enough to need a glide.

## 10. Build order

Small tickets, each useful alone. Proposed here, not created. Tests are named by what they show.

**1. Measure a Swap on the instrument patch** (no behaviour change)
`tools/swap_bench.py --patch <file> --group <id>`, and a `--controller` option that keeps a served
layout connected. Run it idle; write the numbers into docs/research/render-performance.md. Answers
section 9, items 1 and 2. *Tests*: the tool runs on the bundled instrument patch headless and prints
a line per frame after a Swap.

**2. A live edit copies less** (no behaviour change)
`edits.apply` without the whole-patch `deepcopy` (copy what an operation touches), `Host.patch()`
built once per edit, the Group checks run on the Groups an edit touched. Useful to every live edit,
by hand or on air. *Tests*: for every bundled patch and a list of edits, the patch after is equal to
what the old code gives and the patch before is not changed; a `timing` test bounds a Swap's patch
work on the instrument patch.

**3. The served layout is made off the host's lock** (only if ticket 1 shows the stall)
Take the patch and the manifests under the lock, generate outside it. *Tests*: a frame runs while a
layout is being made (a generator held open by the test); the layout served is the same.

**4. A Swap waits for the beat or bar** (#525, first half)
A host queue of waits by Group, beside `_queued`; the Group's `swap.quantize`; the optional
arguments; `swap/pending`, `swap/on`, `swap/cancel`; the page's Wait for and the waiting line; the
Triggers list reports the Group's real quantize. Works on every Group, as a cut. *Tests*: a Swap sent
mid-bar lands on the frame the bar crosses and not before; `swap/pending` goes to the name and back;
the same name again calls it off; another name replaces it; a missing library Group is refused and
leaves nothing waiting; the wait survives a live edit elsewhere and is dropped with its Group;
`resync` moves it; a sender with no options and a Group never set swaps at once, as before.

**5. A Group's standby: Swap with a fade** (#525, second half)
The `standby` record, the page's Swap with a fade and Swap with a cut, the load into the standby,
the trade, the fade, the rules of 4.6, the generator and the page leaving the standby out. *Tests*:
after the fade lands the picture equals a plain Swap's (on chains with no memory); during the fade
every frame lies between the old picture and the new and moves one way (flat-colour chains), so no
frame is torn; the standby runs no pass before the point and the old chain none after the landing;
the Group's id, Controls' addresses and outside wires are as after a plain Swap; fade 0 cuts on the
bar; Undo before, during and after; a save mid-fade opens as the landed patch; a second Swap during
a fade waits and then plays; a chain with fewer ports doesn't lose the wire for the next; the served
layout's version doesn't change at a load.

**6. The instrument patch: the FX chain as a swappable Group** (the gate)
Split `side_a` and `side_b` as in section 2, give each chain a standby, keep the pages as they are
(`"touchosc_page"`), put the chain picker on the FX tabs. Run the gate: `tools/frame_profile.py` and
ticket 1's bench, idle, 1080p and 4K, numbers in the pull request, and the rung reached (section 8)
written into docs/performance-instrument.md. `tools/compare_controllers.py` shows the controllers
unchanged but for the picker. *Tests*: the instrument's tests with the new addresses; the two sides
are still copies of one design; a Swap of `side_a_chain` leaves `side_a`'s Controls alone.

**7. Looks: save and recall a side's settings** (#528, first half; all of it if the gate fails)
The `looks` record, the OSC of 5.2 with its feedback, the wait (ticket 4's queue), the glide in
beats, Bypass, Once modulators, Undo of a recall and of a save, the page's row. The glossary's Look
entry rewritten and the Bus router alias removed (choice 3). *Tests*: save then recall gives the
saved values; a recall sent mid-bar lands on the bar; each float is at its saved value when the
glide's beats have passed and between on the way; a choice changes on the bar; a hand on one
parameter stops that glide and no other; a Once modulator starts; Undo of a recall, a save and a
clear; a missing instance is skipped; a patch saved and opened keeps its Looks; saving a Look
doesn't change the served layout's version.

**8. Looks carry the chain** (#528, second half; needs 5)
`covers` and `chains`: the load at the request, the Controls by id, the trade and fade at the point.
*Tests*: recalling a Look with another chain swaps it and the Controls arrive at the Look's values;
with the same chain nothing is loaded and the Controls glide; a chain edited by hand is left alone;
a missing library Group recalls the settings and reports the chain; a Look during a fade waits for
the chain and not for the settings.

**9. Looks and the chain picker on the controllers** (needs 7; #755 for the picker)
The `look` widget kind in the Layout document, the web controller and the TouchOSC compile; the
generated Looks tab; the picker's blink. Compared side by side by screenshot with the page design
chosen in choice 6. *Tests*: the widget's messages on tap and on hold; lit, blinking and dim follow
the feedback; a patch without Looks gets no tab; `tools/compare_controllers.py` is unchanged for
patches without Looks.

Later, each on its own: a fader that keeps its place across a Swap (#527); pre-roll; emptying the
standby to give memory back; a Look's sources; Looks mirrored to the Backup (#776); a Mixer fully on
one side passing it through.

Tickets 1 to 3 can go first and at once; 4 and 7 do not need each other; 5 needs 4; 6 needs 5; 8
needs 5 and 7; 9 needs 7.

## 11. What else changes when built

- GLOSSARY.md: **Look** (new meaning), **standby**, **swap Mixer**; Swap's entry gains the wait and
  the fade.
- An ADR for the standby (why not two live edits, why not nesting), since it is hard to undo once
  patches hold it. #543 loses "blocks #525 and #528" and keeps its own two questions.
- docs/performance-instrument.md sections 3.2, 3.4, 4.2, 4.4 and 4.10 and its ticket table; the OSC
  reference and the user guide.
- #525 and #528 can be rewritten as tickets 4 to 9; #524 (compile at patch load) is already in.
