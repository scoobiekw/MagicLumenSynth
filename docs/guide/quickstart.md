# QuickStart

From download to a moving picture on a second screen.

## 1. Install it

**Windows.** Download
[MagicLumenSynth.exe](https://github.com/scoobiekw/MagicLumenSynth/releases/latest/download/MagicLumenSynth.exe)
and double-click it. There is nothing to install. It isn't code-signed yet, so Windows SmartScreen may
warn you the first time: choose **More info**, then **Run anyway**.

**Mac.** You need macOS 14 or later. Download the zip for
[Apple Silicon](https://github.com/scoobiekw/MagicLumenSynth/releases/latest/download/MagicLumenSynth-mac-arm64.zip)
or [Intel](https://github.com/scoobiekw/MagicLumenSynth/releases/latest/download/MagicLumenSynth-mac-x86_64.zip).
macOS blocks the app the first time you open it. [Installing on a Mac](../install-mac.md) shows how to
allow it.

**Linux.** There is no download yet. [Running on Linux](../install-linux.md) shows how to run it from its
source code.

## 2. Look around

The app opens the **Starter rig**: four small light effects, ready to mix.

![The app's window: four Viewers along the top, then the node graph, the parameters, the master clock and the Group library](images/app-starter-rig.webp)

- **Viewers**, along the top, show pictures from the patch.
- The **Node graph** is the patch itself: boxes, and wires between them.
- **Parameters** shows the settings of the box you click. Click an empty part of the graph to see the list of all boxes.
- The **Master clock** keeps the tempo.
- The **Group library** holds ready-made effects.

## 3. Play it

1. Press <kbd>Space</kbd>. This is a **Take**: Router A swaps the picture that is on air for the one
   waiting. It lands on the next beat.
2. Click the Mixer in the node graph. In **Parameters**, move its **crossfade** from A to B.
3. Press <kbd>T</kbd> in time with some music, a few times. The master clock follows you.

## 4. Open something bigger

Choose **File > Open patch**, and under **Pictures and effects** pick **Soap film: a draining, swirling
thin film**.

![The Soap film patch: the film in color, its path difference in gray, and the three boxes that make it](images/app-soap-film.webp)

Click the **Thin film** box. In **Parameters**, move **drain**, **swirl** and **stir x**. Each parameter has a tip: hold the pointer
over its name. [The patch's guide](../patches/soap_film.md) explains what you are seeing.

The bundled patches open unsaved, so you can change anything and still get the original back.

## 5. Send the picture out

**To a projector or second screen:**

1. Right-click the node graph's background and add **Outputs > Full Screen**.
2. Drag a wire from the last box's picture output to the Full Screen's input.
3. In its parameters, pick the **display**. The picture covers that screen at once.

<kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>D</kbd> switches every Full Screen off, and on again.

**To Resolume, OBS or other visual software:** the patch already has a **Video Out**. It sends over
Spout on Windows and Syphon on a Mac. In the other app, look for the name in the Video Out's **sender**
parameter.

## 6. Save it

**File > Save as…** asks for a name, in your Patches folder. A patch kept there is listed under
**File > Open patch**. After that, **File > Save** (<kbd>Ctrl</kbd>+<kbd>S</kbd>) writes to the same patch without
asking. The app also remembers where you left off: the next time you start it, the same patch opens.

## Next

- [The app and its patches](user-guide.md) explains modules, wires, Groups and Presets.
- [Performing](performing.md) covers Takes, crossfades, the clock and movement.
- [Web controller](web-controller.md) turns a tablet into the controls.
