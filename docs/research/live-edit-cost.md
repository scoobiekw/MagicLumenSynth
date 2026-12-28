# Rebuilding only what a live edit touches

A plan, 2026-12-27, for the maintainer to decide on. **It was tried up to step 3 and stopped there**: it didn't pass
its own gate ("Step 3, tried", below). "The spares" is built, and so is what came of it instead, pictures only for the
modules that run (ADR 0018); the plan's own times are from before both. It follows #892 and #893,
whose numbers are in render-performance.md (the addendum of 2026-12-27), and would change ADR 0017.

## The short answer

After #893 a live edit still drops frames. On NYEE at 1080p and Medium it costs about 135 ms over
two frames (a Swap 145), and nearly all of that is one design choice: the Host builds the *whole* patch a second
time, draws all of it once off air, and throws the first one away. Adding one Color to 104 instances
rebuilds 104 instances.

The plan is to build only the instances an edit touches and hand the rest over: same textures, same
programs, same services. What that would give:

| | Today | Planned |
|---|---|---|
| Built and warmed up, adding a module (NYEE, Medium) | about 80 ms | 0.4 ms, measured for one plain module alone |
| The same, a Swap of `side_a` (16 modules) | about 80 ms | 5 ms, measured for those modules alone |
| Graphics memory needed beside the running patch, Medium | up to 2.12 GB | 380 MB for the Swap, about 16 MB for one module |
| The same at High | up to 3.91 GB, on an 8 GB card | about twice Medium's |

**What is weak in it.** It does not by itself get an edit under one 60 fps frame: the frame an edit
lands on also carries 16 to 22 ms of work on the patch data, which this plan leaves until its last step.
The "measured alone" figures are a floor, not a prediction: they leave out the bookkeeping that
handing over adds, which nobody has timed, and `side_a` holds no MilkDrop (a preset takes 4 ms to set
up, each time). And it replaces a rule that is easy to trust ("every edit
starts from a clean graph") with one that has to be right for each of 31 services.

**Built since.** Measuring for this plan turned up a much smaller change that takes another 30 ms off every
edit at Medium: keeping more spare pictures ("The spares", below). The times in this plan are from before it.

**The decision** is at the end: build it (A), hide the cost instead (B), or stop here (C).

## What an edit does now

ADR 0017, with NYEE's times at Medium after #893:

1. **The call** (the page's or OSC's thread, holding the Host's lock): the edited patch is made and
   checked. 12 ms, a Swap 17.
2. **The end of the next frame**: a second `Graph` of every instance is built (programs from
   `Programs`, textures from the `Pool`), then every pass runs once off air. 81 to 87 ms, of which the
   warm-up is 50 ms.
3. **The start of the frame after**: the edit is applied again to the patch as it is by then, the new
   graph takes over values, histories, feedback and services, and the old one is released. 16 to 22 ms.
   That frame then draws every pass that is on air, since the new graph holds no picture yet, and waits
   about 21 ms for the graphics driver to free the old graph's pictures.

Memory: between 2 and 3 the card holds the patch twice, 2.12 GB each at Medium and 3.91 GB at High.
At High on the show PC the driver moves pictures out to make room, and the same edit takes over 2 s
(render-performance.md). `edit_room.py` refuses edits on air for this reason. The pool also keeps up
to 1 GB of spares between edits, only so that the next whole graph is quick to make.

### The spares

NYEE's pictures take 2.12 GB and the pool kept 1 GB of spares, so over half of them were freed and made
again at every edit. The freeing was the 21 ms above: the next frame waits for it at its first feedback
copy, which otherwise takes 0.05 ms.

**Built, 2026-12-27.** The limit follows what the card has free (`edit_room.spares`), read once a second:
as many spares as the next edit can take, while 1 GB of the card stays free, and never less than the old
1 GB. By turns with the old limit, two rounds of 8 edits each, ms:

| NYEE, in all | Medium, before | after | High, before | after |
|---|---|---|---|---|
| Swap `side_a` | 153, 148 | 117, 120 | 1979, 1780 | 1854, 1955 |
| Add a module | 137, 140 | 111, 107 | 1942, 1739 | 2041, 1884 |
| Wire it | 137, 135 | 108, 111 | 1737, 1960 | 1711, 2066 |
| Remove it | 136, 139 | 107, 108 | 2069, 1933 | 1865, 1718 |
| Free on the card between edits | 2.51 GB | 1.22 GB | 0.56 GB | 0.56 GB |

At High nothing changes: the card has no room for more. Fewer spares gain less. With 1.25, 1.5,
1.75, 2.0 and 2.2 GB of them, one run each, a Swap took 142, 134, 128, 128 and 116 ms and adding a module 129,
128, 120, 111 and 110: 2 GB is enough for adding a module, and a Swap wants all of it.

## The idea

Keep ADR 0017's shape: a new `Graph` is built beside the running one, warmed up, and swapped in at a
frame's start. Change what is in it. Each of its instances is one of two kinds:

- **built**, as today: its own passes, textures and services;
- **kept**: an empty place while the graph waits. As the edit lands, the old graph's instance hands its
  passes, textures, histories and services over by reference, as `Graph.take_over` already does for
  histories (`inst.histories, was.histories = was.histories, {}`).

While it waits, the new graph only *reads* the running graph's wires, to warm up what it built. So
giving it up stays simple: release what it built, and the running graph was never touched.

**The alternative inside A**, changing the running graph in place, was looked at and is not proposed:
every one of the 22 or so dicts and sets keyed by instance id would need a way back when an edit fails
half way. `Graph.rename` lists them.

### Which instances are kept

An instance is kept when all of these hold, and built otherwise:

- the running graph has its id, with an equal manifest as grown (the test `Graph.adopt` makes);
- the same of its outputs are read. A pass is compiled for the outputs something reads, so a first wire
  from a second output means building that module again;
- it has no error, was not refused its history, and none of its services has failed. Today any edit
  gives a failed module a fresh start, and performers may lean on that without knowing;
- its services are on the list of those that can be kept (below);
- the canvas size, the Quality and the history budget are the graph's own.

A wire that changes only what a module *reads* does not touch it: a pass looks up its sources each
frame. So wiring A into B builds neither, unless A's output was unread until then. This is worth a
test of its own, since Matrix, Router, Mapping and Compositor grow with their wires and get another
manifest.

A patch load, a canvas change, a Quality change and an edit that keeps nothing go the way they go now.
That way stays in the code, as the fallback and as what the tests compare with.

## What can be reused, and what breaks

| Part | Today | Kept instead | What can go wrong |
|---|---|---|---|
| **Programs** | The new graph takes the running one's from `Programs` | The new graph is added as a holder of the kept ones *before* it takes any for what it builds | In the other order `take` can hand a new module the program object a kept one draws with. Two modules of one graph would share its uniforms: right, but set again on each draw, and the services that set constants once would be wrong |
| **Textures** | All new, or spares | Kept ones stay where they are | A texture released twice, or never. Needs a count of what is out of the pool, checked after many edits |
| **Held pictures** | None are carried: every pass on air draws on the landing frame | `drew`, `drawn` and the draw counter go along, so nothing unchanged is drawn again | A module that holds a picture of a source that was replaced under the same id. The draw counter must go on from the old graph's, never restart |
| **Feedback** | The old graph's last frame is copied into the new wire | The wire and its copy (`previous`) go along; no copy | Which wire closes a loop depends on the patch's order, so an edit elsewhere can move it. `previous` is worked out again for the new order, and a copy is made from the source's wire where one is missing |
| **Delay's and other histories** | Already moved, not copied | The same, with the instance | None new. The budget is counted over both kinds |
| **Bypass, rest and Router cuts** | Worked out afresh | `_passed`, `_copied`, `_undrawn` and `_current` go along for kept instances | Stale entries. This is where I expect the bugs that only show on some frames |
| **Services** | 31 classes, each made new, warmed up, then given the old one's state by its own `take_over` | The same object goes along, and its `graph` is pointed at the new graph | See below |
| **Undo** | Steps are patches | Unchanged | Undoing a removal brings the module back with empty memory, as today |
| **The swap on a frame boundary** | Built at a frame's end, lands at the next one's start | Unchanged | An output can be read (`Graph.read`) between the two and build a module again. Each instance counts its builds, and a changed count means building the whole graph |
| **A failed edit** | The new graph is released; the running one plays on | The same, as long as handing over comes last and is plain assignment | Anything that can raise after the first hand-over. All GL work and all checks go before it |

### Services

A service holds its graph (`self.graph`) and reads its clock, size, frame count and Measurements from
it, so a kept one is pointed at the new graph as it lands, not before. Beyond that they fall in
three sorts:

- **Nothing to it**: Light, Router, Matrix, Compositor, Viewer, Strobe, Kaleidoscope, Frame step, Delay,
  Text+. State of their own at most, and no link outside the graph.
- **Registered somewhere**: Tracker and Key (a readback in `graph.readbacks`), what offers
  Measurements (Tracker, Media, Countdown), and the Outputs, inputs and PTZ, which use the Host's
  senders and receivers. A registration kept in the graph has to move with them.
- **Found through the graph**: FFGL, MilkDrop and imported shaders remember their `Instance`
  (`_find_instance`), which is a new object after an edit. They have to look again. A kept FFGL plugin
  would no longer be claimed by a warm-up and handed back when an edit is given up
  (`_release_staged`), which is simpler than today.

A service that isn't on the list is built and takes over as it does now. So the list can grow one
service at a time, and each step can ship.

## What it would not fix

- **The landing frame's patch work**, 16 to 22 ms: reading the patch, applying the edit a second time,
  making 104 `Instance`s (`Host._instances`), checking, recording the step. The last step below.
- **Modules that are slow to make.** A MilkDrop preset takes 4 ms to set up, most of it compiling its
  code again (it could be kept, as programs are). A Swap that brings several in is still late.
- **The controller's layout.** With a tablet connected, a later frame takes about 0.6 s
  when the served layout is made again (535 to 624 ms, the same before and after #893). That is worse than the edit itself, has nothing to do with this
  plan, and is a much smaller job (ticket 3 of the Swap design: make it outside the Host's lock).
  **Do that one first, whatever is decided here.**

## Memory

| | Running | Peak during an edit, today | Peak, planned | Kept as spares, today | Spares, planned |
|---|---|---|---|---|---|
| Medium, Swap of `side_a` | 2.12 GB | 4.24 GB | 2.12 GB + 380 MB | 1.00 GB | what a Swap needs |
| High, the same | 3.91 GB | 7.82 GB | about 3.91 GB + twice that | 1.00 GB | the same |

Only pictures are counted: wires, pass targets and Outputs, from `Graph.shapes()`. Histories, plugin
and driver memory come on top, and are not held twice today either.

This is the strongest reason to build it. Speed at Medium can be hidden in other ways; an edit at High
cannot be made to fit an 8 GB card while the patch is held twice.

## The order to build it in

Each step is a pull request of its own that could be the last. The gate is after step 3.

1. **One record per instance.** Everything a `Graph` keeps by instance id moves into one place, so that
   `rename` and the hand-over each have one thing to move. No behavior change; the frame loop reads
   these, so `tools/frame_profile.py` before and after.
2. **The comparer, before the feature.** A test that plays a patch, edits it and plays on, once with
   everything built and once with what can be kept, and compares every Output's pixels frame by frame.
   Over #893's edit batches on its crowded patch and a few bundled ones, plus a run of 200 random edits
   that ends with as many textures out of the pool as a fresh load of the same patch.
3. **Keep the modules without services**, 49 of NYEE's 104. Warm up only what was built. Then
   measure with `tools/swap_bench.py`. **Gate: if adding a module does not cost less than half of what it
   does now, stop.**
4. **The services**, the easy sort first, then one pull request for each of the harder ones.
5. **The memory**: `edit_room` asks for what an edit builds, not for the whole patch, and the pool's
   limit comes down.
6. **The landing frame**: reuse what the call and the staging made when nothing changed since, record
   the step and release the old parts on the frame after.

A setting for the maintainer to go back to building everything stays in until a show has been played
with it.

## Step 3, tried: it does not pass the gate (2026-12-27)

A rough trial, off by default (`LUMEN_KEEP_MODULES=1`, branch `claude/partial-rebuild`): modules without
services are kept, the rest is built as today. Step 1's one record per instance wasn't needed for it.
By turns with every module built, two rounds of 6 edits each on a copy of the show patch at 1920x1080,
medians, ms:

| In all | Medium, all built | Kept | High, all built | Kept |
|---|---|---|---|---|
| Swap `side_a` | 117, 122 | 109, 106 | 1991, 1976 | 560, 543 |
| Add a module | 108, 119 | 96, 96 | 1954, 1773 | 169, 174 |
| Wire it | 108, 111 | 99, 99 | 2108, 1930 | 175, 171 |
| Remove it | 110, 107 | 98, 95 | 1571, 1712 | 208, 178 |
| Free on the card between edits | 1.2 GB | 2.2 GB | 0.56 GB | 0.52 GB |

- **The gate**: adding a module at Medium had to cost less than half, and costs about a sixth less. **It fails.**
- **Why**: 48 to 50 of the 105 modules are kept, but they were the cheap ones. The warm-up goes from 44 to 40 ms:
  nearly all of it is in the modules with services. Were those kept too (step 4, most of the work and the risk),
  an edit would cost about 56 ms, which is an estimate and only just half.
- **High** no longer runs out of memory for the small edits, but they still drop 8 to 10 frames, and a Swap about 30.
- **Handing over** 50 modules is part of a `take_over` of 0.6 to 1.0 ms, no more than today's.
- **The pictures** were the same on every frame, over 8 edits each (a Swap and an undo among them) on the show patch
  and the instrument and 7 on `matrix_router`, small and at Medium, with no picture leaked. That is a quick look, not step 2's comparer.
- **Known to be wrong in the trial**: the hand-over isn't the last thing that can fail, so an error in a
  service's `take_over` would leave the running patch without its passes.

**So**: A stops here. Giving pictures only to the modules that run (ADR 0018) does more at High for far less, and is
built instead: the addendum on it in render-performance.md has its times.

## Risks

- **A wrong picture instead of a slow one.** Today an edit that goes wrong is late or refused. A
  hand-over that goes wrong shows a stale picture or another module's colors, on air, and perhaps
  only some frames later. The comparer is there for this, and it can only find what its patches have.
- **Errors that an edit used to clear.** Building everything heals a graph in a bad state. The rule
  that a failed instance is never kept covers the failures the app knows of, not the ones it doesn't.
- **Two ways through the code**, for as long as the whole build stays as the fallback. It has to stay:
  a patch load needs it.
- **Drivers.** Leaving out most of the warm-up assumes a pass that has drawn once stays compiled when
  its sources change. That holds on this PC's NVIDIA driver as far as programs shared across graphs
  show (ADR 0013). Mesa and macOS have not been looked at.
- **Devices** (cameras, NDI, PTZ, FFGL plugins, projector windows) can hardly be tested in CI. They
  come last, and until then are built and take over as now.

## The alternatives

**B. Spread the building.** Build and warm up the second graph a few modules a frame while the first
plays, and land when it is done. Much smaller: the order of building changes, not who owns what. No
frame need be late except the landing one. But an edit lands later,
by about 17 frames (0.3 s) if each gives 5 ms to it, and the memory is still held twice, so High on an 8 GB card stays as it is.

**C. Stop here.** After #893 edits at Medium cost a third less than they did (55 to 75 ms), and still drop
about six frames. That is no matter while setting up. It is only a matter for edits on air: Swaps.

**D. Split the patch into graphs of its Groups**, each rebuilt alone. Looked at and not proposed: wires
cross the Groups' edges in both bundled patches that have Groups, and nothing keeps a feedback loop inside one.

## The decision for the maintainer

**Do edits have to work on air at Quality High on the 8 GB card?**

- **Yes**: A, in the order above, after the shows. It is the only one of these that changes the memory.
- **No, but Swaps on air should not drop frames at Medium**: B. Less gain, far less risk.
- **No, edits are for setting up**: C, and spend the time on the controller's layout.

My recommendation is the controller's layout first (the spares are built), then to measure again, then A up to its gate at step 3, with B kept for
big Swaps. A stops early at little cost if the numbers don't come, since steps 1 and 2 are of use
without the rest.

## Not known

- What handing over costs. Estimated from nothing; step 3 measures it.
- Everything at 4K, and on any other graphics card.
