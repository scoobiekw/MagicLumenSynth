# Issue map

MagicLumenSynth's issues moved here from scoobiekw/MagicMoireStudio on 2026-12-08, and were renumbered on the way. A `#N` written before then (in code comments, docs and commit messages) means scoobiekw/MagicMoireStudio#N; that link still works, and GitHub redirects it to the issue here. The issues' own bodies were updated to the new numbers. Comments were not.

| Was (MagicMoireStudio) | Now | Title |
|---|---|---|
| #19 | #1 | LumenSynth Modular Visual Synthesis Ecosystem |
| #21 | #2 | Wayfinder: LumenSynth module architecture |
| #22 | #3 | What passes between plugins in Resolume |
| #23 | #4 | Prior art for patchable visual modules |
| #24 | #5 | Real-time optics in a fragment shader |
| #25 | #6 | Prototype: two modules chained in the host |
| #26 | #7 | What a module is |
| #27 | #8 | How modules share code without breaking Magic Moire |
| #28 | #9 | First module and its spec |
| #29 | #10 | Product name |
| #30 | #11 | Prototype: measure the Lens gather on the target laptop |
| #32 | #12 | Where modules run |
| #33 | #13 | Video in and out of the host: Spout, Syphon and NDI |
| #34 | #14 | Reusing Stoatworks Labs' lens work |
| #35 | #15 | What makes the host a performance instrument |
| #36 | #16 | Magic Moire Studio grown, or a new host app |
| #37 | #17 | Prototype: measure video in and out on the target laptop |
| #39 | #18 | How you patch |
| #40 | #19 | Linux as a third platform |
| #42 | #20 | Polarizer and its spec |
| #45 | #21 | Wayfinder: MagicLumenSynth from first build to instrument |
| #47 | #22 | Spec: the first playable MagicLumenSynth (Pattern, Interference, Spout/Syphon Out, network master clock) |
| #48 | #23 | Headless host renders one Pattern, tested in CI on Windows, macOS and Linux |
| #49 | #24 | Pattern: all 17 patterns, with Phase and Coordinates |
| #50 | #25 | Interference with Laser light |
| #51 | #26 | Interference: Two lines, Band, White and Stage white |
| #52 | #27 | Parameters over OSC: real units, glide, rate parameters, /norm and feedback |
| #53 | #28 | Patches: save, load, the starter patch and settings |
| #54 | #29 | Graph robustness: any output into any input, feedback, unread outputs, errors, warm-up, GPU check |
| #55 | #30 | Live run with Spout Out and Syphon Out |
| #56 | #31 | Master clock: tap tempo, priority order and failover |
| #57 | #32 | Network clock over OSC: Hybrid Labs Pulse and Resolume |
| #58 | #33 | MIDI clock: USB and rtpMIDI |
| #59 | #34 | The window: preview, parameter panels, clock and self-test |
| #60 | #35 | MagicLumenSynth builds and prerelease plumbing |
| #61 | #36 | Performance and clock check on the Zephyrus, and the Mac tester pass |
| #63 | #37 | Prototype: four live Viewers in the host's window on the target laptop |
| #64 | #38 | Spec: MagicLumenSynth performance build (Router, Mixer, Viewers, Looks, modulators, MIDI) |
| #65 | #39 | Triggers: one-shot controls, quantized on the master clock |
| #66 | #40 | Live edits: add and remove instances and wires without reloading the patch |
| #67 | #41 | Mixer module: A/B blend with six modes, crossfade and Auto |
| #68 | #42 | Router module: Program and Preview buses, Take, quantized cuts |
| #69 | #43 | Only what's on air runs: idle chains cost nothing |
| #70 | #44 | LFO modulators on any parameter |
| #71 | #45 | Module presets: save and recall one instance's settings |
| #72 | #46 | MIDI learn: map CCs to parameters and notes to Triggers |
| #73 | #47 | MIDI feedback: LEDs and rings follow the host |
| #74 | #48 | Looks: save a chain from a Router input, hot-load Looks onto inputs |
| #75 | #49 | Viewer module and live raw-frame transport to the page |
| #76 | #50 | Tiled panes with shared gutters, and panes in other windows |
| #77 | #51 | Node graph editor |
| #78 | #52 | Starter patch becomes the rig |
| #79 | #53 | TouchOSC layout for the rig |
| #80 | #54 | Show check: the rig on the Zephyrus with real controllers, and a Mac pass |
| #82 | #55 | macOS: a Viewer pane moved to a second window doesn't open there (CI) |
| #83 | #56 | Host FFGL plugins and ISF shaders as LumenSynth modules |
| #84 | #57 | Spec: LumenSynth modules — Matrix router, Color and Geometry |
| #85 | #58 | Growing outputs and per-port parameters in manifests |
| #86 | #59 | Matrix router module, and today's Router renamed Bus router |
| #87 | #60 | Matrix grid in the Parameters pane |
| #88 | #61 | Matrix visible points |
| #89 | #62 | Color module |
| #90 | #63 | Geometry module, with spin on a per-bar rate |
| #92 | #64 | Spec: LumenSynth Mapping output — surfaces, warp, soft edges, masks, projectors |
| #93 | #65 | Mapping module: surfaces with a corner pin, sent at the projector's resolution |
| #94 | #66 | Mapping editor pane |
| #95 | #67 | Projector window |
| #96 | #68 | Edit on the output, and the test card |
| #97 | #69 | Mesh warp and point snapping |
| #98 | #70 | Soft edges, blend curve, black level and the blend helper |
| #99 | #71 | Output masks |
| #100 | #72 | Per-surface opacity and visibility as parameters |

Pull requests can't move, so they stay in scoobiekw/MagicMoireStudio, up to #101 (Matrix, Color and Geometry). Issues #7, #12, #13, #18, #31, #38 and #43 (licence) stayed there too.
