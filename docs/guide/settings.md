# Settings and troubleshooting

**File > Settings…** has a tab for each subject. Most settings apply as soon as you save. Ports wait until the app starts again.

| Tab | Sets |
|---|---|
| **Connections** | Ports, the OSC addresses, clock sources, Pulse |
| **Rendering** | Frame rate, quality, thumbnails, and how smoothly Full Screen moves |
| **Performing** | The Blackout's length, keys and mouse |
| **Files and memory** | The Shaders folder, and the memory for past frames |
| **TouchOSC** | The layout's colors, and serving it |
| **Web controller** | The tablet page and its QR code |
| **Now playing page** | The [read-only page of the running clips](performing.md#now-playing-time-remaining-for-the-crew), its port and its QR code |

Settings, Presets and saved patches are in the settings folder:

- Windows: `%APPDATA%\MagicLumenSynth`
- Mac: `~/Library/Application Support/MagicLumenSynth`

## Frame rate

Choose 60, 50, 30 or 25 fps, or **Automatic**, which picks the fastest this computer can hold. When a rate proves too fast, Automatic waits a minute or more before it tries it again. While a Full Screen or a projector shows the picture, it never goes up, only down. For a show, a fixed rate is the steadiest. **Headroom** is the share of
each frame that drawing may use before the status line turns amber.

## Smooth movement on Full Screen

**Keep one frame ready, so that none is skipped** is in **File > Settings > Rendering**, and is on unless you turn it off. The picture can
then reach the display up to one frame later: 33 ms at 30 fps. Turn it off if taps and hard cuts feel late.

For even movement, the display's refresh has to be a multiple of the frame rate. Use 30 or 60 fps on a 60 Hz display, and 25 or 50 fps on a
50 Hz one.

## Ports

These are the ports the app uses, unless you change them.

<!-- generated: ports -->

## OSC addresses

Version 0.4 changed the spelling of some addresses: `centre_x` became `center_x`, for example. If a controller was set up for
0.3 or earlier and its faders no longer follow the app, tick **Use 0.3 and earlier OSC addresses** in the **Connections** tab. The notice
about this at the top of the window, the first time you open 0.4 after an earlier version, has a button that takes you there.
[OSC](api-osc.md#addresses-from-03-and-earlier) lists the changes.

## Updates

The app checks for a new version when it starts, and shows a banner when there is one. On Windows it can install the update
itself. On a Mac it opens the download page. **Help > Check for updates at start** turns the check off.

## Troubleshooting

### Frames are late

The status line's frame rate is red or amber.

1. Turn on **Half size** for the heaviest effects.
2. Lower the canvas in **Edit > Canvas size**.
3. Hide Viewers, or lower their rate in **File > Settings > Rendering**.
4. Set **Quality** lower in the same tab.

To see which frames were late, and why, read the next section.

### Which frames were late, and why

The app writes a line for every frame that took too long. Open the folder with **Help > Show the log folder** and read
`late-frames.log`. Older runs are in `late-frames.log.1` and up.

When you quit the app it adds a summary. Start there, at the end of the file:

```text
== 2026-12-31 23:58:10  3 h 12 min, 345,600 frames, 41 late (0.0119 %), the longest 212.4 ms at 2026-12-31 21:14:03
   causes: Camera In (camera1) 19, garbage collection 9, landing live edits 5, others 8
   when: 2026-12-31 21:14 17, 2026-12-31 22:40 6, others 18
```

Then look up the minutes it names. Each late frame is one line:

```text
2026-12-31 21:14:03  frame 129702: 212.4 of 33.3 ms, CPU 11.0 | cause: Camera In (camera1) 198.2 (usually 0.4) | slowest: … | opening: camera 'USB Video'
```

| Part | What it says |
|---|---|
| `212.4 of 33.3 ms` | The frame took 212.4 ms, and had 33.3 |
| `CPU 11.0` | How much of that the app was at work. Much less than the whole means it was kept waiting |
| `cause` | The step that took the most over what it usually takes: a module by its name, or a part of the app |
| `slowest` | The three longest steps, which may be slow in every frame |
| `meanwhile` | Other work of the app that took computer time from the frame, and how much: its window, the controllers, the last patch's file |
| `threads at` | The frame started late and no such work is known: where the rest of the app was. Send this with a bug report |
| `woke` | Modules that started to run in this frame |
| `made` | New pictures in the graphics card's memory, and shaders compiled |
| `a new graph` | A patch was loaded, or a live edit landed |
| `collection` | Python tidied its memory, which stops the whole app. `full` is the long kind |
| `opening`, `opened` | A camera, NDI or other source that the app was opening |
| `log` | What `lumensynth.log` said during the frame, such as a clip being opened |

Some causes are waits:

- **waiting for the host's lock**: another part of the app was busy with the patch. `held by` says which, and what it
  was doing.
- **waiting to start**: the frame was due, but something else had the computer. `behind` names it when it was the app's own
  work. With no `behind`, and `threads at: nowhere but where they wait for work`, look for another program.

The app's own work goes by these names, in the lines and in the summary:

| Name | What sets it off |
|---|---|
| `building the page's state` | The app's window, several times a second while it is open |
| `listing every value for the controllers` | TouchOSC or the web controller, once a second while one is connected, and after an edit |
| `listing what moved for the controllers` | The same, for the controls that moved |
| `listing the values for OSCQuery` | A program connected over OSCQuery, such as Chataigne |
| `looking whether the controllers' layout changed`, `making the controllers' layout` | An edit to the patch, while a controller is connected |
| `sending the web controllers their layout` | A new layout, or a page that opens |
| `saving the last patch` | A second after any change |
- **showing it on the projectors**: the screen took longer than usual to accept the picture.

In a bad minute only the first ten late frames get lines of their own. One more line counts the rest, and the worst of
them follows it.

### A laptop with two graphics chips

The status line says "GPU: drawing on …" when the app is on the slow one. In Windows, open **Settings > System > Display >
Graphics**, add `MagicLumenSynth.exe`, choose **Options > High performance**, then restart the app.

### The screen is black

- Is the **Blackout** on? The header shows a badge. Press <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>B</kbd>.
- Follow the wires back from the Output. Click each box and look at the **Selected** Viewer to find where the picture stops.
- Is something **bypassed**? Its box is dashed.

### A controller does nothing

- Open **View > OSC monitor** and move it. If nothing appears, check the address, the port and the firewall.
- If a line appears marked **ignored**, it says why.
- Check that **View > MIDI input**, **OSC input** or **DMX input** is on.

### The web controller or OSCQuery isn't served

**File > Settings** says "another program on this computer has that port". The app never shares a port, even with a program
that holds it only for this computer's own address, 127.0.0.1.

1. Give it another port in **File > Settings > Connections > Ports**.
2. Start the app again.
3. Scan the web controller's QR code again, and set the new port in an OSCQuery client such as Chataigne.

### A tablet's link stopped working after an update

Until version 0.3.22 the web controller was on port 9013 and OSCQuery on 9012. ASUS's Armoury Crate holds those two ports on
its computers, so they are now 9110 and 9109. A link saved on a tablet still has the old port.

1. Scan the QR code in **File > Settings > Web controller** again on each tablet.
2. Remove the old icon from the tablet's Home Screen, and add the new page.
3. Set port 9109 in an OSCQuery client that was given 9012 by hand.

Ports you chose yourself in **File > Settings** are kept.

### Another app doesn't see the picture

- Look for the **sender** name in the Output's parameters.
- Spout and Syphon only work between apps on the same computer. Use NDI or OMT across a network.
- On a laptop with two graphics chips, both apps must use the same one for Spout.
- NDI needs the [NDI 6 Runtime](inputs-and-outputs.md#bring-a-picture-in).

### Report a problem

Say what you did and what happened in [an issue on GitHub](https://github.com/scoobiekw/MagicLumenSynth/issues). Attach the files
from **Help > Show the log folder**, and the version from **Help > About MagicLumenSynth**.

## Keyboard shortcuts

These are the keys as they come, on Windows. On a Mac, <kbd>Ctrl</kbd> is <kbd>Cmd</kbd>, except in the
Blackout's and the Full Screens' keys, which keep <kbd>Ctrl</kbd>. Change them in
**File > Settings > Performing > Change keys…**. **Help > Keyboard shortcuts** always shows the ones in use.

<!-- generated: shortcuts -->
