# 0018. A Group can sit inside a Group, one level deep, and says so in its own record

Status: **proposed** (2026-12-24), a draft, but for two sections that are built: "A Bus router fed from outside its
Group" and, for a Group beside the router, "The controllers". They are the plan's stage A
([docs/research/inner-groups.md](../research/inner-groups.md)), which the maintainer chose first. The nesting
itself (stage B) is decided after stage A has been played. Context:
scoobiekw/MagicLumenSynth#543, part of #523;
Groups (`lumensynth/groups.py`, #243), the Group library (#244), Swap (#246), a Group's tab with a
panel per chain (#889). The points marked *maintainer* are their answers of 2026-12-24.

## Context

The performance instrument's FX return is one Group: a Bus router, and the loose effects of each
chain it picks between. A chain can't be saved, swapped or removed as one thing there, because a
Group can't hold a Group. The maintainer likes the loose modules and wants both: "i like flexibility
of current model, but subgroups also needed".

A second refusal was in the way of other designs: a Group might not hold a Bus router fed from outside it.

How the maintainer's own patches are wired (read on 2026-12-24) matters here. Every chain starts from one
neutral Color called "FX in", inside the Group; and one chain (a Polarizer) takes a second picture from
another chain (a Colour map).

## Proposed decision

### What it is

- **An inner Group is a Group with `"in": "<the outer Group's id>"`** in its record. Nothing else
  about the record changes. `members` stays instance ids only, and each instance is in the `members`
  of one Group: the innermost. "Everything inside" a Group is its members and its inner Groups'.
- **Still a view.** Instances, wires and what runs are as they were. Loose modules in a Group work
  exactly as now, beside inner Groups or without any.
- **One level.** An inner Group can't hold a Group; that is refused with the reason. The field would
  carry more levels, but every place that draws, lays out or names a Group would need to handle them,
  and no use for a second level is known.

```json
{"id": "fx_loop", "name": "FX return", "members": ["fx_in", "fx_loop_router", "fx_loop_return"], ...},
{"id": "fx_chain1", "name": "Trails", "in": "fx_loop", "members": ["fx_loop_fb", "fx_loop_twirl"], ...}
```

### Ids and addresses

- Instances keep their ids and `/lumensynth/<instance>/<parameter>`. The generated controllers play
  those, so grouping a chain moves nothing they send.
- Group ids stay one flat pool: an inner Group answers at `/lumensynth/<inner>/<control>` and
  `/lumensynth/<inner>/swap`, not under the outer's address. So moving a Group in or out of another
  never changes its address, and #897's `side_a_chain` has the same address beside a side or inside it.

### Controls

- **A Control belongs to the Group its instance is directly in** (*maintainer*). The outer Group's
  panel lists each inner Group's Controls under that Group's name; nothing is picked twice.
- Grouping loose modules inside a Group moves their Controls to the inner Group, in order, with their names
  and flags. Ungrouping an inner Group moves its members and Controls back to the outer one, an id
  already taken there getting a number.
- So a Control's *Group* address changes with that (`/lumensynth/fx_loop/twirl` becomes
  `/lumensynth/fx_chain1/twirl`). A MIDI map or outside controller using the old one is learned again;
  the page says so when a grouping leaves a MIDI map without its target. One learned on the instance's own
  address keeps working.

### Group ports

- Worked out as now, for everything inside. An outer Group port may stand for a port of an inner
  Group's member. A wire between two chains, or from FX in to a chain, is an inner Group port on each.

### Swap

- **An inner Group swaps as any Group does**: it keeps its id, its outer Group and its wires, and no
  other chain is touched. The outer Group port that stood for one of its ports keeps its id and stands for the
  new one.
- **It takes the library Group's name and short label** (numbered if taken), where a Group at the top
  level keeps its own. A Bus router's button is named after the Group feeding it, so a kept name
  would leave "Trails" on a button that now plays something else.
- A library Group that itself holds Groups can't be swapped into an inner one (one level).
- Swapping an outer Group replaces everything inside it, inner Groups included.
- #896's standby is a Group beside the Group it stands by for, so for an inner Group it has the same `"in"`.

### Adding a chain

One gesture, one undo step, nothing on air changes:

- **Right-click the outer Group's box, or its Bus router, > Add chain > a library Group**; or drop one
  from the Group library on the router inside the opened Group.
- It lands inside the router's Group, on the **lowest free input**, its first output Group port wired to it.
- Its first input Group port is wired from the **send**: the output port that feeds the most of the
  router's inputs (at least two), the nearest to the router if several do. The search goes up the wires
  from each input and stops at any Router. Tried on every Bus router of the bundled patches and the
  maintainer's: it finds FX in, or the Source matrix's FX send where there is no FX in, and
  nothing for the source pickers, the logo or the clip decks. With one chain so far, it is what feeds
  that chain; with none, the input is left unwired and the page says so.
- Its button and its panel follow from the wiring (below). **Program and Preview stay as they are**
  (*maintainer*).

Removing one is deleting its box. Its input stays free and the other chains keep their numbers, since a
number is what MIDI, OSC and a Preset hold; the next chain added takes it. If it was on Program,
Program shows nothing until another is picked, as with a loose chain today.

### The controllers

- **A Group on a router's input, inner or beside, is that input's chain**: its panel is that Group's Controls.
  `picked_chains` takes the whole Group that is wired straight into the input, so a
  picture borrowed from another chain never brings that chain's controls along. An input fed by loose
  modules is worked out as before, and one router can have both.
- **Not every Group on an input is a chain.** One keeps the tab it has, and gets no panel, where
  something besides this router and its chains plays its picture (a camera also on a Matrix, the
  composition brought round again, a Group two routers pick; a Viewer doesn't count), or where it is a side or has
  a Bus router of its own. A panel shows only while its chain is on Program, and those Controls are wanted
  at other times too.
- **Nor is a Group behind a loose module** (Group, then a loose Color, then the input). The first draft let the
  walk go on up to the first Group it met. That would take the tab of whatever Group fed the loose chains (a
  composition wired straight to them), and give a chain the panel of the one it borrowed from.
- An inner Group never has a tab of its own. Where its outer Group has no chain picker, its Controls are laid
  out on the outer Group's page after that Group's own.
- The router's button is the inner Group's short label. The web controller and a TouchOSC connected to
  the app get the new layout by themselves; an exported `.tosc` has to be exported again.

### In the graph

- Ctrl+G on boxes inside an opened Group makes an inner Group. Ctrl+G on a selection with Groups in it
  makes them inner Groups, unless one already holds Groups.
- An opened Group shows its loose members and its inner Groups as boxes; double-click opens one. The
  breadcrumb is *Patch › FX return › Trails*, each step a button, and Esc goes up one level.
- Ungrouping an outer Group leaves its inner Groups at the top level, whole.

### Copy, paste, undo, the library

- Copying a Group copies what is inside it, inner Groups included. Pasting a Group inside an opened
  Group makes it an inner one, if neither level is broken by it.
- Undo needs nothing new: the patch's Groups are already kept whole in each step.
- A Group file gains `"groups"`, the inner Groups' records, and is then **format 2**, which an older
  build refuses with its "from a newer MagicLumenSynth" message. A Group with no inner Groups is still
  written as format 1.

### Patch format

- **It stays 5.** An older patch has no `"in"` and opens as it was, with nothing to convert.
- An `"in"` naming no Group, itself or an inner Group is dropped on load: that Group is then at the top level.
- An older build opens a nested patch and plays it the same. It shows the inner Group beside the outer
  one, and keeps the field. Tried with 0.3.26's `groups.prune` and `edits.apply`: both records, their
  Controls and `"in"` survive a load and an edit; a Swap there drops the field.

### A Bus router fed from outside its Group

- **Allowed** (built). The rule only guarded the retired Look alias (`/lumensynth/<router>/look <n> <name>`),
  which replaces whatever chain feeds an input. The guard moves to the alias: it refuses when that chain
  reaches outside the router's Group, and still swaps a Group that feeds the input. When #898 removes
  the alias, the guard goes with it.
- The Matrix rule stays (Salvos that route ports wired across the edge), counted for everything inside.
- The instrument's source pickers stay outside the sides (*maintainer*): a side's box would go from 2
  input ports to 16, and swapping a side would replace its source picks and their addresses.

### The performance instrument

Its four FX chains could become inner Groups `fx_chain1` to `fx_chain4`, named so the router's buttons read as
they do now. FX return's Control addresses would move to the chains. Whether and when is open (the plan's step 6).

## Considered options

- *List the inner Group's id in the outer's `members`* (`docs/research/graph-groups.md`'s sketch). Every
  reader of `members` takes them for instance ids, and an older build deletes an id it doesn't know:
  tried, the nesting is gone after one load and save.
- *Addresses under the outer Group* (`/lumensynth/<outer>/<inner>/<control>`). They would change whenever
  a Group moved in or out, and collide with a Control's own `/norm`, `/mod/...`.
- *Outer Controls that point into an inner Group.* Two lists to keep, and the next Swap removes the
  parameter they point at.
- *A mark on the module that is the send.* One more thing to set up; the wiring already tells.
- *Chains as Groups beside FX return*, as #897 does for the sides. Swapping one already works today. It needs
  the Bus router rule above gone and the controllers to take a Group on a router's input as its chain, both of which
  nesting needs too. So the plan builds that first, as a stage that can be the last. What it lacks: the chains'
  boxes are spread over the top level, and FX return can't be saved or copied with them.
- *Any depth.* See "One level".

## Consequences

- Code that asks what is in a Group must say which it means: `members` (direct) or everything inside.
  The step that adds nesting goes through every reader of `members`.
- Swapping a chain makes the controller layout again, as every Swap does today. #892 measures that cost on
  the instrument, and #894 moves it off the frame's lock if it stalls.
- Linked Groups (#245) are not decided here. Each record keeps its own `library`, so an inner Group could be
  linked on its own.
- #527's fixed Control slots are not needed for the FX return, whose panel is laid out for the chain it
  shows. They are still wanted where faders must keep their place across a Swap.
