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
starts it where you cued it. **Off air** doesn't apply to an audio file, or with **follow** on.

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
(projection mapping).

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

It starts on Spout or Syphon, so a patch from before Send over sends as it did. One that the **Outputs** pane's guide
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

Add one **Viewport Out** for each projector. The **Outputs** pane's guide takes you through it. By hand: wire the
picture into the Viewport Out, then **View > Projector window** puts it on a screen, and **Identify screens** there
shows each screen's number.

The top of the **Outputs** pane says where you are:

- **The picker** names the Viewport Out you are editing and its screen ("Viewport Out 2, screen 3"). Pick another to switch to
  it; clicking a Viewport Out in the node graph or the Canvas pane switches too.
- **Whether a drag shows**: "On screen 2: changes show on the wall now", or "On no screen". Whatever receives its
  [feed](#where-a-viewport-out-sends) gets your changes even then, so a wall fed by one can still show them. While a
  blackout keeps the picture black, the app's or the Viewport Out's own, the line says that in place of this.
- **What you are looking at** (Output or Input) and which picture is wired in.
- **What will move**, such as "Door, top right corner". The other surfaces are dimmed.

### Turn projectors on and off

At the very top of the **Outputs** pane is the **Output list**: one line for each **Viewport Out** and
**Combine**, whether or not it has a screen yet. With more than three, the list scrolls.

- **The screen menu** lists the screens by the numbers **Identify screens** shows. **In a window** shows a projector
  window as an ordinary window. A chosen screen that isn't connected stays listed and says so. Choosing a screen for a
  projector that is off doesn't turn it on; on one with no screen yet, it opens there.
- **On**: a Viewport Out's covers its projector window and its [feed](#where-a-viewport-out-sends): off closes the
  window, keeping its screen for next time, and stops the feed. A box with a dash in it means only one of the two is
  on (a patch saved with its window closed still sends): press it to turn both on. A Combine's **On** is its window.
- **Blackout**: the Viewport Out's or the Combine's own.

The screen menu and **On** are on the Viewport Out's or Combine's own card in **Parameters** too.

A line also says when its picture is on a screen through a **Full Screen** wired to it. Such a Full Screen is not in
the list: set it in **Parameters**.

<kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>D</kbd> turns every projector off, and the next press turns the same ones back
on, on the same screens. It works on windows only: a Viewport Out's feed goes on. It works with a projector window or a
Full Screen in front too, and a controller can send `/lumensynth/fullscreen/toggle`. Loading a patch forgets which ones it turned off. <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>B</kbd>,
the Blackout of every Output, works with either in front too.

The screen menu, **On**, **Blackout** and the key all work while an Output is on air and editing is locked. In a narrow
pane, the list is hidden while **Surfaces** or **Settings** is unfolded.

### Fit to a surface

**Fit to a surface**, beside the picker at the top of the **Outputs** pane, says whether this Viewport Out's picture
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
2. **Screen**: which screen is the projector. **Identify screens** puts each screen's number on it; **Open on
   screen N** fills that screen with the Viewport Out. On a Mac there are no projector windows: send the picture to the
   projector with other software, over Syphon, and go on.
3. **Aim**: **Show test card**, then move and focus the projector.
4. **Fit**: turns [Fit to a surface](#fit-to-a-surface) on. Drag the four corners until the edges on the wall sit where
   you want them. The test card on the wall follows each corner as you drag it.
5. **Done**: **Finish** turns the test card and outlines off. **Another projector** sets up the next one. With two or
   more, **Show the blend helper** takes you to where overlapping projectors are blended.

The guide makes ordinary edits, so while an Output is on air it asks you to unlock editing before it adds or wires
anything. Close it at any time (**✕**): the patch keeps what you have done, and the guide opens again at the step
the patch has reached.

### Give it the whole window

**View > Outputs**, or **Fill window** on the pane, gives the whole window to it:

- **Top**: the Output list, then the Viewport Out, the view (Input, Output, Both, Camera), Edit, Test card, Blend check,
  Snap, Fit, Undo and Redo. **Both** puts the input above the output, each with its own zoom: press or scroll one to work
  on it.
- **Left**: the screen it is on, the surfaces and the masks.
- **Middle**: the picture, as large as it can be.
- **Right**: the settings of the surface or mask you picked, in sections that fold. Press the empty stage, or
  **Projector**, for the keystone, the blend helper and the mapping file.

The same item or button, or <kbd>Esc</kbd>, goes back. <kbd>Space</kbd> still takes, and Blackout still works.
The menu bar is out of the way: <kbd>Alt</kbd> or <kbd>F10</kbd> shows it. In a small pane the side columns fold
away, and **Surfaces** and **Settings** unfold them.

### Fit by hand

In the **Outputs** pane, with [Fit to a surface](#fit-to-a-surface) on:

1. Press <kbd>T</kbd> for a test card, then move and focus the projector.
2. Turn on **edit** (<kbd>E</kbd>). Outlines and handles appear on the wall, so you can align by looking at it. While
   the mouse is over the pane's Output view, a round pointer on the wall shows where it is, so you can aim before you
   press.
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

The part of the picture a surface shows is its **viewport** on the canvas. The **Canvas** pane, and the Outputs pane
under **Viewport**, show it as **X**, **Y**, **W** and **H** in canvas pixels. Type a number, or drag the region. In
the Canvas pane, its edges land on the canvas's edges and on other viewports' edges, while the Outputs pane's **Snap**
is on; <kbd>Ctrl</kbd> (<kbd>Cmd</kbd> on a Mac) pressed during a drag stops that.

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

### Move around the Outputs pane

The pane's view moves as the node graph's does:

- The wheel, or <kbd>Ctrl</kbd>+<kbd>=</kbd> and <kbd>Ctrl</kbd>+<kbd>-</kbd>, zooms up to 8 times.
- Drag with the middle button, or hold <kbd>Alt</kbd> and drag, to pan, even from on a corner. **File > Settings >
  Performing > Change keys…** has the mouse choices: a right drag to pan, a background drag that pans, and a wheel
  that pans.
- A corner may go past the edge of the view. The view stays where it is, and scrollbars show there is more.
- **Fit** (<kbd>F</kbd>) brings the whole picture and every handle back into view. Opening a Viewport Out does the same.

### Name, copy and reset a surface

- **Rename:** double-click a surface's name in the list, type, and press <kbd>Enter</kbd>. <kbd>Esc</kbd>, or a click
  elsewhere, keeps the old name. Its OSC address stays as it was.
- **Duplicate:** <kbd>Ctrl</kbd>+<kbd>D</kbd> (<kbd>Cmd</kbd>+<kbd>D</kbd> on a Mac) copies the current surface while
  the Outputs pane has the focus.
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
mapping, the blend helper, a mapping file and the Canvas pane can still move a locked surface, and Undo can take those
moves back.

The pane also respects the Viewport Out's own lock, which you set in the Canvas pane: nothing of its surfaces and masks
changes by hand until you press **Unlock** above the surface list (in a small pane, under **Surfaces**). The
**keystone** is the exception: it still moves everything on a locked Viewport Out, so a knocked projector can be put right
without unlocking. **Lock keystone**, in the Keystone section, stops that too: while it is on, nothing in the pane moves
or resets the keystone. OSC and controllers still move it.

Turning any of these locks on or off is a step of the Viewport Out's **Undo**. After a stray keystone drag on a locked
Viewport Out, one Undo puts it back with the lock still on, and a second takes the lock off. Nothing done before a lock is
taken back while it is on.

### Blend projectors

Where two projectors overlap, a **soft edge** on each makes the light even. The Outputs pane's **blend helper** sets
up a row or grid of projectors for you. **Blend check** shows a flat white or gray, so you can judge the overlap with
no picture in the way. The helper's list starts with the Viewport Outs that have **Fit to a surface** on checked, so an
LED wall beside the projectors is left alone; blending one turns it on.

The **Canvas** pane shows one picture with every projector's part drawn over it. Drag a part, or a corner of the one
you picked, to move it, or [type where it goes](#place-a-viewport). The view moves as the Outputs pane's does, with the same mouse choices: the wheel, or
<kbd>Ctrl</kbd>+<kbd>=</kbd> and <kbd>Ctrl</kbd>+<kbd>-</kbd>, zooms, and a middle or <kbd>Alt</kbd> drag pans. A
part may go past the edge of the view, and scrollbars show there is more. **Fit** (<kbd>F</kbd>) brings the picture
and every part back. Zoomed in, the picture gets soft, as it is a small copy of the one playing; the outlines stay
sharp.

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

The app can project patterns, watch them with a camera, and work out the mapping. Start a scan from the Outputs pane.
Keep the camera still until it finishes.
