# Reusing a section of the node graph: copy and paste, Groups and a Group library

Research and recommendation, 2026-12-11. The question:

> If I have a section of graph I like to reuse, for example on each input of a compositor, how
> can I do these things: copy and paste it, save it and collapse it down on the node graph.
> Module group? Look at other software with complicated node graphs and make recommendations.

## The short answer

Build it in four steps, each useful on its own:

1. **Copy, paste and duplicate** a selection of boxes, with the wires between them, their
   parameters and their Modulators, plus a patch-wide **Undo** for node-graph edits. This alone
   covers "the same chain on every Compositor input": build it once, select it, Ctrl+D, wire.
2. **Group**: collapse a selection into one box with the ports and the parameters you choose to
   show on it (its **Controls**), and open it again to edit inside. At run time nothing changes:
   the instances inside keep their ids, OSC addresses and MIDI maps; a Group is a view of the
   patch plus a few extra addresses.
3. **Group library**: save a Group as a file in the settings folder; it shows in the add menu
   under its own heading, as Shaders do, and drops onto a wire as a module does.
   **Looks fold into it**: a Look is a library Group with one output, and loading one becomes
   **Swap**, a Trigger that replaces a Group's inside in place, on any input, not only a Bus
   router's. The `/look` OSC address stays as an alias (see *Looks: fold them into Groups*).
4. **Linked Groups** (maybe): copies placed from the same library Group stay tied to it, so
   editing one and saving updates every copy, while each copy keeps its own Control values. Do
   this only if steps 1–3 leave the "edit all four copies" job painful in practice.

Every tool surveyed below has steps 1–3 in some form; they differ mainly on step 4, and the
ones that have it (TouchDesigner clones, Houdini assets, Blender node groups, Nuke gizmos,
Max/MSP and Pure Data abstractions, Notch, Cables.gl, ComfyUI) all split it the same way: **structure is shared, exposed values are per copy**.

## 1. What LumenSynth does today

Read from `lumensynth/page.html` (the node graph pane, #77), `lumensynth/edits.py`,
`lumensynth/host.py`, `lumensynth/looks.py`, `lumensynth/midimap.py`, `lumensynth/node_graph.py`
and GLOSSARY.md, at `ecb2aa4`.

| Can you… | Today |
| --- | --- |
| Select several boxes | No. The graph pane holds one `selected` box or wire; Delete removes it. |
| Copy and paste boxes | No. There is no clipboard in the graph; the only "Duplicate" is the Mapping pane's, for a surface. |
| Undo a graph edit | No, except **Undo Tidy** (puts boxes back after Tidy) and the Mapping pane's own Ctrl+Z for surfaces. Every graph change is a live edit with no history. |
| Save a selection | Partly: a **Look** (scoobiekw/MagicMoireStudio#74) saves the chain upstream of a **Bus router** input to `looks/<name>.json` in the settings folder and loads it onto another Bus router input, replacing the chain there. |
| Group boxes | No. (`node_graph.py` already uses "group" for the add menu's headings: Sources, Process, Mix and route, Shaders, Outputs.) |

No ADR and no issue plans groups, macros or subpatches (`gh issue list --search` for group,
macro, subpatch, copy paste, clipboard, duplicate, template: nothing on point; #149 *New from
template* is about whole bundled patches).

What the model gives us to build on:

- **A patch is JSON**: `instances` (id, module, pinned version, name, params, glide, depth,
  per_beat, `mods`, position) and `wires` (`from`/`to` as `[instance, port]`), at `format` 4.
  The host keeps any field it doesn't know and writes it back on save, so a new top-level
  field is carried safely by older builds.
- **Live edits** (`edits.py`): `add_instance`, `remove_instance`, `add_wire`, `insert_instance`,
  `place`, `rename` and so on, applied as one batch, compiled off air and swapped in on a frame
  boundary. A paste or a Group is a batch of these.
- **Looks already copy a sub-graph**: `looks.chain()` cuts out instances and the wires between
  them; `looks.load_edits()` re-adds them with fresh ids through `patch.renumber()` ("never a
  name the patch had") as one live edit. Copy and paste is that, for any selection, onto the
  canvas instead of a Bus router input.
- **An instance's id is its address**: `/lumensynth/<instance>/<param>`. Renaming changes only
  its display name. A copy gets new ids, so new addresses.
- **MIDI maps are the host's, not the patch's** (`midi_mappings.json`, keyed by target address),
  and one control drives one target.
- **Modulators live on the instance** (`mods`), so they travel with it; a **Follower** names its
  Measurement by text (`"Tracker 1/x"`), which a copy of the Tracker must have rewritten.
- **Presets** are one instance's values; **Looks** are a chain on a Bus router input;
  **Salvos** are Matrix Crosspoints. None of these is a reusable piece of graph with its own
  ports and controls.

## 2. How other node-graph tools do it

Twelve tools, from their own documentation where it could be fetched; claims resting on vendor
forums are marked *[forum]* and ones no source confirmed *[unverified]*. (docs.blender.org and
the Pd sites refused automated fetches; Blender's claims come from the manual's source at
projects.blender.org and Pd's from the manual in the pure-data repository, which those sites
are built from.)

### Tool by tool

**TouchDesigner.** A COMP (Base COMP) holds a network; In and Out OPs inside it become its ports,
and **custom parameters**, tied to inner parameters by **Bind**, are its exposed controls. Save
Component writes a `.tox`; the Palette's *My Components* is the library; a COMP's **External
.tox** parameter reloads its inside from the file at startup, so a file can be shared across
projects. **Clones** follow a master: everything inside is forced to match it, "including
their wiring, layout, parameter values, and flags", while custom parameter *values* stay per
clone; a node flagged **Clone Immune** is left alone. Edits inside a clone are silently
overwritten on the next update. The **Replicator** makes one copy of a master per table row.
No official one-key "collapse selection" was found (community tools add one *[forum]*). Copy and
paste: Ctrl+C/V, format undocumented.

**Notch.** Drag nodes onto a node to make it the Root of an **embedded** system; its **Exposed
Node** lists the properties shown outside. Embedded nodes live in one project; **Create Asset**
saves one to `Documents\Notch\Notch Assets`. **Instance nodes** share their inside while
exposed values and inputs stay per instance; right-click makes one unique. An unpacked asset is
a plain copy.

**Houdini.** *Collapse into Subnet*, then Edit Parameter Interface to show inner parameters on
it; a subnet is an independent copy. *Create Digital Asset* turns it into an **HDA** in an
`.hda` library, offered in the Tab menu under a chosen submenu, with parameters **promoted** in
Type Properties. Instances are **locked** to the definition; *Allow Editing of Contents* unlocks
one, and the edits reach every instance in memory; *Save Node Type* writes them to the library;
*Match Current Definition* throws them away. Promoted values are per instance. The only real
versioning surveyed: internal names like `myasset::2.1` let old and new definitions coexist,
old instances keep the old one, and the menu offers the latest. Copy and paste work between
sessions *[forum]*.

**Blender** (geometry, shader, compositor nodes). Ctrl+C/V copy nodes "including the
connections between them", between node trees and between Blender instances. **Make Group**
(Ctrl+G) makes a node group, with Group Input and Group Output nodes standing for the links that
crossed the selection's edge; Tab enters and leaves, with breadcrumbs; Ctrl+Alt+G ungroups. A
group is a data-block: every group node using it is linked (edit once, all change) and each node
keeps its own socket values; the user-count button makes a **single-user copy**. *Mark as Asset*
puts it in the Asset Browser and in the Add menu by catalog; placing it can Link (read-only,
follows the source file on reload), Append (a copy) or Pack. No versioning.

**Max/MSP.** **Encapsulate** (Ctrl+Shift+E) moves a selection into a `[p]` subpatcher, making
the `inlet`s and `outlet`s and keeping "the logic of your patcher"; De-encapsulate undoes it (both
reset the objects' state). A subpatcher is independent. An **abstraction** is a `.maxpat` used by
name: it opens read-only, and saving an edit "will affect all instances"; *Abstraction to
Embedded Subpatcher* makes one local; `#1` arguments and `#0` give per-instance values and
names. A **bpatcher** shows a patcher's controls on its box. **Snippets** (`.maxsnip`) are pasted
as copies from a sidebar; **Copy Compressed** puts a patch on the clipboard as text to share.

**Pure Data.** `[pd name]` subpatches are independent ("you may change them individually");
abstractions (`name.pd`) are linked ("changing and saving the contents ... will affect all
invocations"); `[inlet]`/`[outlet]` objects make the ports, `$1…` creation arguments and `$0`
make per-instance values and names; graph-on-parent shows inner controls on the box; `[clone]`
makes N copies. No encapsulate command; the clipboard is Pd's own, not the system's.

**vvvv gamma.** Every node is a use of one definition: "one place to define the functionality,
not several synced places". Definitions live in `.vl` documents that other documents reference
as dependencies, and show in the NodeBrowser. Process nodes keep per-instance state. Ctrl+G packs
a selection into a new Process *[forum]*. vvvv's **Groups** are purely visual and "don't have
any meaning to the language".

**Unreal Blueprints.** Right-click a selection: **Collapse Nodes** (a local collapsed graph),
**Collapse to Function** (one definition called from many places) or **Collapse to Macro**
(expanded into each use when compiled); pins are edited on the Inputs and Outputs nodes;
**Expand Node** reverses it. A **Blueprint Macro Library** asset offers its macros in every
Blueprint's context menu. The clipboard is plain text (`Begin Object … End Object`), pasteable
into forums *[forum]*.

**Nuke.** Ctrl+G makes a **Group** (independent), opened in its own Node Graph tab; drag knobs
from inner nodes onto its panel to expose them (marked with a grey dot). *Export as gizmo* writes
a `.gizmo` that behaves as a node type, linked by name: scripts store "only the gizmo's name and
control settings", so changing the file changes every script using it. **ToolSets** save a
selection as `.nk` in a menu and paste copies. **LiveGroups** keep their inside in an external
`.nk`: *Published* is locked, *Make Editable* gives a local copy, *Publish* writes it back, and
"Published with Overrides" keeps exposed values per instance; versions are switched by file path.
The clipboard is Nuke script text.

**Resolume Wire.** No subpatching *[forum]*. Copy and paste within and between patches; *Copy
For Sharing* puts a patch on the clipboard as text. A whole patch is the reusable unit: saved
with a category, it appears in Arena as an Effect or Source, its **input nodes** becoming
Arena's controls, values per clip. Arena refuses patch edits that would break its connections.

**Cables.gl.** A **SubPatch** op groups ops (independent); *Create Op From Selection* makes a
**subpatch op**, ports from the links crossing the edge. "All instances of a subpatch op use the
same content" and update on save, with a warning that saving overwrites another instance's
unsaved edits; port values are per instance. Renamed into `Ops.User.<you>` it is offered in all
your patches.

**ComfyUI.** Select nodes, click the subgraph icon: a **subgraph** with slots made from the
selection's links (it replaced the older "group node"); *Edit Subgraph Widgets* chooses the
exposed widgets; *Unpack* reverses it. Within a workflow, subgraph instances are linked; widget
values are per instance. *Add Subgraph to Library* makes a **blueprint** in the node library,
whose placements are independent. **Ctrl+Shift+V** pastes keeping the links from unselected nodes
into the pasted ones.

### Side by side

| Tool | Collapse a selection | Save to a library | Linked copies | Per-copy values and escape hatch |
| --- | --- | --- | --- | --- |
| TouchDesigner | Into a COMP; In/Out OPs; custom parameters + Bind | `.tox`; Palette | Clones; External .tox | Custom parameter values per clone; Clone Immune; anything else overwritten |
| Notch | Embed onto a Root; Exposed Node | Asset, Assets panel | Instance nodes | Exposed values per instance; make unique |
| Houdini | Collapse into Subnet; promote parameters | `.hda`; Tab menu | HDA instances, locked | Promoted values per instance; Allow Editing / Save Node Type / Match Current Definition; `::version` |
| Blender | Ctrl+G, Group Input/Output made for you; Tab | Mark as Asset; Add menu | All users of a data-block | Socket values per node; single-user copy; Append |
| Max/MSP | Encapsulate (inlets/outlets made for you) | Abstractions; Snippets; Packages | Abstractions, bpatchers | `#1`, `#0`; make embedded |
| Pure Data | By hand into `[pd]` | Abstractions on the search path | Abstractions | `$1`, `$0`; `[clone]` |
| vvvv gamma | Ctrl+G to a Process *[forum]* | `.vl` dependency; NodeBrowser | Always | Pin values and state per node |
| Unreal | Collapse / to Function / to Macro | Macro and Function Libraries | Functions; macros at compile | Pin values per call; Expand Node |
| Nuke | Ctrl+G Group; drag knobs to expose | `.gizmo`; ToolSets; LiveGroups | Gizmos; Published LiveGroups | Knob values per instance; Make Editable / Publish |
| Resolume Wire | None | Patch as an Arena Effect/Source | Arena uses the file | Input values per clip |
| Cables.gl | SubPatch; Create Op From Selection | `Ops.User` namespace | Subpatch ops | Port values per instance; overwrite warning |
| ComfyUI | Subgraph icon; Edit Subgraph Widgets | Subgraph blueprint library | Subgraphs in a workflow | Widget values per instance; Unpack |

### What they agree on, and what it means here

- **Collapse makes the ports for you.** Blender, Max, Cables, ComfyUI and Unreal turn every link
  crossing the selection's edge into a port, drawn inside as In/Out (or Group Input/Output)
  nodes. LumenSynth's Group should do the same.
- **Exposed controls are chosen, one by one.** Every tool keeps a separate list of inner
  parameters shown on the collapsed node (promoted, custom, knobs, widgets, exposed). Showing
  every inner parameter would bury the useful three; LumenSynth's **Controls** follow suit.
- **Linked copies share structure, not values.** Wherever copies are linked (Houdini, Blender,
  Nuke gizmos, Max and Pd abstractions, Notch, Cables, ComfyUI, TouchDesigner clones), each copy
  keeps its exposed values and the definition owns everything else. None lets one copy change
  its structure and stay linked.
- **There is always a way out**: single-user copy, make unique, Make Editable, Allow Editing,
  Unpack, Expand Node, embed. LumenSynth needs **Unlink** and **Ungroup**.
- **They differ on local edits to a linked copy**: TouchDesigner overwrites silently, Cables
  warns, Houdini locks until you unlock on purpose. The Houdini way loses nothing by surprise.
- **They differ on the default.** Most offer both an independent copy (subnet, subpatcher,
  Group, ToolSet, Append) and a linked one (HDA, abstraction, gizmo, Link). Independent first is
  the simpler, safer start; it is also how Looks already behave.
- **Versioning is rare**: only Houdini versions definitions properly. LumenSynth already pins
  module versions in patches and Looks; a library Group's `revision` number is enough to say
  "this copy is older than the library" without Houdini's machinery.
- **A text clipboard is common and useful** (Nuke, Unreal, Max's Copy Compressed, Wire's Copy For
  Sharing): a selection pasted as JSON text can go into a chat or an issue. LumenSynth's patches
  are already JSON.
- **Resolume Wire, the nearest tool to this one, has no subpatching at all**: its unit of reuse
  is a whole patch shown as an Effect. That is roughly where LumenSynth's Looks sit today.

## 3. Recommendation

### Names

GLOSSARY.md already has Layer (a Compositor's input), Look (a saved chain on a Bus router
input), Preset (one instance's values), Patch, Instance, Port and Salvo. Proposed:

| Term | Meaning | Why |
| --- | --- | --- |
| **Group** | Several instances shown as one box in the node graph, with the Ports and Controls chosen for it; double-click to open it. | Nuke's Group and Blender's node group, Ctrl+G in both, and the word the user reached for. (vvvv's Groups are only visual frames; ComfyUI now says subgraph.) Clashes only with the add menu's internal "group" (Sources, Process…), which should be renamed **category** in `node_graph.py` when Groups land; the page already calls those headings, not groups. |
| **Control** (of a Group) | One parameter of an instance inside a Group, shown on the Group's box and in its Parameters panel under a name of its own. | Houdini says "promoted parameter", TouchDesigner "custom parameter", Nuke "knob"; "Control" reads well on a phone and isn't taken. (GLOSSARY lists *control* under Parameter's _Avoid_ as a word for a module's own setting; the Group entry would say it means only this.) |
| **Group port** | An input or output on the Group's box, standing for one port of an instance inside. | It is a Port; no new word needed beyond saying whose. |
| **Group library** | The settings folder's `Groups` folder, where saved Groups live, shown in the add menu and its own pane. | Mirrors the Shaders folder; replaces the Looks library. |
| **Swap** | A Trigger on a Group: replace its inside with a library Group, keeping its id and wires. | What loading a Look does today, on any input. Avoid *load* (patches and Presets load) and *replace*. |
| **Linked Group** | A Group placed from the Group library that stays tied to it (step 4). | "Linked" is Blender's and Nuke's word; avoid *instance* (an Instance is one module's use), *clone* and *replicant* (TouchDesigner's, with other meanings). |
| **Copy, Paste, Duplicate** | The ordinary edit commands, on a selection of boxes. | Avoid *snippet* and *template* (#149 uses template for whole patches). |

Avoid: *macro* (Unreal's macro is different again, and synth users read it as one knob driving
many), *subpatch* (Max and Pd), *module group* (a Group isn't a Module: it has no manifest),
*layer*, *look*, *preset*, *block*.

### What must keep working inside a Group

The rule that makes this safe: **a Group changes the view, not the patch's run-time graph.**
The instances inside stay in `instances` with their own ids; the wires stay in `wires`, joining
those instances directly. The host compiles exactly what it compiles today. A Group adds:

```json
"groups": [{"id": "layerfx1", "name": "Layer FX 1", "members": ["key2", "color3", "geometry2"],
            "ports": [{"id": "picture", "dir": "in",  "port": ["key2", "input"]},
                      {"id": "picture", "dir": "out", "port": ["geometry2", "picture"]}],
            "controls": [{"id": "threshold", "name": "Key", "param": ["key2", "threshold"]},
                         {"id": "hue", "param": ["color3", "hue"]},
                         {"id": "x", "param": ["geometry2", "x"]}],
            "collapsed": true, "position": [640, 220],
            "library": {"name": "Layer FX", "revision": 3, "linked": true}}]
```

(Port and parameter ids here are illustrative.) Patch `format` 5. A build that predates Groups
keeps the field untouched (it keeps unknown fields) and runs the patch the same, just without
the boxes collapsed.

- **OSC addresses.** Every inner instance keeps `/lumensynth/<instance>/<param>`. Each Control
  also answers at `/lumensynth/<group>/<control>` (and `/norm`, `/mod/...`), forwarded to the
  inner parameter, so a TouchOSC layout can target the Group and survive edits inside it.
  `/lumensynth/<group>/...` must never shadow an instance id: Group ids come from the same pool
  (`patch.free_id`).
- **MIDI learn** works on either address; learning on a Control's address is the one that
  survives re-building the inside. Paste never copies MIDI maps (one control drives one target);
  it offers nothing here in step 1.
- **Modulators** stay on the inner parameter (`mods`); a Control shows and edits the one there.
  On paste and when placing a library Group, a **Follower**'s Measurement name that refers to an
  instance being copied (a Tracker inside the selection) is rewritten to the copy's.
- **Undo.** Paste, Group, Ungroup and placing from the library are each one live-edit batch, so
  one undo step each. There is no graph undo today; step 1 adds one (a history of edit batches
  with their inverse, kept by the host as the Mapping pane's history is).
- **The Matrix and Compositor.** A Group port wired to a Matrix or Compositor input is, in the
  patch, a wire from the inner instance's port, so routing, Crosspoints, Salvos, a Compositor's
  `order` and Show tracks see the same ports as before. A Group may not contain a Router whose
  Looks or a Matrix whose Salvos name ports outside it (refuse, or keep it out of the Group).
- **Looks** keep working until they fold into the Group library (step 3): a Look saved from a
  chain that is inside a Group saves the instances, as now. After that, `/look` is an alias for
  Swap (see *Looks: fold them into Groups*).
- **Patch format.** `format` 5 adds `groups`; older patches open unchanged. A Group file in the
  library has its own `format` and pins module versions as a Look does, so a Group made with an
  older Key opens as a patch does.
- **Live edits from outside**: removing an inner instance by OSC drops it from `members` and
  drops its Ports and Controls; an empty Group goes.

### Phases

**Step 1 — Selection, Copy, Paste, Duplicate, Undo.**

- Shift-click and box-drag select several boxes (the Mapping pane already does both for
  points). Delete removes them all as one edit.
- **Ctrl+C** puts the selection on the system clipboard as JSON text in the Look's own shape
  (`{"format", "instances", "wires"}`, plus `"inputs"`: the wires into the selection from
  outside), so it pastes into another window, another patch, or a chat message, as Nuke,
  Unreal and Max's Copy Compressed do.
- **Ctrl+V** pastes at the pointer with new ids (`patch.renumber`), wires inside the selection
  kept, Modulators and glides kept, Followers rewritten as above. **Ctrl+Shift+V** pastes *with
  inputs*: wires from outside into the selection are repeated into the copy (ComfyUI's
  Ctrl+Shift+V), which is what you want for "same source, second chain".
- **Ctrl+D** duplicates in place, offset.
- **Ctrl+Z / Ctrl+Y** for graph edits: the host keeps a history of edit batches (paste,
  delete, wire, place, rename, Tidy), so Undo Tidy becomes ordinary Undo.
- Shares code with Looks: `looks.chain()` generalises to "these ids", `load_edits()` to "onto
  the canvas".

**Step 2 — Group.**

- Select boxes, **Ctrl+G** (or right-click > Group): one box, named "Group 1", with a Group port
  for each wire crossing the selection's edge (as Blender, Max, Cables and ComfyUI do) and no
  Controls yet. **Ctrl+Shift+G** ungroups.
- **Double-click** (or Tab) opens the Group: the node graph shows only its inside, with a
  breadcrumb *Patch › Layer FX 1* and the Group ports drawn as In and Out boxes at the edges.
  Esc or the breadcrumb goes back.
- **Choosing Controls**: in the Parameters panel, right-click a parameter of an inner instance >
  *Show on Group* (Houdini's promote, Nuke's "Manage User Knobs" made one click). The Group's
  own Parameters panel lists its Controls; renaming one is a double-click.
- A collapsed Group's box shows its name, its ports and a thumbnail of its main output, like a
  module's box, with a small stacked-box badge.
- Copy, Paste and Duplicate work on Groups (a Group copied is its members plus its record).
- Not in this step: Groups inside Groups. Proposed since in `docs/adr/0018`, which nests by an
  `"in"` field on the inner Group, not by listing a Group id in `members`.

**Step 3 — Group library.**

- Right-click a Group > **Save to Group library…** writes `Groups/<name>.json` in the settings
  folder: members, wires, ports, Controls, pinned versions, plus a `revision` number and a short
  description.
- The add menu (right-click on the canvas) gets a **Groups** heading listing them (sub-folders
  as submenus, as the Shaders heading does); a Group drops onto a wire as a module does
  (`insert_instance`: main Group port in and out).
- File > **Import Group…** and **Export Group…** to move them between machines; the same JSON
  pasted from the clipboard works too.
- Ship a few with the host, as Looks ship (rig.py), for example *Layer FX* below.

**Step 4 — Linked Groups (maybe).**

- A Group placed from the library remembers `{"library": {"name", "revision", "linked": true}}`.
  Copies with the same name are linked; their boxes show a chain-link badge and a count.
- **Edit all copies**: open any one, change the inside, then *Save to library* (which bumps the
  revision); every linked copy in the patch is rebuilt from it in one live edit (one undo step).
  Each copy keeps its own **Control values** and its own instance ids where the instance is
  still there, so OSC and MIDI maps keep working; Controls that vanished drop their values.
- **Values set inside** a linked copy (not through a Control) would be lost on the next update
  (TouchDesigner's clones overwrite them silently; Cables warns; Houdini locks the inside until
  you choose *Allow Editing of Contents*; Blender edits every user at once). Recommendation:
  Houdini's way, the inside **locked until you choose Edit definition**, then *Save to library*
  or *Revert*.
- **Unlink** makes a copy ordinary (Blender's "make single user"). On opening a patch whose
  linked Groups are older than the library's revision, offer *Update* rather than doing it.
- Why maybe: steps 1–3 already make building four chains quick; linking pays when the user
  keeps refining the chain after it is placed many times. Decide after living with step 3.

### Looks: fold them into Groups

A Look and a library Group are nearly the same thing: a sub-graph saved in a library and
placed again with fresh instance ids. Keeping both would mean two libraries, two file formats,
two panes and two words for one idea. **Recommendation: retire the Look as a kind of file and
pane, keep what it does as a Group action (Swap), and keep its OSC address working.**

What a Look is today (`looks.py`, `rig.py`, `host.py`), and how it fits the product as it is now:

| A Look today | Fit now |
| --- | --- |
| A saved chain ending in one picture, in `looks/<name>.json` | The same as a library Group with one output and no Controls. |
| Loads only onto a **Bus router** input (`_look_target` refuses anything else) | Too narrow since the Compositor (1–16 Layers), the Matrix and the planned Show. The user's own case, a chain per Compositor Layer, can't use it. |
| Loading removes the input's whole upstream chain, found by walking wires (`_replaced`), and adds fresh copies | Fragile: what counts as "the chain" is guessed from the wiring. A Group's members are explicit. |
| Every load gives the chain new ids (`renumber`: "never a name the patch had") | Every load breaks OSC addresses and MIDI maps aimed at the chain's instances. A Group swapped in place keeps its own id, so its Controls' addresses survive. |
| A performance action: a Trigger (`/lumensynth/<router>/look <n> <name>`), learnable on MIDI, fired by a Measurement crossing a level, compiled off air | This is worth keeping. It is the Bus router's "build on Preview, then Take" workflow, and the Show's Cues are planned to fire it (docs/media-server.md, ADR 0001). |
| A fixed **Looks** pane with drag chips, in every bundled patch's layout | Becomes the Group library pane. |
| Four built-in Looks (Fringes, Rings, Spirals, Grid) that the starter rig is built from | Become built-in library Groups. |

Looks are recent and the app is still at 0.2.x, so this is the cheapest it will ever be to
change: the performer's own `looks/` folder needs migrating, and little else outside this
repository depends on them.

**What replaces it.**

- **Swap** (a Trigger on every Group): `/lumensynth/<group>/swap <name>` replaces the Group's
  inside with the library Group `<name>`. The Group keeps its id, its position and the wires on
  its ports, matched by port id. Controls take the library Group's values, as a Look brings its
  values. The swap is one live edit, compiled off air and one undo step. It is learnable on MIDI,
  fireable from a Measurement or a Cue, and works wherever the Group is wired: a Bus router or
  Matrix input, a Compositor Layer, a Mixer.
- **Drag a library Group onto an existing Group** swaps it; dragged onto a wire or a port, it
  places a new one.
- **Saving from a Router input**: right-click a Bus router input > *Save chain to library* groups
  the chain upstream (the Look's walk, kept for this) and saves the Group in one step.

**Keeping old things working.**

- `/lumensynth/<router>/look <n> <name>` stays as an alias. If input n is fed by a Group, it
  swaps that Group; otherwise it does what it does today, but places the library Group as a
  Group, so the next load swaps it. `.../look/save` saves via *Save chain to library*. TouchOSC
  layouts, MIDI maps learned on Look triggers and triggers fired by a Measurement keep working.
  The alias is documented as deprecated; when to remove it is left to a later decision.
- `looks/*.json` (Look `format` 1) are read as Groups: one output port, from `output`, and no
  inputs or Controls. On first start, the host copies them into `Groups/` once and leaves the
  old folder as it was.
- The layout pane id `looks` opens the Group library pane, so saved layouts still open.
- GLOSSARY.md: **Look** stays only as a pointer to Group and Swap ("formerly: a saved chain on
  a Bus router input"). docs/media-server.md's "a clip is a media file or a Look" becomes a
  Group.

**What is lost**: loading a saved chain onto a Router input that has a hand-built chain
replaces that chain by guesswork today; afterwards it does the same once, then swaps a Group.
Nothing a performer can do now goes away.

This belongs with step 3 (the Group library), as its own change after the library exists.

### The Compositor example

Four camera or media feeds into Compositor `compositor1`'s layers, each through the same
Key → Color → Geometry chain.

**Today**: build the chain four times by hand, wiring each box.

**After step 1**:

1. Build the first chain: `media1 → key1 → color1 → geometry1 → compositor1/layer1`.
2. Box-select `key1`, `color1`, `geometry1`; **Ctrl+D** three times (or Ctrl+C, Ctrl+V at three
   places). Each copy arrives with new ids (`key2`, `color2`, `geometry2`…), its Modulators and
   values, wired inside.
3. Wire each copy's input from its Media and its output to `layer2`, `layer3`, `layer4`.
   (With **Ctrl+Shift+V** from a chain whose input is wired, the input wire comes too.)

**After step 2**: select the three boxes, Ctrl+G, name it *Layer FX*. Open it, right-click Key's
threshold, Color's hue and Geometry's x, y and scale > *Show on Group*. Close it. Duplicate the
Group three times and wire. The graph shows:

```
 [Media 1]──▶[▣ Layer FX 1 ]──▶┐
 [Media 2]──▶[▣ Layer FX 2 ]──▶┤
 [Media 3]──▶[▣ Layer FX 3 ]──▶├──▶[ Compositor 1 ]──▶[ Video Out ]
 [Media 4]──▶[▣ Layer FX 4 ]──▶┘
```

and a collapsed box:

```
 ┌────────────────────────┐
 │ ▣ Layer FX 1      ⛓ 4  │   ⛓ 4: linked to the library's "Layer FX", 4 copies (step 4)
 │ ┌────────────────────┐ │
 │ │   thumbnail        │ │
 │ └────────────────────┘ │
 ●picture        picture● │   Group ports (picture kind's colour)
 │ Key 0.42  Hue 12°      │   Controls, also in the Parameters panel and at
 │ X 0.0  Y 0.0  Scale 1  │   /lumensynth/layerfx1/threshold and so on
 └────────────────────────┘
```

Each copy's Controls answer at their own address (`/lumensynth/layerfx2/hue`), so a TouchOSC
page with four strips drives the four layers, and the inner instances still answer at theirs.

**After step 3**: right-click *Layer FX 1* > Save to Group library. In the next patch, right-click
a wire into a Compositor layer > Groups > Layer FX: it drops in, wired.

**Editing all copies, after step 4**: open *Layer FX 2*, *Edit definition*, add a Blur after
Color, *Save to library*. All four copies gain the Blur; each keeps its own Key threshold, hue
and position, because those are Controls. Without step 4: change one, then select the other
three, delete them, and duplicate the changed one (their Control values reset), which is why
step 4 may be worth it.

## Sources

Fetched 2026-12-11. Marked *[forum]*: vendor forums or community pages, not official documentation.

- TouchDesigner: [Component](https://docs.derivative.ca/Component), [Base COMP](https://docs.derivative.ca/Base_COMP), [Custom Parameters](https://docs.derivative.ca/Custom_Parameters), [Binding](https://docs.derivative.ca/Binding), [Clone](https://docs.derivative.ca/Clone), [Replicator COMP](https://docs.derivative.ca/Replicator_COMP), [Palette](https://docs.derivative.ca/Palette), [Application Shortcuts](https://derivative.ca/UserGuide/Application_Shortcuts); *[forum]* [Function Store tools](https://gh.hhj520.top/function-store/FunctionStore_tools/wiki/03.-Miscellaneous)
- Notch: [Embedded Nodes](https://manual.notch.one/2026.1/en/docs/learning/using-the-node-system/assets-and-embedded-nodes/embedded-nodes/), [Building Assets](https://manual.notch.one/2026.1/en/docs/learning/using-the-node-system/assets-and-embedded-nodes/building-assets/)
- Houdini: [Creating digital assets](https://www.sidefx.com/docs/houdini/assets/create.html), [Editing assets](https://www.sidefx.com/docs/houdini/assets/edit.html), [Asset namespaces and versions](https://www.sidefx.com/docs/houdini/assets/namespaces.html), [Asset UI](https://www.sidefx.com/docs/houdini/assets/asset_ui.html), [Edit Parameter Interface](https://www.sidefx.com/docs/houdini/ref/windows/edit_parameter_interface.html), [Assets intro](https://www.sidefx.com/docs/houdini/assets/intro.html), [opcopy](https://www.sidefx.com/docs/houdini/commands/opcopy.html); *[forum]* [clipboard between sessions](https://www.sidefx.com/forum/post/239171)
- Blender: [Node editing](https://docs.blender.org/manual/en/latest/interface/controls/nodes/editing.html), [Node groups](https://docs.blender.org/manual/en/latest/interface/controls/nodes/groups.html), [Data-blocks](https://docs.blender.org/manual/en/latest/files/data_blocks.html), [Data-block menu](https://docs.blender.org/manual/en/latest/interface/controls/templates/data_block.html), [Link and Append](https://docs.blender.org/manual/en/latest/files/linked_libraries/link_append.html), [Asset libraries](https://docs.blender.org/manual/en/latest/files/asset_libraries/introduction.html), [Asset Browser](https://docs.blender.org/manual/en/latest/editors/asset_browser.html) (read from the manual's source, [blender-manual](https://projects.blender.org/blender/blender-manual))
- Max/MSP: [Subpatchers](https://docs.cycling74.com/userguide/subpatchers/), [Abstractions](https://docs.cycling74.com/userguide/abstractions/), [bpatchers](https://docs.cycling74.com/userguide/bpatchers/), [Snippets](https://docs.cycling74.com/userguide/snippets/), [Packages](https://docs.cycling74.com/userguide/packages/), [Sharing](https://docs.cycling74.com/userguide/sharing/)
- Pure Data: [Manual, chapter 2: theory of operation](https://github.com/pure-data/pure-data/blob/master/doc/1.manual/2.theory.of.operation.htm) (§2.2.4, §2.8)
- vvvv gamma: [Definition and use](https://thegraybook.vvvv.org/introduction/lo_3_defAndUse.html), [Patches](https://thegraybook.vvvv.org/reference/language/patches.html), [Groups](https://thegraybook.vvvv.org/reference/language/groups.html), [Referencing libraries](https://thegraybook.vvvv.org/reference/libraries/referencing.html); *[forum]* [Ctrl+G to a Process](https://forum.vvvv.org/t/shortcut-to-group-selected-nodes-into-a-process/21387)
- Unreal: [Collapsing graphs](https://dev.epicgames.com/documentation/en-us/unreal-engine/collapsing-graphs-in-unreal-engine), [Blueprint Macro Library](https://dev.epicgames.com/documentation/unreal-engine/blueprint-macro-library-in-unreal-engine); *[forum]* [text clipboard](https://forums.unrealengine.com/t/blueprint-export-to-text-meta-data-on-image-make-it-easier-to-share-blueprints-on-forrums/47411)
- Nuke: [Group node](https://learn.foundry.com/nuke/content/reference_guide/other_nodes/group.html), [Managing controls](https://learn.foundry.com/NUKE/content/comp_environment/configuring_nuke/managing_controls.html), [Gizmos](https://learn.foundry.com/nuke/content/comp_environment/configuring_nuke/creating_sourcing_gizmos.html), [ToolSets](https://learn.foundry.com/NUKE/content/reference_guide/toolsets_nodes/create.html), [LiveGroups](https://learn.foundry.com/NUKE/CONTENT/comp_environment/organizing_scripts/using_livegroups.html), [Saving and loading LiveGroups](https://learn.foundry.com/nuke/content/comp_environment/organizing_scripts/saving_loading_livegroup.html), [nuke.nodeCopy](https://learn.foundry.com/nuke/developers/15.1/pythondevguide/_autosummary/nuke.nodeCopy.html), [Working with nodes](https://learn.foundry.com/nuke/content/getting_started/using_interface/working_nodes.html)
- Resolume Wire: [User interface](https://resolume.com/support/en/wire-user-interface), [Saving and consolidating](https://resolume.com/support/en/wire-saving-consolidating), [Resolume integration](https://resolume.com/support/en/wire-resolume-integration); *[forum]* [no sub-patching](https://resolume.com/forum/viewtopic.php?p=94641)
- Cables.gl: [SubPatch op](https://cables.gl/op/Ops.Ui.SubPatch), [Subpatch ops](https://cables.gl/docs/5_writing_ops/patchingops/subpatchops), [Ops](https://cables.gl/docs/5_1_permissions/3_ops/ops)
- ComfyUI: [Subgraph](https://docs.comfy.org/interface/features/subgraph), [Shortcuts](https://docs.comfy.org/interface/shortcuts), [Subgraph blueprints](https://docs.comfy.org/custom-nodes/subgraph_blueprints), [Subgraphs announcement](https://blog.comfy.org/p/subgraphs-are-coming-to-comfyui)
- LumenSynth: `lumensynth/looks.py`, `lumensynth/edits.py`, `lumensynth/host.py` (docstring), `lumensynth/midimap.py`, `lumensynth/node_graph.py`, `lumensynth/page.html` (node graph pane), GLOSSARY.md
