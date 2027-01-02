# Inputs, outputs and mapping

How pictures come in, how they leave, and how to place them on projectors.

## Bring a picture in

| Module | Receives |
|---|---|
| **Camera In** | A USB camera or capture device. One Camera In for each camera: to use its picture in more places, wire it to them, or send it through a **Matrix** |
| **Media** | A video, audio or image file, or a folder of numbered images |
| **Texture In** | Spout (Windows) or Syphon (Mac), from another app on this computer |
| **NDI In** | NDI, over the network |
| **OMT In** | Open Media Transport, over the network |
| **DMX In** | A lighting desk's pixel map, as a picture |
| **Audio In** | Sound, as a picture and as Measurements |

**Keep Open** is on by default, so a cut to a camera is instant. Turn it off to save the work of receiving a
picture you aren't showing.

NDI needs the NDI 6 Runtime on the computer ([Windows](https://ndi.link/NDIRedistV6),
[macOS](https://ndi.link/NDIRedistV6Apple)). OMT downloads what it needs the first time you use it, about 36 MB.

### Play a clip

A **Media**'s transport bar, in the Parameters pane, has five buttons: back to start, play backwards, pause, play
forwards and stop. The active one is lit. Drag along the bar under them to move the play head, and drag its two ends to set
the in and out points. Playing backwards keeps the size of **Speed**. H.264 and H.265 files play backwards slowly, and
the button says so.

**Off air** says what the clip does while its picture reaches no Output. A clip in a fade is still on air.

| Off air | While it is off air | When it is on air again |
|---|---|---|
| **stop** | Waits at its start | Plays from the start |
| **pause** | Holds its place | Carries on from there |
| **continue** (the default) | Plays on, unseen | Is where it would be if you had never cut away |

A clip you paused yourself stays paused. On a Bus router's Preview, **stop** and **pause** hold the clip, so a Take
starts it where you cued it. A Take with the clip on both Program and Preview changes nothing, so it can't cut a
playing clip short. Turn on the Bus router's **Restart Same** to have that Take play a **stop** clip from the
start again; the other two still carry on. **Off air** doesn't apply to an audio file, or with
**follow** on.

### Choose a codec for your clips

Use **HAP**, or **HAP Alpha** for a clip with transparency. The graphics card takes their frames as they are in the
file, so they are the lightest to play, forwards, backwards and scrubbed, and several can play at once.

| Codec | Processor time for one 1080p frame | Good for |
|---|---|---|
| **HAP**, **HAP Alpha**, **HAP Q** | About 1.6 ms, and a quarter of the upload to the card or less | Every clip, above all several at once. HAP Alpha has transparency |
| **ProRes 4444** | About 65 ms | Editing. Play one at a time at most: a crossfade with five of them took 55 to 118 ms a frame at its worst, where 30 frames a second allows 33 |
| **H.264**, **H.265** | Not measured | Small files that only play forwards |

These are for HAP Alpha and ProRes 4444 on a Ryzen 7 5800X3D with an RTX 2080 Ti. On a graphics card that can't take HAP's
frames as they are, the app decodes them itself, and a HAP Alpha frame costs 7 to 11 ms.

To convert a folder of clips, run `tools/to_hap.ps1` from the source on Windows, with
[ffmpeg](https://ffmpeg.org) installed. It makes HAP Alpha of the clips with transparency and HAP of the others, and
leaves your originals alone:

```powershell
powershell -ExecutionPolicy Bypass -File tools\to_hap.ps1 "D:\Clips"
```

### Move a PTZ camera

The **PTZ** module drives a pan, tilt and zoom camera over the network with VISCA, a common camera-control protocol. If
the camera doesn't answer over VISCA, the module uses NDI instead, through the NDI In in the same Group.

Its **address** is `auto` to begin with: it takes the address of the NDI source you choose in that NDI In. For a camera
that has no NDI source, type its address. **Learn** finds how far the camera can move.

A **speed** slider moves the camera only while you hold it. If the module says the zoom doesn't move, the camera is
answering but its lens isn't: turn the camera off and on.

The camera's **profile** holds how far each control goes, so a fader's whole travel is the camera's whole range. Sony and
Tongveo are built in, and a new PTZ starts with Sony. If the camera doesn't fit that profile but fits exactly one other
that you have, the module switches to it when the camera connects. If a fader works over only part of its travel, check the profile first.

### Follow something in a picture

The **Tracker** looks for a color, brightness or movement in its picture. It publishes where that is and how much
of it there is, as Measurements that a [Follower](performing.md#movement-modulators) can use. Start with the
[hand as a controller](../patches/camera_hand.md) patch.

## Send a picture out

| Module | Sends to |
|---|---|
| **Full Screen** | A display on this computer |
| **Video Out** | Other apps on this computer, over Spout (Windows) or Syphon (Mac) |
| **NDI Out** | The network, as NDI |
| **OMT Out** | The network, as OMT |
| **Viewport Out** | Part of the canvas: to one projector, LED wall processor or screen, and over Spout, Syphon, NDI or OMT |
| **Combine** | Several Viewport Outs in one picture, for a splitter or wall controller |

**Which to use?** For all of the canvas, use **Full Screen**, **Video Out**, **NDI Out** or **OMT Out**. For part of
it, use **Viewport Out**: you choose the part, its [viewport](#place-a-viewport), and it can be warped to fit a surface
(projection mapping). A Full Screen on a screen of another shape than the canvas shows black bars, or is cropped in the
middle; to choose what is cut, [place it on the canvas](#place-a-full-screen-on-the-canvas).

**Viewport Out** used to be called **Mapping**. Boxes already in a patch keep their names, and their OSC addresses and
mapping files are as they were. The add menu still finds it by *mapping*, *projector*, *LED* or *wall*.

A patch can have several Outputs. **View > Full preview** shows exactly what one of them sends.

A very large frame may not go out. Spout (**Video Out** and **Full Screen** on Windows) takes up to 16384 px a side,
and OMT up to 7680 × 4320 px. A larger frame isn't sent, and the Output's card says why. A **Viewport Out** sends its own
size, whatever the canvas.

### Where a Viewport Out sends

A **Viewport Out** can show on a screen and send its picture on to other software or the network at the same time.
**Send over**, on its card in **Parameters**, picks how: **Spout** (Windows) or **Syphon** (Mac), **NDI**, **OMT** or
**Nothing**. Receivers list it under the name in **Sender**.

It starts on Spout or Syphon, so a patch from before Send over sends as it did. One that the **Outputs** window's guide
adds for a screen starts on **Nothing** (on a Mac, which has no projector windows, on Syphon). Changing Send over works
on air and rebuilds nothing.

An NDI or OMT feed locks editing while something receives it, and a receiver that connects late still gets the
picture. Spout and Syphon send whether or not anything is listening, so they don't lock it.

## The canvas

The **canvas** is the size the patch is drawn at. Set it in **Edit > Canvas size**. For an ordinary screen, use the
screen's own size.

**Custom…** takes any width and height, up to what your graphics card can draw a side (often 16384 or 32768 px). As
you type, it says how much graphics memory each picture wire takes at that size, at the **Quality** you have on: at
5760 × 1080, 47 MiB at Medium or Low and 95 MiB at High. It warns you when the patch's pictures may not fit what the
card has free. It counts the patch's pictures, not the past frames a **Delay** or **Frame Step** keeps. The warning
stops nothing: you can set the size anyway. A patch saved at a canvas larger than this
computer's graphics card can draw doesn't open here.

For a wide surface or several projectors, use **File > Canvas wizard…**. It asks what shape the surface is and
what feeds it, measures this computer, and suggests a size. [The Canvas wizard](../canvas-wizard.md) explains it.

## Map to projectors

Add one **Viewport Out** for each projector. The **Outputs** window's guide takes you through it. By hand: wire the
picture into the Viewport Out, then **View > Output on a screen** gives it one, and **Identify screens** there
shows each screen's number, with the names of the outputs on it.

### The Outputs window

**View > Outputs** opens on **All outputs**: the canvas's picture, with each Viewport Out's
[viewport](#place-a-viewport) drawn over it in that output's color. Where two overlap is striped, and what no output
shows is dimmed. The [Output list](#turn-outputs-on-and-off) stands at the left, and the picked output's settings at
the right.

- **Pick** an output: click its viewport, its row in the list, or its box in the node graph.
- **Open** it: double-click its viewport or its row. That shows its own picture and corners, to
  [fit it](#fit-by-hand).
- **Step back out**: **◂ All outputs**, or <kbd>Esc</kbd>.

If the outputs take different pictures, a menu at the top picks which one you see; a row says when its output takes
another.

The lines at the top say where you are:

- **The picker**, with an output open, names it and its screen ("Viewport Out 2, screen 3"). Pick another to switch to
  it.
- **Whether a drag shows**: "On screen 2: changes show on the wall now", or "On no screen". Whatever receives its
  [feed](#where-a-viewport-out-sends) gets your changes even then, so a wall fed by one can still show them. While a
  blackout keeps the picture black, the app's or the Viewport Out's own, the line says that in place of this.
- **What you are looking at** (All outputs, or one output's Output or Input) and which picture is wired in.
- **What will move**, such as "Door, top right corner". The other surfaces are dimmed.

### Add and remove outputs

**+ Add output**, at the top of the **Output list**, adds a **Viewport Out** for one of your screens, for an ordinary
window, or to send over NDI, OMT, or Spout or Syphon. The new output:

- **Shows the picture you are looking at.** In a patch with no Viewport Out yet, it takes the first picture there is:
  a Video Out's, if one is wired.
- **Has its screen's resolution, 1:1**, and opens there at once. One that sends has 1920 × 1080, or the canvas's size
  where that is smaller.
- **Stands on the next free place** of the canvas, from the top left. With no room left it starts at the top left, over
  the others: drag it where you want it. On a screen larger than the canvas it starts as
  [Fill canvas](#place-a-viewport) makes it.

Each row's second menu picks **the picture** its output shows. With several surfaces, it is the first one's picture.
**✕** removes the output. **Undo** brings it back with its corners, masks and screen.

Adding, removing and picking a picture rebuild the patch, so they wait while an Output is on air. **Unlock editing**, in
the list, lets them through until everything has gone off air. An output whose padlock is on keeps its picture and
can't be removed here.

### Place a Full Screen on the canvas

A **Full Screen** shows the whole picture. To choose which part of the canvas its screen shows instead, press **Place on
canvas** in its row of the **Output list**. A **Viewport Out** takes its place:

- On the same screen, at the screen's resolution, with the same picture, name and **On**.
- Its viewport fills the screen: the largest part of the canvas in the screen's shape, from the middle, with no black
  bars. Drag it to choose what is cut. A Full Screen whose **Scaling** was **stretch** or **one_to_one** shows what it
  did before.
- Anything wired on from the Full Screen now gets the picture from where the Full Screen did.

The Viewport Out has OSC addresses of its own, so a MIDI, OSC or controller button set for the Full Screen needs setting
again. Like adding an output, it waits while an Output is on air, until you press **Unlock editing**. One **Undo** brings
the Full Screen back. A Full Screen that shows a Viewport Out's picture has no such button: place that Viewport Out.

### Turn outputs on and off

At the left of the **Outputs** window is the **Output list**: a row for each **Viewport Out** and **Combine**, whether
or not it has a screen yet. After them comes a row for each Output that sends the whole picture (**Video Out**,
**NDI Out**, **OMT Out** and **Full Screen**), with where it sends. A Full Screen's has its **On** too.

- **The screen menu** lists the screens by the numbers **Identify screens** shows. **In a window** shows the output
  in an ordinary window. A chosen screen that isn't connected stays listed and says so. Choosing a screen for an
  output that is off doesn't turn it on; on one with no screen yet, it opens there.
- **On**: a Viewport Out's covers its window and its [feed](#where-a-viewport-out-sends): off closes the window,
  keeping its screen for next time, and stops the feed. A box with a dash in it means only one of the two is on (a
  patch saved with its window closed still sends): press it to turn both on. A Combine's **On** is its window.
- **Blackout**: the Viewport Out's or the Combine's own.

A Viewport Out's row also has:

- **Its color**: press the square to pick another.
- **S** and **H** (in All outputs): show only this output's viewports, or leave them out. That changes your view, not
  the output, and isn't saved.
- **The padlock**: nothing in the window moves or changes this output. It is saved with the patch.
- **E** and **T**: outlines on its output (**edit**), and its test card.

The screen menu and **On** are on the Viewport Out's or Combine's own card in **Parameters** too.

A row also says when its picture is on a screen through a **Full Screen** wired to it. Pick that Full Screen's display
in **Parameters**: click its row to go there.

<kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>D</kbd> turns every output on a screen off, and the next press turns the same ones back
on, on the same screens. It works on windows only: a Viewport Out's feed goes on. It works with an output's window or a
Full Screen in front too, and a controller can send `/lumensynth/fullscreen/toggle`. Loading a patch forgets which ones
it turned off. <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>B</kbd>,
the Blackout of every Output, works with either in front too.

The screen menu, **On**, **Blackout** and the key all work while an Output is on air and editing is locked. In a small
pane with an output open, the list is under **Lists**.

### Fit to a surface

**Fit to a surface**, at the top right of the **Outputs** window, says whether this Viewport Out's picture
is fitted to the thing it lands on.

- **Off**, for an LED wall processor or a screen: the first surface's [viewport](#place-a-viewport) is drawn straight
  over the whole output, and past the picture's edge is black. The pane shows the picture and the viewport, and no
  corners, mesh, soft edges, masks, keystone or blending. There are no outlines to edit on the output, and no Camera
  view, blend check or black level. The test card still works.
- **On**, for a projector: all of those.

A new Viewport Out starts with it off, and the guide's **Fit** step turns it on. Turning it off clears nothing: your
corners, mesh, soft edges, masks, keystone, blend map and other surfaces stay in the patch, and on brings them back as
they were. While it is off only the first surface is drawn, and the pane says so.

Anything that fits the picture turns it on again, so nothing you set goes unseen: a corner moved over OSC, a surface or
mask added, camera mapping, the blend helper. Placing the viewport and **1:1** don't. Turning it on over a surface
whose corners, flips, turn or mesh were set turns that surface's 1:1 off, and leaves its viewport where it is.
**Undo** brings both back. The Viewport Out's lock holds the switch as it holds the corners.

A patch saved before this switch looks as it did: it opens with it off where that draws the same (one surface over
the whole output, its viewport inside the picture, and none of the above), else on.

### The guide

Under those lines, five steps set up a projector, the test card first. The guide shows by itself while the Viewport Out
has no picture or no screen; after that, its **Guide** button brings it back. Nothing changes until you press a
button, and each button says under its name whether it changes the wall.

1. **Picture**: what the projector shows. Video Out's picture is picked for you. Where there is no Viewport Out yet, this
   adds one.
2. **Screen**: which screen is the projector. **Identify screens** puts each screen's number on it, with the names
   of the outputs there (**off** after one that isn't showing); **Open on screen N** fills that screen with the
   Viewport Out. On a Mac an output can't open on a screen itself yet: send the picture to the projector with other
   software, over Syphon, and go on.
3. **Aim**: **Show test card**, then move and focus the projector.
4. **Fit**: turns [Fit to a surface](#fit-to-a-surface) on. Drag the four corners until the edges on the wall sit where
   you want them: they are in the output's own view, so in All outputs double-click its viewport first. The test card
   on the wall follows each corner as you drag it.
5. **Done**: **Finish** turns the test card and outlines off. **Another projector** sets up the next one. With two or
   more, **Show the blend helper** takes you to where overlapping projectors are blended.

The guide makes ordinary edits, so while an Output is on air it asks you to unlock editing before it adds or wires
anything. Close it at any time (**✕**): the patch keeps what you have done, and the guide opens again at the step
the patch has reached.

### Give it the whole window

**View > Outputs**, or **Fill window** on the pane, gives the whole window to it:

- **Top**: Snap, Fit, Undo and Redo. With an output open, also **All outputs**, which output, and its view (Input,
  Output, Both, Camera). **Both** puts the input above the output, each with its own zoom: press or scroll one to work
  on it.
- **Left**: the Output list. With an output open, also the screen it is on, its surfaces and its masks.
- **Middle**: the picture, as large as it can be.
- **Right**: the picked output's Fit to a surface, Edit, Test card and Blend check, and its viewport. With it open, also
  the settings of the surface or mask you picked, in sections that fold. Press the empty stage, or **Whole output**, for
  the keystone, the blend helper and the mapping file.

The same item or button goes back. So does <kbd>Esc</kbd>, a step at a time: from an open output to All outputs, then
to the panes. <kbd>Space</kbd> still takes, and Blackout still works.
The menu bar is out of the way: <kbd>Alt</kbd> or <kbd>F10</kbd> shows it. In a small pane an open output's side columns
fold away, and **Lists** and **Settings** unfold them.

### Undo in the Outputs window

**Undo** (<kbd>Ctrl</kbd>+<kbd>Z</kbd>) takes back the last thing you did in the window, whichever output it was on:
moving a viewport or a corner, a mask, a lock, a picture, a color, adding or removing an output. A drag is one step, and
so is a blend across several outputs. **Redo** (<kbd>Ctrl</kbd>+<kbd>Y</kbd>) does it again. When the step was on an
output other than the open one, the line at the bottom says which.

- **Which screen or feed** an output uses, and whether it is **On**, are not steps. Undo leaves them as they are.
- **What a controller or OSC moves** is not a step either, and Undo leaves it where it was moved to.
- **The node graph's own steps** are undone in the node graph (**Edit > Undo**). If you change the node graph after adding
  or removing an output here, or picking its picture or color, the window can't take that step back until the node graph's
  change is undone. It says so, and goes on with the step before it.

### Fit by hand

In the **Outputs** window, with the output open and [Fit to a surface](#fit-to-a-surface) on:

1. Press <kbd>T</kbd> for a test card, then move and focus the projector.
2. Turn on **edit** (<kbd>E</kbd>). Outlines and handles appear on the wall, so you can align by looking at it. While
   the mouse is over the Output view, or over its viewport in All outputs, a round pointer on the wall shows where it is,
   so you can aim before you press.
3. Drag a surface's four corners until it fits. That is its **corner pin**. Arrow keys nudge.
4. For a curved screen, use **Bend**, or move the points of its **mesh**. You can
   [add rows and columns](#add-and-remove-mesh-rows-and-columns) where you need them.
5. Add a **mask** to keep light off something.

**Keystone** moves every surface of a projector together.

### Drag and snap

With **Snap** on, a corner you drag near another surface's corner lands on it. One near an edge or the middle of the
output lands on that line, across and down each on its own. A pink line or ring shows what it took. In the **Input**
view, corners snap to the picture's edges and middle, and to the edges of other viewports of that picture. Only surfaces' corners snap: mesh points, mask points and the
keystone's corners go where you put them.

Two keys work once a drag is under way:

- <kbd>Shift</kbd> keeps the drag to one axis, across or down, whichever you have moved further.
- <kbd>Ctrl</kbd> (<kbd>Cmd</kbd> on a Mac) stops the snapping.

Held down as you press the button, they add to and take from the selection instead.

### Smooth edges

A slanted or bent edge is smooth: each pixel it crosses is lit by the share of it the surface covers. An edge on whole
pixels stays sharp. Two surfaces that share an edge, such as two with **welded** corners, meet without a dark line.

An edge's softness is sent as transparency. A projector window and **Full Screen** show it over black. An app that
receives the picture over Spout, Syphon, NDI or OMT must use its alpha, or the edge looks stepped there.

### Place a viewport

The part of the picture an output shows is its **viewport** on the canvas. In **All outputs**, click one and drag it:

- **Its middle** moves all of it. <kbd>Shift</kbd> keeps the move to one axis.
- **An edge** moves that edge alone, and so changes the shape.
- **A corner** resizes it in the shape of its output, so the picture isn't stretched. Hold <kbd>Shift</kbd> for any shape.

**Viewport**, at the right, shows it as **X**, **Y**, **W** and **H** in canvas pixels, to type. With **Lock shape** on,
W changes H with it, and H changes W. With it off, a corner drags to any shape, and <kbd>Shift</kbd> keeps the shape.

While **Snap** is on, edges land on the canvas's edges and on other viewports' edges. <kbd>Ctrl</kbd> (<kbd>Cmd</kbd>
on a Mac) pressed during a drag stops that. The arrow keys nudge the picked viewport, further with <kbd>Shift</kbd> and
less far with <kbd>Alt</kbd>.

The **Input** view of an open output shows its viewports too. Edges drag alone there as well. With
[Fit to a surface](#fit-to-a-surface) on, a corner there moves by itself, for a viewport that isn't a rectangle.

**Fill canvas** makes the viewport the largest part of the canvas in the output's shape, so the output has no black bars
and nothing is stretched. On a 1280 × 720 canvas, a 1280 × 800 projector gets a viewport 1152 × 720: all of the height,
with some of the left and right cut. Drag it sideways to choose which.

An output with no size of its own takes the screen's when you choose a screen for it, and with
[Fit to a surface](#fit-to-a-surface) off, a viewport in the screen's shape. If you have set its **width** or
**height**, they stay, and the picture is scaled to the screen, with black bars where the shapes differ. **Use the
screen's size** then shows beside the viewport's numbers, and does the same. **Undo** puts back the size and the
viewport together.

Tick **1:1** to send that part of the canvas pixel for pixel, for a projector or an LED wall processor. Set the
Viewport Out's **width** and **height** to the display's first. The viewport then takes that size, each pixel is copied
from one canvas pixel and not resampled, and it stays on those pixels when the canvas or the output changes size.
Opacity still applies on top, as do soft edges and masks with [Fit to a surface](#fit-to-a-surface) on. A part past
the canvas's edge is black with it off, and repeats the last pixels with it on.

1:1 is for a surface that fills its output straight, as every one does with Fit to a surface off. With it on, a
surface turned or flipped, with a mesh or with a corner moved on the output can't be 1:1: the box is greyed, and says
why. Moving a 1:1 viewport keeps it, in whole pixels. Changing its size turns 1:1 off, as the blend helper and the
keystone do.

### Add and remove mesh rows and columns

Put mesh points only where the wall needs them. In the **Output** view, pick the surface first, then:

- **Add:** <kbd>Alt</kbd>+click its mesh, or double-click it. A click on or near an upright line adds a row at that
  height; one near a level line adds a column. The other points stay where they are, and so does the picture: only a
  **Smooth** mesh pulled far out of shape may shift, by a pixel or two. The new point where you clicked is picked,
  ready to drag.
- **Remove:** click a point, press <kbd>R</kbd> for its whole row or <kbd>C</kbd> for its whole column, then
  <kbd>Delete</kbd>. The other points stay where they are. The outer rows and columns can't be removed.

Each is one step of **Undo**. A mesh too dense to show its points takes no clicks: type a smaller **Rows** or **Cols**
first. Typing a count spaces those rows or columns evenly again and keeps the mesh's shape as closely as it can.

Adding or removing a row or column renumbers the ones after it, so check any OSC message that moves a single mesh point.
LumenSynth 0.4.8 and older opens a patch with such a mesh, but spaces its rows and columns evenly, so the picture
between the points is stretched there.

### Pick points with the keyboard

Click the pane's picture first, so that it has the focus.

- <kbd>Tab</kbd> and <kbd>Shift</kbd>+<kbd>Tab</kbd> step through every corner, mesh point and mask point.
- <kbd>Ctrl</kbd> (<kbd>Cmd</kbd> on a Mac) and an arrow key pick the next point that way on the same surface or mask.
- The arrow keys alone move what you picked.

### Move around the picture

In All outputs and in an open output, the view moves as the node graph's does:

- The wheel, or <kbd>Ctrl</kbd>+<kbd>=</kbd> and <kbd>Ctrl</kbd>+<kbd>-</kbd>, zooms up to 8 times.
- Drag with the middle button, or hold <kbd>Alt</kbd> and drag, to pan, even from on a corner. **File > Settings >
  Performing > Change keys…** has the mouse choices: a right drag to pan, a background drag that pans, and a wheel
  that pans.
- A corner or a viewport may go past the edge of the view. The view stays where it is, and scrollbars show there is more.
- **Fit** (<kbd>F</kbd>) brings the whole picture and every handle back into view. Opening a Viewport Out does the same.

### Name, copy and reset a surface

- **Rename:** double-click a surface's name in the list, type, and press <kbd>Enter</kbd>. <kbd>Esc</kbd>, or a click
  elsewhere, keeps the old name. Its OSC address stays as it was.
- **Duplicate:** <kbd>Ctrl</kbd>+<kbd>D</kbd> (<kbd>Cmd</kbd>+<kbd>D</kbd> on a Mac) copies the current surface while
  the Outputs window has the focus.
- **Reset corners**, under **Corners**, puts the current surface back over the whole output, in one step of **Undo**.
  Its mesh, flips and turn stay, and a corner welded to it comes with it.

A locked surface is not renamed or reset, and nothing is duplicated on a locked Viewport Out.

### Hide and lock surfaces

Each row of the surface list has three switches:

| Switch | What it does | Changes the wall |
| --- | --- | --- |
| Eye | Turns the surface off | Yes |
| Handles | Hides its outline and handles in the pane, to reach a corner under them | No |
| Padlock | Stops drags, arrow keys, typed values, <kbd>Delete</kbd> and the eye for that surface | No |

A padlock is saved with the patch. It protects against slips in the pane only: OSC, MIDI, the **keystone**, camera
mapping, the blend helper and a mapping file can still move a locked surface, and Undo can take those moves back.

The window also respects the Viewport Out's own lock, the padlock on its row in the Output list: nothing of its
viewports, surfaces and masks changes by hand until you press it again, or **Unlock** above the surface list. The
**keystone** is the exception: it still moves everything on a locked Viewport Out, so a knocked projector can be put right
without unlocking. **Lock keystone**, in the Keystone section, stops that too: while it is on, nothing in the pane moves
or resets the keystone. OSC and controllers still move it.

Turning any of these locks on or off is a step of **Undo**. After a stray keystone drag on a locked
Viewport Out, one Undo puts it back with the lock still on, and a second takes the lock off. Nothing done before a lock is
taken back while it is on.

### Blend projectors

Where two projectors overlap, a **soft edge** on each makes the light even. The Outputs window's **blend helper** sets
up a row or grid of projectors for you. **Blend check** shows a flat white or gray, so you can judge the overlap with
no picture in the way. The helper's list starts with the Viewport Outs that have **Fit to a surface** on checked, so an
LED wall beside the projectors is left alone; blending one turns it on.

**All outputs** shows how much of the picture two projectors share: the overlap is striped. Drag a viewport or its
edge to change it, or [type where it goes](#place-a-viewport).

To see how the whole blend is shaping up, project a **Test grid** (**Sources** in the add menu). It draws over the
whole canvas, so blended projectors should show one continuous picture, which the Viewport Out's own **Test card** can't
show you.

1. Add a **Test grid**, wire it into every Viewport Out, and turn each Viewport Out's **Test card** off.
2. Drag each Viewport Out's corners until the lines meet where projectors overlap.
3. Fade **lines** to 0, leaving the flat **background** color, and judge the blend. A darker band in the overlap:
   raise the **blend gamma** on those Viewport Outs; a lighter one: lower it.

**squares** sets how many grid squares go down the canvas, and **circles** turns the circles off.
**pattern** switches the whole canvas to something else:

| pattern | what it shows | use it to check |
|---|---|---|
| grid | squares, circles and a border on the background color | geometry, alignment, the blend |
| color bars | white, yellow, cyan, green, magenta, red, blue and black | that the projectors' colors match |
| gray ramp | 0 to 100 % in eleven steps, rising across the top and falling across the bottom | levels and color balance: a waveform monitor shows a stepped X |
| red, green, blue | the whole canvas in one full color | color uniformity and dead pixels |
| checkerboard | two colors (**checker 1** and **checker 2**), a line on every tile's edge and its name | an LED wall's panels: their order, position and edge pixels |

The checkerboard's tiles are **tile width** by **tile height** pixels (176 x 176 to start with), counted from the top
left corner: set them to your LED panel's pixels, and the canvas to the wall's own size. **labels** names them **A1** (a
letter for the column, a number for the row: A1, B1, C1 across the top), **1.1** (the column's number, then the row's)
or not at all. Names are 28 px tall in each tile's bottom left; they shrink where the tiles are too small, and a tile cut
off through its name has none.

These patches are ready to start from: [two projectors](../patches/mapping_two_projector_blend.md),
[three projectors](../patches/mapping_three_projector_blend.md) and
[three through a quad splitter](../patches/mapping_quad_splitter_three_projectors.md).

### Align with a camera

The app can project patterns, watch them with a camera, and work out the mapping. Start a scan from the Outputs window.
Keep the camera still until it finishes.
