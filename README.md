# Magic Moire Studio

**Magic Moire Studio** layers two line patterns, spins them against each other and lets you
watch the moiré that appears. Each layer has its own colour, and the layers can be combined
with Alpha, Add, Difference or Difference inverted blending. You can then:

- **Render a MOV** that loops seamlessly (the loop length is worked out from the two spin rates),
  render a **PNG sequence**, or save a single **PNG frame**.
- **Send it live** to VJ and media-server software: **Spout** on Windows, **Syphon** on macOS.
- **Control it over OSC** from TouchOSC, Lemur, Max, TouchDesigner, a lighting desk, and so on.

The app runs a small local server and shows its controls in your web browser.

---

## Contents

1. [Download and install](#download-and-install)
2. [Quick start](#quick-start)
3. [The screen](#the-screen)
4. [Patterns](#patterns)
5. [Seamless loops](#seamless-loops)
6. [Rendering and PNG export](#rendering-and-png-export)
7. [Live output: Spout and Syphon](#live-output-spout-and-syphon)
8. [Resolume plugin](#resolume-plugin)
9. [OSC reference](#osc-reference)
10. [Updates](#updates)
11. [Troubleshooting](#troubleshooting)
12. [Building from source](#building-from-source)
13. [Licences](#licences)

---

## Download and install

Download from the [latest release](https://github.com/scoobiekw/MagicMoireStudio/releases/latest).

| File | Use it when |
|---|---|
| `MagicMoireStudio_with_ffmpeg.exe` | **Windows, recommended.** Self-contained, so nothing else is needed. |
| `MagicMoireStudio.exe` | Windows, smaller download. MOV rendering needs [ffmpeg](https://ffmpeg.org/download.html) installed (on your PATH, or `ffmpeg.exe` next to the app). |
| `MagicMoireStudio-mac-arm64.zip` | **Mac with Apple Silicon** (M1 and later). Unzip and move the app to Applications. |
| `MagicMoireStudio-mac-x86_64.zip` | **Intel Mac.** Unzip and move the app to Applications. |

The Mac apps aren't signed: the first time, right-click the app and choose **Open**, then **Open**
again. MOV rendering on a Mac needs ffmpeg (`brew install ffmpeg`). You can also build the app
yourself with `build_mac.sh` (see [Building from source](#building-from-source)).

There's no installer. On Windows, put the exe wherever you like and double-click it.

- **Windows SmartScreen** may warn that the app is unrecognised, because it isn't code-signed.
  Choose **More info → Run anyway**.
- **Windows Firewall** may ask about network access the first time. Allow it on
  **private networks** if you want to control the app from another device (over OSC, or from a phone or iPad).

---

## Quick start

1. Double-click the exe (on a Mac, the app). The studio opens in its own window.
2. Choose a **pattern** for Layer A and Layer B, then set different **spin** speeds.
   The moiré appears in the preview straight away.
3. To use it live in Resolume or similar, choose **Output → Send to Spout** (Windows) or
   **Output → Send to Syphon** (Mac). Then pick **Magic Moire Studio** as a source in your software.
4. To make a clip, choose **File → Render MOV…** and click **Render MOV**. Files are saved to `Pictures/DiffPatterns/Renders` unless you choose another folder under **Edit → Preferences…**.
5. To quit, close the window, or choose **File → Quit** (Ctrl+Q).

---

## The screen

The screen holds what you play live: **Layer A** on the left, the **Preview**, **Blend** and
**Presets** in the middle, and **Layer B** on the right. In a narrower window they share two
columns, or stack in one. Click a pane's title to fold it away, and drag it by its grip (⋮⋮) to
any place in any column, with a mouse or a finger. Drag the gap between two columns to change
their widths (double-click it to even them out). The page remembers which panes are folded, where
they are and how wide the columns are, separately for each number of columns.

Everything else is in the menus at the top. They work the same in the app window, a browser and
on a phone or iPad; on a Mac, Ctrl is ⌘.

| Menu | What's in it |
|---|---|
| **File** | **New look** (the default layers), recall, save and delete looks, import and export presets, **Render MOV…** (Ctrl+R), **Save PNG frame** (Ctrl+Shift+S), cancel a render, open the renders folder, **Quit** (Ctrl+Q). While a render runs, its progress shows next to **File**. |
| **Edit** | Copy layer A to B (or B to A), **Swap layers**, reset either layer, and **Preferences…** (Ctrl+,): OSC control, the renders folder, the app window, network control (a phone or iPad as a remote) and where updates come from. |
| **View** | Tick or untick each pane to open or fold it, **Reset layout**, **Open viewer**, **Open in browser**, **OSC monitor** (recent messages and every address), **Full screen** (F11). |
| **Playback** | **Play / Pause** (Space), **Go to start** (Home), seamless loop or fixed length. |
| **Output** | Size, swap width and height, frame rate and codec, **Send to Spout/Syphon** (Ctrl+L), flip vertically, recall and save output presets, and **Output settings…** for all of them at once. |
| **Help** | **User guide** (F1), OSC addresses, **Check for updates…**, release notes, **About**. |

Menus open with a click, or from the keyboard with Alt and the menu's first letter (or F10), then
the arrow keys and Enter. Space and Home are left to a text box or slider that's being edited.
On another device, the commands that change the computer itself (Quit, folders, updates) are greyed out.

The studio runs in its own window, with one taskbar (or Dock) entry and no terminal. Closing the
window quits the app. To use your web browser instead, tick **Open in the web browser instead of
the app's own window** under **Edit → Preferences… → App window** (from the next start), or start the app with
`--browser`. **View → Open in browser** opens a browser tab as well, while the window stays open.

### Layer A and Layer B

| Control | What it does |
|---|---|
| **Pattern** | One of 17 patterns (see [Patterns](#patterns)). |
| **Colour** | The colour of the layer's lines (default black): click the swatch to pick one, drag the slider beside it for opacity, or type a hex code (`#rrggbb`, or `#rrggbbaa` with opacity). Half opacity draws the lines half see-through, in every blend mode. |
| **Zoom** | Scales the whole pattern about its centre (0.1–10, 1 = as drawn). Unlike Spacing it scales everything, so a zone plate, log spiral or hyperbolic pattern zooms as a picture would. |
| **Spacing** | Distance between lines, in pixels at the output size. |
| **Line weight** | How much of each spacing is black (0.05 thin – 0.95 thick). |
| **Count** | Rays, spiral arms or spokes. Only shown for patterns that use it. |
| **Spin** | Rotation speed in degrees per second. Positive turns clockwise. |
| **Spiral curl** | Spirals only: which way the arms bend. **Follow spin** (the default) trails them behind the turn, as LiquidTurntable's spiral does: the frame's edge lags half a turn behind the centre (or the spiral's own winding, if that's less). When the spin reverses, the spiral has weight. Over 5 seconds, on a smooth S-curve, it slows, stops as its arms straighten, and comes back the other way as they sweep round to trail on the other side. Nothing turns faster than the spin. A stopped spiral keeps its last curl. **Clockwise** and **Counterclockwise** fix the curl as if the spiral were turning that way, with the pattern's full winding set by its spacing. Renders draw the settled curl and spin. |
| **Start angle** | The layer's rotation at time 0. |
| **Offset X / Y** | Moves the layer's centre, as far as the edge of the canvas (X up to half the width, Y up to half the height). Two offset centres make the classic two-centre moiré. |
| **Show layer B** | Layer B only. Untick it to hide Layer B and work with one pattern. Its controls fold away, and the preview, renders, PNGs and live output use Layer A alone. The loop length then comes from Layer A only. Your Layer B settings are kept for when you tick it again. |

Every slider has a **↺** button, and double-clicking the slider does the same thing:
both reset it to its default. The colour has a **↺** button too. The ↺ turns blue whenever that value differs from its default.

### Preview and transport

The preview shows exactly what will be rendered, scaled down.

- **Pause / Play** stops and starts the animation, and the live output with it.
- The **scrub bar** jumps to any point in the loop.

### Blend, and Outputs

| Control | What it does |
|---|---|
| **Blend** | How Layer B is drawn over Layer A. See [Blend modes](#blend-modes) below. |
| **Background** | Any colour, with opacity, picked like a layer colour. **Transparent**, **White** and **Black** set those in one click. Fully opaque gives a solid background; anything less keeps an alpha channel in renders, PNGs and live output. |
| **Codec** | **HAP / HAP Alpha**, which plays on the GPU in Resolume, **ProRes 4444**, or **PNG sequence** (numbered frames in a folder of their own). |
| **Width / Height / FPS** | Output resolution in px (64–8192 each side) and frame rate. Used for renders, PNG frames and live output. **Quick size** picks 1080×1080, 1920×1080, 3840×2160 or 2160×2160; **⇄ Swap** flips portrait and landscape. The preview shows the true shape, letterboxed. HAP needs both sides to be multiples of 4 and ProRes multiples of 2, so renders round down and the page says so. |
| **Duration** | **Seamless loop** (worked out for you) or **Fixed length** in seconds. |
| **Max loop** | Refuses to render loops longer than this, as a guard against accidental hour-long renders. |

### Blend modes

Layer B is drawn on top of Layer A. Where only one layer has a line you see that layer's
colour; the blend mode decides the colour where **both** layers have a line.

| Mode | Where the lines cross |
|---|---|
| **Alpha (normal)** | Layer B's colour covers Layer A. |
| **Add** | The two colours are added together and get brighter (red + cyan = white). |
| **Difference** | The difference between the two colours. Identical colours give black. |
| **Difference inverted** | White minus the difference. Identical colours give white. |
| **Mask: XOR** | Crossings are cut out, so they become background. Lines elsewhere keep their colour. |
| **Mask: intersect** | Only the crossings are kept, in Layer B's colour. |

With both layers black (the default), Alpha looks like the classic overlaid moiré. For
coloured moiré, try two contrasting colours with **Difference** on a **Black** background.

The preview, live output, renders and PNGs all use the same blending maths, so they match.

The info box underneath shows how often each layer repeats and the resulting loop length.

### Presets

The **Presets** pane saves named settings and brings them back.
There are two kinds, kept apart so you can mix them:

- **Look presets** hold both layers (pattern, colour, spacing, spin and so on), **Show layer B**,
  the blend mode and the background.
- **Output presets** hold the width, height, FPS, codec and duration settings. Presets saved by older versions (with one square size) recall as size × size.

To save, type a name and click **Save look** or **Save output**. Saving under an existing name
asks before replacing it. Click a preset in the list to put its name in the box.

**Recalling a look:** pick it in the list, then click where it should go:

| Button | Effect |
|---|---|
| **Both** | Both layers, Show layer B, blend mode and background. Double-clicking a look does the same. |
| **A** / **B** | Only that layer changes. Everything else stays as it is. |

With **A** or **B**, *using the preset's* picks which layer of the preset to copy: the
**same layer**, or **Layer A** / **Layer B**. So you can put a preset's Layer A into Layer B.
Recalling into B also switches **Show layer B** on.

**Recalling output settings:** pick a preset and click **Recall output settings**, or double-click it.

**Export presets…** downloads every preset as one `.json` file. **Import presets…** adds the
presets from such a file; when a name already exists, the imported one is renamed, e.g.
*Red spiral (2)*. Nothing is overwritten.

Presets are stored in `presets.json`, next to the settings file (see [Troubleshooting](#troubleshooting)).

### Viewer

**View → Open viewer** opens the picture alone in your browser, filling its window (letterboxed to
the output's shape) and drawn at the screen's resolution. Put it on a projector, a second screen or
a tablet, and double-click (or double-tap) it for fullscreen. It follows every change made on the
page, over OSC or from another device. Its address is the page's with `/view` added, such as
`http://127.0.0.1:8765/view`. With a transparent background it shows the preview's checkerboard,
so choose **White** or **Black** for a clean picture.

### Control from a phone or iPad

The app keeps running on the computer, and a phone or tablet on the same network can open the
same page to control it by touch.

1. On the computer, open **Edit → Preferences…** and tick **Allow control from other devices on this network**.
   It shows the address to open, such as `http://192.168.1.10:8765/`.
2. On the phone or iPad, open that address in the browser.

Changes from either side show on both, and in the live output, at once.

- It's off until you turn it on. While it's off, other devices are refused.
- Anyone on the network can then control the app, so use it on a network you trust.
- Some things stay on the computer, so another device can't do them: settings (OSC, the renders
  folder, the update source), choosing or opening folders, updates, and **Quit**.
- If the device can't connect, allow Magic Moire Studio through the firewall on **private networks**.

---

## Patterns

Each pattern looks the same again after rotating by a certain angle, its **symmetry**.
That angle is what makes seamless loops possible.

| Pattern | Repeats every | Notes |
|---|---|---|
| Parallel lines | 180° | |
| Wavy lines | 180° | |
| Concentric circles | any angle | Spinning has no visible effect |
| Zone plate | any angle | Rings get closer together towards the edge |
| Radial lines | 360° ÷ count | Default 36 rays |
| Spiral | 360° ÷ count | Count = number of arms |
| Log spiral | 360° ÷ count | Spacing sets how tightly it winds |
| Polar grid | 360° ÷ count | Rings plus spokes |
| Square grid | 90° | |
| Triangle grid | 60° | |
| Checkerboard | 90° | Line weight is ignored |
| Dot grid (square) | 90° | Line weight sets the dot size |
| Dot grid (hex) | 60° | Line weight sets the dot size |
| Concentric squares | 90° | |
| Concentric diamonds | 90° | |
| Concentric hexagons | 60° | |
| Hyperbolic (x·y) | 90° | |

---

## Seamless loops

A layer looks the same again after `symmetry ÷ |spin|` seconds. The clip loops when
**both** layers line up at the same moment, which is the smallest time that is a whole
multiple of both.

> **Example:** radial lines (36 rays, 10° symmetry) at 4°/s repeat every 2.5 s.
> A square grid (90°) at −6°/s repeats every 15 s. **Loop = 15 s.**

The last frame of a render leads directly into the first, with no jump.

Spin rates that are close but not simple ratios can give very long loops. Parallel lines
at 3°/s against a grid at −5°/s need 180 s. Round the speeds (4 and −6 rather than 3.9
and −6.1) to keep loops short. **Max loop** stops a render before it starts if the loop
is too long.

---

## Rendering and PNG export

### Render a clip

Click **Render MOV** (it reads **Render PNG frames** when the codec is PNG sequence).
The progress bar shows frames done and an estimated time left. **Cancel** stops the
render and deletes the unfinished file or folder.

- Files go to the **Renders folder** (`Pictures/DiffPatterns/Renders` unless you type another
  path or pick one with **Choose…**; clear the box to go back), named after the pattern(s) and the
  date and time. They never overwrite an earlier file.
- **PNG sequence** writes `frame_00001.png`, `frame_00002.png`… into a new folder. Frames
  have transparency, or a solid background if you chose a fully opaque one. A seamless loop
  plays straight through from the last frame back to the first.
- **HAP Alpha** is the best choice for Resolume. **ProRes 4444** works in editing software.
- Renders run on the CPU at roughly 0.15 s per frame at 1080 px and about 0.6 s at 2160 px.
  A 15-second loop at 30 fps and 2160 px takes about 4–5 minutes.
- **Open renders folder** opens the folder in Explorer or Finder.

### Save a single PNG

**Save PNG frame** saves exactly what the preview shows at that moment, at the full output
size, with transparency unless the background is fully opaque. Pause first and use the scrub bar to pick
the moment. The file name includes the time, e.g. `moire_spiral_square_grid_…_t3.25s.png`.

For a set of still, non-animated patterns, `make_moire.py` generates 20 patterns as
PNGs in one go: `python make_moire.py 2160 out_folder 10` (the last number sets how
coarse the lines are).

---

## Live output: Spout and Syphon

Choose **Output → Send to Spout** (Windows) or **Output → Send to Syphon** (macOS), or press Ctrl+L. The output is drawn on the
GPU and runs at 60 fps at 2160×2160 on a typical graphics card.

- It uses the **colours, width and height, FPS, blend and background** you've set (rounded down to multiples of 4).
- It follows **Play, Pause and the scrub bar**, and every slider and OSC change.
- **Sender name** is the name receivers see (default "Magic Moire Studio").
- **Flip vertically**: the picture arrives the right way up in Resolume and other Spout receivers;
  tick this if one shows it upside down.
- The output keeps running if you close the browser tab, until you untick it or quit the app.

| Software | Where to find it |
|---|---|
| Resolume Arena / Avenue | Sources → Spout (Windows) or Syphon (Mac) → *Magic Moire Studio* |
| TouchDesigner | Syphon Spout In TOP |
| OBS | Spout2 plugin / Syphon Client source |
| MadMapper, Millumin, VDMX | Syphon (Mac) / Spout (Windows) input |

Changing a pattern, its spacing or its offset takes a moment while the new pattern is drawn.
Spin, angle, colour, blend and background changes are instant.

---

## Resolume plugin

**Moire Pattern** is one pattern layer as a Resolume effect plugin (FFGL), with no app running.
It draws over the clip it's on with the app's blend modes, and effects stack: put two on a black
clip, the second on Difference, for the app's two-layer moiré. Same 17
patterns, spacing, line weight, count, spin, angle, offsets, zoom, spiral curl and colour, drawn on the GPU at the
composition's size. Download `MoirePattern.dll` (Windows) or `MoirePattern-FFGL-osx-universal.zip`
(macOS) from the release.

**Moire Synth** puts two patterns (carriers A and B) in one clip and interferes them before
they're drawn, so it can show the moiré on its own, let one pattern shift or bend the other,
and colour by the interference. Spin, drift and colour drift glide between speeds and can
follow Resolume's tempo; pattern changes morph and every live change is seamless. Download `MoireSynth.dll` (Windows) or `MoireSynth-FFGL-osx-universal.zip`
(macOS).

Install steps, parameters, OSC addresses and build instructions: [resolume/README.md](resolume/README.md).

---

## OSC reference

Magic Moire Studio listens for OSC on **UDP port 9000** on every network interface. You can
change the port or turn OSC off under **Edit → Preferences… → OSC control**. **View → OSC monitor**
lists every address and shows the most recent messages; unrecognised addresses are marked *(ignored)*.

OSC changes appear on the page and in the live output straight away, and edits on the page
are kept in sync too.

### Conventions

- **Layers:** `a` or `1` is Layer A, and `b` or `2` is Layer B. Addresses are case-insensitive.
- **Types:** int, float, string, `T`/`F` and bundles are all accepted. Numbers can be int or float.
- **Out-of-range values** are clamped to the slider range.
- **`/norm`:** add it to any layer value address to send **0.0–1.0**, scaled to that
  slider's range. Use this for faders and encoders.
- **`/reset`:** add it to a layer value to reset that value, or send `/moire/a/reset`
  to reset the whole layer.

### Layer addresses

Replace `a` with `b` for Layer B.

| Address | Arguments | Range | Effect |
|---|---|---|---|
| `/moire/a/pattern` | string or int | key or 0–16 | Pattern. Keys below. |
| `/moire/a/pattern/norm` | float | 0–1 | Pattern, chosen by fader position |
| `/moire/a/spacing` | float | 6–600 | Line spacing, px at output size (alias `period`) |
| `/moire/a/weight` | float | 0.05–0.95 | Line weight (alias `duty`) |
| `/moire/a/zoom` | float | 0.1–10 | Pattern scale, 1 = as drawn (alias `scale`) |
| `/moire/a/count` | int | 1–180 | Rays, arms or spokes |
| `/moire/a/spin` | float | −90–90 | Degrees per second, + = clockwise |
| `/moire/a/angle` | float | −180–180 | Start angle in degrees |
| `/moire/a/curl` | string or int | `spin`, `cw`, `ccw` (0–2) | Spiral curl: follow spin, clockwise, counterclockwise |
| `/moire/a/x` | float | ± width / 2 | Horizontal offset in px (`/norm` 0–1 = left edge to right edge) |
| `/moire/a/y` | float | ± height / 2 | Vertical offset in px (`/norm` 0–1 = top edge to bottom edge) |
| `/moire/a/color` | string, or 3–4 numbers | `#rrggbb` / `#rrggbbaa`, or r g b (a) | Layer colour and opacity (alias `colour`). Numbers are 0–1, or 0–255 if any of r, g, b is above 1. Without an opacity the colour is fully opaque. |
| `/moire/b/on` | 1 / 0, or no argument | | Show, hide, or toggle Layer B (aliases `show`, `enable`). Layer A is always on. |
| `/moire/a/<value>/norm` | float | 0–1 | Any value above, scaled to its range |
| `/moire/a/<value>/reset` | none | | Reset one value to its default |
| `/moire/a/reset` | none | | Reset the whole layer |

**Pattern keys and index numbers:**
`0 lines` · `1 wavy_lines` · `2 circles` · `3 zone_plate` · `4 radial` · `5 spiral` ·
`6 log_spiral` · `7 polar_grid` · `8 square_grid` · `9 triangle_grid` · `10 checkerboard` ·
`11 dots_square` · `12 dots_hex` · `13 concentric_squares` · `14 concentric_diamonds` ·
`15 concentric_hexagons` · `16 hyperbolic`

### Global addresses

| Address | Arguments | Effect |
|---|---|---|
| `/moire/mode` | `alpha` `add` `difference` `difference_inverted` `xor` `intersect`, or 0–5 | Blend mode (`union` still works and means `alpha`) |
| `/moire/background` | `transparent` `white` `black`, 0–2, a colour (`#rrggbb` / `#rrggbbaa`), or r g b (a) | Background |
| `/moire/background/color` | a colour, or r g b (a) | Background colour, as above |
| `/moire/play` | 1 / 0, or no argument | Play, pause, or toggle |
| `/moire/time` | float (seconds) | Jump to a point in the animation |
| `/moire/live` | 1 / 0, or no argument | Start, stop, or toggle Spout/Syphon output |
| `/moire/live/name` | string | Spout/Syphon sender name |
| `/moire/live/flip` | 1 / 0 | Flip the live output vertically |
| `/moire/width` | int (64–8192) | Output width in px |
| `/moire/height` | int (64–8192) | Output height in px |
| `/moire/size` | int (64–8192) | Square output: sets width and height (layouts from older versions keep working) |
| `/moire/fps` | float (1–120) | Output frame rate |
| `/moire/render` | none | Start a render (MOV or PNG sequence) with the current settings |
| `/moire/png` | none | Save the current frame as a PNG |
| `/moire/cancel` | none | Cancel the render |
| `/moire/reset` | none | Reset both layers and the blend mode |
| `/moire/preset/recall` | name or index, then optional target and source | Recall a look preset. Target `a`, `b` or `both` (default). Source `a` or `b` picks which layer of the preset to use. Index 0 is the first preset in the list. |
| `/moire/preset/save` | name | Save the current look as a preset |
| `/moire/output/recall` | name or index | Recall an output preset (width, height, FPS, codec, duration) |
| `/moire/output/save` | name | Save the current output settings as a preset |
| `/moire/sync` | none | Send every value back to this device (needs [feedback](#feedback-sending-osc-back-to-controllers) on) |

For on/off addresses, any number of 0.5 or more counts as *on*, so TouchOSC buttons
and toggles work as they are.

### Examples

```
/moire/a/pattern spiral
/moire/a/count 3
/moire/a/spin 12.0
/moire/b/pattern 8            (square grid)
/moire/b/spin/norm 0.25       (-45 °/s: 0.25 of the way from -90 to 90)
/moire/mode difference
/moire/a/color "#ff2200"
/moire/b/color 0 0.8 1          (r g b, 0-1)
/moire/b/color 0 0.8 1 0.5      (the same, half see-through)
/moire/background "#10101080"   (dark grey, half see-through)
/moire/b/on 0                 (hide layer B)
/moire/png                    (save this frame)
/moire/live 1
/moire/preset/recall "Red spiral"        (both layers)
/moire/preset/recall 0 b a               (first preset's Layer A into Layer B)
/moire/output/recall "4K HAP loop"
```

Quick test from Python, using the [python-osc](https://pypi.org/project/python-osc/) package:

```python
from pythonosc.udp_client import SimpleUDPClient
c = SimpleUDPClient("127.0.0.1", 9000)   # use the Magic Moire Studio computer's IP from another device
c.send_message("/moire/a/spin", 20.0)
c.send_message("/moire/b/pattern", "square_grid")
```

### TouchOSC tips

- Set the connection to **UDP**, host = the IP address of the computer running Moire
  Studio, send port = **9000**.
- Use `/norm` addresses on faders, so the fader's 0–1 range covers the whole slider.
  For example, a fader on `/moire/a/spin/norm` is centred at zero spin.
- Use a button sending `/moire/a/spin/reset` to snap back to the default.
- Turn on **Send feedback to controllers** (see below) and set TouchOSC's receive port to
  **9001**, so its faders and buttons move when you change things on the page.

### Feedback: sending OSC back to controllers

With **Send feedback to controllers** ticked under **Edit → Preferences… → OSC control**, Magic Moire Studio sends
its state back, so faders, buttons and labels on TouchOSC, Lemur, Open Stage Control or
TouchDesigner follow changes made on the page, by another controller, by a preset recall or by
`/moire/reset`.

| Setting | Default | What it does |
|---|---|---|
| Send feedback to controllers | off | Turns feedback on |
| Host | empty | A fixed device to send to, as an IP address or host name (e.g. a TouchDesigner machine). Optional. |
| Port | 9001 | UDP port feedback is sent to (TouchOSC's usual receive port) |
| Reply to whichever device last sent OSC | on | Also sends to the IP that last sent OSC to the app, so a tablet works without typing its address |
| Echo a change back to the controller that made it | off | Normally a value isn't sent back to the device that just set it, which avoids fader jitter. That device still gets the side effects: e.g. the count after a pattern change, or everything a reset or preset recall changed. |

The page shows where feedback is going and how many messages have been sent.

**What's sent.** The same addresses the app accepts, so a control that sends an address also
receives it:

| Address | Type | Value |
|---|---|---|
| `/moire/a/spacing`, `weight`, `count`, `spin`, `angle`, `x`, `y`, `zoom` | f (count: i) | The value |
| `/moire/a/curl` | i | Spiral curl index: 0 follow spin, 1 clockwise, 2 counterclockwise |
| `/moire/a/<param>/norm` | f | The same value as 0–1 of the slider range, for faders |
| `/moire/a/pattern` | s | Pattern key, e.g. `spiral` |
| `/moire/a/pattern/index` | i | Pattern index (0–16) |
| `/moire/a/color` | s | `#rrggbb`, or `#rrggbbaa` when not fully opaque |
| `/moire/b/on` | i | 1/0 |
| `/moire/mode` | i | Index (see the table above) |
| `/moire/background` | i | Index, sent only when the background is exactly Transparent, White or Black |
| `/moire/background/color` | s | The background as `#rrggbb` or `#rrggbbaa`, always sent |
| `/moire/play`, `/moire/live`, `/moire/live/flip` | i | 1/0 |
| `/moire/live/name` | s | Spout/Syphon sender name |
| `/moire/width`, `/moire/height` | i | Output width and height in px |
| `/moire/fps` | f | Output frame rate |
| `/moire/time` | f | Play position in seconds, sent on play, pause and seek (not continuously) |
| `/moire/preset/names` | s s s… | Look preset names, in list order, for labelling preset buttons |
| `/moire/output/names` | s s s… | Output preset names |

Layer B uses `/moire/b/…`. Only values that changed are sent, as one OSC bundle per change,
and at most about 30 bundles a second per device, so dragging a slider doesn't flood the
network.

**Catching up.** A device gets every value the first time it sends OSC to the app, when the
feedback settings change, and whenever it sends `/moire/sync`.

### MagicLumenSynth's TouchOSC layout

MagicLumenSynth ships a TouchOSC layout, `MagicLumenSynth.tosc`, for its starter rig (what a
new patch is). One landscape page has:

- **Router A** and **Router B**: Program and Preview buttons for inputs 1 and 2 (the rig's
  Looks), **Take**, and Quantize (Now, Beat, Bar).
- **Mixer**: the A–B crossfade, **Auto** with its length in beats, and the blend Mode.
- **Clock**: **Tap** (tap tempo) and the clock source (Pulse, Resolume, rtpMIDI, USB MIDI): the
  one picked leads the master clock when it is there. Tap tempo always comes last, so it isn't one
  to pick.

Buttons and faders follow MagicLumenSynth through OSC feedback, so a Take made on the page, a
quantized cut landing or an Auto fading shows on the tablet too.

**Getting the layout.** While MagicLumenSynth runs, open
`http://127.0.0.1:8775/touchosc/MagicLumenSynth.tosc` in a browser on the same computer to
download it (if 8775 was taken, the app uses the next free port: see the address it prints). In
a checkout it is `lumensynth/touchosc/MagicLumenSynth.tosc`. Open it in TouchOSC on the computer
and send it to the tablet with TouchOSC's editor sync, or copy the file to the tablet.

**Ports.** In TouchOSC, under **Connections → OSC**, set connection 1 to **UDP**, Host = the IP
address of the computer running MagicLumenSynth, Send Port = **9010**, Receive Port = **9011**.
MagicLumenSynth sends feedback to whichever device last sent it OSC, and a device gets every value
the first time it does, so press anything once (or send `/lumensynth/sync`) and the layout
catches up.

The rows of choices (Router inputs, Quantize, Mode, Auto's length, the clock source) are
radios driven by a short Lua script: their tag holds the address and the choice for each step.
`python tools/touchosc_layout.py` rebuilds the file from the rig's modules;
`tests/test_lumensynth_touchosc.py` checks that every control addresses something the rig
answers and follows its feedback.

---

## Updates

Magic Moire Studio checks this repository's releases when it starts, and when you click
**Help → Check for updates…**.

- When a newer version exists, a **banner** appears at the top of the page
  with a link to the release.
- **Windows:** click **Install & restart**. The app downloads the new exe, checks its
  **SHA-256**, swaps itself, and opens the new version. A download that fails the check
  is thrown away, and the old version stays.
- **macOS:** you get the download link.
- **Check when the app starts** can be turned off under **Update source**. The source
  can also point at a fork (`github:owner/repo`) or a JSON manifest URL. Leave it blank
  for the official releases.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| Render says *ffmpeg not found* | Use `MagicMoireStudio_with_ffmpeg.exe`, or install ffmpeg and put it on your PATH or next to the app. On Mac: `brew install ffmpeg`. |
| Spout/Syphon picture is upside down | Tick **Flip vertically**. |
| Nothing arrives over OSC | Check the page says *Listening on UDP port 9000*, and allow the app in your firewall for private networks. The sender must use this computer's IP, not 127.0.0.1, when sending from another device. **Recent messages** shows anything that does arrive. |
| *Can't listen on UDP 9000* | Another program is using that port. Pick a different port under OSC control. |
| Loop is very long | Use simpler spin ratios (see [Seamless loops](#seamless-loops)), or switch Duration to **Fixed length**. |
| The window is blank, or no window opens | The window needs Microsoft Edge WebView2, which comes with Windows 11 and up-to-date Windows 10 (otherwise get the *Evergreen Runtime* from Microsoft). Without it, the app opens the page in your browser instead. You can also open `http://127.0.0.1:8765` yourself: the exact address is in `log.txt` in the settings folder below. If a second copy is running it uses the next port up. |
| The app is running but has no window | Look in Task Manager's **Details** tab for `MagicMoireStudio.exe` and end it. Then start the app again. |
| Windows SmartScreen warning | **More info → Run anyway** (the app isn't code-signed). |

The app picks up where you left off: the layers, blend, background, output size and live output
name come back the next time it starts (the clock starts again from 0 and the live output starts
off). They're kept in `state.json`, in the settings folder below.

Settings (OSC port, OSC feedback, update source, renders folder, app window or browser) are stored in `%APPDATA%\MoireStudio\settings.json`
(Windows) or `~/Library/Application Support/MoireStudio/settings.json` (macOS). Presets are in
`presets.json` in the same folder, and what the app reported as it ran (its address, ffmpeg, live
output, any errors) is in `log.txt`. Set the `MOIRE_CONFIG_DIR` environment variable to use a
different folder (handy for a portable copy).

---

## Building from source

You need Python 3.12 or newer.

**Run from source:**
```bash
pip install numpy pillow moderngl glcontext glfw SpoutGL pywebview     # Windows
pip install numpy pillow moderngl glcontext "syphon-python[numpy]" pywebview   # macOS
python moire_studio.py               # in the app window
python moire_studio.py --browser     # in your browser instead
```
Without pywebview it opens in the browser.

**Tests:**
```bash
pip install pytest
python -m pytest tests
```
The tests cover the preset store, the HTTP API (they start a real server on a free port with
its own settings folder), the OSC handler and OSC feedback (a local UDP socket stands in for the
controller).

**Windows exes:** run `build_windows.bat`. Results go to `dist\`. If ffmpeg is on your PATH,
it also builds the bundled version.

**macOS app** (build on the Mac, Apple Silicon or Intel, macOS 12+):
```bash
chmod +x build_mac.sh
./build_mac.sh                              # dist/Magic Moire Studio.app
FFMPEG_BIN=/path/to/static/ffmpeg ./build_mac.sh   # also builds a version with ffmpeg inside
```
The script checks OpenGL and Syphon before building. Bundling ffmpeg needs a *static*
ffmpeg build; Homebrew's won't work, because it depends on Homebrew's libraries.
The app isn't signed, so on other Macs right-click it and choose **Open** the first time.

**Releasing:** write the release notes, then on Windows run

```powershell
powershell -File release.ps1 -Version 1.6.0-rc.2 -Notes notes.md -DryRun   # checks, builds and self-tests only
powershell -File release.ps1 -Version 1.6.0-rc.2 -Notes notes.md           # a version with -rc.N is a prerelease
```

It sets `APP_VERSION` in `app_state.py`, commits and pushes, and waits for the **Tests** run on
that commit; if it fails, nothing is released. Then it builds both Windows exes (moving aside a
copy running from `dist\`), runs each with `--self-test` (the app window opens, checks that the
page started with its menus and WebGL, and closes), and creates the GitHub release tagged
`vX.Y.Z` with the exes attached. Publishing starts the **Mac release builds** workflow
(`.github/workflows/mac-release.yml`), which builds the app on GitHub's Apple Silicon and Intel
Macs, attaches `MagicMoireStudio-mac-arm64.zip` and `MagicMoireStudio-mac-x86_64.zip`, and then
self-tests the Mac app's window, and the **Resolume plugin** workflow, which attaches the
plugins. The script waits for both and checks all eight files are there. To add Mac builds to an
older release, run that workflow from the Actions tab and give it the tag. Keep these file
names, because that's how the updater finds them.

**Releasing MagicLumenSynth**, the second product in this repo, works the same way with
`-Product MagicLumenSynth`:

```powershell
powershell -File release.ps1 -Product MagicLumenSynth -Version 0.1.0 -Notes notes.md -MacOS unchecked -DryRun
powershell -File release.ps1 -Product MagicLumenSynth -Version 0.1.0 -Notes notes.md -MacOS checked
```

It sets `APP_VERSION` in `lumensynth/version.py`, builds `MagicLumenSynth.exe` with
`build_lumensynth.bat`, self-tests it (the window opens, its menu bar is there and the host draws) and publishes
it tagged `magiclumensynth-vX.Y.Z`, always as a **prerelease** (until Magic Moire Studio retires),
so Magic Moire Studio copies never see it as an update. The notes get a macOS line: `-MacOS
checked` ("checked by a Mac tester") or `-MacOS unchecked` ("not yet checked on a Mac"); without
one the script asks, and refuses to go on without an answer. Publishing starts the
**MagicLumenSynth release builds** workflow (`.github/workflows/host-release.yml`), which attaches
`MagicLumenSynth-mac-arm64.zip` and `MagicLumenSynth-mac-x86_64.zip`; the script waits for it and
checks all three files are there. Magic Moire Studio's workflows skip `magiclumensynth-v*`
releases and the host's skips `v*` ones (`tests/test_release_workflows.py`). MagicLumenSynth's
updater (`lumensynth/updater.py`) looks only at `magiclumensynth-v*` releases, prereleases
included. Both builds carry `THIRD_PARTY_NOTICES.md`.

### Files

| File | What it is |
|---|---|
| `moire_studio.py` | Server, pattern engine, MOV renderer |
| `app_state.py` | Shared state, defaults, settings, version number |
| `app_window.py` | The app's own window (pywebview), or the browser if there's none; `--self-test` |
| `release.ps1` | Releases a version of Magic Moire Studio or MagicLumenSynth: CI, build, self-test, publish (see Releasing) |
| `tools/window_shot.ps1` | Screenshots one window (the app's) by its own pixels |
| `live_output.py` | GPU live renderer with Spout and Syphon output |
| `blend.py` | Colour blend modes, shared by the preview, live output and renders |
| `osc_control.py` | OSC listener and address map |
| `osc_feedback.py` | OSC feedback: sends state changes back to controllers |
| `presets.py` | Look and output presets: save, recall, export, import |
| `tests/` | pytest tests |
| `updater.py` | Update checks and Windows self-update |
| `index.html` | The control page |
| `make_moire.py` | Stand-alone generator for still PNG pattern sets |
| `build_windows.bat` / `build_mac.sh` | Build scripts |
| `.github/workflows/mac-release.yml` | Builds the Mac apps for each release (`v*` tags) on GitHub |
| `build_lumensynth.bat` / `build_lumensynth_mac.sh` / `lumensynth_app.py` | MagicLumenSynth's build scripts and their entry point |
| `.github/workflows/host-release.yml` | Builds MagicLumenSynth for each of its releases (`magiclumensynth-v*` tags) on GitHub |
| `lumensynth/touchosc/MagicLumenSynth.tosc` / `tools/touchosc_layout.py` | MagicLumenSynth's TouchOSC layout for the starter rig, and the script that writes it |
| `THIRD_PARTY_NOTICES.md` | The licences of the libraries MagicLumenSynth's builds bundle |
| `.github/workflows/tests.yml` | Runs `ruff` and `pytest` on every push |
| `shaders/MoireField.glsl` | The patterns and blending on the GPU, shared by the preview, live output and Resolume plugins |
| `resolume/` | The Resolume (FFGL) plugins, Moire Pattern and Moire Synth: shaders, C++ and CMake build ([README](resolume/README.md)) |
| `.github/workflows/resolume-plugin.yml` | Builds the plugins for Windows and macOS, and attaches them to releases (`v*` tags) |
| `dev_server.py` | Runs this checkout on port 8795 with throwaway settings, for development |
| `icon.ico` / `icon.icns` | App icons |

---

## Licences

`MagicMoireStudio_with_ffmpeg.exe` includes an **FFmpeg** build from
[gyan.dev](https://www.gyan.dev/ffmpeg/builds/), which is licensed under the **GPL v3**.
FFmpeg's source code is at [ffmpeg.org](https://ffmpeg.org/download.html#get-sources).

Other components: NumPy and Pillow (BSD-style licences), ModernGL (MIT), GLFW (zlib),
SpoutGL / Spout (BSD), syphon-python / Syphon (MIT / BSD).
