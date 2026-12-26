# MIDI, OSC, DMX and TouchOSC

Every parameter can be played from outside the app. This page covers hardware and TouchOSC. A tablet can also play the
patch from its browser: see [Web controller](web-controller.md).

## Which address does what

Each parameter has an address made from its instance and its own name, such as
`/lumensynth/mixer/crossfade`. Right-click a parameter and choose **Copy OSC address** to get it.
[The OSC reference](api-osc.md) lists everything you can send.

**View > OSC monitor** shows the messages arriving. Each is marked **applied**, or **ignored** with the reason. Look
there first when a control does nothing.

## MIDI

1. Press **MIDI** beside a parameter or button.
2. Move the knob, or press the key or pad.

That is all: the two are now linked. The app sends the value back, so motor faders, rings and lit pads follow the
screen. The mapping is saved with the patch. Game controllers are learned the same way.

**View > MIDI Learn buttons** hides the buttons when you have finished. The **~** buttons stay.

## DMX

The app listens for Art-Net and sACN. The **DMX** pane shows what each universe receives.

There are three ways to use it:

- **Learn** a channel to a parameter, as with MIDI.
- **Follow** a channel with a [Follower](performing.md#movement-modulators).
- **DMX In** makes a picture from a block of channels. The
  [pixel map patch](../patches/dmx_pixel_map.md) shows how.

## TouchOSC

The app makes a TouchOSC layout from your patch: the Perform view, your Groups' Controls, the routers and Tap.

**The quick way.** Turn on **File > Settings > TouchOSC > Serve to TouchOSC**. In TouchOSC on the tablet, open
**Connections > Editor**, pick **MagicLumenSynth on** your computer, and the layout loads. While it stays connected, a name or
color you change in the app changes on the tablet.

**With a file.** **File > Export TouchOSC layout for this patch** writes one to copy to the tablet.

**Connect the controls.** In TouchOSC's **Connections > OSC**:

| Setting | Value |
|---|---|
| Connection 1 | UDP |
| Host | The computer running the app. **Browse** finds it |
| Send Port | 9010 |
| Receive Port | 9011 |

Press any control once. The app then knows the tablet, and sends every value back to it. Up to 8 devices get feedback.

Double-tap a fader to put it back to its value in the saved patch.

To move, add or remove controls, use the app's [Layout Editor](web-controller.md#the-layout-editor) rather than TouchOSC's own editor.

The [TouchOSC tour patch](../patches/midi_osc_tour.md) explains the Starter rig's own layout.

## A show controller

Use a show controller such as Chataigne for cues, timelines and timecode. It reads the app's parameters by itself, over
OSCQuery. [Shows from Chataigne](../chataigne.md) has example projects.
