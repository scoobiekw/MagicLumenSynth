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

### If the picture is late: lag compensation

The picture you see is late: the Output, the network or Spout, the mixer and the projector each add a little. Set
**Lag compensation** in the Master clock pane to that many milliseconds, and the clock runs that far ahead of its
source, so a Strobe's flash or a Take on the beat is seen on the beat. The pane says how early it is running. A minus
holds the picture back, for when you see it before you hear it. It belongs to this computer and its venue, so opening
another patch keeps it.

- Everything on the beat moves: Strobe, Modulators, rates in beats, Quantize, Autos and the Blackout.
- **Tap**, **Resync** and the bar and beat counter stay with the music, so tap along to what you hear.
- Live cameras, movement that follows sound, and faders can't be helped.

A sender that already compensates needs its **Compensate** switched off, in **File > Settings > Clock sources**
(**Order…**): Pulse with its own Latency Compensation set, for one. Over Link, LumenSynth can't tell which app leads or
whether it compensates, so set Link's switch by hand.

Find the number over **Link**: its beats are LumenSynth's beats (so are **Tap**'s, until another source has led). From
**Pulse** over OSC, from MIDI clock and from Resolume, LumenSynth takes the tempo, but its whole beats may fall
between the music's, so a flash needn't meet the kick whatever the amount.

The most exact way is a **Timing card** (under **Sources**), which shows the delay as a place on a ruler. Put one on
air. A tall needle crosses the ruler once a beat, over 0 (the triangle) as the beat falls, with a tick every 50 ms and
a long one every 100, worked out from the tempo. The lit box above is the beat of the bar the needle is measuring from.

1. Follow Pulse over **Link**, with Pulse's own Latency Compensation at 0 and Link's **Compensate** on.
2. Film the wall and Pulse's window in one shot with a phone in slow motion. On the frame where Pulse's window flashes,
   read the needle. It shows the amount set minus the picture's delay, so at -120 add 120 ms, and at +40 take 40 off.
3. Change the amount and film again: the needle reads 0 when you have it.

Or film with sound and read the frame of a kick. Sound takes about 3 ms a metre, so film from where the audience
stands: the reading allows for it, and the picture meets the kick there.

The needle moves a frame at a time, so read a few beats and take the middle one. Trust the video over your eyes: a
moving bar seen at a flash looks further along than it was. If the lit box isn't the beat that just fell, the picture
is more than half a beat out, which the needle alone can't tell.

Without a camera, put a Strobe on every beat (**speed** 1, **pulse width** 0.1), play music with a clear kick, stand
where the audience stands and raise the amount until flash and kick are together. If you know the Latency
Compensation that Pulse needs on this rig, it is the same number here without its minus: set it in one of the two,
not both.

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
