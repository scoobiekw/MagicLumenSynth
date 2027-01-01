# MagicLumenSynth

MagicLumenSynth, the host for LumenSynth modules, and the vocabulary it shares with Magic Moire Studio (scoobiekw/MagicMoireStudio: the app and its Resolume plugins), whose patterns it draws. Magic Moire Studio was folded into this repo on 2026-12-15 and is no longer maintained: its shader, its Resolume plugins and its Python (as the tests' reference) live here now.

## Products

**Magic Moire Studio**:
The standalone app: a preview, live Spout/Syphon output and MOV/PNG renders of layered patterns.
_Avoid_: MagicMoire, the tool, the generator, the app (the host is an app too)

**Plugin**:
A Resolume (FFGL) build that runs inside Resolume, such as Moire Pattern or Moire Synth.
_Avoid_: effect (unless it is one), extension

**LumenSynth**:
The family of modules that model optical phenomena, patched together in the host.
_Avoid_: the ecosystem, the synth

**MagicLumenSynth**:
The host app (shown as "Magic LumenSynth"), which replaces Magic Moire Studio over time.
_Avoid_: LumenSynth (the module family), the new app

**Host**:
The role MagicLumenSynth plays: running LumenSynth patches, taking live inputs and sending pictures to other visual software.
_Avoid_: engine, runtime, player

**Module**:
One LumenSynth building block the host runs, built to combine with the others by passing pictures and fields.
_Avoid_: oscillator, processor, unit, plugin

## Patterns

**Pattern**:
One of the 17 shape families (lines, rings, spirals, hex grid and so on) the app and plugins draw.
_Avoid_: oscillator, generator, texture

**Carrier**:
A pattern instance feeding a mix, as Moire Synth's carriers A and B do.
_Avoid_: oscillator, layer (in Moire Synth; a Layer is a Compositor's)

**Pattern layer**:
One pattern drawn in Magic Moire Studio, blended over the pattern layers beneath it. Magic Moire Studio's own screens and code call it a layer; here that word is the Compositor's.
_Avoid_: layer (a Compositor's), carrier (in the app)

**Field**:
A per-pixel quantity that is not color, such as phase, coordinates or polarization, computed inside a pattern or passed between modules.
_Avoid_: signal, map, texture

**Phase**:
How far through its repeat a pattern is at a pixel, counted in cycles without wrapping; one cycle is one fringe.
_Avoid_: angle, offset

## Patching

**Patch**:
A saved graph of module instances, their wires and their parameter values, pinned to the module versions it was made with, and its Layout.
_Avoid_: scene, preset (a preset is one module's settings), project

**Layout**:
Where a patch's panes are: tiled in the main window and in other windows (on which screens), tabbed or hidden. Saved in the patch, not in settings, unlike most applications' workspaces (docs/adr/0008).
_Avoid_: workspace, window arrangement

**Instance**:
One use of a module in a patch, with its own name, parameter values and seed.
_Avoid_: node, copy

**Short label**:
The few characters an instance's or Group's name gets where room is tight: TouchOSC's tabs, a slot row's name, the name over a group of controls. It is the name shortened (without its Group's or the patch's name in front, cut at a word) and follows renames until edited, beside the name in the Parameters pane, in the node graph's rename or at `/lumensynth/<id>/short_label`; an edited one stays, and emptied it is the name shortened again. Feedback sends it, so the iPad relabels with no re-export.
_Avoid_: nickname, alias, abbreviation, display name (the name itself)

**Port**:
A named input or output on a module; a module's first output is its main output.
_Avoid_: jack, socket, pin

**Wire**:
A connection from one module's output port to another's input port, carrying one kind.
_Avoid_: cable, link, edge, signal

**Kind**:
What a wire carries: Picture, Phase, Coordinates or Polarization; the host defines the set, and each kind can be read as a picture or as a single value.
_Avoid_: type, format, channel

**Coverage**:
How much of a field is present at a pixel; where there is none, the receiving module uses its own parameters.
_Avoid_: mask, alpha (except in a picture)

**Feedback loop**:
Wires that lead from a module back to itself; the wire that closes the loop carries the previous frame.
_Avoid_: cycle, recursion

**History**:
Past frames a module keeps of one of its inputs or of one of its own outputs, which its shader reads by age (1 is the last frame); stored at a precision the module's instance chooses, within the History budget.
_Avoid_: buffer, delay line (Delay is one module that uses a history), feedback loop (a wire, not a module's own memory)

**History budget**:
The GPU memory, set in Settings, that every module's History may take between them; a module that would go over it passes its input through until it fits.
_Avoid_: cache, VRAM limit

**MilkDrop preset**:
A `.milk` file (MilkDrop 1 and 2's format, which NestDrop, Winamp, projectM and BeatDrop all play; `.milk2` is MilkDrop 3's double preset): base values, per-frame and per-pixel equations, custom waves and shapes, and HLSL warp and composite shaders. The host draws one as a **preset module** (docs/adr/0006).
_Avoid_: NestDrop preset (NestDrop is one app that plays them), MilkDrop plugin (the Winamp visualiser, not the preset); preset alone (a module Preset is a set of parameter values)

**Preset module**:
A module the host builds from a MilkDrop preset and draws with its own MilkDrop renderer: its base values become parameters, its audio comes from the audio input, and a patch carries its text.
_Avoid_: shader module (that one runs an ISF or Shadertoy shader as it is written)

**Plugin module**:
A module the host builds from an FFGL plugin (a Windows DLL, such as Resolume's Extra Effects): it runs in the app's process in a GL context of its own, its parameters become ports and parameters, and a patch keeps it by its id, with a placeholder where the plugin is missing.
_Avoid_: shader module (that one is built from a shader's text)

**Shader module**:
A module the host builds from an ISF or Shadertoy shader, used unchanged: its inputs become ports and parameters, its passes run as the shader says, and a patch carries its text.
_Avoid_: plugin, effect (an Effect is any module with a picture main input and output)

**Shaders folder**:
By default the settings folder's `Shaders`, or another folder set in File > Settings, with a folder per kind (`ISF`, `Shadertoy`, `FFGL`, `MilkDrop`) that the host reads shader, plugin and preset modules from; the add menu's Shaders heading mirrors its subfolders as submenus. File > Scan and Import copies them in from elsewhere (docs/adr/0005). The Shader manager curates it.
_Avoid_: plugins folder, shader library (for other apps' folders)

**Shader manager**:
The pane (File > Shader manager…) for browsing and culling what the Shaders folder holds: by kind and folder, with search, a thumbnail for each, what's broken, and which patches, Groups and Presets use each one. From it you add one to the graph, hide it, mark it a favorite, move it between folders or delete it (docs/adr/0012).
_Avoid_: shader browser, shader library, plugin manager

**Hidden** (a shader, plugin or preset):
Left out of the add menu and its search, but kept on disk: a patch that uses it still opens and runs it. Hidden, and shown again, in the Shader manager.
_Avoid_: culled, disabled, deleted (Delete sends the file to the recycle bin)

**Favorite** (a shader, plugin or preset):
One marked in the Shader manager to be offered first: the add menu's Shaders heading has a ★ Favorites submenu, and the add menu's search lists favorites first.
_Avoid_: starred, pinned; favorites for the Perform view (that is the Perform view)

**Last import**:
The modules the latest File > Scan and Import brought in, kept in the Shaders folder's `library.json` until the next import that brings any in. The Shader manager's Last import filter lists only them; the Scan and Import dialog's Review in Shader manager opens the pane with it on, for culling right after a big import.
_Avoid_: new shaders, recent (a file added another way, File > Add shader, isn't in it)

**Shadowed** (a shader, plugin or preset):
A file in the Shaders folder whose module id another file already has: the first one found is the module, and the shadowed one is offered nowhere but the Shader manager's Broken list.
_Avoid_: duplicate (two copies of one file aren't always shadowed: different names give different ids), conflict

**Group**:
Several instances shown as one box in the node graph (Ctrl+G), with the Group ports and Controls chosen for it; double-click it (or Tab) to open it and edit inside, where its **In** box has a point per source wired in from outside, by the source's name, from which any number of wires can be dragged, Ctrl+Shift+G to ungroup. A wire dropped on the closed box gives the Group a new input: that source waits, on the box and in In, until it is wired to a box inside. A Group is a view: its instances keep their ids, wires, OSC addresses and MIDI maps, so the patch runs the same. Its id comes from the instances' pool (`group1`), and its Controls answer at `/lumensynth/<group>/<control>` too. The add menu's headings (Sources, Process...) are its **categories**, not groups.
_Avoid_: module group (a Group has no manifest), subpatch, macro, block, category (the add menu's headings)

**Swap**:
A Trigger on every Group, `/lumensynth/<group>/swap <name>`, that replaces the Group's inside with a Group from the Group library (or drag one onto it), as one live edit and one undo step. The Group keeps its id, name, position and the wires on its Group ports (by port id, else in order, so an FX send and return stay wired whatever the library Group's ports are called), so its Controls' addresses and MIDI maps keep working; Controls take the library Group's values.
_Avoid_: load (what Looks did: it renamed every instance), replace, recall (a Preset's)

**Group port**:
An input or output on a Group's box, standing for one port of an instance inside it; grouping makes one for each wire crossing the selection's edge, named after the inner port.
_Avoid_: inlet, outlet, pin, socket

**On controller** (the flag):
Whether the controller layout shows a control: a Group's Control marked `"on_controller": false`, or a module's parameter its instance marks off (`"on_controller": {"<parameter>": false}`), is left off the layout the generator makes and out of what the Layout document's builder adds with its Group or module whole. It is set in the app's page: right-click a parameter, or a Group's Control in the Group's panel > Allow on controller. It stays a Control or a parameter everywhere else and still answers over OSC and MIDI. It was a Control's `"touchosc": false` before the Layout document (still read).
_Avoid_: TouchOSC flag, hidden (a parameter the page hides: `shown_by`), Performance mark (the few an instance offers to play live)

**Control** (of a Group):
One parameter of an instance inside a Group, shown on the Group and in its Parameters panel under a name of its own (right-click the parameter > Show in Group controls). It is the inner parameter, not a copy: moving either moves both. Only this is a Control: a module's own setting is a Parameter (whose _Avoid_ lists *control*).
_Avoid_: promoted parameter, custom parameter, knob, exposed parameter

**Group library**:
The settings folder's `Groups` folder, where saved Groups live as files (right-click a Group > Save to Group library; `Layers/Layer FX` keeps it in a folder), beside the Groups that ship with the host (Layer FX, the retired Looks, and the Physics presets in `Physics/`: Newton's rings, Fresnel lens, Double slit, Thin film (still) and Wire mesh, each a real optical thing made of the modules the app has, #762; the moving soap film is the Thin film module, #763). The add menu's Groups heading and the Group library pane list them; placing one adds a fresh copy (new ids) at the click, onto a wire (wired through) or into an input port, and remembers which library Group and revision it came from. File > Import Group… and Export Group move one between computers as a file. A Look file reads as a Group with one output.
_Avoid_: template (a whole patch, #149), snippet, preset (one module's values), look library

**Tidy**:
Lays out the node graph's boxes: wires left to right, fewest crossings, then shortest wires. A Tidy is one ordinary step of the node graph's Undo (Ctrl+Z, Edit > Undo Tidy), which puts every box back.
_Avoid_: auto-layout, arrange

## Parameters

**Parameter**:
One setting of a module, held in real units (degrees, cycles, nanometers) with a range and a default.
_Avoid_: control (a Group's Control is a Parameter shown on a Group), knob, uniform

**Rate parameter**:
A parameter that sets a speed, such as Spin; the host accumulates it into a position so changing it never jumps. Setting Rotate folds Spin's position into it, so Rotate is always against the canvas (0 is upright).
_Avoid_: speed control

**Field-driven parameter**:
A parameter that also takes a wire, which varies it per pixel.
_Avoid_: modulation input, CV

**Glide**:
The host smoothing a parameter's change over time. Each float has a glide time, its module's unless the patch sets one (`/glide <s>` over OSC). A value sent to `/now` (or `/norm/now`) skips it and is there on the next frame, as a show controller's automation wants (#328).
_Avoid_: lag, slew, smoothing

**Weight**:
Inertia the host gives a parameter's changes, such as Geometry's position, rotate and scale: a change starts slowly, eases in and keeps its momentum, where a Glide moves at full speed from the start.
_Avoid_: smooth transform, damping, easing

**Modulator**:
A moving source the host attaches to a parameter, such as an LFO, an audio band or a MIDI control, that varies it over time for the whole picture.
_Avoid_: automation, CV, modulation input (a field-driven parameter varies it per pixel)

**Once** (an LFO shape):
One pass of a Modulator, from the bottom of its swing to the top over one period, started by its Start trigger (`<param>/mod/start`), then held at the top until the next Start. Loop (the rising saw) and Bounce (the triangle) are the shapes that repeat.
_Avoid_: one-shot, envelope

**Restart on the bar**:
A Modulator's cycle starting again at phase 0 on each bar line of the Master clock (one longer than a bar, on every bar line its length reaches), against running free at its speed. Set for the whole patch on the Master clock, and per Modulator (clock, bar or free); a Once's Start waits for the next bar line under it.
_Avoid_: retrigger, reset, quantise (a Trigger's quantise waits for a point; this moves the phase)

**Range** (a parameter's Min and Max in a patch):
The part of a float parameter's own range, Min to Max, that a patch narrows it to for one instance, set in the Parameters pane's Min/Max view: its slider, MIDI CCs and OSC `/norm` cover Min..Max along its curve, a value outside it is clamped, and its Modulator's Depth and Window are shares of it. A Group's Control shares its parameter's Range. The module's whole range by default, and then nothing is written to the patch.
_Avoid_: limits, window (a Modulator's Window is inside the Range), bounds

**Window** (a Modulator's Min and Max):
The part of a parameter's range, Min to Max along its curve, that its Modulator's value is rescaled onto, so the modulated value never leaves it; the whole range by default.
_Avoid_: clip, limits (it rescales rather than clips)

**Measurement**:
A number an input keeps up to date, such as a Tracker's x, an audio band, a DMX channel or a Media's time remaining.
_Avoid_: signal, reading, sensor value

**Follower**:
A Modulator that follows one Measurement, with gain, attack and release.
_Avoid_: envelope follower (it follows more than audio), signal

**Tracker**:
A module that measures the picture wired into it, such as where the liquid in a dish is and how much of it there is, and publishes those Measurements.
_Avoid_: detector, blob tracker

**Trigger**:
A one-shot action rather than a value, such as Take, a Group's Swap or tapping the tempo, fired by a button, a MIDI note or OSC.
_Avoid_: event, cue (a point on a Show that fires Triggers), bang

**Preset**:
One instance's saved parameter values, recalled onto that instance or another of the same module. Every module also has the built-in Default Preset: its starting values. File > Export presets… and Import presets… move them all between computers as one presets file; importing renames a name in use ("Red spiral (2)") and overwrites nothing.
_Avoid_: look (a whole chain), patch, scene

**Copy values to** / **Swap values with**:
One instance's parameter values, modulators, field depths and per-beat rates given to another instance of the same module, or traded with it, as one undo step (`/lumensynth/<instance>/copy_to <other>`, `.../swap_with <other>`). Never wires, names, Ranges, glide times or Bypass. Named apart from a Group's **Swap**, which replaces the Group's inside with a library Group.
_Avoid_: swap (a Group's), copy alone (Ctrl+C copies boxes), duplicate

**Copy settings** / **Paste settings**:
The same state as Copy values to carries, copied from one box and pasted onto every selected box of its module, as one undo step. Always said with "settings": Copy and Paste alone (Ctrl+C, Ctrl+V) are for whole boxes. The host keeps what was copied, as it was then, until the next Copy settings, across patches. **Copy parameter settings** / **Paste parameter settings** are the same for one parameter: its value, modulator and Range (Min/Max), onto any parameter of its type, kept inside that one's own range.
_Avoid_: paste values, clipboard (the computer's, which holds copied boxes)

**Reset to defaults**:
An instance made as a new one of its module starts: every parameter its default, modulators and field depths removed, and its Ranges and glide times back to its module's, as one undo step (`/lumensynth/<instance>/defaults`). Not a reset (`/lumensynth/<instance>/reset`, #652), which puts it back to the patch as saved, the show's home; that address was there first, so this one has its own word and address.
_Avoid_: reset (the patch as saved), clear, init, recall Default (the Default Preset sets the same values but isn't a step of Undo)

## Light

**Light**:
The light a light-based module models: a laser, two spectral lines, a band, or white light at a color temperature.
_Avoid_: source (ambiguous with Resolume's sources), illuminant

**Stage white**:
The host's color temperature for white light, set to match the venue's lighting rig; every module's white follows it unless an instance overrides it.
_Avoid_: white point, white balance

**Reflected** (Interference's):
Interference's switch for light reflected from a thin film rather than seen through it (Interference 0.3.0): the film's front surface turns the light over, half a wave at every wavelength, so where the path difference is 0 the beams cancel and the thinnest film is black, and every color is the complement of the one seen through. A Path offset of half a wavelength does that only at that one wavelength.
_Avoid_: phase flip, inverted (that is the picture's negative, not this)

**Thin film**:
A module that makes a soap film that moves: its output is the optical path difference the film's thickness makes (2 × 1.33 × thickness), a gray picture in micrometres that Interference's Path reads in nm at its default Path scale, so Interference's Light gives it a soap film's colors, black where it has thinned away with Interference's **Reflected** on (scoobiekw/MagicLumenSynth#763). The film drains under gravity, thinnest at the top (**Drain**, along the **Gravity angle**), and swirls (**Swirl**, at the size **Scale** sets). It is stateless, worked out afresh each frame, so it loops seamlessly, once every 1/**Speed** minutes, and has no wake. It is stirred two ways that add together: the **Stir field**, a field wired into Swirl, stirs it where the field is bright; and the **stir point** (**Stir X**, **Stir Y**: one XY pad on a controller) is a vortex that follows it. A still film or Newton's rings is a Preset of other modules, not this one.
_Avoid_: soap bubble (a bubble is curved; this is a flat film), thin-film interference (the physics Interference draws, not this module)

## Time

**Master clock**:
The tempo source the host follows, chosen by a priority order: network sources first, then local ones, then tap tempo.
_Avoid_: sync, transport (the show position)

**Global Quantize**:
When what waits for the Master clock lands (a Take, a crossfade's Auto, a Matrix's routing): Now, on the next Beat or on the next Bar. One for the patch, saved in it; a Router or Mixer follows it while its own Quantize is Global, the default, or has one of its own. A patch from before it keeps the Quantizes it had.
_Avoid_: default quantize, launch quantize

**Timing**:
The controller's popout for the Master clock, opened by a button left of the crossfader that shows the Global Quantize: that Quantize, the tempo by 1 BPM, ÷2 and ×2, Resync, and the beats in a bar. Tap, with the tempo, stays on the strip, right of the crossfader. The only Quantize on the controllers.
_Avoid_: tempo page, clock panel

**Link**:
Ableton Link: a network clock source that shares tempo and bars with other Link apps. It leads only while another Link app is in the session, and the host's bars line up with Link's.
_Avoid_: Ableton sync, network clock (Pulse, Resolume and rtpMIDI are network sources too)

**Transport**:
The show position, in seconds, that a Show and Media follow: it plays, pauses, locates, loops and runs at a rate. It is separate from the host's own time, which never jumps, and from the Master clock. A show controller such as Chataigne drives it over OSC (`/lumensynth/transport/...`); a Media with **follow** on plays where it says (#327).
_Avoid_: playhead (the Transport's position as drawn), timecode (one way to show or follow it), master clock

**Show**:
A patch's timeline: tracks that match a Compositor's inputs, in its Z order, each with Clips, keyframes on Parameters and Cues, played on the Transport. Deferred (ADR 0009): a show controller such as Chataigne runs the show, and the patch keeps the `show` name reserved for it.
_Avoid_: scene, sequence, project, cue list

**Clip**:
A span of a Show's track during which one chain feeds that track's Compositor input; off its span, the chain is idle.
_Avoid_: look (a saved chain), media (the module that plays a file), cue

**Cue list**:
Cues played in order, by themselves or with Go, kept in the patch (**View > Cues**). A cue list can be launched by itself, or played by a cue of another list, and the same list can be played in several places; it can never contain itself. Lists run side by side; of two that need the same Bus router or the same Media, the one started last takes over and the other stops. It works the Media and their Bus routers from outside, by their own parameters and Triggers; no module knows of it (ADR 0020, 0021).
_Avoid_: playlist, queue, Show (a timeline), stack

**Master list**:
The Cue list that the main Go and Back drive: the first in the pane, one in every patch that has cues. Otherwise it is a list like any other.
_Avoid_: main list, show list, parent list (any list that plays another)

**Nested list**:
A Cue list as played by a cue of another. Go steps through its cues before moving on in the list above it, and it ends when its last cue ends with Next cue.
_Avoid_: sublist, subcues, child list, group (a **Group** is instances in one box)

**Place** (of a Cue list):
The cue a Cue list is on: what its Go and Back count from, Back being Go in reverse. Each list has one of its own, and keeps it when another list takes over from it; Reset puts it back to the start and leaves the screen as it is.
_Avoid_: playhead (the Transport's), position, cursor

**Launch**:
Starting a Cue list at its first cue, or any one cue, out of order: from the pane, a controller, MIDI, OSC, or the Bus router button of the input it plays on. Launching another list leaves the Master list's Place where it was, so its next Go carries on from there.
_Avoid_: trigger (a **Trigger** is one action), jump, fire

**Cue**:
In a **Cue list**, one of its entries: a Media, on the Bus router it plays on, or a Nested list, and what happens at its end: the next cue, a loop (of the whole list, for a Nested list), or its last frame held. On a **Show**, a point that fires Triggers, such as a Take, a Swap or playing Media, and can hold the Transport there until Go.
_Avoid_: scene (a cue recalls no saved state), trigger (what a cue fires), marker

## Inputs and outputs

**Live input**:
A picture arriving in real time from outside, over NDI, OMT, Spout, Syphon or a webcam, brought into a patch by one of the host's input modules.
_Avoid_: camera feed, source (ambiguous with Resolume's sources)

**Keep Open**:
A source module's toggle for its Live input, on by default: while the module is idle its receiver stays open and receiving, so a cut to it is instant (a UVC camera can take seconds to open). Off, an idle module closes its receiver, saving what receiving costs (an NDI receive decodes on the CPU), and opens it again when it comes on air or is previewed, so the cut waits for the open and its first frame (scoobiekw/MagicLumenSynth#639).
_Avoid_: standby, warm source

**Media**:
A source module that plays a video, audio or still file, or a folder of numbered images (#218). The host owns its play head, which runs free until a Show's Transport exists for it to follow, at a speed (negative plays backwards) between in and out points, looping, ping-ponging or once. Intra-frame video (Motion JPEG, DXV, HAP, ProRes) plays backwards and scrubs instantly; long-GOP video (H.264) does both slowly. It publishes its total run time and time remaining, in seconds, as Measurements, and plays an audio file to the host's audio device. Its **off air** choice says what it does while it isn't on air: stop (wait at its start), pause (hold its place) or continue (play on unseen, the default) (#904).
_Avoid_: clip (a span on a Show), player, movie

**Countdown**:
A source module that counts down to a local time as text over a transparent canvas, showing no unit it doesn't need (`5:06`, then `6`), then an end message (Happy New Year by default, on one line or several) from zero on (scoobiekw/MagicLumenSynth#571). Its text is drawn in an installed font only when it changes; on each of the last ten seconds a pulse grows it, flashes it, and moves its `pulse` Measurement, so a Trigger from that fires ten times. The message comes in with its **Entrance** (a pulse that grows it in, a coin-like spin, both or none), which **Test entrance** plays off air, leaving the Measurements to the real clock. A picture wired to its Picture input fills the letters of the message, the numbers or both; that isn't its main input, so it is still a source.
_Avoid_: timer, clock (the master clock), text module

**TextPlus**:
A source module that draws several lines of text over a transparent canvas, with simple markup typed in its text: `**bold**`, `*italic*`, `__underline__`, `[red]colored[/]` (a color by name or `[#ff8800]`), and `# ` or `## ` before a line to make it bigger (`lumensynth/text_plus.py`). What isn't a pair is drawn as typed, and a backslash draws a mark itself. Its text is a multiline parameter, so it is typed in a text box and set over OSC like any other.
_Avoid_: text module, rich text box, title generator

**Audio In**:
A source module that listens to one audio device of its own, an input or what an output device plays (scoobiekw/MagicLumenSynth#384). It captures in stereo, and what it publishes and draws is the left channel's. It publishes `<name>/level`, `low`, `mid` and `high` as Measurements, its three bands set by four edges, and draws them as pictures: Bands (red low, green mid, blue high, alpha level), Spectrum and Wave, in the layouts ISF and Shadertoy shaders read their audio in; an FFGL plugin's FFT buffer wired from it gets its whole spectrum. "settings" listens to the device chosen in the Audio settings, the host-wide audio input whose `audio/*` Measurements MilkDrop presets read when no Audio In is chosen.
_Avoid_: microphone, audio module, audio source

**Raw sample tap**:
An Audio In's last few seconds of samples, left and right, at its device's rate, kept in Python for features that need the sound itself, such as audio embeddings; nothing in the graph reads it.
_Avoid_: audio buffer, recording

**Output**:
One of the host's modules that sends a picture from a patch to other visual software; a patch can have several. Video Out sends over the platform's video system (Spout on Windows, Syphon on macOS), NDI Out and OMT Out send it as an NDI or Open Media Transport source on either, and Full Screen shows it on a display. It sends the canvas size, except when wired straight from a Viewport Out or a Combine: then that module's own size. A frame larger than what carries it takes (16384 px a side over Spout, 7680 × 4320 over OMT) isn't sent, and the Output says why. An Output's sender name is what receivers list it as (NDI and OMT show it as "COMPUTER (name)"); two Outputs can share a name only over different systems.
_Avoid_: sender, sink, destination

**Blackout**:
The host's master switch that fades every Output's picture to opaque black over a number of beats of the master clock (File > Settings; 0 cuts), and back on a second press (scoobiekw/MagicLumenSynth#433). It acts where the Outputs encode their frames, so the patch, its previews and the Viewers keep running. Ctrl+Shift+B (also with a projector window or a Full Screen in front), `/lumensynth/blackout` and the TouchOSC layout's button toggle it; the header shows a badge while it is on or fading. It is never kept in the patch. A Viewport Out's or a Combine's own `blackout` parameter is that Output's alone, and is kept.
_Avoid_: kill, master fade

**Viewport Out**:
An Output that takes parts of its input pictures, each its **viewport**, and places them on an output of its own size (#64): a projector, an LED wall processor or a screen, and its **feed**, both at once. One Viewport Out is one output. Use it for part of the canvas, and Full Screen, Video Out, NDI Out or OMT Out for all of it (docs/adr/0019). It was called the Mapping until scoobiekw/MagicLumenSynth#971, and what is saved and addressed still is: its module id (`mapping`), so a box's id and OSC address (`mapping1`), the `map_*` edits, the default sender name. Its surfaces and masks together are its **mapping** (the patch's `mapping` field, a `.lsmap` mapping file), and fitting a picture to a surface with them is **projection mapping**.
_Avoid_: Mapping (the box), mapper, warp output, projector output

**Feed**, **Send over**:
What a Viewport Out sends to other software or the network beside a screen (#976): its **Send over** (`send_over`) picks this computer's own system (Spout or Syphon; kept as `host`, so a patch made on one sends on the other), NDI, OMT or nothing, under its sender name. Absent from a patch it is the computer's own; the Outputs window's guide starts one it adds for a screen on nothing. The choices are `sends.FEEDS`, so another system is added there. A Viewport Out's **On** covers its **Projector window** and its feed (the `map_on` edit; `feed: false` in its mapping while off).
_Avoid_: protocol, output type, sender (that is its name)

**Surface**:
One region of a Viewport Out's input placed, warped, on its output; later surfaces draw over earlier ones. Each has its own `opacity` and `visible` parameters, `<surface id>_opacity` and `<surface id>_visible`.
_Avoid_: slice, layer, quad

**Padlock**:
A surface's `locked` field, saved in the patch (#957): the Outputs window's hands can't change that surface (drag, nudge, typed value, Delete, its eye), while OSC, MIDI, the keystone, camera mapping, the blend helper, and mapping files still can, and Undo takes those back. Turning a padlock, the **Viewport Out**'s lock or **Lock keystone** on or off is a step of the Viewport Out's Undo. The **Viewport Out**'s own lock (#465) holds every surface and mask there the same way, its viewports in **All outputs** too, but not its **Keystone**, which has a lock of its own.
_Avoid_: freeze, protect

**Fit to a surface**:
A Viewport Out's switch (`fit` in its mapping, #973): whether its picture is fitted to the thing it lands on. On, its surfaces, masks, keystone, blend map, black level, blend check and outlines are all drawn. Off, its first surface alone is drawn straight over the whole output, black past the picture's edge (`mapping.drawn()` is the one place that says so), and the Outputs window offers none of the rest; nothing stored is cleared. A new Viewport Out starts with it off.
_Avoid_: warp mode, projector mode, straight mode

**Viewport**:
The part of the picture an output shows: a Viewport Out surface's four corners, frame-relative (`regions.py`; a surface's `from`). The Outputs window shows and sets it as X, Y, W and H in canvas px, typed or dragged (#972, #974): an edge moves alone, and a corner keeps it in the shape of its output unless **Lock shape** is off or Shift is held. **Fill canvas** makes it the largest part of the canvas in that shape, so the output has no black bars and nothing is stretched; an output larger than the canvas starts so. Only Viewport Out has one (docs/adr/0019). A **1:1** viewport is one canvas pixel to one output pixel: kept as the surface's `pixels` [x, y], its top-left in canvas px, from which the viewport is worked out in one place (`mapping.placed()`) from the output's size and the picture's, so it stays on its pixels as either changes, and they are copied, not sampled. Only a surface drawn filling its output straight can be 1:1, as every one is with **Fit to a surface** off; resizing it, bending it or the blend helper turns that off.
_Avoid_: input region (its name until #971), slice, crop (a Geometry's); pixel-perfect, native (for 1:1)

**Corner pin**:
A surface's four corners on the output, mapped with a true perspective (homography), so flat faces stay flat.
_Avoid_: quad warp; keystone (that is the whole output's)

**Keystone**:
A perspective correction of a whole Viewport Out's output: drag the four corners of its keystone frame (at first the output's corners) and every surface's corner pin and every mask point moves by the same homography (#305). It changes the surfaces themselves, so there is no second layer to keep in step; Ctrl+Z undoes it, and Reset frame only puts the frame back. The frame is kept in the Viewport Out's mapping, so the patch, Swap and mapping files keep it (#314). The **Viewport Out**'s lock leaves it free; **Lock keystone** (`keystone_locked`, kept on the box in the patch) stops the pane's hands moving it, not OSC or a controller.
_Avoid_: output pin, master pin

**Mesh warp**:
A grid of rows x columns points inside a surface's corner pin, kept in the pin's own unit square so moving a corner carries it; flat (folding at the points) or smooth (curving through them) (#69). Its rows and columns are evenly spaced in the picture until one is added or removed by hand on the Outputs window's stage (#961).
_Avoid_: grid warp, bezier warp

**Bend**:
Setting a surface's **Mesh warp** for a curved screen from how far each edge bows (left, right, top, bottom, outward positive): each edge an arc, the middle following smoothly (#307). The points can be fine-tuned by hand after; Bend again replaces them.
_Avoid_: curve warp, cylinder mode

**Weld**:
Corners of different surfaces joined so they move together; snapping only puts a corner on another, a weld keeps it there (#69).
_Avoid_: link, glue

**Soft edge**:
A surface edge feathered to blend with an overlapping projector: a share of its viewport (`soft`: left, right, top, bottom) across which the picture fades out through the Viewport Out's **blend curve** (`blend_power`, `blend_luminance`, `blend_gamma` and a gamma per channel), so two projectors' opposite soft edges add up to even light (#70).
_Avoid_: edge blend (for one edge), feather (that is a mask's)

**Black level**:
A Viewport Out's `black_level`: light added outside its soft edges, so the overlap's two projectors' black doesn't show as a gray band.
_Avoid_: black compensation, pedestal

**Blend check**:
A Viewport Out's `blend_check`: a flat white, gray or black drawn through its surfaces' soft edges in place of the picture, so an overlap shows on the wall without content in the way (#304). White or gray should look even across the overlap; black shows only **Black level**.
_Avoid_: white mode, solid edge

**Blend map**:
A Viewport Out's weight per output pixel, 0 to 1, made from a **Scan set** for overlaps that **soft edges** can't describe: three projectors over one point, or a share that overlaps only part of a neighbor's side (#365). Each projector's weight is its distance to the edge of its part, over the sum of every projector's distances at that point (Raskar et al.), so the weights at one point add up to 1. It dims the picture through the same **blend curve** as a soft edge, and **Black level** stays off where it dims. It is kept in the mapping (`blend_map`, a 16-bit gray PNG), so mapping files carry it.
_Avoid_: blend mask, alpha map, weight map

**Blend helper**:
The Outputs window's tool that sets several Viewport Outs' viewports and soft edges for a row or grid of projectors with a given overlap, in projector px across and down (default 15 % of a projector). Before you apply it, it previews each Viewport Out's part of the canvas and says when an overlap would stretch the picture: **Fit overlap** and **Fit canvas** keep its shape. Unmatched projectors (Viewport Outs of different sizes) in a row or column each get a part sized by their own px, or by their picture's size on the wall when you give it (**On the wall**, in cm say), so every one keeps square pixels (#352).
_Avoid_: blend wizard, auto blend (that is camera calibration's)

**All outputs**:
What the **Outputs** window opens with (#974): one input picture (the one most surfaces take, unless another is picked) with every Viewport Out's viewports drawn over it, each outlined in its own **Viewport Out color**, their **Overlaps** shaded and the gaps left dim (#290). It reads and edits the Viewport Out instances themselves: there is no module behind it, and each output keeps its own Viewport Out (docs/adr/0011). A double-click on a viewport, or on a row of the **Output list**, opens that one; its **All outputs** button and Esc step back out.
_Avoid_: Canvas view, Canvas pane (a pane of its own until #974), combined mapper, stage view, advanced output

**Viewport Out color**:
A Viewport Out's own color (`colour`, an instance field kept in the patch, like a box's `position`), which **All outputs** and the coverage view of a **Scan set** draw it in. A new Viewport Out gets the first color of the palette no other Viewport Out has. Mapping files don't carry it: it is the patch's, not the calibration's.
_Avoid_: tint, label color, Mapping color (its name until #971)

**Overlap**:
Part of an input picture that surfaces of two or more Viewport Outs both show, where their **Soft edges** should meet so the projectors' light adds up to even. **All outputs** shades each one; where no Viewport Out shows the picture is a gap.
_Avoid_: blend zone, blend area, coverage (a field's, see **Coverage**)

**Overlap picture**:
The host's picture of an input picture, at reduced size, saying per pixel how many Viewport Outs show it and which: what **All outputs** shades **Overlaps** and gaps from. It is worked out per pixel, not by intersecting rectangles, so any region shape (later, a 3D model's UV outline) and, later, masks can count in it.
_Avoid_: coverage map, coverage (a field's)

**Scan**:
Projecting calibration patterns (white, black, Gray code and its inverses) from one Viewport Out and capturing them from one camera view, to find which projector pixel lights each camera pixel (#309, #341). Its result is a **Correspondence map**.
_Avoid_: calibration (that is the whole process), capture (a single frame)

**Correspondence map**:
A **Scan**'s result: for each camera pixel, the projector column and row it saw, with a confidence mask of where that was clear. A surface's four corners dragged on the camera picture are turned into its corner pin and **Mesh warp** from it, so the surface looks flat from the camera.
_Avoid_: lookup table, pixel map

**Scan set**:
Several projectors scanned in turn with one camera that stays put (#363). Each projector shows the patterns while the others are black. A projector here is a Viewport Out, or one surface's part of a Viewport Out's output (a splitter's tile). A first pass flashes each one white to find the ones the camera sees. Their **Correspondence maps** share the camera picture, so where two or more decoded is an overlap, and where none did is a gap. With "Faster" ticked (#366), projectors whose light doesn't overlap on the camera picture show the patterns at the same time, in passes (a row takes two: odd, then even); each camera pixel goes to the projector whose white flash lit it.
_Avoid_: multi-scan, batch scan

**Target**:
In camera mapping, a quad on a **Scan set**'s camera picture that one picture should fill, shared by the projectors that light it (#364). Each projector gets a surface for it: the largest rectangle of the picture that the projector covers (its viewport), aimed at its part of the target, with soft edges where neighbors overlap.
_Avoid_: screen (that is a display, or the real surface), zone

**Mask**:
A shape on a Viewport Out's output, after the warp, that blacks out its inside (or, inverted, keeps only its inside), with a feather, an on/off and rounded (bezier) points (#71). Moving a surface never moves a mask. What it leaves of each pixel is the mask's own coverage, not a field's **Coverage**.
_Avoid_: matte, cut-out

**Projector window**:
A borderless window showing a Viewport Out or a **Combine** full screen on a screen of its own, found again by position and size, then size, then name; with none of those connected it opens as an ordinary window (#67). An LED processor or any other screen gets one too, so what the app shows says "its window", and **View > Output on a screen** opens it (#974); the code keeps this name (`projectors.py`).
_Avoid_: output window, Full Screen (that is the Full Screen Output's window)

**Output list**:
The list beside the Outputs window's picture (#967, `projector_list.py`, `page/projectors.js`), a row for each Viewport Out and **Combine**, whether its **Projector window** is open, closed or not yet on a screen. A Viewport Out's row also has its **Viewport Out color**, its lock, **Edit mode** and the test card, and in **All outputs** solo and hide, which change that view alone and aren't saved. Its screen menu, On and blackout change the Output's own settings, so they work while editing is locked. A Viewport Out's On covers its window and its **feed**, and shows a dash while only one of them is on; a Combine's is its window. Its picture menu, its ✕ and **+ Add output** (`new_output.py`, #975) rebuild the patch, so the edit lock holds them. After these rows comes one for each Output that sends the whole picture (Video Out, NDI Out, OMT Out, Full Screen), with where it sends, a Full Screen's own On, and its **Place on canvas**, which puts a Viewport Out in its place on the same screen so that what it shows can be placed (`new_output.place_edits`). A row says when its picture is on a screen through a Full Screen. The screen menu and on/off of a row are on the module's card in Parameters too. **Ctrl+Shift+D** (`/lumensynth/fullscreen/toggle`) switches off every projector window that is on and every Full Screen, and the next press the same ones back on.
_Avoid_: projector list (its name until #971)

**Outputs** (the window):
The pane (View > Outputs) where outputs are placed and fitted, on one stage: **All outputs**, every viewport over the picture, or one output open, with its surfaces, viewports and corner pins. The **Output list** stands beside either, and the picked output's settings on the other side (#974, docs/adr/0019). Its Undo takes back what was done in it, newest first, on any output (#977).
_Avoid_: Mapping pane, mapping editor (its names until #971), Canvas pane (part of it since #974)

**Combine**:
An Output that tiles several Viewport Outs into one output for a splitter or wall controller, whose outputs are locked together where a GPU's are not (#197): input n is tile n, laid out as a grid (`columns` × `rows`, left to right then top to bottom; the default 2 × 2 over 3840 × 2160 is a UHD to 4 × 1080 wall controller) or as custom rectangles. Each Viewport Out is drawn at its own size into its tile, so its blackout, test card and edit overlay stay in its tile and nothing it does spills onto the next projector. Its `identify` shows each tile's number and what feeds it.
_Avoid_: mosaic, splitter (the hardware), multiview

**Tile**:
One rectangle of a **Combine**'s output: what one output of the splitter shows, so one projector.
_Avoid_: region (a Viewport Out's viewport), quadrant

**Edit mode**:
A Viewport Out's `edit` toggle: every surface's outline and corner handles drawn into its own output, the surface selected in the Outputs window highlighted, and a round pointer where the mouse is over its Output view, or over its viewport in **All outputs** (#962, #974), so you align by watching the wall (#68).
_Avoid_: overlay mode, calibration mode

**Test card**:
A Viewport Out's `test_card` toggle: a grid, circles, color bars and the Viewport Out's name and output size, shown on its output in place of the picture, masks still applied (#68, #71). Each surface shows the whole card through its corners and mesh, at full strength, so it follows a corner as it is dragged; the output's own edge shows faintly round them.
_Avoid_: test pattern, test image

**Test grid**:
A source module for setting up several projectors: test patterns at the canvas's size, one at a time by its `pattern`: the grid, color bars, a gray ramp (eleven steps, rising across the top half and falling across the bottom), full red, green or blue, or a two-color checkerboard for LED walls, its tiles `tile_width` x `tile_height` canvas px (176 x 176 unless changed) counted from the top left corner, with lines and, by its `labels`, a name on each: `A1` (column letter, row number), `1.1` (column, row) or none. The grid is true squares on a flat background (`squares` of them down the canvas's height), heavier lines through the center, a border at the canvas's edge and, with `circles` on, circles a canvas height across (one in the middle and more side by side out to both edges, cut off where the canvas ends); its `lines` fades to 0 to leave the background alone for judging the blend. It is wired into Viewport Outs like any picture, so it goes through their viewports, soft edges, blend maps and corners, and blended projectors show one continuous pattern. Unlike a **Test card**, it covers the whole canvas rather than one Viewport Out's surfaces, and it is a module in the patch, not a toggle on a Viewport Out.
_Avoid_: test card (the Viewport Out's), alignment grid

**Projector wizard**:
The Outputs window's steps that put a Viewport Out on a projector (Picture, Screen, Aim, Fit, Done), called the guide in the pane: its **Guide** button opens it (#963, `page/mapwizard.js`). The step comes from the patch's state, so closing it loses nothing.
_Avoid_: setup wizard, blend wizard

**Composition**:
The picture a patch sends to its Outputs.
_Avoid_: master, final output

**OSCQuery**:
The host's parameter tree served over HTTP on TCP 9109 (`oscquery.py`; 9012 until 0.3.22), for show controllers such as Chataigne: every parameter's OSC address with its type, range and choices, its value streamed over a WebSocket while a client listens, and paths added, removed and renamed as instances come and go. Values are still set over OSC on 9010; it is read-only.
_Avoid_: OSC feedback (the values sent back to controllers over UDP on 9011)

**Web controller**:
The controller page the host serves to tablets and phones on TCP 9110 (`web_controller.py`, MagicLumenSynth#684; 9013 until 0.3.22), opened from the QR code in File > Settings > Web controller: the Perform view, Tap and the PTZ cameras, over a WebSocket. Its link carries a **pairing code**; a page without it is refused. Its control messages go the OSC server's way; its feedback is its own (one sender thread), not OSC feedback.
_Avoid_: web remote, browser controller

**Now playing**:
The list of the running Media with their total run time and time remaining (`now_playing.py`, MagicLumenSynth#905): those on air first, then those playing on off air. It shows in the Now playing pane (View > Now playing) and on the **Now playing page**, which others in the production open on their own devices (TCP 9111, `now_playing_page.py`; File > Settings > Now playing page). The page can only be read: it has a server and a code of its own, and takes no controller's place. Its lines are Media; people may call them clips, but a **Clip** is a span on a Show.
_Avoid_: clip list, cue list, viewer page (a **Viewer** is a module)

**Stage timer**:
A read-only page for someone on stage (`page/timer.html`): one Countdown's time left, filling the screen, over the time of day. It opens from the Now playing page, on the same server and code, and sends no picture: the device draws the digits and counts on by itself if the network drops.
_Avoid_: countdown (the module), clock

**Controller window**:
The Web controller's page in a window on the computer the app runs on (**Window > Controller**, MagicLumenSynth#906; a tab when the app is in a browser), to play with the mouse or a touch screen. It only plays: the host refuses its edits whatever Allow editing says. Served to this computer alone while the web controller is off, and takes no tablet's place, as the layout editor's window.
_Avoid_: operator mode, controller pane (a pane is one of the app's own: **Layout**)

**Served layout**:
The running patch's TouchOSC layout as the app serves it to TouchOSC itself (`touchosc_serve.py`) and to the Web controller (`served_layout.py`, MagicLumenSynth#721): made once for both, again only when what it shows changes, at a version both get; a client is sent the whole layout, or the controls that changed since its version. Unlike File > Export TouchOSC layout, nothing is saved.
_Avoid_: live layout, pushed layout

**Layout document**:
The controller layout a patch carries as its versioned `"controller_layout"` section: its fixed canvas (1024 x 768 by default, scaled to fit, never reflowed), its pages and their widgets (docs/adr/0016, docs/controller-layout-document.md; MagicLumenSynth#688: its format and warnings are built, `lumensynth/controller_layout.py`; the layout served to both controllers is arranged by it, `lumensynth/layout_tree.py`; and the builder edits it, `lumensynth/layout_builder.py`: a widget moved, resized, removed, rebound or added for any parameter of the patch, a tab or page regenerated; the rest to come). The Web controller draws it; the TouchOSC layout is compiled from it, one way, getting what TouchOSC can express. Edited in the Web controller's edit mode, the builder (**Window > Layout editor** on the computer the app runs on, or **Edit layout** on a tablet's page while File > Settings > Web controller > Allow editing is on, which it is not as the app starts, nor after 30 minutes with no edit; never while an Output is on air, which for the builder is one shown on a display or received over NDI or OMT; each edit is a step of the patch's Undo).
_Avoid_: layout (the window's panes: **Layout**), .tosc (one output compiled from it), template (a **Page template** is one page of it)

**Widget kind**:
One of the fixed set of controls a Layout document's widgets are made of (fader, XY pad, joystick, zoom rocker, choice row or grid, button, preset, crosspoint, Salvo, tab row, label, mark fader, mark XY pad, Destination panel, XY router, Viewer tile, thumbnail button, Group picker, and the container, which holds widgets and is a module's card), each with its settings. A widget's behaviour comes only from its kind, which the renderers own; the document never holds code. A kind may be web-only: TouchOSC gets a labelled placeholder or nothing.
_Avoid_: control type, component, script

**Generated page**, **edited page**:
A Layout document's page is generated (rebuilt from the patch whenever what it shows changes, as the TouchOSC export always was) or edited (kept as the user left it). Moving, resizing, binding, adding or removing a widget makes it edited; "regenerate this page" makes it generated again, throwing the edit away (an overwrite, never a merge). Its title, menu, order and color change without either. On a page with tabs each tab is generated or edited apart, and what shows on every tab (Perform's strip) apart from them: an edit to a widget makes edited the tabs that show it, so the Composition tab edited leaves A1 generated, and a tab can be regenerated alone.
_Avoid_: auto page, custom page, locked page

**Page template**:
A Layout document's page that several tabs share: each tab names a Group (Side A, Side B) or a Matrix router output (the Source panel's), and the page's widgets bind to "this tab's" one, so one edit changes every tab. A widget may also show on some of the page's tabs only, with an address for each (the Perform page, whose tabs each show their own modules' cards).
_Avoid_: shared page, copy, Group (the tab's context, not the page)

**Destination panel**:
A Widget kind bound to one Matrix router output, as the Source panel's pickers play: that output's Filter's Sources as a 5x5 grid, the routed one lit, Take and the Feedback hold as the Matrix requires, the Sources after 25 in a row, and the routed input's Performance marks. The Source panel read from today's layout has those as widgets of their own instead (a crosspoint for each place, a mark fader or mark XY pad for each mark), so each can be moved.
_Avoid_: router panel (the hardware), Source panel picker (one use of it), Matrix grid (the pane's)

**Unbound widget**:
A widget of an edited page whose instance, parameter or Group is gone: it stays where it was, grayed, its old address shown in the builder and inert on stage, and binds again if the address comes back. Not stored: it is what its binding resolves to.
_Avoid_: broken widget, orphan

**Unplaced tray**:
The parameters the generator would have put on an edited page (the Layout document's `"unplaced"`): nothing lands on an edited page by itself; the **Library**'s "Not on a page yet" lists them to drag on.
_Avoid_: inbox, new controls

**Hidden page**:
A Layout document's page that neither controller shows, and that keeps what is on it: hidden alone, or with every other by Start from blank, which leaves one empty page of the user's own (scoobiekw/MagicLumenSynth#846). Shown again from Pages…, by Undo, or as it is regenerated. Not deleted, and not cleared (which empties a page that stays shown).

**Library** (the layout editor's):
The panel beside the page that holds every control a Layout document's page can have, browsed by where it sits in the patch (a Group, its modules, their controls), filtered by type, searched, and added by dragging or tapping: a Group whole, a module whole, or one control (scoobiekw/MagicLumenSynth#845). Not the Group library or the Patches library, which are always named in full.
_Avoid_: palette (the colors), Add… list, toolbox

**OSC monitor**:
The pane (View > OSC monitor) listing the latest control messages from outside the page: OSC messages, and MIDI and game controller controls through their mappings, each marked applied or ignored with the host's reason (`messages.ControlMonitor`, MagicLumenSynth#145). The page's own edits aren't listed. A stream to one address is one line with a count, and the host keeps them only while the pane is open.
_Avoid_: OSC log (the OSC server's short summary in the status line)

## Performing

**Effect**:
Any module with a Picture input and a Picture output; it can sit anywhere in a chain, including after a Mixer.
_Avoid_: filter, FX

**Bypass**:
The host's off switch on a module, the parameter `bypass`: while on, the module does no work and its main input goes on to its main output untouched (a source gives nothing). Every module that draws has it except an Output. It is kept in the patch, not in a Preset. An instance whose module is missing when its patch opens (a shader whose file is gone and whose text the patch doesn't carry, a module this build lacks) opens bypassed, its error saying what is missing, while the rest of the patch runs (scoobiekw/MagicLumenSynth#430).
_Avoid_: mute, disable, solo; Mix at 0 (an Effect at rest: not drawn either, but its memory starts empty when it comes back, and it still draws while another of its outputs is read)

**Half size**:
The host's per-instance switch for a costly module, the parameter `half_size`, off by default, shown just above Bypass on every module that has Bypass (scoobiekw/MagicLumenSynth#705). While on, the instance draws at half the canvas's width and height (rounded up), its pass targets and histories too, so the GPU shades a quarter of the pixels; its inputs are made smaller first and its outputs scaled up to the canvas, so whatever reads it (the next module, Viewers, thumbnails, Outputs) reads canvas-size pictures as ever. An imported shader (ISF, Shadertoy) and a MilkDrop preset draw their own passes, buffers and frames at that size too, and see it as their resolution (ISF's `RENDERSIZE`, Shadertoy's `iResolution`, MilkDrop's `texsize`; scoobiekw/MagicLumenSynth#876). The picture is softer, and the module's sizes in px (Edges' line width) are of the smaller picture. Like Bypass it is kept in the patch, not in a Preset; a patch without it opens at full size. A module that can't (a Router, a per-port pass, an FFGL plugin, a module whose host service works at the canvas's size: Kaleidoscope, the receivers) draws at full size and says why in its error. Switching it starts its memory (a Feedback's trails, a shader's persistent buffers, a MilkDrop preset's feedback) again.
_Avoid_: low-res, draft, downscale, render scale (the canvas's own size: Canvas wizard); Quality (File > Settings', for the whole patch)

**Perform view**:
The Perform pane: the parameters picked for the show, from any instance, set large in the order they were picked (right-click a parameter > Show in Perform view; right-click it there to move it or take it out). Like a Control it is the parameter itself, at its own OSC address, so its MIDI map and tally are its instance's. It is kept in the patch; the pane joins the layout with the first pick. File > Export TouchOSC layout lays out the same parameters.
_Avoid_: favorites, dashboard, macro panel

**Performance mark**:
An instance's own choice of the few parameters it offers to play live, kept per parameter: the TouchOSC export draws faders for the marked parameters of whatever generator a Matrix output routes, under that output's grid (scoobiekw/MagicLumenSynth#548). A fresh instance has its module's marks (a manifest's `"perform": true`; for a shader, its dialect's rule: MilkDrop's Zoom, Rotation, Warp, Move, Stretch, Decay, Time speed and Audio response, every ISF input, Shadertoy's time speed and mouse position); right-click a parameter > Show on Source panel changes one, with Undo, and the patch keeps only the changes. Unlike the Perform view it is per instance, in the module's order, and shows nothing by itself.
_Avoid_: performance parameter, perform flag (the manifest's field, not the term); the Perform view (the patch's one pick list); favorite

**On air**, **previewed**, **idle**:
What a module is on a frame. On air: its picture reaches an Output, so it runs every frame. Previewed: it isn't on air, but a shown Viewer shows it or a Bus router keeping its Preview running (Keep Preview, on by default) has it on Preview, so it runs as a preview. Idle: neither; it doesn't run, and from two seconds on it holds no picture (ADR 0018): it draws a new one on the frame it comes back. A Full Screen that is on but whose window isn't on its display (the display dropped out, or none is chosen) shows as previewed, not on air, and says why; it is on air again as soon as its window is back. A Mixer fully on one side, or a Compositor's layer at opacity 0, leaves what feeds the other idle, and a Matrix router keeps on air only the inputs its outputs that reach an Output show. Whether anyone watches an Output is another matter, and its status's `sending` doesn't say: an Output over Spout or Syphon sends every frame, received or not. Where that matters (the builder, ADR 0016) an Output counts when it is shown on a display or an NDI or OMT receiver takes it.
_Avoid_: active, live, enabled

**Edit lock**:
What keeps anything from rebuilding the running patch while an Output is on air for someone: a Full Screen or projector showing, or an NDI or OMT Output or **feed** with a receiver. It engages by itself; editing is unlocked by hand, above the node graph or in the Edit menu, until the Outputs have gone off air. Adding, removing and wiring modules, their Undo, another patch, the canvas size and a Quality that changes how wires are kept wait for it. Values, moving and naming boxes, and cues (a Swap, or a patch loaded over OSC) don't. The controller layout's Allow editing is another matter.
_Avoid_: freeze, protect, show mode (the PC's), a Viewport Out's lock (its surfaces')

**Quality**:
File > Settings' level, Low, Medium or High: how exactly frames are drawn against how fast. It sets how picture wires are kept (16- or 32-bit) and, at Low, how often previews run.
_Avoid_: performance mode, LOD, resolution, Draft/Show, preset (one module's settings); a module has no quality of its own

**Canvas**:
The size a patch is drawn at, width by height, kept in the patch (Edit > Canvas size): every picture wire is that size. It is at most what the graphics card can draw a side (its `GL_MAX_TEXTURE_SIZE`: `Host.max_canvas`), so a patch made for a card that draws a larger one doesn't open here.
_Avoid_: resolution, render size, frame size (an Output's frame may be its Viewport Out's own)

**Canvas wizard**:
File > Canvas wizard… and Edit > Canvas size > Canvas wizard… (scoobiekw/MagicLumenSynth#591, `canvas_wizard.py`): three steps for setting up a projection surface. It asks the surface's shape (any ratio) and what feeds it (blended projectors: how many across and down, each one's px and the overlap; or one wall controller or processor input), measures what a frame costs this computer now (the GPU's time in the modules' passes and the frame thread's CPU time), and gives the canvas to set: the surface's own px in the feed when the frame rate and headroom in File > Settings allow it, else the largest canvas of its shape that they do, which the outputs scale up. It warns, as the canvas dialog does, where the patch's pictures at that size may not fit the card's free memory. The canvas sets only the GPU's share: when the CPU's alone is over, no canvas keeps the rate, and it says which rate the patch keeps. `docs/canvas-wizard.md` has the measurements.
_Avoid_: render fit, resolution calculator, auto-resolution, dynamic resolution (nothing changes by itself)

**Interface size**:
View > Interface size, 100, 125 or 150 %: the page's text and controls in every window, bigger for a dark stage at arm's length. Kept in the settings folder, never in the patch. It doesn't change the pictures the Outputs send.
_Avoid_: zoom (the node graph's own view), scale, UI scale, font size

**Mix**:
An Effect's wet/dry control, the parameter `mix`: how much of the Effect's result replaces its incoming picture, blended in linear light. 0 is all dry (the input passes through), 1 is all wet (the full effect, and the default). The host does the blend for every module whose manifest says `"mix": true` (Blur, Color, Color map, Delay, Displace, Drop shadow, Edges, Feedback, Geometry, Kaleidoscope, Key, Luma key, Psychedelic, RGB shift, Shape mask, Strobe, Twirl, Watercolor). At 0 the Effect is at rest (so is a Blur at Amount 0): it isn't drawn while its input is a picture and none of its other outputs is read, and coming back from 0 an Effect with a memory (Feedback's trails, Delay's frames) starts it empty (scoobiekw/MagicLumenSynth#541).
_Avoid_: amount (Color's old name for it, still accepted), opacity, wet/dry as a parameter name

**At rest**:
An Effect that shows its input unchanged this frame and so isn't drawn: what reads it reads its input's wire, as behind a Bypass, and it costs the GPU nothing. An Effect is at rest at Mix 0, a Blur also at Amount 0, and a Color or a Geometry also with every value neutral, at any Mix: nothing graded, and nothing cropped, flipped, moved, turned, scaled, mirrored or tiled (scoobiekw/MagicLumenSynth#887). It is decided frame by frame from the values the pass would see, so a modulated value rests the Effect on the frames it is neutral, a value still gliding or carried by Weight draws until it arrives, and a Geometry that has spun draws until its turn is taken out (set Rotate). It still draws where its picture wouldn't be its input bit for bit: at Half size, on another kind than a picture, with a field wired to one of its neutral values, while another of its outputs is read, and on a feedback wire.
_Avoid_: bypassed (the performer's switch), idle (not on air or previewed), holding (it drew, and keeps that picture)

**Crop**:
A Geometry's cut of a share from each side of the picture coming into it (**crop left**, **right**, **top**, **bottom**, 0 to 1), made before its mirror, tiles, flips and moves, so it travels with the picture. The cut moves the picture's edges: what is left stays where it was, and Geometry's **edge** says what is past the new ones (black: clear, so a Compositor's layer below shows). With **edge** zoom the frame is kept inside what is left instead: its middle in the frame's middle, enlarged until it fills it. Left and right that add up to 1, or top and bottom, leave nothing (scoobiekw/MagicLumenSynth#984).
_Avoid_: trim, mask (a Shape mask's, or an Output's), viewport (a Viewport Out surface's part of the picture)

**Key**:
An Effect that makes part of its picture transparent: by a screen's color (a chroma key), by brightness (a luma key), or by what differs from a Clean plate (a difference key). It sends the keyed picture and its Matte on; the Mixer, Compositor or Viewport Out puts them over something else. It keys with the same definitions as the Tracker, so the same settings key the same pixels.
_Avoid_: keyer (it composites nothing), mask (the Tracker's output, and a Viewport Out's), chroma key (one of its kinds)

**Luma key**:
An Effect that keys by brightness alone, with few settings: black, white or both made transparent (two toggles), a **Threshold** (how near black, or white, is keyed out wholly) and a **Softness** (how much further is partly kept). It reads black as the Key does, by the picture's brightness over black, and white by the pixel's own color, so a white picture that was cropped, turned, scaled or faded is keyed out whole, with no gray line at its edge. It is the simple case of the Key's luma key, for a source laid over others (the performance instrument's A1, A2, B1 and B2).
_Avoid_: luma keyer, black key

**Shape mask**:
An Effect that shows a second picture, its **Fill**, inside a shape: a logo or a still with transparent parts, wired into its main input. The Fill goes in the shape's **light parts** (by a **Threshold** and a **Softness**, read as the Luma key reads them), its **dark parts** or the **whole shape**, and never outside it. **Shading** is how much of the light parts' own brightness the Fill keeps, so gray stays darker than white; it dims and never tints. **Rest** says whether the parts that aren't filled stay as they are or are clear. It is one box for what a Luma key and two Compositors do.
_Avoid_: mask alone (a Viewport Out's, the Tracker's output, and a blend mode), stencil, cookie cutter, matte (the gray picture a Key sends)

**Matte**:
A gray picture saying how much of each pixel a Key keeps: white is kept, black keyed out. The Key's `matte` output is its picture's alpha (before its Mix).
_Avoid_: mask, alpha channel (where it ends up), stencil

**Feedback**:
An Effect that draws its picture back under itself, moved, faded and walked round the hue circle, so it repeats: as **Trails** (each frame the last frame's loop, faded by decay per second, so they look the same at any frame rate) or as **Copies** (exactly N copies in one frame, each a repeat on from the last). It keeps its own **Loop** (its `loop` output, a History of one frame) apart from what it shows, so an **Entry key** chooses what of the picture goes into the loop and a **Reveal key** where the repeats show through it. In Trails, **Auto gain** lets the loop steer its own gain (x0.5 .. x2 a second, on top of decay) toward a **Target** mean brightness, so it neither dies to black nor blows out to white. **Invert** and **Contrast** are a real video feedback loop's two other controls (the camera's luminance inversion and the monitor's contrast), taken with the walks on OKLCH lightness about mid-gray, hue and alpha kept: Invert is how much of each repeat is the negative of the one before (per copy in Copies and per beat of the master clock in Trails: at 1 every other copy is a negative, and Trails turn negative and back beat by beat, at any frame rate, and stand while the clock does; around 0.5 the repeats go to gray), and Contrast pushes each repeat's lights and darks apart (under 1, together), more with each repeat (per second in Trails, as the walks), so that with blur and a little zoom the loop grows rings and fronts. At their defaults (0 and 1) they change nothing. Its **Log-polar** space repeats about the pivot instead: zoom and rotate slide the picture through endless nested rings, each **Scale** times smaller, joined into a **Spiral** that steps that many rings each time round (Droste, as Escher drew it). A Feedback loop of wires still works beside it.
_Avoid_: echo, ghosts (Copies), feedback loop (the wires)

**Edges**:
An Effect that draws clean lines along its picture's edges: by **Sobel** (lines on both sides of an edge), **DoG** (a difference of Gaussians: thinner lines on the dark side), **Flow DoG** (DoG steered along the way each edge runs: unbroken, inky lines) or **Canny** (one-pixel lines, weak edges kept where they join strong ones), or, from a phase or coordinates wire, along that wire's exact **Contours**. **Paint** first flattens the picture into painterly patches (an anisotropic Kuwahara filter), so texture draws no lines. The lines take one color, the picture's own, or a hue from which way the edge faces, over transparent, black, the picture or the painted picture. **Vivid** raises the picture's own colors to full brightness, and **Glow** lights a halo round the lines in their color, like neon (in the picture output only). Its `lines` output is the lines alone (white, alpha the line), its `strength` output how strong each edge is (gray, after Steady), which it keeps as a History of one frame for **Steady**. Its `outline` output is a coordinates wire: each pixel's distance to the nearest line (x) and that line's direction (y), so a Pattern can draw stripes parallel to every outline. Its `distance` output is that distance as a gray picture, for a field.
_Avoid_: edge detect, outline (a Viewport Out's), sketch

**Steady**:
An Edges' anti-shimmer: each edge's strength eases in and out over time, the same at any frame rate, so live video's noise averages away before the threshold, and a line holds down to a lower threshold where its edge was strong last frame (hysteresis). 0 is off.
_Avoid_: denoise, temporal filter, smoothing (Edges' blur before it finds edges)

**Flow**:
A module that works out where its picture is moving, at each pixel, and sends that on as wires, where a Tracker's flow Measurements are one number for the whole dish. Its `x` and `y` outputs are the motion as signed gray pictures (+x right, +y down, in frame heights a second times **Gain**), its `speed` output how fast (gray, from 0), and its `flow` output x and y together as one coordinates wire; its `picture` output is the input, or (**View**) the flow as color, the hue the direction and the brightness the speed. Motion slower than its **Noise floor** reads 0, so camera noise does; **Smoothing** is how far round each point the picture is taken as moving together, and its Steady eases the motion over time. It reads the motion from the picture's brightness (the gradient method), so a light that changes reads as motion, and very fast motion reads slow. Into a Feedback's Offset X (at a depth of the canvas's height over its width) and Offset Y (at a depth of -1: that offset is up), the trails are dragged the way the picture moves.
_Avoid_: optical flow (in what the performer reads), motion vectors, motion detect

**Delay**:
An Effect that shows its picture from some time ago: one delay (**All**), a delay each for red, green and blue (**RGB**), or **Spectrum**: Taps copies from now back to the delay, each tinted its own hue round OKLCH so that together they are white (a still picture is unchanged, a moving one leaves a rainbow trail), in beats of the master clock (the default: a change of tempo changes the time), seconds or frames. A change of delay **sweeps**, blending between frames, never cutting to black; a wire plugged into a delay gives each pixel its own (**Time displacement**). It keeps its **Record** (its `record` output, a History of up to Max length frames) and reads it back by the delay.
_Avoid_: delay line, echo (Regeneration's repeats), buffer, time machine

**Freeze** (Delay):
A Trigger that stops a Delay recording: its History keeps the frames it holds, and the delay then **scrubs** back through them. Press again to record again. (A Feedback's Freeze holds its Loop the same way.)
_Avoid_: pause, hold, stop

**Regeneration**:
A Delay's echo: the delayed picture, faded by this much, goes back into its Record, so each echo comes round again a delay later, beyond Max length. 0 is off.
_Avoid_: feedback (the Effect), decay (a Feedback's)

**Drop shadow**:
An Effect that casts a shadow from its picture's alpha and draws the picture over it, so text or a logo reads over a busy picture behind. The shadow takes a color and an **opacity**, falls a **distance** (frame heights) towards an **angle** (0 right, 90 down; a Modulator swings it round in time with the tempo), is grown by **Spread** (round, as a disc grows a shape: a bolder outline round thin lines) and then softened by **Blur** (a Gaussian). **Shadow only** sends the shadow alone, to composite elsewhere. It needs a picture with transparent parts (text, a logo, a Key's output): an opaque one hides its shadow.
_Avoid_: glow (a shadow is under the picture, not lit), outline (Edges', or a Viewport Out's), offset (a Feedback's)

**Displace**:
An Effect that pushes its picture about by a field, where Geometry, Twirl and Kaleidoscope move the whole frame by a formula: each pixel has a **push** of its own, how far the picture moves there in frame heights (+x right, +y down), with **Amount** how far it reaches. **Push** says where it comes from: **Own slopes** (the picture's own brightness, so bright shapes magnify what is in them, as drops of glass), **Map's slopes** (the brightness of the picture wired into its **Map** input, so a Thin film, a Pattern or a generator becomes glass the picture is seen through; a field there pushes by the slopes of its value) or **Map as the push** (a coordinates wire's x and y are the push itself, weighted by its coverage: a Flow's `flow` drags the picture the way it moves). On slopes the push goes down the slope, as glass moves what is under it (each pixel shows the picture from nearer the bright part), and never further than Amount; **Turn** turns it, clockwise, so at 90° it runs along the contours, a swirl, and at 180° a bright shape shrinks what is in it. **Split** pushes red less and blue more, so edges part into colors, and **Relief** lights the slopes from the top left with a highlight, a wet or metal surface. A field into Amount pushes only where it is bright.
_Avoid_: displacement map, distort, refract, warp (a Viewport Out's mesh), offset (a Feedback's)

**Blur**:
An Effect that softens its picture by a Gaussian blur, cheap enough to leave in a chain: it runs at half size, and at **Amount** 0 it is at rest, so it costs nothing (scoobiekw/MagicLumenSynth#589). Amount 1 reaches about 4% of the frame's height, most of the change near the top, as Resolume's Kaleido FX Fast Blur, which it stands in for after the performance instrument's Kaleidoscopes.
_Avoid_: soften, defocus, Fast Blur (Resolume's)

**Color map**:
An Effect that gives each part of its picture a color by its brightness, taken from a **Ramp** (scoobiekw/MagicLumenSynth#871): Spectrum, which goes round the hue circle, a built-in ramp from a dark color to a light one (Fire, Thermal, Ocean, Neon, Sunset), or Custom's four colors. **Cycles** is how many cycles of the ramp there are from black to white: above 1 the colors come again partway up, which solarises the picture. With **Fold** (on in a new one) every second cycle runs the ramp backwards, so no ramp has a seam; without it each cycle starts the ramp again, its last color against its first. **Shift** (a Field-driven parameter) is where in the ramp black starts, and **Cycle** (a Rate parameter, in cycles a bar of the master clock) walks the colors through the picture. **Bands** cuts each cycle into flat steps, **Lines** draws a contour line along each band's edge, as wide on any canvas, and **Keep** brings back the picture's own brightness under the ramp's color. It reads brightness as the Key does.
_Avoid_: palette (the controllers' own tab colors: the control is Ramp), gradient map, false color, solarize (what Cycles above 1 does), posterize (Color's, which steps each channel)

**Strobe**:
An Effect that cuts its picture to opaque black in time with the master clock (scoobiekw/MagicLumenSynth#754): lit for the first **Pulse width** (a share, 0 to 1) of each **Speed** beats, counted from the clock's beat 0, so it stays on the beat through a change of tempo. A new one is off, since flashing light can trigger seizures. Its Mix is how deep the dark is.
_Avoid_: flash (one lit part), blackout (every Output's fade to black), gate, blink

**Watercolor**:
An Effect that turns its picture into a watercolor (scoobiekw/MagicLumenSynth#875), in the two steps of Bousseau, Kaplan, Thollot and Sillion (2006). First a **Wash** flattens the picture into areas of even color, a **Brush** (frame heights) across, at half size: **Quick**, a blur that snaps to the colors nearest it, or **Painted**, the anisotropic Kuwahara filter that is Edges' Paint (one copy, `shaders/LumenPaint.glsl`). Then each effect changes the **Pigment density** d, which changes a color C as displayed by C (1 − (1 − C)(d − 1)): 1 leaves it, 2 squares it, as a second layer of pigment would. **Rim** darkens each wash's edge (d rises by the wash's gradient), **Granulation** speckles it with a fine noise, **Pooling** thickens and thins it in large soft patches that move at the **Drift** and loop, and **Grain** gathers pigment in the paper's hollows. The **paper** is made by the shader, the instance's own (its seed), and stays put while the picture moves under it: **Wobble** pushes the wash about along its slope, so edges go ragged, **Dry brush** leaves its high points bare, and **Paper** is what is under the paint, from nothing (the picture's own alpha) to white.
_Avoid_: aquarelle, paint (Edges' Paint), posterize (Color's), paper texture (the paper is made, not loaded)

**Psychedelic**:
An Effect that melts its picture and turns its colors, a liquid light show's look on any picture. **Melt** is how far, at most, each pixel shows the picture from somewhere else, in frame heights (+x right, +y down): the push is layers of sine waves bent by each other, **Waves** of them to a frame height, moving at the **Flow** and looping once a cycle, and each instance's seed gives it waves of its own. **Split** pushes red less and blue more, as a Displace's, so edges part into colors. **Rainbow** turns the picture's hues round the color circle, by **Bands** turns from its black to its white, which draws rainbow contours along its shading, and the **Cycle** keeps them turning; **Vivid** makes the colors stronger. The turn keeps each color's sum of red, green and blue, so grey stays grey and black stays black. A field into Melt melts only where it is bright. Where a Displace pushes by a map and a Color's Hue shift turns every hue alike, this needs no map and turns each brightness its own way. With Melt, Rainbow and Vivid at 0 the picture is as it came.
_Avoid_: trippy, acid, warp (a Viewport Out's mesh), fringe (one cycle of a pattern: the control is Split), solarize (a Color map's Cycles), hue shift (Color's)

**Spike**:
A Kaleidoscope's Spike X and Spike Y (radial shape): they bend the rings round its center into straight-sided shapes, a star (X) or a polygon (Y), a point or a side to each segment; 0 is round. They stand in for Resolume's Kaleido FX Spike X and Y (scoobiekw/MagicLumenSynth#589).
_Avoid_: star, warp

**Ratio** (a Kaleidoscope's):
Stretches a Kaleidoscope's mirrored space across or up, on the frame's axes: 0.5 is even, and its ends flatten the pattern into vertical (0) or horizontal (1) stripes. It stands in for Resolume's Kaleido FX Ratio.
_Avoid_: aspect, squash

**Polar** (a Kaleidoscope's):
A Kaleidoscope reading its picture by angle and distance from the center instead of across and up, so the picture streaks out along the spokes, a starburst. It stands in for Resolume's Kaleido FX Polar.
_Avoid_: tunnel, polar coordinates (a Pattern's polar grid is something else)

**Clean plate**:
A frame kept as the background, with the scene empty, so that what differs from it can be found: what a Key's difference key keeps and a Tracker's brightness key measures.
_Avoid_: background plate, reference frame

**Router**:
The family of modules that send pictures from their inputs to their outputs: the Bus router and the Matrix router. In the node graph, a wire or a library Group dropped onto a Router's wired input, or onto its box, takes its lowest free input and leaves the others wired; Shift+drop replaces the wired input (scoobiekw/MagicLumenSynth#717).
_Avoid_: switcher, bank, layer (a Resolume layer is the nearest thing)

**Bus router**:
A Router that picks which of its inputs go to its Program and Preview buses.
_Avoid_: router (the family), switcher

**Matrix router**:
A module that sends any of its inputs to any of its outputs, each output showing one input or none. "Matrix" is its short form.
_Avoid_: XY router, patchbay, crossbar

**Crosspoint**:
One input-to-output connection inside a Matrix router.
_Avoid_: route, patch (the whole graph), connection (a wire)

**Feedback crosspoint**:
A Crosspoint that routes an input into an output that can lead back, along the patch's wires and through any Router's choice, to that input's source: a loop one frame behind. It is allowed but always confirmed: the app asks, a TouchOSC button takes a hold, and the host refuses an unconfirmed set; a Salvo holding one loads without asking.
_Avoid_: loop crosspoint, video feedback (the picture it makes)

**Salvo**:
A named set of 1 to n Crosspoints of one Matrix router, saved with the patch and recalled together: held for Take while the Matrix uses Take, otherwise applied at once.
_Avoid_: preset (one module's settings), look, scene

**Filter** (a Matrix router's):
Which inputs each of its outputs offers. The Matrix does the filtering itself (scoobiekw/MagicLumenSynth#941): it tells every panel what each output offers, in order, and an output refuses a Source left unchecked for it, whatever routes it there (a controller, OSC, MIDI, a Salvo, a Preset, a modulator). A Source already on an output when it is unchecked stays until another is routed, and a Safe Salvo loads whole. The Source panel draws the list packed from its first button, so each slot tab offers its own set and 25 buttons serve a bigger Matrix. Kept in the patch. The Matrix pane's Filter mode edits it (scoobiekw/MagicLumenSynth#640).
_Avoid_: Visible point (the whole grid's, in the app), mask

**Filter set**:
A named copy of a Matrix router's whole Filter, saved with the patch beside its Salvos and loaded to switch every output's set of Sources at once.
_Avoid_: Salvo (Crosspoints), layout preset

**Visible point**:
An input or output a Matrix router shows in its grid. Hidden points still route.
_Avoid_: enabled, active (a hidden point is still live)

**Output label**:
The name given to one of a Matrix router's outputs ("Deck 1"), kept in the patch with the Matrix; an output without one shows as "Output 4". Set by double-clicking its header in the Matrix grid, or over OSC, and taken back with Undo.
_Avoid_: output name (an Output is a module), alias, tag

**Input label**:
What a Router's input shows as: the Output label of the Matrix output wired into it (after the Matrix's name when the output has none: "Matrix 1 · Output 2"); else the name of the Group the source is in (when the Router isn't in it too); else the source's own name; with nothing wired, its number. The page's Router rows and Matrix grid and a TouchOSC export's buttons show it.
_Avoid_: source name, input name

**Source panel**:
The page of an exported TouchOSC layout that plays a Matrix router feeding the sides' source pickers, as the maintainer's rig's NestDrop pages did (scoobiekw/MagicLumenSynth#548): one tab on the master row per output it feeds (its Output label), all sharing the page; the output's Crosspoint as a 5x5 grid of the Matrix's first 25 inputs, a row of the inputs after them, and faders for the Performance marks of whatever the output routes, which follow the routing.
_Avoid_: Nest page (its name until 2026-12-24, from the NestDrop decks; ids and served scripts still say nest), deck page, queue

**Popout**:
The panel the Source panel's Colors (or More) button opens over its sources: the controls marked for performance of what the tab's output routes that the page's faders can't play (its colors, each with its opacity, choices, buttons). It follows the routing and the tab, and closes on something that has none; the faders stay in reach under it. All inputs of one kind (every Pattern) share one panel's controls.
_Avoid_: dialog, overlay

**Colors page**:
A page in the controller's Inputs ▾ menu with a Color picker for each color marked for performance (Performance marks) of whatever feeds a Source panel's Matrix, a card per source, which the Source panel has no room for, then of every other module in no Group (a pattern wired to nothing yet). It is for setting up a source before it is routed; the one routed has its colors on the Source panel's Popout too. A color that has an opacity of its own (Pattern's Background) has that fader beside it. A patch with none has no such page.
_Avoid_: palette page

**Color picker**:
A controller's control for one color: a button in the color it is now, which opens the picker over the page: a pad (hue across, black to white upwards), a Saturation fader beside it and the patch's Saved colors under it. A tap anywhere else closes it. One on a page edited before there was a button stands open on the page, and a color pad added before there was a picker is the pad alone.
_Avoid_: color wheel

**Saved colors**:
Eight colors kept in the patch, so each look has its own set, offered under every Color picker: a tap picks one, a hold stores the color shown now in its place. OSC: `/lumensynth/saved_color/<1-8>` (`lumensynth/saved_colours.py`).
_Avoid_: palette (the controllers' own tab colors), swatches

**Router page**:
A page of its own, in the controller's Routing ▾ menu, for each Router outside the Groups that isn't a Source panel's Matrix, holding what is played with it during a show: a Matrix's Salvos and its outputs in use as a modal XY router panel (pick a destination, then a source), a Bus router's Program and Preview; and its Take, a Matrix's only where Use take was on when the layout was made. Spare outputs (nothing wired from them, no Output label) are left off. Its tile is the Router's short label (the Destinations' page is "Dest").
_Avoid_: Routing page (it was Setup's dump of every Router's controls, before Routing settings)

**Routing settings**:
The controller's Setup page for what is set once before a show, not played: a line per Matrix outside the Groups (Source panel's included): its short label and its Use take. Setup is for setting up; what a show plays is on Perform, Inputs ▾ and Routing ▾. Perform, top left, takes the color of the Master's tab (Composition's) so the way back to the show is plain.
_Avoid_: Routing (the top bar's menu of Router pages)

**Bus**:
One of a Bus router's two outputs: Program, the input on air, or Preview, the input lined up next.
_Avoid_: deck, side, channel

**Keep Preview**:
A Bus router's toggle, on by default: its Preview input runs as a preview even when nothing shows it, so a Take cuts to a picture already moving. Off, the Preview bus only selects: what it lines up runs only while something shows it (a Viewer following Selected) and once a Take puts it on air.
_Avoid_: warm preview, hot preview

**Look** (retired):
Formerly a saved chain on a Bus router input: see **Group** and **Swap**. Saved Looks are now Groups in the Group library, the built-in ones (Fringes, Rings, Spirals, Grid) included, and `/lumensynth/<router>/look <n> <name>` is kept only as a deprecated alias that swaps the Group feeding input n.
_Avoid_: in new text, for a saved chain: say Group (in the Group library)

**Take**:
Swapping a Bus router's Program and Preview, as a hard cut; with the same input on both it changes nothing, unless its Restart Same is on: then it cuts from that input to itself, so a clip on air only through it that stops off air plays from its start again; on a Matrix with use take on, landing every Crosspoint change held since the last Take, together.
_Avoid_: cut (a direct cut to Program skips Preview), transition

**Compositor**:
A module that draws its picture inputs, its Layers, over each other in its own order (at first the highest input nearest the front), each with its own opacity and blend mode; later also placed on the canvas with its own position, size and rotation. Showing one layer alone (opacity 1, every other wired layer at 0, in any mode but Intersect and the masks, which leave nothing of a layer on nothing) it cuts to that layer as a Router does: it isn't drawn, and what reads it reads the layer's wire (scoobiekw/MagicLumenSynth#884).
_Avoid_: layer stack, mixer (two pictures, crossfaded), stage

**Layer**:
One picture input of a Compositor, with its place in the stack, its opacity and its blend mode.
_Avoid_: track (the Show's, which feeds a layer), pattern layer (Magic Moire Studio's), input (its port)

**Mixer**:
A module that combines two pictures, A and B, by a blend mode and a crossfade. Landed on one side (the first and last twentieth of the crossfade) it cuts to that side as a Router does, in every mode: it isn't drawn, the other side needn't run, and what reads it reads that side's wire (scoobiekw/MagicLumenSynth#884).
_Avoid_: crossfader (the Mixer's control), A/B sides

**Mask mode**:
A blend mode of the Mixer and the Compositor, LumenSynth's own (not Magic Moire Studio's), in which the picture on top doesn't show but keeps the picture beneath it: by its alpha (mask) or its brightness (luma mask), or, inverted, cuts it out.
_Avoid_: key (the Key module's, which makes alpha from a color), matte

**Separable blend**:
A blend mode of the Mixer and the Compositor, LumenSynth's own (#811), that combines each color channel of the picture on top with the one beneath by one function, mixed in where the two overlap: multiply (light through two screens), screen, subtract, divide, overlay, lighten and darken. The two modules share one list of modes, these at its end. The Mixer's crossfade reaches the full blend in the middle, as for Add and the Differences; a Compositor layer's opacity scales its coverage, so the full blend comes at 1.
_Avoid_: layer style, transfer mode, composite operation

**Solid**:
A source module that fills the canvas with one color at an opacity. Under a picture (as A of an alpha Mixer, the picture as B) it is a background, as Magic Moire Studio's is.
_Avoid_: background (the Solid's use, not the module), color (the Color module), fill

**Viewer**:
A module that shows a picture in a pane on screen and sends it nowhere; it follows its wire, Selected, or an Output (what is wired into that Output).
_Avoid_: monitor, preview (a Bus router's bus)

**Selected**:
What a Viewer following Selected shows: the box last clicked in the node graph, or the Preview bus of the Bus router whose Preview changed last, whichever came later (before either, the first Bus router's Preview). It was called "last preview" before scoobiekw/MagicLumenSynth#405; patches that say so still open following Selected, and OSC still takes `last_preview`.
_Avoid_: last preview (it clashes with a Bus router's Preview bus)

## Keys and mouse

**Action**:
Something the performer can do from the keyboard, such as Save, Take or Duplicate, with one Scope and any number of Key bindings, none included (then it is turned off). Every key the host answers comes from one table of Actions (docs/adr/0010).
_Avoid_: command, shortcut (a Key binding), hotkey

**Key binding**:
One key, with its modifiers, that runs an Action, such as Ctrl+S for Save. `Mod` is Ctrl on Windows and Linux and Cmd on a Mac. Preview input n and Program input n are bound as families: the performer picks their modifier, and the digits 1–9 follow.
_Avoid_: shortcut, accelerator, hotkey, keymap (a Profile)

**Scope**:
Where an Action's Key bindings work: **Global** (any focus, even while typing), **Performing** (anywhere but while typing, in a dialog or with a menu open), or one pane while the focus is inside it (**Node graph**, **Outputs**). A pane's binding may reuse a Global or Performing key and wins while it has the focus; inside one Scope a key does one thing.
_Avoid_: context, mode, layer

**Fixed key**:
A key that is not a Key binding and can't be changed: menu navigation, Esc and Enter in dialogs and renames, Esc to cancel a MIDI Learn, text editing in fields, Esc in a projector window. The Keys page lists them, grayed.
_Avoid_: reserved key, system shortcut

**Profile**:
A named, read-only set of Key bindings and Mouse navigation choices that the performer starts from (**LumenSynth**, the default, and **Drag to pan**), so the host works like the other tools they know. Settings keep only the performer's changes on top of it, never a copy, so switching Profile keeps those changes and Reset drops them (docs/adr/0010).
_Avoid_: preset (one module's settings), keymap, scheme, layout (the patch's panes)

**Inherited conflict**:
Two Actions on one key in one Scope that the performer didn't make on the Keys page (which offers to move a key instead): a Profile switch, or a release's new default, gives an Action a key that one of the performer's changes already uses. The change wins and the other Action has no key there until it's given another; both rows show red, and the Keys page and the Cheat sheet show a badge.
_Avoid_: clash, collision

**Mouse navigation**:
Four choices, each from a short list, for how the node graph (and the Outputs window's stage) answers the mouse: what a drag on the background does (select or pan), which drag pans, what the wheel does, and which modifier adds to a selection and which removes. Part of a Profile, set on the Keys page; gestures are not bound one by one.
_Avoid_: mouse bindings, gestures (in general)

**Cheat sheet**:
Help > Keyboard shortcuts: a read-only list of every Action's Key bindings, the Fixed keys and the Mouse navigation, made from the same table as the Keys page, which is where they are changed (File > Settings > Keys).
_Avoid_: keymap, key reference
