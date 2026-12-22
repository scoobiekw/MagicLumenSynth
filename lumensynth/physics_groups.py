"""The Physics presets (scoobiekw/MagicLumenSynth#762, part of #21): built-in Groups of the Group
library (group_library.BUILT_IN), under its Physics/ folder, each a real optical thing made of the
modules the app already has. Like the MilkDrop decks (#535) they swap in through the Group
library's Swap, and like any built-in Group one the performer saves under the same name is the
one used.

    Physics/Newton's rings  Pattern's zone plate (phase, r squared) as Interference's Path, in white
                            light reflected: the air gap under a lens on flat glass, black where it touches
    Physics/Fresnel lens    the same zone plate lit by a laser: the interference of a plane wave and
                            a spherical one, which is what a zone plate is
    Physics/Double slit     two Patterns' circles (phase) as Interference's beams: two sources' waves
                            and the hyperbolic fringes where they meet
    Physics/Thin film (still) Pattern's wavy lines (phase) as Interference's Path in white light, swirled
                            by Twirl: a draining soap film's interference colours
    Physics/Wire mesh       a Solid light behind two square grids of black wire, one turned a little, each
                            multiplying it in a Compositor: the classic moire, as light through two screens

Each Group has one output port, its picture, so it swaps in for any Group feeding a Router input
(the starter rig's). Its Controls are named for performing, and the parameters they show have
their Range narrowed to where the picture stays interesting (a patch's "range", host.py), which
the Control shares. Instances pin the module versions they were made with, as a saved Group does.
"""
import copy

FOLDER = "Physics"
VERSIONS = {"pattern": "0.1.0", "interference": "0.3.0", "twirl": "0.1.0", "solid": "0.1.0", "compositor": "0.2.0"}


def _instance(iid, module, name, params, position, ranges=None):
    return {"id": iid, "module": module, "version": VERSIONS[module], "name": name, "params": params,
            "position": list(position), **({"range": ranges} if ranges else {})}


def _wire(a, b):
    return {"from": list(a), "to": list(b)}


def _group(name, description, instances, wires, output, controls):
    """A Group file (group_library's form) with one output port and the Controls given as
    (name, instance, parameter)."""
    return {"name": name, "description": description, "revision": 1, "instances": instances, "wires": wires,
            "group": {"name": name, "ports": [{"id": output[1], "dir": "out", "port": list(output)}],
                      "controls": [{"id": pid, "name": shown, "param": [iid, pid]} for shown, iid, pid in controls]}}


NEWTONS_RINGS = _group(
    "Newton's rings",
    "Newton's rings: the air gap under a curved lens resting on flat glass, which grows as the square of the "
    "distance out, so the colours it reflects make rings, black in the middle where the lens touches the glass "
    "and reflection turns one beam over against the other. "
    "Ring size is the lens's curve; Gap lifts the lens, so the rings flow in or out; Breathe keeps them flowing.",
    [_instance("lens", "pattern", "Lens", {"pattern": "zone_plate", "spacing": 0.012}, (0, 0),
               {"spacing": [0.003, 0.05], "offset_x": [-0.4, 0.4], "offset_y": [-0.3, 0.3]}),
     _instance("gap", "interference", "Air gap", {"light": "white", "reflected": True, "path_offset": 0.0, "nm_per_cycle": 550.0},
               (260, 0), {"path_offset": [0.0, 2000.0], "drift": [-400.0, 400.0]})],
    [_wire(["lens", "phase"], ["gap", "path"])],
    ["gap", "picture"],
    [("Ring size", "lens", "spacing"), ("Gap", "gap", "path_offset"), ("Breathe", "gap", "drift"),
     ("Centre X", "lens", "offset_x"), ("Centre Y", "lens", "offset_y")])

FRESNEL_LENS = _group(
    "Fresnel lens",
    "Fresnel lens: a zone plate, concentric zones getting closer going out, here as a laser draws it (the "
    "fringes of a plane wave and a spherical one). Focus sets how tight the zones are; Pulse streams them "
    "in or out; Colour is the laser's, and the zones grow as it goes red, as a zone plate's focus does.",
    [_instance("zones", "pattern", "Zones", {"pattern": "zone_plate", "spacing": 0.004}, (0, 0),
               {"spacing": [0.001, 0.02], "flow": [-2.0, 2.0], "offset_x": [-0.4, 0.4], "offset_y": [-0.3, 0.3]}),
     _instance("laser", "interference", "Laser",
               {"light": "laser", "wavelength": 532.0, "nm_per_cycle": 532.0, "exposure": -1.5}, (260, 0),
               {"exposure": [-4.0, 0.0]})],
    [_wire(["zones", "phase"], ["laser", "path"])],
    ["laser", "picture"],
    [("Focus", "zones", "spacing"), ("Pulse", "zones", "flow"), ("Colour", "laser", "wavelength"),
     ("Brightness", "laser", "exposure"), ("Centre X", "zones", "offset_x"), ("Centre Y", "zones", "offset_y")])

DOUBLE_SLIT = _group(
    "Double slit",
    "Double slit: the waves from two slits, seen from above as in a ripple tank, cancelling along hyperbolas "
    "that fan out from between them. Slit gap moves the second slit (more fringes the wider); Sweep slides "
    "the fringes sideways; Coherence fades them out; Colour is the laser's.",
    [_instance("slit_a", "pattern", "Slit A", {"pattern": "circles", "spacing": 0.012, "offset_x": -0.05}, (0, 0)),
     _instance("slit_b", "pattern", "Slit B", {"pattern": "circles", "spacing": 0.012, "offset_x": 0.05}, (0, 200),
               {"offset_x": [-0.04, 0.3]}),
     _instance("screen", "interference", "Fringes", {"light": "laser", "wavelength": 633.0, "exposure": -3.0},
               (260, 0), {"drift": [-2000.0, 2000.0], "exposure": [-4.0, 0.0]})],
    [_wire(["slit_a", "phase"], ["screen", "beam_a"]), _wire(["slit_b", "phase"], ["screen", "beam_b"])],
    ["screen", "picture"],
    [("Slit gap", "slit_b", "offset_x"), ("Sweep", "screen", "drift"), ("Coherence", "screen", "coherence"),
     ("Colour", "screen", "wavelength"), ("Brightness", "screen", "exposure")])

THIN_FILM = _group(
    "Thin film (still)",
    "Thin film (still): a soap film or oil on water, its colours those of white light reflected from a film a few "
    "hundred nanometres thick, draining in wavy bands and swirled. Film thickness picks the colours; Bands "
    "sets how fast it thickens across the picture; Drain keeps the colours flowing; Swirl stirs it.",
    [_instance("bands", "pattern", "Draining", {"pattern": "wavy_lines", "spacing": 0.08}, (0, 0)),
     _instance("film", "interference", "Film",
               {"light": "white", "nm_per_cycle": 300.0, "path_offset": 200.0, "exposure": -0.5}, (260, 0),
               {"path_offset": [0.0, 1500.0], "nm_per_cycle": [50.0, 1000.0], "drift": [-300.0, 300.0],
                "exposure": [-2.0, 1.0]}),
     _instance("swirl", "twirl", "Swirl", {"angle": 300.0, "radius": 1.0}, (520, 0))],
    [_wire(["bands", "phase"], ["film", "path"]), _wire(["film", "picture"], ["swirl", "picture"])],
    ["swirl", "picture"],
    [("Film thickness", "film", "path_offset"), ("Bands", "film", "nm_per_cycle"), ("Drain", "film", "drift"),
     ("Swirl", "swirl", "angle"), ("Brightness", "film", "exposure")])

WIRE_MESH = _group(
    "Wire mesh",
    "Wire mesh: light through two fine square meshes, one behind the other, as window screens or net curtains: "
    "each mesh's wires multiply the light, so the classic moire's big soft bands show where the wires line up. "
    "Twist turns the top mesh (smaller twists, wider bands); Stretch scales it; Slide shifts it, which sweeps the "
    "bands fast; Turn keeps it turning.",
    [_instance("light", "solid", "Light", {"color": "#fff2dc"}, (0, -200)),
     _instance("mesh_a", "pattern", "Mesh A",
               {"pattern": "square_grid", "spacing": 0.012, "weight": 0.35, "color": "#000000"}, (0, 0)),
     _instance("mesh_b", "pattern", "Mesh B",
               {"pattern": "square_grid", "spacing": 0.012, "weight": 0.35, "angle": 2.0, "color": "#000000"},
               (0, 200), {"angle": [-20.0, 20.0], "zoom": [0.85, 1.15], "offset_x": [-0.05, 0.05], "spin": [-10.0, 10.0]}),
     _instance("overlay", "compositor", "Overlay", {"mode2": "multiply", "mode3": "multiply"}, (260, 0))],
    [_wire(["light", "picture"], ["overlay", "layer1"]), _wire(["mesh_a", "picture"], ["overlay", "layer2"]),
     _wire(["mesh_b", "picture"], ["overlay", "layer3"])],
    ["overlay", "picture"],
    [("Twist", "mesh_b", "angle"), ("Stretch", "mesh_b", "zoom"), ("Slide", "mesh_b", "offset_x"),
     ("Turn", "mesh_b", "spin")])

GROUPS = (NEWTONS_RINGS, FRESNEL_LENS, DOUBLE_SLIT, THIN_FILM, WIRE_MESH)


def built_in(fmt):
    """{library name: Group file} of the Physics presets, in Group file format `fmt`."""
    return {f"{FOLDER}/{g['name']}": {"format": fmt, **copy.deepcopy(g)} for g in GROUPS}
