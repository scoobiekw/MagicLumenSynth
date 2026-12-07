# Magic Moire Studio

Optical-pattern visuals for live performance: the Magic Moire Studio app, its Resolume plugins, and LumenSynth, the family of modules growing out of them.

## Products

**Magic Moire Studio**:
The standalone app: a preview, live Spout/Syphon output and MOV/PNG renders of layered patterns.
_Avoid_: MagicMoire, the tool, the generator

**Plugin**:
A Resolume (FFGL) build that runs inside Resolume, such as Moire Pattern or Moire Synth.
_Avoid_: effect (unless it is one), extension

**LumenSynth**:
Working title for the family of modules that model optical phenomena; the final name is still open.
_Avoid_: the ecosystem, the synth

**Module**:
One LumenSynth plugin, built to combine with the others; Moire Pattern and Moire Synth are the first two.
_Avoid_: oscillator, processor, unit

## Patterns

**Pattern**:
One of the 17 shape families (lines, rings, spirals, hex grid and so on) the app and plugins draw.
_Avoid_: oscillator, generator, texture

**Carrier**:
A pattern instance feeding a mix, as Moire Synth's carriers A and B do.
_Avoid_: oscillator, layer (in Moire Synth)

**Layer**:
One pattern drawn in the app, blended over the layers beneath it.
_Avoid_: carrier (in the app)

**Field**:
The per-pixel value a pattern computes before it becomes colour.
_Avoid_: signal, map, texture

## Inputs

**Live input**:
A picture arriving in real time from outside, such as NDI, Spout or a webcam, that a module can process.
_Avoid_: camera feed, source (ambiguous with Resolume's sources)
