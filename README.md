# MagicLumenSynth

MagicLumenSynth (shown as "Magic LumenSynth") is an app for playing light live. You patch modules
together and play the result from a screen, a tablet or a MIDI controller:

- **Sources**: patterns, a thin film, a countdown, text with bold, italics and colors, cameras, clips, and pictures from other apps.
- **Light**: Interference and Polarizer, which work out colors as real light makes them.
- **Effects**: Color, Geometry, Kaleidoscope, Key, Twirl, RGB shift, Strobe, Watercolor, Psychedelic and more.
- **Mixing and routing**: Mixer, Compositor, Bus router and Matrix router.
- **Outputs**: projectors and displays, and other visual software.

It sends and receives pictures over Spout, Syphon, NDI and OMT. It grew out of [Magic Moire Studio](https://github.com/scoobiekw/MagicMoireStudio), whose patterns
its Pattern module draws. The vocabulary is in [GLOSSARY.md](GLOSSARY.md). To make a
module of your own, start with [Writing a module](docs/writing-a-module.md).

**Docs:** [QuickStart, User Guide, API reference and Programmer's Guide](docs/guide/index.md). Each full release
publishes them as a website, at kennedy-williams.net/unclemagic/lumensynth.

**Download:** [the latest release](https://github.com/scoobiekw/MagicLumenSynth/releases/latest)
(Windows and Mac builds, with its notes).

Releases are on this repo's Releases page, tagged `magiclumensynth-vX.Y.Z`; up to 0.3.01 they
were all prereleases. Releases up to 0.1.7 were published from scoobiekw/MagicMoireStudio, which held both products
until the split.

**On a Mac:** [docs/install-mac.md](docs/install-mac.md) says how to install the app step by step: which
zip to download, and how to open it the first time, since it isn't notarized by Apple yet.

**On Linux:** there is no build yet. [docs/install-linux.md](docs/install-linux.md) says how to run it from source.

## Support

MagicLumenSynth is free. If it's part of your show, you can support it:

- [Buy Me a Coffee](https://buymeacoffee.com/unclemagic)
<!-- Sponsors: uncomment once GitHub approves the Sponsors profile, with GITHUB_SPONSORS_LIVE in lumensynth/support.py and the line in .github/FUNDING.yml.
- [GitHub Sponsors](https://github.com/sponsors/scoobiekw)
-->

## Getting the code

```bash
git clone https://github.com/scoobiekw/MagicLumenSynth.git
```

Magic Moire Studio's code that LumenSynth uses was folded in on 2026-12-15 (#561), from
scoobiekw/MagicMoireStudio at 0469b47, and Magic Moire Studio is no longer maintained:
`shaders/MoireField.glsl` (which the Pattern and Mixer modules include), the Resolume plugins'
source (`resolume/`) and its Python app in `reference/`, which the tests compare the modules with.
Older clones made with `--recurse-submodules` can delete their `vendor/` folder.

## Running from source

You need Python 3.12 or newer.

```bash
pip install -r requirements/app-windows.txt            # Windows
pip install -r requirements/app-macos.txt             # macOS
pip install -r requirements/app-linux.txt             # Linux, with --browser (docs/install-linux.md)
python -m lumensynth                 # the window
python -m lumensynth --browser       # the page in the browser instead
python -m lumensynth --help          # headless runs, one-frame renders, ports
```

**NDI In** and **NDI Out** need the NDI 6 Runtime installed on the computer
([Windows](https://ndi.link/NDIRedistV6), [macOS](https://ndi.link/NDIRedistV6Apple); NDI Tools
installs it too). The app doesn't include it, because NDI's SDK license can't be combined with the
GPL. The Windows app finds the installed runtime through `NDI_RUNTIME_DIR_V6`; the macOS app's
build points cyndilib at `/usr/local/lib/libndi.dylib`, where NDI's installer puts it
(`tools/link_ndi_runtime_mac.sh`). Running from source falls back to the copy inside cyndilib.

**Video Out** sends over Spout on Windows and Syphon on macOS; **NDI Out** sends the same picture
as an NDI source, listed on the network as "COMPUTER (sender name)". Both send at the canvas size;
NDI Out's stream declares the frame rate the app runs at, and reopens (receivers reconnect by
themselves) when the canvas size or the rate changes. One sender on a computer can have an NDI
name: an NDI Out whose name another program has says so, and sends once the name is free. NDI®
is a registered trademark of Vizrt NDI AB ([ndi.video](https://ndi.video)).

**OMT In** and **OMT Out** do the same over [Open Media Transport](https://openmediatransport.org),
the open, MIT-licensed alternative to NDI that vMix and others use: OMT In lists the OMT sources on
the network (found with DNS-SD, named "COMPUTER (sender name)") and keeps their alpha; OMT Out
sends with alpha. They use libomt and its codec libvmx (both MIT), which the app doesn't include,
like NDI's runtime: the first OMT In or OMT Out downloads them, once, from OMT's release on GitHub
(about 36 MB, checked against its SHA-256) into the settings folder, and says so meanwhile.
`LUMENSYNTH_OMT_DOWNLOAD=0` turns that off; `LUMENSYNTH_OMT_DIR` names a folder holding a libomt of
your own. Running from source, `python tools/fetch_omt.py` puts the same release in `libs/omt/`
instead (the tests' real-library checks use it). Linux has no libomt release.

Its settings live in its own folder (`LUMENSYNTH_CONFIG_DIR` overrides it, for tests and
development). The page is on http://127.0.0.1:8775 (or the next free port); OSC comes in on 9010,
feedback goes out on 9011, rtpMIDI listens on 5004 and 5005, and OSCQuery serves the parameter tree
on TCP 9109, and the web controller (while it is on) on TCP 9110. **File > Settings…** changes these
ports for the next start (kept in the settings folder's `ports.json`); `--port`, `--osc-port`,
`--feedback-port`, `--rtpmidi-port`, `--oscquery-port` and `--controller-port` override them for one run. When an update installs itself
and restarts, the new copy is started with the same command line, so it uses the same ports.
OSCQuery, the web controller and the layout served to TouchOSC never share a TCP port: one that another
program has on any of this computer's addresses, 127.0.0.1 alone included, is refused, and File > Settings
says so (`lumensynth/tcp_port.py`); the port kept is never swapped for another, since tablets keep the
link, port and all, on their Home Screens. ASUS's Armoury Crate holds 9012, 9013 and 9014 on 127.0.0.1,
which is why OSCQuery and the web controller left 9012 and 9013, their ports until 0.3.22: a settings
folder that kept those two is read as 9109 and 9110 (`settings.FORMER_PORTS`). **After updating from
0.3.22 or earlier,** scan the web controller's QR code again on each tablet (a link on its Home Screen
carries the old port: remove it and add the new one), and set port 9109 in Chataigne or any other
OSCQuery client that was given 9012 by hand.

**Your cameras in the bundled patches.** A local build (from source, or an exe from `build_lumensynth.bat`) keeps
the camera, NDI source and PTZ settings you give a bundled patch in the settings folder's `device_settings.json`,
and puts them back when you open that patch again (`lumensynth/devices.py`). A release opens it as it ships.

**Canvas wizard.** File > Canvas wizard… (also in Edit > Canvas size) sets up a projection
surface of any shape: it asks the surface's shape and what feeds it (blended projectors, or a wall
controller's input), measures what a frame costs this computer, and gives the canvas to draw at the
frame rate below, with how much each Output scales it up or down (`docs/canvas-wizard.md`).

**Laptops with two GPUs.** On a laptop with integrated and discrete graphics (NVIDIA Optimus,
AMD switchable), Windows may start the app on the integrated GPU, which drops frames. Assign it
to the discrete one once: Windows Settings > System > Display > Graphics, add
`MagicLumenSynth.exe` (or `python.exe`, running from source), Options > **High performance**,
then restart the app. The NVIDIA Control Panel's Manage 3D settings > Program Settings does the
same. The page's status line says "GPU: drawing on …" while it draws on an integrated or software
renderer, and the log names the renderer at every start (`GL renderer: …`).

**Frame rate.** File > Settings… also sets the frame rate, 60, 50, 30 or 25 fps or **Automatic**
(the fastest whose frame the render fits in within the **headroom**, 90% of a frame as it comes),
at once; it is kept in `frame_rate.json`. The status line shows the fps it runs at against its
target and each frame's render time against the frame's: amber over the headroom, red when a
frame takes longer than a frame and the fps drops. `/lumensynth/frame_rate` sets it over OSC.
Beside it, **Viewers** caps how often every Viewer pane is sent a frame (60 fps as it comes; each
Viewer's own Refresh cap still applies): each frame a pane is sent costs the GPU a downscale and a
readback, so a lower rate leaves more of it to the show.

**The window layout is saved in the patch.** Unlike most applications, which keep their
workspaces in their preferences, MagicLumenSynth keeps the layout with the patch: the panes in the
main window and in other windows (and which screen each is on), tab groups and hidden panes.
Drag a pane or a tab out of the window to give it a window of its own where you let go (or use
**View > Panes** or **Window > New window**). Drag that window by its title bar back over another one to
dock it there; hold **Ctrl** to keep it a window.
Saving a patch saves its layout, opening a patch restores it, and opening someone else's patch
brings their layout; **View > Reset layout** goes back to the default. There are no layouts kept
apart from patches (docs/adr/0008).

**Presets to another computer.** Presets are kept per module in the settings folder's `presets`.
**File > Export presets…** writes every one as a single `.json` file (the app window asks where;
a browser downloads it), and **File > Import presets…** adds the Presets in such a file: a name
already in use comes in renamed ("Red spiral (2)"), so nothing is overwritten. A file that isn't a
presets file is refused with nothing changed, and Presets of a module this copy doesn't have are
skipped and listed.

**Shaders.** ISF shaders (`.fs`, from the [ISF library](https://editor.isf.video/shaders), VDMX,
Resolume...) and Shadertoy shaders run as modules, their text unchanged: their inputs become
ports and parameters (so OSC, MIDI learn, Modulators and Presets reach them), and a patch carries
their text, so it opens on another machine. They live in the Shaders folder's `ISF` and
`Shadertoy` (the Shaders folder is the settings folder's `Shaders` unless **File > Settings…**
sets another, on a bigger drive say: it offers to move what is in the old one there), and the node graph's add menu shows them under **Shaders > ISF** and
**Shaders > Shadertoy**, each subfolder a submenu of its own; **File > Scan and Import…** copies them
in from the standard ISF folders (`%ProgramData%\ISF`; `/Library/Graphics/ISF` on macOS), Resolume's
Extra Effects and the Downloads folder, zips in it included (docs/adr/0005);
**File > Add shader…** adds one from a file (an ISF `.fs`, with its `.vs` and imported images, a Shadertoy JSON export, or a
MilkDrop `.milk` preset, with the images its shaders read), picked or by its path, which brings the files it links to
along; **File > Paste Shadertoy shader…** adds Shadertoy code pasted tab by tab. The host shows a shader's credit and description and never
checks its license: using a shader within it is up to you. `lumensynth/shader_sources.py` says
how each part of a shader maps onto the graph.

**FFGL plugins** (Windows, 64-bit) run as modules too, in the app's own process, each in a GL
context of its own: a source plugin has no inputs, an effect one, a mixer as many as it takes. Their
parameters become ports and parameters like a shader's, and they follow the master clock's time and
tempo. They live in the Shaders folder's `FFGL` (subfolders are submenus of
**Shaders > FFGL**); **File > Scan and Import…** copies them in from Resolume's Extra Effects folders
(`Documents\Resolume Arena\Extra Effects`, `...\Resolume Avenue\...`), and **File > FFGL plugins…**
lists what was found, why a plugin didn't load, copies one in from a file, and adds a folder of
plugins to scan where it is (kept until you remove it). Each field there that takes a path has a
**Browse…** button in the app's window, as Add shader's and Scan and Import's do (in a browser, type or paste it). A patch keeps a plugin by its id: on a machine without it, a placeholder keeps its
wires and values and passes its input through until the plugin is there. A plugin that fails is
switched off on its own (its module's **Reload** tries it again), and one that crashes while
loading is skipped on the next start. The host never checks a plugin's license.
`lumensynth/ffgl_sources.py` says how a plugin maps onto the graph; the tests build their own
plugins with `tools/build_ffgl.py` (CMake and Visual Studio's C++ tools).

**MilkDrop presets** (`.milk`, the presets NestDrop, Winamp's MilkDrop 2, projectM and BeatDrop
play; MilkDrop 3's `.milk2` as its first preset) run as modules, drawn by the host itself
(docs/adr/0006): their per-frame and per-pixel equations, warp mesh, custom waves and shapes,
and their HLSL warp and composite shaders, translated to GLSL. Their base values (zoom, rotation,
warp, decay, gamma, echo...) are parameters, with a time speed and **Audio response**, and NestDrop's
deck controls: **Speeds** (how fast the preset's own zoom, rotation, warp, motion and stretch run),
**Bass**, **Mid** and **Treble gain**, and a **Wave mode** (picking presets is the Group library's
Swap: each preset saved as a library Group); `bass`, `mid`
and `treb` and the waves come from the audio input (File > Settings, Audio). A picture wired to
**Picture in** is drawn into the preset's feedback, as NestDrop's sprites are. They live in the
Shaders folder's `MilkDrop` (subfolders are submenus of **Shaders > MilkDrop**), with the
images their shaders read beside them or in a `textures` folder; **File > Scan and Import…** copies
them in from NestDrop's presets (`Plugins\Milkdrop2\Presets` in a NestDrop folder in Program Files,
your home folder, Documents, Desktop or Downloads), Winamp's, projectM's and the Downloads folder,
zips included, with the textures folder beside them. A patch carries a preset's text. To use
NestDrop itself instead, receive its Spout output with **Texture In**. `lumensynth/milkdrop_sources.py`
says how a preset maps onto the graph, and the ADR what the renderer can't do yet.

**File > Shader manager…** shows a pane listing every shader, plugin and preset the Shaders folder
holds (and the FFGL folders you added), by kind and folder, searched by name, credit and category.
Double-click one or press **Add** to put it in the middle of the node graph, or drag it onto the
graph or onto a wire. Pick several with Ctrl or Shift, then **Hide** them (left out of the add
menu and its search; a patch that uses one still runs it; **Show hidden** lists them, dimmed) or make
them **Favorite** (a ★, a **★ Favorites** submenu first under Shaders, and first in the add menu's
search). The marks are kept in the Shaders folder's `library.json`, so they go with it.
To sort them into folders (the add menu's submenus), drag the rows picked onto a folder's heading
of their kind, or use **Move to…**: each goes with its `.vs`, its images, or the folder named after
it, and a plugin keeps what the FFGL cache knows of it (so it isn't loaded again, and one marked bad
stays bad). Click a heading for **New folder**, **Rename folder** and **Remove folder** (empty ones
only). Shaders themselves can't be renamed, as a module's id comes from its name. A loaded plugin,
and anything in a folder added in File > FFGL plugins, stays where it is.

**View > OSC monitor** shows a pane listing the latest OSC messages and the MIDI and game
controller controls you mapped with Learn, newest first, each marked **applied** or **ignored**
with the reason (an unknown address, a value the parameter can't take...). A stream to one address
is one line with its latest value and a count. The page's own edits aren't listed, and nothing is
kept while the pane is closed.

**View > Now playing** shows a pane of the running Media with their run time and time remaining, and
**File > Settings > Now playing page** serves the same list, read-only, to others in the production
(scoobiekw/MagicLumenSynth#905): off by default, on TCP 9111 (kept in `now_playing.json`), with a code
of its own that the web controller refuses.

**Tests:**

```bash
pip install -r requirements/dev.txt
python -m ruff check .
python -m pytest
```

CI (`.github/workflows/tests.yml`) runs them on Windows, on a self-hosted runner (the maintainer's PC,
where the GL tests run on its GPU), and on Linux with Mesa's software OpenGL. macOS isn't run on
pushes or pull requests: its runner's software renderer failed too often, so a Mac tester checks
Mac builds (`release.ps1 -MacOS`). The suite still runs there by hand from
`.github/workflows/host-macos.yml`: `gh workflow run host-macos.yml --ref <branch>`.

## TouchOSC layout

MagicLumenSynth ships a TouchOSC layout, `MagicLumenSynth.tosc`, for its Starter rig (what the
app opens first, and **File > Open patch > Routing and outputs > Starter rig**). One landscape page has:

- **Router A** and **Router B**: Program and Preview buttons for inputs 1 and 2 (the rig's
  Groups), **Take**, and Quantize (Now, Beat, Bar).
- **Mixer**: the A–B crossfade, **Auto** with its length in beats, and the blend Mode. (Auto's
  Quantize, on the Mixer's Parameters, can hold it for the next beat or bar.)
- **Blackout**: fades every Output to black over File > Settings' beats, and back.
- **Clock**: **Tap** (tap tempo) and the clock source (Link, Pulse, Resolume, rtpMIDI, USB MIDI): the
  one picked leads the master clock when it is there. Tap tempo always comes last, so it isn't one
  to pick.
- **FPS**: the frame rate (60, 50, 30, 25, Auto; as File > Settings), and what MagicLumenSynth
  runs at: "60 / 60 fps  6 ms", the fps against its target and each frame's render time.

Buttons and faders follow MagicLumenSynth through OSC feedback, so a Take made on the page, a
quantized cut landing or an Auto fading shows on the tablet too.

**A tour.** **File > Open patch > Control and timing > MIDI and OSC: the TouchOSC layout's tour** is the
rig with three Groups on each Router: its guide (`docs/patches/midi_osc_tour.md`) says what each control does.

**Getting the layout.** While MagicLumenSynth runs, open
`http://127.0.0.1:8775/touchosc/MagicLumenSynth.tosc` in a browser on the same computer to
download it (if 8775 was taken, the app uses the next free port: see the address it prints). In
a checkout it is `lumensynth/touchosc/MagicLumenSynth.tosc`. Open it in TouchOSC on the computer
and send it to the tablet with TouchOSC's editor sync, or copy the file to the tablet.

**A layout for your own patch.** **File > Export TouchOSC layout for this patch** writes one for the
patch that is running, sized for one iPad in landscape.

*A bar along the top* picks the page:

- **Perform** is the page you play.
- **Inputs ▾** has a page for each output of a Matrix that feeds the source pickers (a camera, a deck),
  and the Colors page.
- **Routing ▾** has a page for each other Router outside the Groups.
- **Setup ▾** has the Groups that feed the source pickers, and the settings you make once.

An item with nothing in it is left out.

*Always on Perform*, in the lower part:

- A row of tabs, with a level fader under each: the number in the Perform view (right-click a
  parameter > **Show in Perform view**) named as the tab, or else one that belongs to that tab alone.
  A level named Master is the last, at the right, under its Group's tab.
- The Perform view's buttons, and those of its choices that no Group holds. A Group's choices stay on
  its page.
- Along the bottom, **Timing** (the global Quantize, the tempo's steps and the beats in a bar), the
  Perform view's first number as a crossfader, and **Tap**, showing the tempo (`/lumensynth/bpm`).

*Above that*, a page for the tab you pick:

- The Controls that tab's Group shows (right-click a parameter > **Show in Group controls**), each Bus
  router's Program and Preview inputs and Take, and each Matrix's input for each output and Take.
  Quantize is set once, under Timing, and Use take on Setup's **Routing settings** page.
- Each module's controls stand together under its name. An effect has a **Bypass**, which turns it off
  whatever its Mix.
- A Router's Preview sits under its Program, with its Take beside them. An X and Y pair is one XY pad.
- A number is a fader (on its `/norm` address), a choice a row of buttons, a toggle an on/off button and
  a Trigger a button. A Router's inputs are named after what feeds them. All of them follow the app
  through feedback.

*Groups of one design* (the same Controls) that the Perform view plays get a tab for each copy, per
chain and per effect (A1, A2, A FX, B1, B2, B FX). Tabs of the same kind share one set of controls,
which the tab points at its Group. A control that a Group lacks is hidden on that tab. Copies that
differ a little still count as one design, so an effect removed, added or replaced on one side leaves
the pages as they were. A Control of one input of a module (a Compositor's blend mode for layer 3) goes
with the chain feeding that input. Every other Group gets a tab, in patch order. A Bus router outside
the Groups that feeds one Group's members comes with that Group.

*Colors.* Each tab has a color, which its level and its page's controls share: the built-in ones, or
your own from **File > Settings > TouchOSC** (kept in the settings folder, for every layout exported
from then on).

Nothing is dropped for want of room. Text parameters have no control on the layout, and the export says
which it left out. To add one by hand, right-click it > **Copy OSC address**.

**Straight to TouchOSC, with nothing to export.** File > Settings > TouchOSC > **Serve to TouchOSC**
serves that same layout to TouchOSC as TouchOSC's own editor does (off by default; TCP port 6667, as
the editor's 6666 plus one, so both can run on one computer). In TouchOSC on the tablet, under
**Connections → Editor**, pick **MagicLumenSynth on <computer>** (it lists itself as the editor does)
or type this computer's address and the port, and the layout loads. While it stays connected, a name
or color changed here changes on the tablet at once, and a control added or taken away sends it the
whole layout again. The settings line says which tablets are connected.

**Ports.** In TouchOSC, under **Connections → OSC**, set connection 1 to **UDP**, Host = the IP
address of the computer running MagicLumenSynth, Send Port = **9010**, Receive Port = **9011**.
Or press **Browse** beside Host: MagicLumenSynth lists itself on the network (Bonjour/Zeroconf,
`_osc._udp`, as Resolume does) as **MagicLumenSynth on <computer>**, and picking it fills in Host
and Send Port; then set Receive Port to **9011**. `--no-advertise` turns the listing off; the
status line at the bottom of the page says what it is listed as.
MagicLumenSynth sends feedback to every device that has sent it OSC lately (the 8 most recent, so a
tablet running TouchOSC and a computer running Chataigne both follow it; File > Settings lists
them), and a device gets every value the first time it does, so press anything once (or send `/lumensynth/sync`) and the layout
catches up. `/lumensynth/sync <id> ...` sends those instances' values alone, in that order: the
exported layout's tab rows ask for the instances the picked tab shows, as every value of a big
patch is a lot to send at each tab. Feedback goes in packets of at most 1,400 bytes, so a large
sync arrives whole.

**Reset.** `/lumensynth/<instance>/<param>/reset` puts a parameter back to its value in the patch as
last opened or saved (the show's home, not the module's default), and `/lumensynth/<instance>/reset`
every parameter of an instance; a Group's address resets its members, and a Group's Control's
address its parameter. Any OSC sender (Chataigne, a MIDI mapping's OSC, a button of your own) can
send them; a 0 argument (a button's release) does nothing. Each reset is one step of Undo (Edit >
Undo, `/lumensynth/undo`), glides and waits for its quantize as a hand move does, and leaves a
Matrix's crosspoints and Use take alone. An instance with a parameter called `reset` (Feedback's Trigger) keeps
that address for it. In an exported layout, **double-tap** a fader or an XY pad to send its reset:
two quick taps that barely move it, the second within about 0.3 s of the first (a drag or a quick
move doesn't count); on a shared page it resets the Group its tab picked. Each fader's TouchOSC
default is its saved value too.

**Copy, swap and reset to defaults.** An instance's panel (its **Values…** button, beside Preset) and
its box's right-click menu in the node graph have **Copy values to** and **Swap values with**, which
list the patch's other instances of the same module, and **Reset to defaults**. A copy gives the
other instance this one's parameter values, modulators, field depths and per-beat rates; a swap
trades them; Reset to defaults makes the instance as a new one of its module starts, every
parameter its default with no modulators or field depths, and its Ranges (Min/Max) and glide times
back to its module's. Copy and swap leave Ranges and glide times alone, and none of them touches
wires, names, Bypass or a Matrix's routing. Each is one step of Undo, and values glide as a
hand move's do. Over OSC: `/lumensynth/<instance>/copy_to <other>`, `/lumensynth/<instance>/swap_with
<other>` and `/lumensynth/<instance>/defaults` (a 0, a button's release, does nothing). Reset to
defaults is not `/reset` above, which goes back to the patch as saved.

**Copy settings and Paste settings**, in the same two menus, give one box's settings to many: copy
them from one box, select the others, right-click one of them and paste. It carries what Copy values
to carries, onto every selected box of the same module, as one step of Undo; boxes of another module
are left alone and named. What is pasted is the box as it was when copied, in this patch or the next
one opened. Ctrl+C and Ctrl+V still copy whole boxes.

**Copy parameter settings and Paste parameter settings**, on a parameter's right-click menu (a Group's
Control's and the Perform view's too), do the same for one parameter: its value, its modulator and its
Range (Min/Max), onto a parameter of the same type in any module, as one step of Undo. The value goes
over as the number it is. Where the two parameters' ranges differ, a Range is cut to what the target's
module allows (or left as the target has it, when none of it is), and a value outside goes to the
nearest end, and the page says so. A parameter with no modulator or no Range of its own clears the target's.
Its glide time, field depth and a rate's per-beat setting stay as they are.

The rows of choices (Router inputs, Quantize, Mode, Auto's length, the clock source) are
radios driven by a short Lua script: their tag holds the address and the choice for each step.
`python tools/touchosc_layout.py` rebuilds the file from the rig's modules;
`tests/test_lumensynth_touchosc.py` checks that every control addresses something the rig
answers and follows its feedback.

## Web controller

A tablet or phone can play the patch from its browser, beside TouchOSC or instead of it, with no app
to buy (scoobiekw/MagicLumenSynth#681). Turn it on in **File > Settings > Web controller** and scan the
QR code there with the tablet's camera (in Safari, Share > Add to Home Screen opens it full screen).
The page shows the Perform view's faders and choices, the crossfader, Tap, and a joystick, zoom rocker
and presets for each PTZ camera. It is served on TCP 9110 on every network, apart from the app's own
page, and serves the controller alone; its link carries a pairing code, and a page without it is
refused (New code there closes the old link). At most four pages at once.

**Window > Controller** opens the page in a window on this computer, to play it with the mouse or a touch screen, whether
or not the web controller is on. It only plays: the host refuses its edits (scoobiekw/MagicLumenSynth#906).

**The Layout Editor** (**Window > Layout editor**) rearranges the layout with the mouse, in a window on this
computer, whether or not the web controller is on. The edits are saved with the patch, and TouchOSC shows
them too. [How to use it](docs/guide/web-controller.md#the-layout-editor):

- Drag a control to move it, or a corner to resize it, on an 8 px grid. **Library** has every control in
  the patch, to drag onto the page, and **Regenerate…** goes back to the generated layout.
- **Play** lets clicks through, to change page or tab.
- To edit in a browser on another computer (scoobiekw/MagicLumenSynth#688), turn on **Allow editing** in the
  web controller's settings, then click **Edit layout** there. It needs a mouse: a tablet's page only plays.
- Allow editing is for setting up: it goes off after 30 minutes with no edit, and is off whenever the app
  starts.
- One page edits at a time, and never while an Output is shown on a display or received over NDI or OMT. An
  Output that goes on air ends the editing at once.

The QR code opens the link in the tablet's default browser. On an iPad, Safari and Chrome both work
(every iPad browser draws with Safari's engine): a drag on a control never scrolls, zooms or
reloads the page, and the layout shrinks to fit while Chrome's toolbar is showing.

**Viewers on the tablet** (scoobiekw/MagicLumenSynth#767): **Viewers**, beside the dot at the top
right, opens a strip of three live pictures, by default **Side A**, **Side B** and **Selected** (the
last Preview, as a Viewer following Selected shows). Each tile's menu picks any Group's output or
any instance instead, and the tablet remembers the choice; tap a tile for it larger, tap again to go
back. The rate (8 fps by default, up to 15) is in the strip's corner. Three tiles at 8 fps take about
2.3 Mbit/s of Wi-Fi. Pictures are sent only while the strip is open and the page is in front, and
cost the app's frames about 0.1 ms each while it is; closed, nothing. What a tile shows runs while it
is shown, as with a Viewer in the window: a tile showing Selected keeps what Selected points at
running.

**On an iPad for a show** (scoobiekw/MagicLumenSynth#686):

- **Home Screen:** in Safari, Share > **Add to Home Screen** (in Chrome, the Share button in the
  address bar > Add to Home Screen). It opens full screen with no browser bars, under its own
  icon, and keeps the pairing code.
- **Screen awake:** the page keeps the screen on while it is open, from the first touch and again
  after it comes back from the background. iPadOS before 18.4 doesn't allow that from a Home
  Screen app: set **Settings > Display & Brightness > Auto-Lock** to **Never** for the show.
- **No stray gestures:** turn on **Guided Access** (**Settings > Accessibility > Guided
  Access**), open the controller, then triple-click the top (or Home) button and tap **Start**.
  The Home Screen gesture, the Control Center and notifications then can't take the page away
  mid-set; triple-click again and enter the passcode to leave. On a touch screen the page keeps
  the layout's lowest controls 20 px clear of the bottom edge, where iPadOS's own gesture sits.
- **Wi-Fi:** use a dedicated access point for the laptop and tablets rather than the venue's
  network. After a drop or a trip to the background, the page reconnects and takes the app's
  values, without a reload; the dot at the top right turns red while it is offline. A tablet
  that reconnects takes back its own place, so a main tablet and a backup can both drop and
  return at once.
- **Check it:** with the tablets connected, open **File > Settings > Web controller**: each tablet
  shows its round trip, **touch to Output** (from a touch on the tablet to the frame with it going
  to the Outputs, the median of its last 20 touches; move a control a few times first) and whether
  its screen is kept awake.
- **Latency on the show network:** besides Settings, at soundcheck run
  `python tools/controller_latency.py "<the QR code's link>"` on a laptop beside the tablets. Never
  run it mid-set: it moves a control back and forth. It reports the round trip and the time from a
  control message to its feedback.

## Chataigne and other OSCQuery clients

To run a show from Chataigne (sequences, cues, Link, timecode), see
[docs/chataigne.md](docs/chataigne.md), which has an example project.

MagicLumenSynth serves its parameter tree over **OSCQuery** on TCP **9109**, on every network (the
page itself stays on 127.0.0.1), and lists it on the network as `_oscjson._tcp` beside `_osc._udp`.
In Chataigne, add the generic **OSCQuery** module and pick **MagicLumenSynth on <computer>**, or
set its remote host to the computer's address and its port to 9109: it builds every instance's
parameters with their ranges and units, choices as drop-downs (a module's Presets under
`preset/recall`, the Group library under a Group's `swap`, a Router's inputs under `program` and
`preview`), and Triggers as buttons. Values go to MagicLumenSynth over OSC on 9010; switch on a
container's **Listen** and its values follow the app back over the WebSocket, at most 30 times a
second. Adding, removing or renaming an instance (or a new wire into a Router, a new Preset) tells
Chataigne (1.10.5 or later; 1.10.0 needs **Sync Data** pressed), which reads the tree again.
Instances show as their name and id, "Router A (routera)": Chataigne finds a container by that
label, so a renamed instance gets a new one at its new address. ossia score and other OSCQuery clients read the same tree.
TouchOSC doesn't read OSCQuery; it keeps using OSC feedback on 9011. `lumensynth/oscquery.py` has
the details.

**A timeline's automation** (a Chataigne Mapping layer, about 50 values a second) should go to a
parameter's `/now` address, `/lumensynth/<instance>/<param>/now` (or `/norm/now` for 0..1): the
value lands on the next frame without its glide, so the curve arrives as drawn rather than smoothed
and late. Or set a parameter's glide time for the patch to 0 once and send to its plain address:
the OSCQuery tree lists every float's glide time under its instance's **glide** container
(`/lumensynth/<instance>/glide/<param>`, seconds), and over OSC it is also
`/lumensynth/<instance>/<param>/glide <s>`. `/now` isn't in the tree: send it as an OSC Custom
Message (Chataigne's generic OSC module).

---

## Building and releasing

**Windows exe:** `build_lumensynth.bat` (results in `dist\`). **macOS app:** `./build_lumensynth_mac.sh`
on the Mac (Apple Silicon or Intel, macOS 14 or later, which the app needs too). Both bundle the
page, the modules, the TouchOSC layout, the shared shaders (`shaders/*.glsl`) and
`THIRD_PARTY_NOTICES.md`.
Both compile the graph walk (`graph.py`, `params.py`, `routers.py`, `on_air.py`) with Cython first
(`tools/compile_graph.py`; 0.3–1 ms less a frame on the performance rig, docs/research/render-performance.md), in a staging copy under
`build\compiled`, never in the tree, and build the app from that copy. That needs a C compiler:
Visual Studio's C++ build tools on Windows, Xcode's command-line tools on macOS. Without one the
build says so and goes on in plain Python. `--self-test` reports which form the app runs
(`"graph_walk"` in `self-test.json`: `compiled` or `python`), and `release.ps1` prints it.

**Releasing:** write the release notes (`powershell -File release.ps1 -DraftNotes -Notes notes.md`
drafts them from the pull requests merged since the last release, for you to rewrite), then on
Windows run

```powershell
powershell -File release.ps1 -Version 0.2.0 -Notes notes.md -MacOS unchecked -DryRun   # checks, builds and self-tests only
powershell -File release.ps1 -Version 0.2.0 -Notes notes.md -MacOS checked
```

It sets `APP_VERSION` in `lumensynth/version.py`, commits and pushes, and waits for the **Tests**
run on that commit; if it fails, nothing is released. Then it builds `MagicLumenSynth.exe` with
`build_lumensynth.bat`, self-tests it (the window opens, its menu bar is there and the host draws)
and publishes it tagged `magiclumensynth-vX.Y.Z`, as a full release marked latest (a release candidate, `-Version X.Y.Z-rc.N`, as a
**prerelease**), so `releases/latest/download/<file>` always fetches the newest. The notes
get a macOS line: `-MacOS checked` ("checked by a Mac tester") or `-MacOS unchecked` ("not yet
checked on a Mac"); without one the script asks, and refuses to go on without an answer.
Publishing starts the **MagicLumenSynth release builds** workflow
(`.github/workflows/host-release.yml`), which attaches `MagicLumenSynth-mac-arm64.zip` and
`MagicLumenSynth-mac-x86_64.zip`; the script waits for it and checks all three files are there.
So that a broken Mac build shows up before a release stalls on it, a pull request that changes the
Mac build (`build_lumensynth_mac.sh`, `requirements/app-macos.txt`, `requirements/build.txt`,
`host-release.yml`, `lumensynth_app.py`, `tools/compile_graph.py`, `tools/link_ndi_runtime_mac.sh`
or `icon.icns`) runs the same workflow's Mac jobs as its **Mac app build**
checks: they build and self-test the pull request's code and attach nothing.
The update check (`lumensynth/updater.py`) looks only at `magiclumensynth-v*` releases and
finds them by these file names. It runs when the app starts (in the background; not with
`--no-window` or `--self-test`) and offers a newer release in a banner in the window, with a link
to its release page. Below 1.0 it offers test builds (prereleases) too; from 1.0 on, only official
releases. Drafts are never offered. **Help > Check for updates at start** turns it off (kept in the
settings folder's `updates.json`); **Help > Check for updates…** checks now.
The app logs to stderr and to `logs\lumensynth.log` in the settings folder (`lumensynth/logfile.py`;
2 MB, four older files kept), the only log the `--windowed` exe has: **Help > Show the log folder**
opens it (in the browser it says where it is), and **Help > About** names it. When the frame thread
hasn't finished a frame for 5 s (a freeze), the log gets every thread's stack, once, and a line when
frames resume (`lumensynth/stall.py`). Each late frame, with what made it late, is a line in
`logs\late-frames.log` (`lumensynth/frame_log.py`; 4 MB, four older files kept), and each run ends with a summary.
Each Full Screen writes a line every 10 s to `logs\present.log` (`lumensynth/present_log.py`): how many
refreshes of its display each frame stayed up, and how many frames were uneven, which is a hitch on the
display that no late frame explains.

### Files

| File | What it is |
|---|---|
| `lumensynth/` | The host: graph, modules (`lumensynth/modules/`), page, window, OSC, MIDI, clock, outputs |
| `docs/guide/`, `docs/site/` | The HTML docs' pages, and the frame and stylesheet they are shown in |
| `tools/build_docs.py` / `tools/docs_reference.py` | Builds the HTML docs, and the parts of them made from the code |
| `tools/publish_docs.py` / `.github/workflows/publish-docs.yml` | Uploads them to the website, for each full release or by hand |
| `docs/writing-a-module.md` | A tutorial for writing a module, with the rules; its example is in `docs/examples/` |
| `lumensynth_app.py` | Entry point for the PyInstaller builds (the same as `python -m lumensynth`) |
| `shaders/LumenSource.glsl` | The source modules' (Texture In, NDI In, Camera In) shared GLSL |
| `shaders/MoireField.glsl` | The patterns and blending that Pattern, Mixer and the Resolume plugins share (from Magic Moire Studio) |
| `resolume/` | The Resolume (FFGL) plugins Moire Pattern and Moire Synth; `tools/build_ffgl.py` builds them |
| `reference/` | Magic Moire Studio's Python app, the tests' reference renderer (never imported by the app) |
| `tests/` | pytest tests; `tests/lumensynth_modules/` holds test-only modules |
| `build_lumensynth.bat` / `build_lumensynth_mac.sh` | Build scripts |
| `release.ps1` | Releases a version: CI, build, self-test, publish (see Releasing) |
| `.github/FUNDING.yml` | The repo page's Sponsor button: the support links, as Help > About's (`lumensynth/support.py`) |
| `.github/workflows/tests.yml` | Runs `ruff` and `pytest` on pushes to main and pull requests |
| `.github/workflows/host-release.yml` | Builds the Mac apps (and checks the Windows exe) for each release, and the Mac apps for pull requests that change their build |
| `lumensynth/touchosc/MagicLumenSynth.tosc` / `tools/touchosc_layout.py` | The TouchOSC layout for the starter rig, and the script that writes it |
| `lumensynth/touchosc_export.py` | TouchOSC building blocks, and the layout for the running patch (File > Export TouchOSC layout for this patch) |
| `lumensynth/touchosc_wire.py` / `lumensynth/touchosc_serve.py` | That layout as TouchOSC's editor sends it (MessagePack), and the server that sends it to TouchOSC (File > Settings > TouchOSC > Serve to TouchOSC) |
| `tools/resolume_live_check.py` | Checks the Resolume clock source against a real Resolume |
| `happymagic/` / `build_happymagic.bat` | HappyMagic, a small Windows app on its own: drop videos or folders on it and it converts them to HAP. The build puts ffmpeg inside the exe; `tools/check_happymagic.py` tries a build as it is used |
| `tools/to_hap.ps1` | Converts every video in a folder to HAP (HAP Alpha where it has transparency), the lightest format for a Media to play (the card takes its frames as they are); needs only ffmpeg |
| `tools/window_shot.ps1` | Screenshots one window by its own pixels |
| `tools/touchosc_budget_variants.py` | Bigger copies of a TouchOSC layout, to measure how many nodes a tablet handles smoothly |
| `tools/list_displays.py` | Pre-flight for projectors: the displays as the projector windows number them, with size, refresh and scaling, and what would get in the way of a blend |
| `tools/dmx_send.py` | Stands in for a lighting console: sends Art-Net or sACN (a fader, or a pixel map for DMX In), to check DMX in by hand |
| `tools/merge_order.py` | Trial-merges the open PRs with main and with each other: which files conflict, and an order to merge them in |
| `tools/narrowed_ranges.py` | Lists the Ranges (Min/Max) a saved patch narrows, as **Edit > Copy narrowed ranges** does, and with `--write` puts chosen ones in the module manifests, naming the bundled patches that changes |
| `tools/frame_profile.py` | Where a frame's time goes: times the frame thread, the GL calls and the GPU on a patch, in a copy of its own (`docs/research/render-performance.md`); `tools/profile_patches/` holds the patches it is run on that aren't bundled |
| `tools/swap_bench.py` | What a live edit costs, frame by frame and step by step: a Group Swap and the ordinary edits, on a patch of its own or yours (`--patch`), with a controller connected if asked (`docs/research/render-performance.md`) |
| `tools/feedback_load.py` | What controllers' feedback costs the frames: a Host renders a patch at 60 fps while a process of its own plays tablets (each fed back) and OSCQuery clients, scenario by scenario (#683) |
| `LICENSE` | The GNU General Public License, version 3: MagicLumenSynth's license |
| `THIRD_PARTY_NOTICES.md` | The licenses of the libraries the builds bundle |
| `docs/projector-test-plan.md` | The run sheet for a session with real projectors: setup, the three-projector blend, Keystone and Bend, what to capture, fallbacks |
| `docs/ISSUE_MAP.md` | Which issue here each `#N` from the Magic Moire Studio days became |
| `icon.ico` / `icon.icns` | App icons |

## Licenses

MagicLumenSynth is free software: you can redistribute it and/or modify it under the terms of the
GNU General Public License as published by the Free Software Foundation, either version 3 of the
License, or (at your option) any later version. It is distributed in the hope that it will be
useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
FOR A PARTICULAR PURPOSE. See [`LICENSE`](LICENSE) for the full text.

Copyright (C) 2026 scoobiekw. The libraries the builds include keep their own licenses, listed in
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). The NDI runtime isn't one of them: NDI In and NDI
Out use the runtime installed on the computer.
