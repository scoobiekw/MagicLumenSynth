# The app and its patches

This is the first page of the User Guide. It covers the window, and how to build a patch. The pages after
it cover [performing](performing.md), [inputs, outputs and mapping](inputs-and-outputs.md),
[controllers](controllers.md), [shaders](shaders.md) and [settings](settings.md).

Some words have an exact meaning in the app. They are in **bold** where they first appear, and the
[glossary](../../GLOSSARY.md) defines them all.

## The window

The window is made of **panes**. Drag a pane by its title onto another pane to move it: onto its middle to
make tabs, onto an edge to split the space. Drag it out of the window and let go to give it a window of its
own there, on whichever screen that is (an outline shows where); drag it onto a pane in another window to move it there. **Esc** during
a drag cancels it. The **–** at its right hides it. **Window** lists every pane: choose one to show or hide it.

To put a window's panes back, drag it by its title bar over another LumenSynth window: that window shows
where they would go, and letting go docks them there. Hold **Ctrl** to leave it a window of its own, floating
above the other. (On a Mac, drag the pane by its title inside the window instead.)

Without dragging (with the app fullscreen on one screen, say, or in a browser), use **View > Panes >** the
pane **>** **Main window**, **Window 2** and so on or **New window**, or **Window > New window >** the pane.

| Pane | What it is for |
|---|---|
| **Viewers** | Pictures from the patch, live |
| **Node graph** | The patch: boxes and wires |
| **Parameters** | The settings of the box you pick |
| **Perform** | The few settings you picked for the show |
| **Master clock** | Tempo, beat and bar |
| **Group library** | Saved Groups, ready to place or Swap in |
| **Outputs** | Placing the picture on projectors, walls and screens: all of them over the picture, or one opened |
| **Matrix** | A Matrix router's grid of inputs and outputs |
| **DMX**, **Audio** | What those inputs receive |
| **Shader manager** | Your shaders, plugins and presets |
| **OSC monitor** | The messages arriving, and what each did |
| **Now playing** | The clips that are running, and their [time remaining](performing.md#now-playing-time-remaining-for-the-crew) |
| **Cues** | The [cue lists](performing.md#play-clips-in-order-the-cue-list): clips played one after another, by themselves or with **Go** |

The layout is saved in the patch, so a show opens the same way on another computer. **View > Reset layout** goes
back to the default.

The status line at the top right shows the frame rate and how long each frame takes to draw. It turns amber
when there is little room left, and red when frames are late.

## Patches

A **patch** is a saved graph: its boxes, wires, values and window layout. **File > Open patch** lists your
own first, the last saved on top, then the ones that come with the app. **File > Save** writes the patch where
you opened it from or last saved it. **File > Save as…** opens your Patches folder; to take a patch to another
computer, pick another folder there, such as a USB drive.

The app writes the running patch to its settings folder a moment after every change, and opens it again the
next time. That is a safety net, not a replacement for saving.

## Modules and wires

A box is an **instance** of a **module**. Right-click the background, or press <kbd>Tab</kbd>, to add one.
Type to search. The menu has these headings:

- **Sources** make a picture: patterns, light, text, cameras, clips.
- **Process** changes one picture: color, blur, edges, kaleidoscope, strobe.
- **Mix and route** combines pictures or chooses between them.
- **Shaders** has your own shaders, plugins and MilkDrop presets.
- **Outputs** sends the picture somewhere.
- **Groups** has the Group library.

[The module reference](api-modules.md) lists every module with its ports and parameters.

Drag from an output to an input to make a wire. Drop a new box on a wire to put it in the middle. Colors
show what a wire carries:

| Wire | Carries |
|---|---|
| **Picture** | Color and transparency |
| **Phase** | How far through its repeat a pattern is at each pixel |
| **Coordinates** | A position for each pixel |
| **Polarization** | The state of polarized light at each pixel |

The last three are **fields**. They are what makes the light modules behave like light. A Pattern's Phase
wired into Interference makes fringes, for example, where its Picture would only light the beam.

You can wire a loop. The wire that closes it carries the previous frame, so the picture feeds back.

### Edit the graph

- <kbd>Ctrl</kbd>+<kbd>Z</kbd> undoes an edit.
- <kbd>F</kbd> brings every box into view, and **Tidy** lays them out.
- <kbd>Ctrl</kbd>+<kbd>F</kbd> finds a box by name, inside Groups too.
- <kbd>B</kbd> **bypasses** the selected boxes: the picture goes through unchanged.
- Double-click a box's title to rename it.

All the keys are in [Settings and troubleshooting](settings.md#keyboard-shortcuts), and you can change them.

During a show, the app prepares the change first, then swaps it in between two frames.

Adding or removing a module can still hold the picture for a moment, so do that off air when you can.

Editing locks by itself when an Output goes on air. Here that means a Full Screen or a projector that is showing,
or an NDI or OMT feed (an Output's, or a Viewport Out's) with a receiver. Spout and Syphon don't lock it, because the
app can't tell whether anyone is watching. To edit anyway, click **On air: unlock editing** above the node graph, or choose
**Edit > Unlock editing**. Click the same button to lock it again. It also locks again the next time an Output
goes on air.

While editing is locked:

- You can't add, remove or wire modules, undo those changes, open another patch, change the canvas size or change
  **Quality**.
- Faders, buttons, routers and cameras work as usual, and you can still move and rename boxes.
- A Group's **Swap** and opening a patch still work from a controller or over OSC, because a show may use them as cues.

Even with editing unlocked, the app refuses an edit on air that the graphics card has no room for, because it could
freeze the picture. The hint above the graph then says **Edits locked**. To make room, close other programs that use the
graphics card, or switch the Output off first. On Windows, the app names the programs that hold the most graphics
memory when it starts, such as a web browser. With **Quality** at Medium in **File > Settings**, an edit needs
about half the room it needs at High, so change that before a show. Moving and renaming boxes always works. The app checks this only on
Windows with an NVIDIA graphics card.

## Parameters

The **Parameters** pane shows one box: the one you click in the node graph or pick with <kbd>Ctrl</kbd>+<kbd>F</kbd>.
Click an empty part of the graph, or **All** at the top of the pane, to see the list of all boxes. Click one there to
open it.

With no box picked, type in the filter at the top. It shows the boxes and parameters that have every word you typed:
*zoom* shows every zoom in the patch, and *camera brightness* only the cameras' brightness. <kbd>Esc</kbd> clears it.
**Pin** on a box keeps it in view whichever box you pick.

Each **parameter** is in real units: degrees, nanometers, beats. Beside a number you will find:

- the slider, and a box to type a value in;
- **~**, to make it move by itself ([Modulators](performing.md#movement-modulators));
- **MIDI**, to learn a control for it ([MIDI learn](controllers.md#midi)).

**Min/Max** at the top of a panel shows two more boxes per number. They narrow the slider to the part you want
to play, for this instance. MIDI, OSC and Modulators then cover that part too.
**Edit > Copy narrowed ranges** copies a list of every number this patch narrows, to paste into a message or a note.

Right-click a parameter to show it in the Perform view, put it on its Group, or copy its OSC address.

### Mix, Bypass and Half size

- **Mix** blends an effect with the picture going into it. At 0 the effect isn't drawn at all, so it costs
  nothing.
- **Bypass** switches a module off. An effect passes its input through, and a source gives nothing.
- **Half size** draws a module at half the width and height and scales it back up. Use it when a heavy effect
  makes frames late, above all at 4K. It works on imported shaders and MilkDrop presets too: a
  ray-marched generator is often the heaviest module in a patch. Where it can't work, the switch says why.

### Copy, swap and reset

**Values…** beside a module's Preset has **Copy values to**, **Swap values with** and **Reset to defaults**.
The first two list the other instances of the same module. Each is one step of undo.

To give several boxes the same settings:

1. Right-click a box in the node graph and choose **Copy settings**.
2. Select the boxes to change (**Shift**-click adds one).
3. Right-click one of them and choose **Paste settings onto … selected boxes**.

It carries values, modulators and field depths, not wires, names, Min/Max, glide times or Bypass. Boxes of
another module are left alone, and the message names them. One undo puts them all back. **Values…** has the
same two commands. **Ctrl+C** and **Ctrl+V** still copy whole boxes.

For one parameter, right-click it and choose **Copy parameter settings**, then right-click another parameter
and choose **Paste parameter settings**. It carries the value, the modulator and Min/Max. The other parameter can
be in any module, but must be of the same type: a slider onto a slider, a list onto a list. A value the other
parameter can't reach goes to the nearest one it can, and a message tells you. It works on a Group's Controls and in the
Perform view too.

## Presets

A **Preset** is one module's saved values. Type a name beside **Preset** and press **Save**. Choose one and
press **Recall** to go to it: the values glide there. Presets belong to the module, so they work in every patch.

**File > Export presets…** writes all of them to one file, and **File > Import presets…** adds such a file. A
name you already use comes in renamed, so nothing is overwritten.

## Groups

A **Group** shows several boxes as one. Select them and press <kbd>Ctrl</kbd>+<kbd>G</kbd>. Double-click the
Group to work inside it. To come out, right-click anywhere and choose **Back to the patch**, or press <kbd>Esc</kbd>.

Inside, the **In** box has a point for each source that comes in from outside. Drag from it to wire that source to
more than one box. To give a Group a new source, drag a wire from the source and drop it on the Group's box. It waits
on the box and in **In** until you wire it inside; a waiting source costs nothing to draw. Dropping onto an input
that is already wired adds the source too, and leaves the wire there alone (hold <kbd>Shift</kbd> to replace it).
To take a waiting source away again, drag its wire off the box, or click the wire and press <kbd>Delete</kbd>.

Right-click a parameter inside and choose **Show in Group controls** to put it on the Group's own panel. It is then one
of the Group's **Controls**.

Right-click a Group and choose **Save to Group library** to use it again. The library comes with some:

- Four looks for the Starter rig: Fringes, Rings, Spirals and Grid.
- **Layer FX**: a Key, a Color and a Geometry in one box.
- In its **Physics** folder: Newton's rings, Fresnel lens, Double slit, Thin film (still) and Wire mesh.

**Swap** replaces what is inside a Group with one from the library, live. The Group keeps its wires, name and
addresses, so your controllers go on working. Drag a library Group onto a Group to do it, or use **Swap** in the
Group library pane.
