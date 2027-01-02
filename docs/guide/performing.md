# Performing

How to choose what is on air, mix it, keep it in time and make it move.

## Choose a picture: the Bus router

A **Bus router** has many inputs and two buses:

- **Program** is on air.
- **Preview** is lined up next.

**Take** swaps them. Press <kbd>1</kbd> to <kbd>9</kbd> to put an input on Preview, then
<kbd>Space</kbd> to Take. <kbd>Shift</kbd> with a number cuts straight to Program.

**Quantize** says when a Take lands: at once (Now), on the next beat, or on the next bar. The button is
armed until then. There is one global Quantize, in the Master clock pane and under **Timing** on the
controller, and each router and mixer follows it until you give it a Quantize of its own in the Parameters
pane; **Global** there goes back to following.

A **Matrix router** sends any input to any output. Click its grid to route. With **use take** on, your
changes wait until you press **Take**, then land together. A **Salvo** is a saved set of routes.

## Mix pictures

- The **Mixer** crossfades two pictures, A and B. Its **mode** says how they combine: alpha, add,
  difference, multiply, screen, overlay and more. Alpha is a plain crossfade: in the middle you see half of each.
  **Auto** makes the crossfade by itself, over a number of beats.
- The **Compositor** stacks many pictures as **layers**. Each has its own opacity and blend mode, and you can
  change their order.
- **Key** and **Luma key** make part of a picture transparent, so another shows through.
- The **Shape mask** fills a logo or a still with another picture.

### Fill a logo with a picture

1. Load the logo in a **Media** module. It needs a transparent background, so use a PNG that has one.
2. Add a **Shape mask**. Wire the logo into **Shape** and the picture to fill it with into **Fill**.
3. Set **fills** to suit the logo:

    - **light parts** fills its white and gray and leaves the dark parts alone. If some of the dark fills too,
      raise **threshold**.
    - **whole shape** fills all of it. Use this for a logo in one color, or a solid black shape.
    - **dark parts** fills only the dark.

**shading** is how much of the logo's own gray and white still shows in the light parts: at 0 they fill alike.
Set **rest** to **clear** to see through the parts that aren't filled.

### Crop a layer

**Geometry** moves a picture, and crops it. To crop one layer of a Compositor:

1. Add a **Geometry** onto the wire into the layer: right-click the wire and type *crop*.
2. Under **Crop**, set **crop left**, **crop right**, **crop top** or **crop bottom**. Each is the share cut from
   that side, so 0.25 cuts a quarter off.

What is left stays where it was, and the layers below show where the rest was (**edge zoom** is the exception,
below). The crop cuts the picture as it comes in, so the same Geometry's position, scale, turn, flips, mirror
and tiles take the cut with them: **crop left** is the picture's own left, even when **flip h** shows it on the
right. An edge can be moved slowly or with an LFO without stepping. Left and right that add up to 1 leave
nothing, and so do top and bottom.

**edge** says what shows past the new edges:

| edge | Past the cut |
|---|---|
| **black** | Nothing: it is clear, so a layer below shows |
| **clamp** | The outermost row or column that is left, drawn out |
| **repeat** | Copies of what is left |
| **mirror** | Reflections of what is left |
| **zoom** | No cut shows: what is left fills the frame |

**Edge zoom** works to the crop's own edges, so a small logo in a large picture fills the frame once you crop to
it. At **position** 0 the middle of what is left is in the middle of the frame, enlarged until it fills it. It
keeps its shape, so where you kept a bigger share of the width than of the height, the ends of the width are
outside the frame, and the other way round. **position** pans from there. Position, turn and scale zoom in only
as far as they need to keep the frame inside the crop, so nothing from past the cut ever shows. So turning
**scale** up does nothing until it passes the size that already fills the frame, which for a small crop can be
large. With **tiles** above 1, or **mirror** on **quad flipped** or **kaleidoscope**, what is left is enlarged
to fill the frame first, and position and turn work on that, so the pan stays nearer its middle.

**With a Shape mask**, where you crop decides what the crop takes:

- To trim the shape, so that its fill and its drop shadow follow the cut, crop before the mask: on the wire out
  of the Media, ahead of any Luma key.
- To cut the finished picture, shadow and all, crop after the **Drop shadow**.

To play a side from a controller, right-click it and put it on its Group or in the Perform view.

## Strobe

A **Strobe** cuts its picture to black in time with the master clock. **Flashing light can trigger seizures in
people with photosensitive epilepsy**, so a new Strobe does nothing until you switch on its **on** setting.

- **speed** is how many beats one flash and its dark take: 1 flashes on every beat, 0.125 eight times a beat.
- **pulse width** is how much of that is lit: 0 is always black, 1 never dark.
- **mix** is how deep the dark is: at 0.5 the picture dims by half and doesn't go black.

Set the speed while the Strobe is off. Dragging it while it runs can flicker as fast as the frames, off the beat,
until you let go.

## Go to black

<kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>B</kbd> is the **Blackout**. It fades every Output to black, and back.
**File > Settings > Performing** sets how many beats it takes; 0 is a cut. Viewers stay live, so you can set
up the next picture.

## The Perform view

Right-click a parameter and choose **Show in Perform view**. The Perform pane shows the ones you picked, large, in
your order. The [TouchOSC layout](controllers.md#touchosc) and the [web controller](web-controller.md) are built
from the same choice.

## Keep time: the master clock

The app follows the best tempo source it can find, in the order you set with **Order…**:

| Source | Comes from |
|---|---|
| **Link** | Ableton Link, shared with the other Link apps on the network |
| **Pulse** | Hybrid Labs Pulse, over OSC |
| **Resolume** | Resolume's tempo, over OSC |
| **rtpMIDI**, **USB MIDI** | MIDI clock |
| **Tap** | You, with <kbd>T</kbd> or the Tap button. Always last |

**÷2** and **×2** halve and double the tempo. **Resync** makes the nearest beat the start of a bar.

On the controller these are behind **Timing**, left of the crossfader, with the global Quantize, the beats
in a bar, and buttons that move the tempo by 1 BPM.

## Play clips in order: the cue list

A cue list plays Media one after another: an intro that runs straight into a loop, say, or a clip for each press of **Go**. A patch can have several, and each can be launched by itself.

1. Add a **Media** for each clip and wire each to an input of one **Bus router**, its **Program** to your Output.
2. Open **View > Cues** and press **Add cue** for each clip. Pick what happens at its end: **Next cue** starts the next one by itself, **Loop** goes round until Go, **Hold last frame** waits for Go.
3. Press **Go**. The cue starts from its beginning, on Program at once.

**Which Bus router a cue plays on.** A cue cuts one Bus router and no other. If its Media is wired to only one, through effects or not, there is nothing to set up. If it can reach several, such as Side A and Side B, pick one in the cue's row; the pick is saved with the cue. Until you do, the row says so: the clip plays, but nothing is cut. Through a **Matrix router**, the cue cuts to the input whose Matrix output carries the clip at that moment, and never changes the Matrix. If no output sends the clip to its Bus router, the row says that, and nothing is cut.

The next cue waits at its first frame, so the change comes with no gap. **Back** starts the cue before, **▶** any cue, and **Reset** makes the next Go start the first (what is on screen stays). If you cut Program to something else by hand, the list waits rather than take it back. If the next clip can't open, the one before holds its last frame, and the pane says why.

**Several lists.** The list on top is the **Master list**, with the large **Go**. **Add list** makes another below it, for a part of the show that you call when you need it, such as a logo's intro and its loop. Name it, and add its cues as you did the Master list's.

- **Launch** starts a list at its first cue. Its own **Go**, **Back** and **Reset** work that list alone and never leave it: at its last cue, Go does nothing.
- Lists run side by side. With one on Side A and one on Side B, an intro still runs into its loop while you change the clips on the other side.
- Launching another list, or any cue in it, leaves the Master list where it was, so your next Go carries on with the show. Starting one of the Master list's own cues moves it there.
- Each list shows the cue that is running, the time it has left and the next cue. The arrow beside a list's name folds it down to its buttons.
- **↑** and **↓** reorder the lists below the Master list. Only **Make master** puts another list on top, and each list keeps its place when you do. **×** removes a list and its cues. Undo brings either back.

The lists set each Media's **loop** and **off air** themselves. They are saved in the patch; which cue is running isn't, so a patch opens with none running. You can edit them while an Output is on a display.

**From MIDI and OSC.** The Master list's Go and Back, and any cue, can be learned to a MIDI button of its own, which stays with its cue when you move it. Over OSC, `/lumensynth/cues/go`, `/back`, `/reset` and `/goto <n>` (the nth cue) work the Master list, and `/start <id>` starts any cue. Each list has addresses by its id, which a rename or a move doesn't change: `/lumensynth/cues/list/<id>/launch`, `/go`, `/back` and `/reset`. Hold the pointer over a list's name to see its own.

**From the Bus router's buttons.** Cutting the Bus router's **Program** to an input that a cue of the Master list plays starts that cue, and the list runs on from there. So the button of a Group such as Logo, in the app or on the web controller, launches its intro, and the loop follows. Pressing the button that is already lit starts its cue if none on that input is running, and leaves a running one alone. With the Bus router's **Restart Same** on, a **Take** with that input on both Program and Preview starts the running cue again. If several cues play the same input, it starts the first.

**Go and Back on the web controller.** No layout has them until you add them. Open **Window > Layout editor**, go to the page you want them on and press **Library**. Under **The show**, open **Cue list** and click **Go** or **Back**, then drag it into place. Do this before the show: you can't edit while an Output is on a display ([The Layout Editor](web-controller.md#the-layout-editor)). There is no page that shows the lists yet.

## Now playing: time remaining for the crew

**View > Now playing** shows a pane of the clips that are running: the name of each, where it shows, its total run time, and,
largest, the time remaining at the speed it plays at now. Each clip is a **Media** box. It is listed under
the name you gave the box, or its file's name if you gave it none.

- Clips on air come first. A clip that keeps playing off air is marked **Off air**. One that is waiting off air isn't listed.
- A clip that **Loops** counts to the end of the loop, and a **Ping-pong** to where it turns.
- The last 30 seconds have a thick frame and the words **LAST 30**. The last 10 turn the whole line white. A loop
  shorter than 30 or 10 seconds never gets that mark.

To let others in the production read it on their own phones or computers:

1. Turn on **Serve** in **File > Settings > Now playing page** (**Share…** in the pane opens it).
2. Have them scan the QR code, on the same network as this computer.

They can only read it. The link has a code of its own, which can't open or play the web controller. **New code** stops the
links given out so far. The page is on port 9111 unless you change it there. If it loses the connection it says so, and after
15 seconds shows no times rather than wrong ones. A phone's screen may sleep: set its auto-lock to stay on.

### A countdown for someone on stage

With a **Countdown** in the patch, **File > Settings > Now playing page** also shows a QR code that opens its **Stage timer**
straight away, and the page itself has a link to it: the time left, filling the screen, over the
time of day. It turns amber for the last 30 seconds and red for the last 10, then shows the Countdown's message. Turn the
device on its side for the largest digits. If the network drops it says so and counts on by itself. On a tablet or phone it
opens with how to keep the screen from going dark (on an iPad, **Settings > Display & Brightness > Auto-Lock > Never**), beside
or below the time, until you press **OK**.

## Movement: Modulators

Press **~** beside a parameter to make it move by itself.

- An **LFO** swings it in a shape: sine, bounce, loop, square, random and others. It can follow the clock (for
  example 1/4, or 2 bars) or run free in Hz. **Once** makes one pass each time you press Start.
- A **Follower** follows a **Measurement**: the level of the sound, a DMX channel, or where a Tracker sees your
  hand. **Gain**, **attack** and **release** shape it.

**Depth** is how far it moves, as a share of the parameter's range.

A **rate** such as Spin is a speed. Changing it never makes the picture jump.

### Move to sound

Choose the device in the **Audio** pane. Then set a Follower's source to `audio/low`, `audio/mid`, `audio/high` or
`audio/level`. The **Audio In** module listens to a device of its own, and can draw the sound as a picture. The
[Audio In patch](../patches/audio_in.md) shows both. Each hears a stereo device's left channel: a sound only on
the right moves nothing.

## What runs, and what doesn't

Only what reaches an Output or a visible Viewer is drawn. Everything else is idle and costs almost nothing, so a
patch can hold many more looks than the computer could draw at once.

A box's outline shows its state: red is **on air**, green is previewed.

## Before a show

1. Set the frame rate in **File > Settings > Rendering**, and watch the status line through your heaviest looks.
2. Hide the Viewers you don't need. Each one costs a little.
3. On a laptop with two graphics chips, check that the app uses the fast one
   ([how](settings.md#a-laptop-with-two-graphics-chips)).
4. Turn off **View > MIDI input**, **OSC input** or **DMX input** for anything you aren't using.
5. Save the patch, and save a copy as a file on a USB stick.

After a show or a rehearsal, `late-frames.log` says [which frames were late, and why](settings.md#which-frames-were-late-and-why).
