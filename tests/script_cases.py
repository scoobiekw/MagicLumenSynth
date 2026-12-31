"""Behaviour cases for the TouchOSC layout's Lua scripts (touchosc_export.py's *_SCRIPT, and
touchosc_wire.text_script) and their ports on the web controller's page (web_controller.html's B.*),
written once as data and run in both (#722): in Lua by tests/touchosc_lua.py's Scene, in Node by
tests/touchosc_js.py.

A case is a control running a script in a small tree of controls (its siblings, its parent "group",
the "root"; only it runs a script, the others record what they're told), and steps: what it hears
from the host (osc), is told by another script (notify) or the hand (set), the clock (at) and
TouchOSC's calls (init, update), and expect: what it shows and sends then. The seam is what a
script sees: self (its tag, values, colour, messages...), its parent and root, getMillis and sendOSC.

expect's keys: "sent", what it sent since the expect before, [[address, [args]]]; "took", whether
onReceiveOSC took each message heard since (returned true); a property of the control ("x", "y", "text",
"touch", "color" [r, g, b] (a node's may give a 4th, its alpha), "alpha", "visible", "interactive", "steps", "textSize", "frame" [x, y, w, h],
"enabled", each message's flag) or of another control by name ("<name>.<property>"); and
"<name>.notified", the notifies it got since the expect before, [[key, value]]."""
from lumensynth import matrix
from lumensynth import touchosc_export as tx
from lumensynth import touchosc_wire

SYNC = "/lumensynth/sync"
CONFIRM = matrix.CONFIRM
EMPTY = list(tx.NEST_EMPTY)
WHITE = [1, 1, 1]
RED = [0.85, 0.12, 0.12]
BASE = [0.2, 0.3, 0.4]


def script(name):
    """A *_SCRIPT by name, as the export puts it in a control (CHOICE's with its MAX filled in)."""
    text = getattr(tx, name + "_SCRIPT")
    filled = {"CHOICE": {"max": tx.MAX_INPUTS}, "SWITCH": {"bypass": "m_bypass"}, "SWITCHED": {"row": "fold"}}
    return text % filled[name] if name in filled else text


def node(name, type="BUTTON", tag="", color=(1, 1, 1), frame=(0, 0, 100, 40), visible=True, interactive=True,
         steps=1, text_size=15, messages=(True,), children=(), orientation=None, **values):
    orientation = orientation if orientation is not None else 1 if type == "RADIO" else 0      # TouchOSC's: 1 and 3 lie across
    return {"name": name, "type": type, "tag": tag, "color": list(color), "frame": list(frame), "visible": visible,
            "orientation": orientation,
            "interactive": interactive, "steps": steps, "textSize": text_size, "messages": list(messages),
            "children": list(children), "values": {"x": 0, "y": 0, "touch": False, "text": "", **values}}


def label(name, **kw):
    return node(name, type="LABEL", **kw)


CASES = []


def case(names, title, control, steps, around=(), elsewhere=(), text=None):
    """A case of the scripts `names` (joined, in that order, as a control's script), or `text`."""
    names = names.split("+")
    tree = node("root", "GROUP", children=[node("group", "GROUP", children=[control, *around]), *elsewhere])
    CASES.append({"id": f"{'+'.join(names)}: {title}", "names": names,
                  "script": text if text is not None else "".join(script(n) for n in names),
                  "tree": tree, "self": control["name"], "steps": [list(s) for s in steps]})


def init():
    return ("init",)


def update():
    return ("update",)


def at(ms):
    return ("at", ms)


def hear(address, *args):
    return ("osc", address, list(args))


def notify(key, value=None):
    return ("notify", key, value)


def hand(key, v):
    return ("set", key, v)


def turn(name, x):
    """Another control of the scene, `name`, set to `x`."""
    return ("turn", name, x)


def press():
    return hand("x", 1)


def release():
    return hand("x", 0)


def touch(on):
    return hand("touch", on)


def expect(looks=None, **kw):
    return ("expect", {**(looks or {}), **kw})


def tap(start, x):
    """A tap at `start` ms landing the value at x, 60 ms long."""
    return [at(start), touch(True), at(start + 5), hand("x", x), at(start + 60), touch(False)]


def target(t, n, rgb=(0.5, 0.3, 0.7)):
    return notify("target", [t, n, *rgb])


def hexrgb(h):
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]


# ------------------------------------------------------------ LIT, ARMED, ROOT, TEXT
case("LIT", "red while the host's Blackout is on, its own colour at 0", node("ctl", color=BASE), [
    init(), hear("/lumensynth/blackout", 1), expect(took=[True], color=RED, sent=[]),
    hear("/lumensynth/blackout", 0), expect(took=[True], color=BASE),
    hear("/lumensynth/other", 1), expect(took=[False], color=BASE)])

PENDING = "/lumensynth/a_take/pending"
case("ARMED", "blinks white every 300 ms while pending, its colour at 0", node("ctl", color=BASE), [
    init(), hear(PENDING, 1), expect(took=[True]),
    at(0), update(), expect(color=WHITE), at(300), update(), expect(color=BASE), at(600), update(), expect(color=WHITE),
    hear(PENDING, 0), expect(took=[True], color=BASE), at(1200), update(), expect(color=BASE),
    hear("/lumensynth/a_take/x", 1), expect(took=[False])])
case("TARGET+ARMED", "a tab change stops the blink and takes the tab's colour",
     node("ctl", tag="11", color=BASE, messages=(True, False)), [
         init(), hear(PENDING, 1), target(2, 2), expect(color=[0.5, 0.3, 0.7], enabled=[False, True]),
         at(0), update(), expect(color=[0.5, 0.3, 0.7])])

case("ROOT", "asks for every value as it opens, and once more a second later", node("root_script"), [
    init(), expect(sent=[[SYNC, []]]), at(500), update(), expect(sent=[]),
    at(1001), update(), expect(sent=[[SYNC, []]]), at(3000), update(), expect(sent=[])])

case("TEXT", "a label renamed while served shows its text", label("ctl", text="old"), [init(), expect(text="Side A")],
     text=touchosc_wire.text_script("Side A"))
case("TEXT", "brackets in the text", label("ctl"), [init(), expect(text="a]]b [x]")],
     text=touchosc_wire.text_script("a]]b [x]"))

# ------------------------------------------------------------ the XY router panel
case("XY_BACK", "a press tells the panel back, a release nothing", node("ctl"), [
    press(), expect({"group.notified": [["back"]]}), release(), expect({"group.notified": []})])

case("XY_DEST", "a press picks its destination in its colour", node("ctl", tag="2 4 xy_sources", color=BASE), [
    press(), expect({"xy_sources.notified": [["pick", [2, 4, *BASE]]]}), release(), expect({"xy_sources.notified": []})],
     elsewhere=[node("xy_sources", "GROUP")])

LABELS = "/lumensynth/m/inputs/labels"
case("XY_SHOWS", "names the source routed there", label("ctl", tag=f"/lumensynth/m/output2 {LABELS}"), [
    hear("/lumensynth/m/output2", 3), expect(took=[True], text=""),
    hear(LABELS, "Cam", "Gfx", "Mac"), expect(text="Mac"), hear("/lumensynth/m/output2", 1), expect(text="Cam"),
    hear("/LumenSynth/M/Output2", 2), expect(text="Gfx"), hear("/lumensynth/m/output2", 0), expect(text=""),
    hear("/lumensynth/m/output1", 1), expect(took=[False], text="")])

case("XY_PANEL", "a pick points the sources, names the heading and asks; back hides them",
     node("xy_src", "GROUP", tag="m1 xy_dests\nProgram\nPreview", visible=False,
          children=[label("xy_src_heading"), node("s1"), node("s2")]), [
         init(), notify("pick", [2, 2, 0.5, 0.3, 0.7]),
         expect({"s1.notified": [["target", [2, 2, 0.5, 0.3, 0.7]]], "s2.notified": [["target", [2, 2, 0.5, 0.3, 0.7]]],
                 "xy_src_heading.text": "Preview: pick a source", "xy_dests.visible": False},
                visible=True, sent=[[SYNC, ["m1"]]]),
         notify("pick", [1, 2, 0.5, 0.3, 0.7]), expect({"xy_src_heading.text": "Cam A: pick a source"}),
         notify("back"), expect({"xy_dests.visible": True}, visible=False, sent=[])],
     around=[node("xy_dests", "GROUP", children=[label("xy_dest1_label", text="Cam A")])])

OUT1, OUT2 = "/lumensynth/m/output1", "/lumensynth/m/output2"

POP_TAG = f"{OUT1}=2 {OUT2}=5\nlabels {LABELS}\n2 pop1 1 2 spiral Spiral\n3 pop1 2 2 rings Rings\n4 pop2 1 1 clip,clip_tint Clip"


def panels():
    return [label("pop_label"), node("pop1", "GROUP", visible=False, children=[label("pop1_heading"), node("c1")]),
            node("pop2", "GROUP", visible=False, children=[label("pop2_heading"), node("c2"), node("c2_card", "BOX", color=(1, 1, 1, 0.5))])]


case("POPOUT", "a press opens the panel of what is routed, pointed at it, and another closes it",
     node("pop", tag=POP_TAG, color=BASE), [
         init(), expect({"pop1.visible": False}, visible=True, sent=[]), press(), release(),
         expect({"pop1.visible": True, "pop2.visible": False, "pop1_heading.text": "Spiral",
                 "c1.notified": [["target", [1, 2, *BASE]]]}, sent=[[SYNC, ["spiral"]]]),
         press(), release(), expect({"pop1.visible": False, "c1.notified": []}, sent=[])], around=panels())
case("POPOUT", "open, it follows the routing, by the inputs' names, and closes on something without one",
     node("pop", tag=POP_TAG, color=BASE), [
         init(), press(), release(), expect(sent=[[SYNC, ["spiral"]]]), hear(LABELS, "Cam", "Spiral", "Circles", "Clip"),
         hear(OUT1, 3), expect({"pop1_heading.text": "Circles", "pop1.visible": True}, took=[True, True], sent=[[SYNC, ["rings"]]]),
         hear(OUT1, 3), expect(sent=[]), hear(OUT1, 4),
         expect({"pop1.visible": False, "pop2.visible": True, "c2.notified": [], "c2_card.color": BASE, "c2_card.alpha": 0.5},
                sent=[[SYNC, ["clip", "clip_tint"]]]),
         hear(OUT1, 1), expect({"pop2.visible": False, "pop_label.visible": False}, visible=False, sent=[]),
         hear(OUT1, 2), expect({"pop1.visible": False, "pop_label.visible": True}, visible=True, sent=[])], around=panels())
case("POPOUT", "a tab picked shows its own output's, in its colour; Close closes it",
     node("pop", tag=POP_TAG, color=BASE), [
         init(), hear(OUT2, 3), press(), release(), expect(sent=[[SYNC, ["spiral"]]]), target(2, 2, (1, 0, 0)),
         expect({"c1.notified": [["target", [2, 2, 1, 0, 0]]]}, color=[1, 0, 0], sent=[[SYNC, ["rings"]]]),
         notify("close"), expect({"pop1.visible": False}, visible=True, sent=[]),
         hear("/lumensynth/other", 1), expect(took=[False])], around=panels())
case("POPOUT_CLOSE", "a press tells the popout's button", node("ctl", tag="pop"), [
    press(), expect({"pop.notified": [["close"]]}), release(), expect({"pop.notified": []})], elsewhere=[node("pop")])

case("TIMING", "a press shows the panel its tag names, and another hides it", node("timing", tag="timing_panel"), [
    press(), expect({"timing_panel.visible": True}, sent=[]), release(), expect({"timing_panel.visible": True}),
    press(), expect({"timing_panel.visible": False})], around=[node("timing_panel", "GROUP", visible=False)])
case("TIMING", "the panel's Close hides it", node("ctl", tag="timing_panel"), [
    press(), expect({"timing_panel.visible": False}), release(), expect(sent=[])], elsewhere=[node("timing_panel", "GROUP")])

case("XY_SOURCE", "a punch routes its input and goes back to the destinations", node("ctl", tag=f"{OUT2} 3 0"), [
    init(), press(), expect({"group.notified": [["back"]]}, sent=[[OUT2, [3]]])])
case("XY_SOURCE", "held, it confirms and goes back", node("ctl", tag=f"{OUT2} 3 0.6"), [
    init(), expect({"ctl_ring.visible": True}), at(0), press(), at(300), update(),
    expect({"ctl_ring.x": 0.5, "group.notified": []}, sent=[]),
    at(600), update(), expect({"ctl_ring.x": 1, "group.notified": [["back"]]}, sent=[[OUT2, [3, CONFIRM]]])],
     around=[node("ctl_ring", "RADIAL")])

# ------------------------------------------------------------ the Matrix's buttons
case("CROSSPOINT", "a press routes its input; lit while the output shows it; named by the labels",
     node("ctl", tag=f"{OUT2} 3 0", color=BASE), [
         init(), press(), expect(sent=[[OUT2, [3]]]), release(), expect(sent=[], **{"ctl_ring.x": 0}),
         hear(OUT2, 3), expect(took=[True], color=WHITE), hear(OUT2, 1), expect(color=BASE),
         hear(LABELS, "A", "B", "Cam C"), expect({"ctl_label.text": "Cam C"}, took=[True]),
         hear(OUT1, 3), expect(took=[False], color=BASE)],
     around=[label("ctl_label"), node("ctl_ring", "RADIAL")])
case("CROSSPOINT", "a Feedback crosspoint's: let go sooner sends nothing; held, it confirms",
     node("ctl", tag=f"{OUT2} 3 0.6"), [
         init(), at(0), press(), at(300), update(), expect({"ctl_ring.x": 0.5}, sent=[]),
         at(400), release(), expect({"ctl_ring.x": 0}, sent=[]),
         at(1000), press(), at(1600), update(), expect({"ctl_ring.x": 1}, sent=[[OUT2, [3, CONFIRM]]]),
         at(1700), update(), expect(sent=[])],
     around=[node("ctl_ring", "RADIAL")])

LOAD, LOADED = "/lumensynth/m/salvo/load", "/lumensynth/m/salvo/loaded"
case("SALVO", "a press loads it; lit while the host says it was loaded last",
     node("ctl", tag=f"{LOAD} {LOADED} 0\nWide shot", color=BASE), [
         init(), press(), expect(sent=[[LOAD, ["Wide shot"]]]), release(),
         hear(LOADED, "Wide shot"), expect(took=[True], color=WHITE), hear(LOADED, "Close"), expect(color=BASE),
         hear(LOAD, "Wide shot"), expect(took=[False], color=BASE)])
case("SALVO", "a Safe Salvo's: held to load", node("ctl", tag=f"{LOAD} {LOADED} 0.6\nSafe wide"), [
    init(), at(0), press(), at(300), update(), at(400), release(), expect({"ctl_ring.x": 0}, sent=[]),
    at(1000), press(), at(1600), update(), expect({"ctl_ring.x": 1}, sent=[[LOAD, ["Safe wide"]]])],
     around=[node("ctl_ring", "RADIAL")])

NEST_AROUND = [label("ctl_label"), node("ctl_ring", "RADIAL"), node("ctl_loop")]
case("NEST_BUTTON", "the labels wake or dim it; lit while routed; a tab switches its crosspoint",
     node("ctl", tag=f"{OUT1}|{OUT2} 3 0 0.1,0.2,0.3", messages=(True, False, True)), [
         init(), expect({"ctl_ring.visible": False, "ctl_loop.visible": False}, color=WHITE),
         hear(LABELS, "Cam", "Gfx", "3", "Mac"),
         expect({"ctl_label.text": ""}, took=[True], interactive=False, color=EMPTY),
         hear(LABELS, "Cam", "Gfx", "Title", "Mac"),
         expect({"ctl_label.text": "Title"}, interactive=True, color=[0.1, 0.2, 0.3]),
         hear(OUT1, 3), expect(took=[True], color=WHITE), hear(OUT2, 3), expect(took=[False]),
         press(), expect(sent=[[OUT1, [3]]]), release(), expect(sent=[]),
         target(2, 2, (0.5, 0.5, 0.5)), expect({"ctl_label.text": "Title"}, enabled=[False, True, True], color=[0.5, 0.5, 0.5]),
         press(), expect(sent=[[OUT2, [3]]])],
     around=NEST_AROUND)
case("NEST_BUTTON", "/loops feedback makes it held, with its ring and mark",
     node("ctl", tag=f"{OUT1} 2 0", color=BASE, messages=(True, True, True)), [
         init(), hear(OUT1 + "/loops", 2),
         expect({"ctl_ring.visible": True, "ctl_loop.visible": True}, took=[True], interactive=True, color=BASE),
         at(1000), press(), at(1300), update(), expect({"ctl_ring.x": 0.5}, sent=[]),
         at(1400), release(), expect({"ctl_ring.x": 0}, sent=[]),
         at(2000), press(), at(2600), update(), expect({"ctl_ring.x": 1}, sent=[[OUT1, [2, CONFIRM]]]),
         release(), hear(OUT1 + "/loops"), expect({"ctl_ring.visible": False, "ctl_loop.visible": False}),
         press(), expect(sent=[[OUT1, [2]]])],
     around=NEST_AROUND)
case("NEST_BUTTON", "a grid place takes its turn of what the output offers, but for the row's",
     node("ctl", tag=f"{OUT1} 1 0 0.1,0.2,0.3 2:4", messages=(True, True, True)), [
         init(), hear(LABELS, "A", "B", "3", "D", "E"), expect({"ctl_label.text": "A"}),
         hear(OUT1 + "/offered", 1, 2, 3, 4, 5), expect({"ctl_label.text": "B"}, took=[True]),
         hear(OUT1 + "/offered", 1, 4, 5), expect({"ctl_label.text": "E"}),
         press(), expect(sent=[[OUT1, [5]]]), release(),
         hear(OUT1 + "/offered", 4), expect({"ctl_label.text": ""}, interactive=False, color=EMPTY),
         press(), expect(sent=[])],
     around=NEST_AROUND)
case("NEST_BUTTON", "a row place is empty while the output doesn't offer it",
     node("ctl", tag=f"{OUT1} 4 0 0.1,0.2,0.3 row:4", messages=(True, True, True)), [
         init(), hear(LABELS, "A", "B", "C", "D"), hear(OUT1 + "/offered", 1, 2, 3, 4), expect({"ctl_label.text": "D"}, interactive=True),
         hear(OUT1 + "/offered", 1, 2, 3), expect({"ctl_label.text": ""}, interactive=False)],
     around=NEST_AROUND)
case("NEST_BUTTON", "the tag's names until feedback; a tab's input 0 is empty",
     node("ctl", tag=f"{OUT1}|{OUT2} 2|0 0 0.1,0.2,0.3\n2=Cam B", messages=(True, False)), [
         init(), target(1, 2), expect({"ctl_label.text": "Cam B"}, interactive=True, color=[0.5, 0.3, 0.7]),
         target(2, 2), expect({"ctl_label.text": ""}, interactive=False, color=EMPTY, enabled=[False, True])],
     around=NEST_AROUND)

NEST_TAG = f"sync {OUT1}=2 {OUT2}=3\n2=Mix\n3=Brightness level\nat 3=10 20 30 40"
case("NEST_FADER", "plays the input the tab's output routes: its block, name and place",
     node("f1", "FADER", tag=NEST_TAG, messages=(True, False, True, True)), [
         init(), target(2, 2, (0.1, 0.2, 0.3)),
         expect({"f1_name.visible": True, "f1_name.frame": [10, 0, 30, 40], "f1_name.text": "Brightness level",
                 "f1_name.textSize": 9}, enabled=[False, True, True, True], visible=True, frame=[10, 20, 30, 40],
                color=[0.1, 0.2, 0.3]),
         target(1, 2), expect({"f1_name.text": "Mix", "f1_name.textSize": 15}, enabled=[True, False, True, True]),
         hear(OUT1, 3), expect({"f1_name.text": "Brightness level"}, took=[True], sent=[[SYNC, []]]),
         hear(OUT1, 3), expect(sent=[]),
         hear(OUT1, 5), expect({"f1_name.visible": False}, enabled=[False, False, True, True], visible=False, sent=[[SYNC, []]]),
         hear(OUT2, 2), expect(took=[True], sent=[], visible=False), hear("/lumensynth/m/output3", 2), expect(took=[False])],
     around=[label("f1_name")])
case("NEST_FADER", "a name's size counts its characters, not its bytes",
     node("f1", "FADER", tag=f"{OUT1}=3\n3=Lumière", messages=(False, True)), [
         init(), target(1, 1), expect({"f1_name.text": "Lumière", "f1_name.textSize": 12}, enabled=[True, True], sent=[])],
     around=[label("f1_name")])

PRESET_TAG = f"{OUT1}=2 {OUT2}=3\n3=/lumensynth/cam1\nat 3=10 20 30 40\npreset 4"
case("PRESET", "shows for a PTZ camera's input; a tap recalls, a hold stores",
     node("p1", tag=PRESET_TAG, messages=(True, True)), [
         init(), target(1, 2, (0.1, 0.2, 0.3)),
         expect({"p1_ring.visible": False, "p1_label.visible": False}, visible=False, color=[0.1, 0.2, 0.3]),
         target(2, 2), expect({"p1_ring.visible": True, "p1_label.visible": True, "p1_ring.frame": [14, 29, 22, 22],
                               "p1_label.frame": [10, 20, 30, 40]}, visible=True, frame=[10, 20, 30, 40]),
         at(0), press(), at(100), update(), at(200), release(),
         expect({"p1_ring.x": 0}, sent=[["/lumensynth/cam1/recall", [4]]]),
         at(1000), press(), at(1600), update(), expect({"p1_ring.x": 1}, sent=[["/lumensynth/cam1/store", [4]]]),
         at(1700), release(), expect(sent=[]),
         hear(OUT2, 2), expect(took=[True], visible=False), press(), release(), expect(sent=[]),
         hear("/lumensynth/m/output5", 3), expect(took=[False])],
     around=[node("p1_ring", "RADIAL"), label("p1_label")])

# ------------------------------------------------------------ JOYSTICK, DOUBLE_TAP
STICK = "joystick:/c/pan_speed,/c/tilt_speed,/c/pan_mode,/c/tilt_mode"
case("JOYSTICK", "a touch drives the speeds, squared past the dead zone; let go, it springs back and stops",
     node("pad", "XY", tag=STICK, messages=(True, True), x=0.5, y=0.5), [
         touch(True), expect(sent=[["/c/pan_mode", ["speed"]], ["/c/tilt_mode", ["speed"]],
                                   ["/c/pan_speed", [0]], ["/c/tilt_speed", [0]]]),
         hand("x", 1), expect(sent=[["/c/pan_speed", [1]], ["/c/tilt_speed", [0]]]),
         hand("y", 0.25), expect(sent=[["/c/pan_speed", [1]], ["/c/tilt_speed", [-(((0.5 - 0.12) / 0.88) ** 2)]]]),
         hand("x", 0.54), expect(sent=[["/c/pan_speed", [0]], ["/c/tilt_speed", [-(((0.5 - 0.12) / 0.88) ** 2)]]]),
         touch(False), expect(x=0.5, y=0.5, sent=[["/c/pan_speed", [0]], ["/c/tilt_speed", [0]]])])
case("JOYSTICK", "an ordinary pad's block sends nothing and stays where it was let go",
     node("pad", "XY", tag="joystick:-|" + STICK.split(":")[1], messages=(True, True, False, False), x=0.5, y=0.5), [
         touch(True), hand("x", 0.9), touch(False), expect(x=0.9, sent=[])])
SHARED = f"{OUT1}=2 {OUT2}=3\n2=X / Y\n3=Pan / Tilt\njoystick:-|" + STICK.split(":")[1]
SHARED_MESSAGES = (True, True, False, False, True, True)
case("NEST_FADER+JOYSTICK", "routed to a PTZ camera, or its tab picked, it goes to its middle and sends nothing",
     node("pad", "XY", tag=SHARED, messages=SHARED_MESSAGES, x=0, y=0), [
         init(), target(1, 2), expect(x=0, y=0, sent=[]), target(2, 2), expect(x=0.5, y=0.5, sent=[]),
         target(1, 2), hand("x", 0.1), expect(x=0.1), hear(OUT1, 3), expect(took=[True], x=0.5, y=0.5, sent=[])],
     around=[label("pad_name")])
case("NEST_FADER+JOYSTICK", "a finger on it isn't moved by the routing",
     node("pad", "XY", tag=SHARED, messages=SHARED_MESSAGES, x=0, y=0), [
         init(), target(1, 2), touch(True), hand("x", 0.9), hear(OUT1, 3), expect(took=[True], x=0.9, y=0, sent=[])],
     around=[label("pad_name")])

# ------------------------------------------------------------ ROCKER: a zoom rocker's buttons (the builder's swap, #688)
case("ROCKER", "a press nudges the fader beside it by its step, again while held, and stops at its end",
     node("fx_up", tag="rocker fx 0.2 100"), [
         press(), expect({"fx.x": 0.5}, sent=[]), at(399), update(), expect({"fx.x": 0.5}),
         at(400), update(), expect({"fx.x": 0.7}), at(450), update(), expect({"fx.x": 0.7}),
         at(500), update(), expect({"fx.x": 0.9}), at(600), update(), at(700), update(), expect({"fx.x": 1}),
         release(), at(900), update(), expect({"fx.x": 1})],
     around=[node("fx", "FADER", x=0.3)])
case("ROCKER", "its down button's step is under 0, and with no repeat a hold nudges once",
     node("fx_down", tag="rocker fx -0.25 0"), [
         press(), at(2000), update(), expect({"fx.x": 0.05}), release(), press(), expect({"fx.x": 0})],
     around=[node("fx", "FADER", x=0.3)])
case("ROCKER", "on a shared page it takes its tab's colour and hides, with its sign, where the fader isn't",
     node("fx_up", tag="rocker fx 0.2 100"), [
         target(2, 2, (0.1, 0.2, 0.3)), expect({"fx_up_label.visible": False}, visible=False, color=[0.1, 0.2, 0.3]),
         target(1, 2), expect({"fx_up_label.visible": True}, visible=True)],
     around=[node("fx", "FADER", tag="10 x=/a|- reset:/a|-"), label("fx_up_label")])

# ------------------------------------------------------------ WHEEL: an endless control seen edge-on (#688)
WHEEL = "wheel fx 0.5 1"
case("WHEEL", "a drag along it nudges the fader beside it by its distance times its sensitivity; where the finger lands moves nothing",
     node("fx_wheel", "FADER", tag=WHEEL, x=0.5), [
         at(1000), touch(True), hand("x", 0.7), expect({"fx.x": 0.3}, sent=[]),
         hand("x", 0.9), expect({"fx.x": 0.4}), hand("x", 0.5), expect({"fx.x": 0.2}),
         touch(False), expect({"fx.x": 0.2}, x=0.5)],                   # let go, its handle rests in the middle
     around=[node("fx", "FADER", x=0.3)])
case("WHEEL", "it has no end of its own: a stroke goes on from where the value is, which stops at the parameter's ends",
     node("fx_wheel", "FADER", tag=WHEEL, x=0.5), [
         at(1000), touch(True), hand("x", 0), hand("x", 1), expect({"fx.x": 0.8}), touch(False),
         at(2000), touch(True), hand("x", 0), hand("x", 1), expect({"fx.x": 1}), hand("x", 0.9), expect({"fx.x": 0.95}), touch(False)],
     around=[node("fx", "FADER", x=0.3)])
case("WHEEL", "a jump that comes before its touch is where the finger landed too",
     node("fx_wheel", "FADER", tag=WHEEL, x=0.5), [
         at(1000), hand("x", 0.2), at(1002), touch(True), hand("x", 0.4), expect({"fx.x": 0.4})],
     around=[node("fx", "FADER", x=0.3)])
case("WHEEL", "two taps reset the parameter its fader plays now, and a drag is no tap",
     node("fx_wheel", "FADER", tag=WHEEL, x=0.5), [
         *tap(1000, 0.8), expect(sent=[]), *tap(1200, 0.8), expect({"fx.x": 0.3}, sent=[["/b/reset", []]]),
         at(3000), touch(True), hand("x", 0.6), hand("x", 0.9), at(3050), touch(False), *tap(3200, 0.4), expect(sent=[]),
         *tap(5000, 0.4), *tap(5500, 0.4), expect(sent=[])],             # too far apart
     around=[node("fx", "FADER", x=0.3, tag="01 x=/a|/b reset:/a|/b", messages=(False, True, True, True))])
case("WHEEL", "one made without the reset takes no double tap",
     node("fx_wheel", "FADER", tag="wheel fx 0.5 0", x=0.5), [*tap(1000, 0.8), *tap(1200, 0.8), expect(sent=[])],
     around=[node("fx", "FADER", x=0.3, tag="reset:/a")])
case("WHEEL", "on a shared page it takes its tab's colour and hides where the fader isn't",
     node("fx_wheel", "FADER", tag=WHEEL), [
         target(2, 2, (0.1, 0.2, 0.3)), expect(visible=False, color=[0.1, 0.2, 0.3]), target(1, 2), expect(visible=True)],
     around=[node("fx", "FADER", tag="10 x=/a|- reset:/a|-")])

# ------------------------------------------------------------ SPRING, CAMERA: a PTZ camera's focus, its panel
case("SPRING", "let go, it goes back to its middle and sends 0 to the one the touch began on",
     node("f", "FADER", tag="spring:-|/c/focus_speed", messages=(False, True), x=0.5), [
         touch(True), hand("x", 0.9), expect(x=0.9, sent=[]), touch(False), expect(x=0.5, sent=[["/c/focus_speed", [0]]])])
case("SPRING", "an ordinary parameter's block stays where it was let go",
     node("f", "FADER", tag="spring:-|/c/focus_speed", messages=(True, False), x=0.5), [
         touch(True), hand("x", 0.9), touch(False), expect(x=0.9, sent=[])])
case("SPRING", "sprung in the builder, a parameter that is no speed is reset as it is let go",
     node("f", "FADER", tag="spring:/c/hue/reset|-", messages=(True, False), x=0.2), [
         touch(True), hand("x", 0.9), expect(sent=[]), touch(False), expect(x=0.9, sent=[["/c/hue/reset", []]])])
MODE = "/lumensynth/ptz/focus_mode"
case("AUTO", "the shade over a camera's focus shows while its focus mode is auto, with its word",
     node("f_auto", "BOX", tag=f"auto:{MODE}=0", visible=False), [
         init(), expect({"f_auto_label.visible": False}, visible=False, sent=[]),
         hear(MODE, "auto"), expect({"f_auto_label.visible": True}, took=[True], visible=True, sent=[]),
         hear("/lumensynth/ptz/exposure", "manual"), expect(took=[False], visible=True),
         hear(MODE, "manual"), expect({"f_auto_label.visible": False}, took=[True], visible=False)],
     around=[label("f_auto_label", visible=False)])
case("AUTO", "on a shared page it shows for the tab picked, and never on one without the control",
     node("f_auto", "BOX", tag=f"auto:{MODE}=1|/lumensynth/b/focus_mode=0|-"), [
         init(), expect(visible=True), target(2, 3), expect({"f_auto_label.visible": False}, visible=False),
         hear("/lumensynth/b/focus_mode", "auto"), expect(visible=True), target(3, 3), expect(visible=False),
         hear(MODE, "manual"), target(1, 3), expect(visible=False)],
     around=[label("f_auto_label")])
HELD = [node("b_ring", "RADIAL")]
case("HOLD", "a toggle held long enough sends the other of what the host says, let go sooner nothing",
     node("b", tag="hold:0.5:toggle:/c/on", messages=(True,)), [
         init(), at(0), touch(True), press(), at(300), update(), expect({"b_ring.x": 0.6}, sent=[]),
         touch(False), release(), update(), expect({"b_ring.x": 0}, x=0, sent=[]),
         at(1000), touch(True), press(), at(1500), update(), expect({"b_ring.x": 1}, sent=[["/c/on", [1]]]),
         at(1600), update(), expect(sent=[]), release(), touch(False), expect({"b_ring.x": 0}, x=1),
         at(2000), touch(True), press(), at(2500), update(), expect(sent=[["/c/on", [0]]]), touch(False), release(), expect(x=0)],
     around=HELD)
case("HOLD", "it is lit while the host says so, and stays so whichever comes first of its release and the touch's end",
     node("b", tag="hold:1:toggle:/c/on"), [
         init(), hear("/C/on", 1), expect(took=[True], x=1), touch(True), press(), touch(False), release(), expect(x=1, sent=[]),
         hear("/c/on", 0), expect(x=0), hear("/c/other", 1), expect(took=[False], x=0)], around=HELD)
case("TARGET+HOLD", "a press on a shared page sends to the tab's address, and a tab picked under it ends the hold",
     node("b", tag="11 hold:0.5:press:/a/take|/b/take", messages=(True, False)), [
         init(), target(2, 2, (0.1, 0.2, 0.3)), expect(enabled=[False, True], color=[0.1, 0.2, 0.3]),
         at(0), touch(True), press(), at(500), update(), expect(sent=[["/b/take", []]]), touch(False), release(),
         at(1000), touch(True), press(), target(1, 2), at(1600), update(), expect({"b_ring.x": 0}, sent=[])], around=HELD)
case("TARGET+COLOUR", "pointed at a tab, a control in a colour of its own keeps it",
     node("f", "FADER", tag="11", color=BASE, messages=(True, False)), [
         target(2, 2, (1, 0, 0)), expect(enabled=[False, True], color=BASE)])
case("COLOUR", "what another script is told besides is told it still",
     node("f", "FADER", color=BASE), [notify("resync"), target(1, 1, (1, 0, 0)), expect(color=BASE)])
case("COLOUR_PAD", "a colour picked is sent as its red, green and blue, and drawn: hue across, black to white upwards",
     node("p", "XY", tag="colour:/c/tint", messages=(True,), x=0, y=0), [
         touch(True), hand("x", 0.5), hand("y", 0.5), expect(color=[0, 1, 1], sent=[["/c/tint", [0, 0, 0]], ["/c/tint", [0, 1, 1]]]),
         hand("y", 1), expect(color=WHITE, sent=[["/c/tint", [1, 1, 1]]]), hand("y", 0.25), expect(color=[0, 0.5, 0.5], sent=[["/c/tint", [0, 0.5, 0.5]]]),
         hand("y", 0), expect(color=[0.2, 0.2, 0.2], sent=[["/c/tint", [0, 0, 0]]])])
case("COLOUR_PAD", "the host's colour puts it where that is picked, a grey where it was across, and sends nothing back",
     node("p", "XY", tag="colour:/c/tint", messages=(True,), x=0.3, y=0), [
         hear("/C/tint", "#ffffff"), expect(took=[True], x=0.3, y=1, color=WHITE),
         hear("/c/tint", "#0000ff"), expect(took=[True], x=4 / 6, y=0.5, color=[0, 0, 1]),
         hear("/c/tint", "#ff00ff"), expect(took=[True], x=5 / 6, y=0.5),
         hear("/c/tint", "none"), hear("/c/other", "#ff0000"), expect(took=[True, False], x=5 / 6, sent=[]),
         touch(True), hear("/c/tint", "#ff0000"), expect(took=[True], x=5 / 6), touch(False)])
case("TARGET+COLOUR_PAD", "on a shared page it shows and plays the picked tab's own colour, not the tab's",
     node("p", "XY", tag="111 colour:/a/tint|/b/tint|-", color=BASE, messages=(True, False, False), x=0, y=0.5), [
         hear("/b/tint", "#00ffff"), expect(took=[True], x=0, color=BASE), target(2, 3, (1, 0, 0)),
         expect(x=0.5, y=0.5, color=[0, 1, 1], enabled=[False, True, False]), touch(True), hand("y", 1),
         expect(sent=[["/b/tint", [1, 1, 1]]])])
TINT = "/c/tint"
SAT, SAVED = node("p_sat", "FADER", x=1), node("p_colour1", x=1)
DUSTY, WARM = [0x6b / 255, 0x7f / 255, 0x99 / 255], [0x8c / 255, 0x85 / 255, 0x7b / 255]
BLUE = [82 / 23 / 6, 0.184, 26 / 51]                        # DUSTY's hue, saturation and lightness


def pad(**kw):
    return node("p", "XY", **{"tag": f"colour:{TINT}", "messages": (True,), "x": 0, "y": 0.5, **kw})


case("COLOUR_PAD", "a dusty blue and a warm grey are reached with the saturation beside it (#867)", pad(), [
         touch(True), hand("x", BLUE[0]), hand("y", BLUE[2]), touch(False), expect(), notify("saturation", BLUE[1]),
         expect(sent=[[TINT, DUSTY]], color=DUSTY),
         touch(True), hand("x", 10 / 102), hand("y", 263 / 510), touch(False), expect(), notify("saturation", 34 / 494),
         expect(sent=[[TINT, WARM]], color=WARM)], around=[SAT])
case("COLOUR_PAD", "the host's colour is shown with its saturation, which its fader is told", pad(), [
         hear(TINT, "#6b7f99"), expect(took=[True], x=BLUE[0], y=BLUE[2], color=DUSTY, sent=[],
                                       **{"p_sat.notified": [["shown", [BLUE[1], *DUSTY]]]})], around=[SAT])
case("COLOUR_PAD", "the saturation changed keeps the hue and the lightness", pad(), [
         hear(TINT, "#ff0000"), hear(TINT, "#0000ff"), expect(), notify("saturation", 0.5),
         expect(x=4 / 6, y=0.5, sent=[[TINT, [0.25, 0.25, 0.75]]]), notify("saturation", 1), expect(x=4 / 6, sent=[[TINT, [0, 0, 1]]])],
     around=[SAT])
case("COLOUR_PAD", "taken to grey, black or white, by the hand or the host, it comes back with the hue it had", pad(), [
         hear(TINT, "#0000ff"), notify("saturation", 0), expect(sent=[[TINT, [0.5, 0.5, 0.5]]]), hear(TINT, "#808080"),
         notify("saturation", 1), expect(took=[True], x=4 / 6, sent=[[TINT, [0, 0, 1]]]),
         hear(TINT, "#000000"), touch(True), hand("y", 0.5), touch(False), expect(x=4 / 6, sent=[[TINT, [0, 0, 1]]]),
         hear(TINT, "#ffffff"), touch(True), hand("y", 0.5), touch(False), expect(x=4 / 6, sent=[[TINT, [0, 0, 1]]]),
         hear(TINT, "#404040"), expect(x=4 / 6, y=64 / 255), notify("saturation", 1), expect(x=4 / 6, sent=[[TINT, [0, 0, 128 / 255]]])],
     around=[SAT])
case("COLOUR_PAD", "the host's answer, rounded to a step of 255, leaves the pick where the hand left it", pad(), [
         touch(True), hand("x", 0.6013), hand("y", 0.0123), touch(False), notify("saturation", 0.1007), expect(),
         hear(TINT, "#030303"), expect(took=[True], x=0.6013, y=0.0123)], around=[SAT])
case("COLOUR_PAD", "while its saturation is held the host's colour moves neither", pad(), [
         hear(TINT, "#ff0000"), expect(), hear(TINT, "#00ff00"), expect(took=[True], x=0, **{"p_sat.notified": []})],
     around=[node("p_sat", "FADER", x=1, touch=True)])
case("COLOUR_PAD", "a saved colour tapped is picked at once, and one held is stored", pad(), [
         notify("pick", DUSTY), expect(x=BLUE[0], y=BLUE[2], sent=[[TINT, DUSTY]]),
         notify("store", "/s/3"), expect(sent=[["/s/3", DUSTY]])], around=[SAT])
case("TARGET+COLOUR_PAD", "on a shared page each tab keeps its own hue through a grey",
     pad(tag="11 colour:/a/tint|/b/tint", messages=(True, False)), [
         hear("/a/tint", "#0000ff"), hear("/a/tint", "#808080"), target(2, 2), hear("/b/tint", "#00ff00"), expect(x=2 / 6),
         target(1, 2), expect(x=4 / 6), notify("saturation", 1), expect(x=4 / 6, sent=[["/a/tint", [1 / 255, 1 / 255, 1]]])], around=[SAT])
case("SATURATION", "moved, it tells its pad; told what the pad shows, it stands there in that colour",
     node("p_sat", "FADER", x=1), [
         touch(True), hand("x", 0.4), expect({"p.notified": [["saturation", 0.4]]}, sent=[]),
         notify("shown", [0.9, *DUSTY]), expect({"p.notified": []}, x=0.4, color=DUSTY), touch(False),
         notify("shown", [0.2, *WARM]), expect({"p.notified": []}, x=0.2, color=WARM)], around=[pad()])
case("SATURATION", "it shows on the tabs its pad is on", node("p_sat", "FADER", x=1), [
         target(2, 2), expect(visible=False), target(1, 2), expect(visible=True)], around=[pad(tag="10 colour:/a|-")])
SAVE = "/lumensynth/saved_color/1"
case("SAVED_COLOUR", "it shows the patch's colour, filled whether pressed or not", node("p_colour1", tag=SAVE, x=1), [
         hear(SAVE, "#6b7f99"), expect(took=[True], color=DUSTY), hear("/lumensynth/saved_color/2", "#ffffff"), expect(took=[False], color=DUSTY),
         touch(True), press(), release(), expect(x=1, sent=[])], around=[pad()])
case("SAVED_COLOUR", "a tap has its pad pick it", node("p_colour1", tag=SAVE, x=1), [
         hear(SAVE, "#6b7f99"), at(0), touch(True), at(200), update(), release(), touch(False),
         expect({"p.notified": [["pick", DUSTY]]}, color=DUSTY, sent=[])], around=[pad(color=WARM)])
case("SAVED_COLOUR", "held, it turns into its pad's colour, and stores that once it is", node("p_colour1", tag=SAVE, x=1), [
         hear(SAVE, "#000000"), at(0), touch(True), at(300), update(), expect({"p.notified": []}, color=[0.25, 0.5, 0]),
         at(600), update(), at(700), update(), release(), touch(False),
         expect({"p.notified": [["store", SAVE]]}, color=[0.5, 1, 0], sent=[])], around=[pad(color=[0.5, 1, 0])])
case("SAVED_COLOUR", "let go too soon it is its own colour again, and a tab picked under it ends the hold",
     node("p_colour1", tag=SAVE, x=1), [
         hear(SAVE, "#000000"), at(0), touch(True), at(300), update(), target(2, 2), expect(visible=False, color=[0, 0, 0]),
         at(900), update(), touch(False), expect({"p.notified": []}), target(1, 2), expect(visible=True)],
     around=[pad(tag="10 colour:/a|-", color=WHITE)])
SWATCH, PANEL = node("p_swatch", x=1), node("p_picker_panel", "GROUP", visible=False, children=[pad(), node("p_sat", "FADER", x=1)])
case("COLOUR_PAD", "in a panel, it tells the button that opens it the colour it shows, the host's and a pick", pad(), [
         hear(TINT, "#6b7f99"), expect({"p_swatch.notified": [["shown", [BLUE[1], *DUSTY]]]}, took=[True], color=DUSTY),
         notify("pick", WHITE), expect({"p_swatch.notified": [["shown", [BLUE[1], *WHITE]]] * 2}, sent=[[TINT, WHITE]])], elsewhere=[SWATCH])
case("SWATCH", "a colour's button is drawn in the colour its pad shows, filled whether pressed or not", node("p_swatch", x=1), [
         notify("shown", [0.2, *DUSTY]), expect(color=DUSTY), touch(True), press(), release(), touch(False),
         expect(x=1, color=DUSTY, sent=[])], around=[PANEL])
case("SWATCH", "a press opens its picker and tells the bar, another closes it", node("p_swatch", x=1), [
         touch(True), touch(False), expect({"p_picker_panel.visible": True, "bar.notified": [["opened", "p_picker_panel"]]}),
         touch(True), touch(False), expect({"p_picker_panel.visible": False, "bar.notified": []})],
     around=[PANEL], elsewhere=[node("bar", "GROUP")])
case("SWATCH", "a tab picked closes its picker, points it at the tab and leaves the button its own colour; without the colour it is hidden",
     node("p_swatch", x=1, color=DUSTY), [
         touch(True), touch(False), expect({"p_picker_panel.visible": True}), target(1, 2, (1, 0, 0)),
         expect({"p_picker_panel.visible": False, "p.notified": [["target", [1, 2, 1, 0, 0]]], "p_sat.notified": [["target", [1, 2, 1, 0, 0]]],
                 "p_name.visible": True}, visible=True, color=DUSTY),
         target(2, 2, (0, 1, 0)), expect({"p_name.visible": False}, visible=False), target(1, 2, (1, 0, 0)), expect(visible=True)],
     around=[node("p_picker_panel", "GROUP", visible=False, children=[pad(tag="10 colour:/a|-"), node("p_sat", "FADER", x=1)]), label("p_name")])
case("CAMERA", "a colour's button on its panel keeps the colour it shows",
     node("cam_routes", tag=f"{OUT1}=3\ninput 3", messages=(True,)), [
         init(), target(1, 1, (1, 0.8, 0.6)), expect({"tint_swatch.color": DUSTY, "pan.color": [1, 0.8, 0.6]})],
     around=[node("cam", "GROUP", children=[node("tint_swatch", color=DUSTY), node("pan", "XY", color=BASE)])])
case("NEST_FADER+SPRING", "routed elsewhere while held, it still stops the camera",
     node("f", "FADER", tag=f"{OUT1}=3\n2=Hue\n3=Focus\nspring:-|/c/focus_speed", messages=(False, True, True), x=0.5), [
         init(), target(1, 2), touch(True), hand("x", 0.9), hear(OUT1, 2), touch(False),
         expect(took=[True], x=0.9, sent=[["/c/focus_speed", [0]]])],
     around=[label("f_name")])
case("CAMERA", "shows its panel while the tab's output routes its input, its controls and card in the tab's colour",
     node("cam_routes", tag=f"{OUT1}=2 {OUT2}=3\ninput 3", messages=(True, True), visible=False), [
         init(), expect({"cam.visible": False}),
         target(1, 2, (1, 0.8, 0.6)),
         expect({"cam.visible": False, "pan.color": [1, 0.8, 0.6], "head_card.color": [1, 0.8, 0.6],
                 "head_card.alpha": 0.13, "pan_name.color": WHITE}),
         target(2, 2, (0.1, 0.2, 0.3)), expect({"cam.visible": True, "pan.color": [0.1, 0.2, 0.3]}, sent=[]),
         hear(OUT2, 1), expect({"cam.visible": False}, took=[True]), hear(OUT1, 3), expect({"cam.visible": False}, took=[True]),
         hear(OUT2, 3), expect({"cam.visible": True}, took=[True]), hear("/lumensynth/cam1/iris", 1), expect(took=[False], sent=[])],
     around=[node("cam", "GROUP", children=[
         node("pan", "XY", color=BASE), node("head_card", "BOX", color=(*BASE, 0.13), interactive=False),
         label("pan_name", interactive=False, color=WHITE)])])
case("CAMERA", "a rocker's value's bar, which takes no touch, is in the tab's colour as its buttons are; another such bar isn't",
     node("cam_routes", tag=f"{OUT1}=3\ninput 3", messages=(True,)), [
         init(), target(1, 1, (1, 0.8, 0.6)),
         expect({"zoom.color": [1, 0.8, 0.6], "zoom_up.color": [1, 0.8, 0.6], "meter.color": list(BASE)})],
     around=[node("cam", "GROUP", children=[
         node("zoom", "FADER", color=BASE, interactive=False), node("zoom_up", color=BASE),
         node("meter", "FADER", color=BASE, interactive=False)])])
case("CAMERA", "a chain's panel shows while its Bus router has its input on Program, with no tab to tell it (#889)",
     node("p_chain2_routes", tag="/lumensynth/r/program=1\ninput 2", visible=False), [
         init(), expect({"p_chain2.visible": False}),
         hear("/lumensynth/r/program", 2), expect({"p_chain2.visible": True, "f.color": list(BASE)}, took=[True], sent=[]),
         hear("/lumensynth/r/program", 3), expect({"p_chain2.visible": False}, took=[True]),
         hear("/lumensynth/r/preview", 2), expect({"p_chain2.visible": False}, took=[False], sent=[])],
     around=[node("p_chain2", "GROUP", children=[node("f", "FADER", color=BASE)])])

FX_A, FX_B = "/lumensynth/side_a_fx/mix", "/lumensynth/side_b_fx/mix"
case("DOUBLE_TAP", "two taps send back where it was, then the reset",
     node("f", "FADER", tag=f"reset:{FX_A}"), [
         at(-5000), hand("x", 0.3), *tap(0, 0.8), expect(sent=[]), *tap(200, 0.8),
         expect(sent=[[FX_A + "/norm", [0.3]], [FX_A + "/reset", []]])])
case("DOUBLE_TAP", "a drag is no tap; taps too far apart are no double-tap",
     node("f", "FADER", tag=f"reset:{FX_A}"), [
         at(-5000), hand("x", 0.3), at(0), touch(True), at(5), hand("x", 0.5), at(50), hand("x", 0.6), at(100), touch(False),
         *tap(200, 0.6), expect(sent=[]), *tap(1000, 0.6), expect(sent=[])])
case("DOUBLE_TAP", "an XY pad resets both its parameters",
     node("pad", "XY", tag="reset:/p/pan,/p/tilt", messages=(True, True)), [
         at(-5000), hand("x", 0.2), hand("y", 0.7), *tap(0, 0.6), *tap(200, 0.6),
         expect(sent=[["/p/pan/norm", [0.2]], ["/p/tilt/norm", [0.7]], ["/p/pan/reset", []], ["/p/tilt/reset", []]])])
case("DOUBLE_TAP", "a Y that counts down the picture goes back turned over, only in its own block",
     node("pad", "XY", tag="reset:/t/x,/t/y|/g/x,/g/y ydown:01", messages=(False, False, True, True)), [
         at(-5000), hand("x", 0.2), hand("y", 0.75), *tap(0, 0.6), *tap(200, 0.6),
         expect(sent=[["/g/x/norm", [0.2]], ["/g/y/norm", [0.25]], ["/g/x/reset", []], ["/g/y/reset", []]])])

# ------------------------------------------------------------ a page shared by several Groups
case("TARGET", "follows tab t's block in its colour, hidden for a Group without it",
     node("fx", "FADER", tag="101", messages=(True, False, False)), [
         target(2, 3, (0.1, 0.2, 0.3)), expect({"fx_name.visible": False, "fx_label.visible": False},
                                               enabled=[False, False, False], visible=False, color=[0.1, 0.2, 0.3]),
         target(3, 3), expect({"fx_name.visible": True, "fx_label.visible": True}, enabled=[False, False, True], visible=True)],
     around=[label("fx_name"), label("fx_label")])
case("TARGET", "an XY pad's blocks of two", node("pad", "XY", tag="11", messages=(True, True, False, False)), [
    target(2, 2), expect(enabled=[False, False, True, True])])

MEMO = f"11 x={FX_A}|{FX_B}"
case("TARGET+MEMORY", "keeps each target's value and shows it at a tab change, quietly",
     node("fx", "FADER", tag=MEMO, messages=(True, False, True, True)), [
         hear(FX_A, 0.3), expect(took=[False]), hear(FX_B, 0.7), expect(took=[True]),
         target(2, 2), expect(x=0.7, enabled=[False, False, True, True]), update(), expect(enabled=[False, True, True, True]),
         hand("x", 0.5), target(1, 2), expect(x=0.3), update(), target(2, 2), expect(x=0.5)])
case("TARGET+MEMORY", "one address on every tab: the host's value shows on whichever is picked",      # an added control (#834)
     node("fx", "FADER", tag=f"11 x={FX_A}|{FX_A}", messages=(True, False, True, True)), [
         hear(FX_A, 0.3), expect(took=[False]), target(2, 2), expect(x=0.3), update(), hear(FX_A, 0.7), expect(took=[False]),
         target(1, 2), expect(x=0.7)])
case("TARGET+MEMORY", "a pad keeps a Y that counts down the picture as it stands: turned over",
     node("pad", "XY", tag="11 x=/t/x|/g/x y=/t/y|/g/y ydown:01", messages=(True, True, False, False, True, True, True, True)), [
         hear("/t/y", 0.25), hear("/g/y", 0.25), hear("/g/x", 0.25), target(2, 2), expect(x=0.25, y=0.75), update(),
         hand("y", 1), target(1, 2), expect(y=0.25), update(), target(2, 2), expect(y=1)])
case("TARGET+MEMORY+DOUBLE_TAP", "a double-tap resets the block the tab plays",
     node("fx", "FADER", tag=f"{MEMO} reset:{FX_A}|{FX_B}", messages=(True, False, True, True)), [
         target(2, 2), update(), at(-5000), hand("x", 0.4), *tap(0, 0.8), *tap(200, 0.8),
         expect(sent=[[FX_B + "/norm", [0.4]], [FX_B + "/reset", []]], enabled=[False, True, True, True])])

# ------------------------------------------------------------ CHOICE, OFF
MODE = "/lumensynth/a/blend/mode"
case("CHOICE", "names: the host's choice selects its step; a pick sends its name",
     node("mode", "RADIO", tag=f"names {MODE} add multiply screen", steps=3), [
         init(), hear(MODE, "multiply"), expect(took=[True], x=1, sent=[]), hear(MODE, "SCREEN"), expect(x=2),
         hear(MODE, "nope"), expect(x=2), hand("x", 0), expect(sent=[[MODE, ["add"]]]),
         hear("/lumensynth/a/blend/other", "add"), expect(took=[False], x=0)])
case("CHOICE", "numbers: compared and sent as numbers",
     node("rate", "RADIO", tag="numbers /lumensynth/a/rate 1 2 4", steps=3), [
         init(), hear("/lumensynth/a/rate", 4), expect(x=2), hear("/lumensynth/a/rate", "2"), expect(x=1),
         hand("x", 0), expect(sent=[["/lumensynth/a/rate", [1]]])])
COUNT, INPUT = "/lumensynth/r/count", "/lumensynth/r/input"
case("CHOICE", "a Router's inputs: the count sizes the row and spreads its labels; the labels name them",
     node("row", "RADIO", tag=f"inputs {INPUT} {COUNT} 1 2", steps=2, frame=(100, 0, 400, 40), messages=(True, True, True)), [
         init(), hear(COUNT, 4),
         expect({"row_1.frame": [100, 0, 100, 40], "row_2.frame": [200, 0, 100, 40], "row_4.frame": [400, 0, 100, 40],
                 "row_4.visible": True}, took=[True], steps=4),
         hear(COUNT, 2), expect({"row_3.visible": False, "row_4.visible": False, "row_2.visible": True}, steps=2),
         hear(COUNT + "/labels", "Cam", "Gfx"),
         expect({"row_1.text": "Cam", "row_2.text": "Gfx", "row_3.text": "3", "row_4.text": "4"}, took=[True]),
         hear(INPUT, 2), expect(x=1), hand("x", 0), expect(sent=[[INPUT, [1]]]),
         hear(COUNT, 3), expect(x=1, steps=3, sent=[])],
     around=[label(f"row_{i}") for i in range(1, 5)])
case("CHOICE", "a Router's inputs turned to a column: the count spreads its labels down it",
     node("col", "RADIO", tag=f"inputs {INPUT} {COUNT} 1 2", steps=2, frame=(100, 20, 40, 400), orientation=0, messages=(True, True, True)), [
         init(), hear(COUNT, 4),
         expect({"col_1.frame": [100, 20, 40, 100], "col_2.frame": [100, 120, 40, 100], "col_4.frame": [100, 320, 40, 100],
                 "col_4.visible": True}, took=[True], steps=4),
         hear(COUNT, 2), expect({"col_2.frame": [100, 220, 40, 200], "col_3.visible": False}, steps=2)],
     around=[label(f"col_{i}", frame=(100, 20, 40, 200)) for i in range(1, 5)])
case("CHOICE", "on a shared page: follows tab t's address, hidden for a Group without it",
     node("mode", "RADIO", tag="names /a/mode|-|/c/mode add mult", steps=2, messages=(True, False, False)), [
         init(), target(2, 3, (0.1, 0.2, 0.3)),
         expect({"mode_name.visible": False, "mode_add.visible": False, "mode_mult.visible": False},
                enabled=[False, False, False], visible=False, color=[0.1, 0.2, 0.3]),
         hand("x", 1), expect(sent=[]), target(3, 3),
         expect({"mode_name.visible": True, "mode_add.visible": True}, enabled=[False, False, True], visible=True),
         hand("x", 0), expect(sent=[["/c/mode", ["add"]]])],
     around=[label("mode_name"), label("mode_add"), label("mode_mult")])
case("CHOICE", "a grid's line: none while the choice is on another line; a pick clears the others and tells the Bypass",
     node("blend", "RADIO", tag="grid /a/blend add multiply", steps=2), [
         init(), hear("/a/blend", "screen"), expect(x=-1), hear("/a/blend", "multiply"), expect(x=1),
         hand("x", 0), expect({"blend_line2.notified": [["clear"]], "blend_bypass.notified": [["picked", "add"]]},
                              sent=[["/a/blend", ["add"]]]),
         notify("clear"), expect(x=-1, sent=[]), notify("pick", "multiply"), expect(x=1, sent=[])],
     around=[node("blend_line2", "RADIO"), node("blend_bypass")])

case("CHOICE+SPARE", "a grid's last line of one choice: its second cell is empty, sends nothing and leaves the line as it was",
     node("blend_line2", "RADIO", tag="grid /a/blend add", steps=2, x=-1), [
         init(), hear("/a/blend", "screen"), expect(x=-1), hand("x", 1), expect({"blend.notified": []}, x=-1, sent=[]),
         hand("x", 0), expect({"blend.notified": [["clear"]]}, x=0, sent=[["/a/blend", ["add"]]]),
         hand("x", 1), expect(x=0, sent=[]), notify("clear"), expect(x=-1), hand("x", 1), expect(x=-1, sent=[]),
         hear("/a/blend", "add"), expect(x=0, sent=[]), hand("x", 1), expect(x=0, sent=[])],
     around=[node("blend", "RADIO")])

case("CHOICE+SPARE", "a grid's last line of one choice, picked as its script starts: the empty cell leaves it picked",
     node("blend_line2", "RADIO", tag="grid /a/blend add", steps=2, x=0), [
         init(), hear("/a/blend", "add"), hand("x", 1), expect(x=0, sent=[])],
     around=[node("blend", "RADIO")])

FOLD = "/lumensynth/m/mirror"
case("CHOICE+SWITCH", "none picked while bypassed; a pick, even of the one it had, sends it and lets the Bypass go",
     node("fold", "RADIO", tag=f"names {FOLD} left right quad", steps=3), [
         init(), hear(FOLD, "right"), expect(took=[True], x=1), notify("switched", True), expect(x=-1, sent=[]),
         hear(FOLD, "quad"), expect(took=[True], x=-1, sent=[]), hand("x", 2),
         expect({"m_bypass.x": 0}, x=2, sent=[[FOLD, ["quad"]]]),
         notify("switched", False), expect(x=2, sent=[]), notify("switched", True), expect(x=-1),
         notify("switched", False), expect(x=2, sent=[]), hand("x", 0), notify("switched", True), notify("switched", False),
         expect(x=0, sent=[[FOLD, ["left"]]])],
     around=[node("m_bypass", x=1)])
case("BYPASS+SWITCHED", "a Bypass tells the row that lifts it, whoever changed it",
     node("m_bypass", color=BASE), [
         init(), hand("x", 1), expect({"fold.notified": [["switched", True]]}, x=1),
         hand("x", 0), expect({"fold.notified": [["switched", False]]}, x=0)],
     around=[node("fold", "RADIO"), label("m_bypass_label")])

case("CHOICE+PICK", "a pick shows on its picker's button; let go, its panel closes, on the choice it had too",
     node("fold_line2", "RADIO", tag=f"grid {FOLD} left right quad", steps=3), [
         init(), hear(FOLD, "right"), expect({"fold_picked.notified": [["picked", "right"]], "group.visible": True}, took=[True], x=1),
         hand("touch", True), hand("x", 2), expect({"fold_picked.notified": [["picked", "quad"]], "group.visible": True}, sent=[[FOLD, ["quad"]]]),
         hand("touch", False), expect({"group.visible": False}, sent=[])],
     elsewhere=[label("fold_picked")])
case("PICKED", "what its choice is on, from the host and from a pick; nothing for a choice it hasn't",
     label("fold_picked", tag=f"{FOLD}\nleft=L→R\nquad=Quad", text="L→R"), [
         hear(FOLD, "quad"), expect(took=[True], text="Quad"), notify("picked", "LEFT"), expect(text="L→R"),
         hear(FOLD, "other"), expect(took=[True], text="L→R"), hear("/lumensynth/m/other", "quad"), expect(took=[False], text="L→R")])

SHARED = node("fold_picker_panel", "GROUP", visible=True, children=[node("fold", "RADIO")])
case("PICKED", "on a shared page: every tab's choice kept, the tab picked's shown, its panel closed and told; hidden for a Group without it",
     label("fold_picked", tag="/a/fold|-|/c/fold\nleft=L\nquad=Quad", text="L"), [
         init(), hear("/c/fold", "quad"), expect(took=[True], text="L"),
         notify("target", [3, 3, *RED]), expect({"fold_picker.color": RED, "fold_picker_panel.visible": False,
                                                 "fold.notified": [["target", [3, 3, *RED]]]}, text="Quad", visible=True),
         notify("target", [2, 3, *RED]), expect({"fold_picker.visible": False, "fold_name.visible": False,
                                                 "fold_opens.visible": False}, visible=False),
         hear("/a/fold", "left"), notify("target", [1, 3, *RED]), expect({"fold_picker.visible": True}, text="L", visible=True),
         notify("picked", "quad"), notify("target", [3, 3, *RED]), notify("target", [1, 3, *RED]), expect(text="Quad")],
     around=[node("fold_picker"), label("fold_name"), label("fold_opens"), SHARED])

FOLDS = "/a/mirror|/b/mirror\nleft=L\nquad=Quad"
BESIDE = [node("m_picker"), node("m_bypass"), label("m_opens")]
case("PICKED", "beside a Bypass: off leaves the fold that comes back; a pick and a tab tell the Bypass",
     label("m_picked", tag=FOLDS, text="L"), [
         init(), hear("/a/mirror", "quad"), expect(text="Quad"), hear("/a/mirror", "off"), expect(text="Quad"),
         notify("picked", "left"), expect({"m_bypass.notified": [["picked", "left"]]}, text="L"),
         hear("/b/mirror", "off"), notify("target", [2, 2, *RED]), expect({"m_bypass.notified": []}, text="L"),
         notify("target", [1, 2, *RED]), expect({"m_bypass.notified": [["fold", "left"]]}, text="L"),
         hear("/b/mirror", "quad"), notify("target", [2, 2, *RED]),
         expect({"m_bypass.notified": [["fold", "quad"]]}, text="Quad")],
     around=BESIDE)

DROPPED = node("mirror_picker_panel", "GROUP", children=[node("mirror", "RADIO"), node("mirror_line2", "RADIO")])
case("OFF", "beside a dropdown: press, press again, a pick while bypassed, off from the host, the tab changed",
     node("mirror_bypass", tag="off /a/mirror|/b/mirror mirror left", messages=(True, False)), [
         init(), press(), expect({"mirror.notified": [["clear"]], "mirror_line2.notified": [["clear"]]}, sent=[["/a/mirror", ["off"]]]),
         release(), expect({"mirror.notified": [["pick", "left"]]}, sent=[["/a/mirror", ["left"]]]),
         press(), notify("picked", "quad"), expect(x=0, sent=[["/a/mirror", ["off"]]]),
         hear("/a/mirror", "off"), expect(x=1, sent=[]), release(), expect(sent=[["/a/mirror", ["quad"]]]),
         target(2, 2), expect({"mirror_bypass_name.visible": True}, visible=True),
         notify("fold", "kaleido"), press(), release(), expect(sent=[["/b/mirror", ["off"]], ["/b/mirror", ["kaleido"]]])],
     around=[DROPPED, label("mirror_bypass_name")])
case("OFF", "lit while the host's choice is off; pressed, off; let go, the choice last heard",
     node("mirror_bypass", tag="off /a/mirror|/b/mirror mirror horizontal", messages=(True, False)), [
         init(), hear("/a/mirror", "off"), expect(took=[True], x=1, sent=[]),
         hear("/a/mirror", "vertical"), expect(x=0),
         press(), expect({"mirror.notified": [["clear"]], "mirror_line2.notified": [["clear"]]}, sent=[["/a/mirror", ["off"]]]),
         release(), expect({"mirror.notified": [["pick", "vertical"]]}, sent=[["/a/mirror", ["vertical"]]]),
         notify("picked", "kaleido"), press(), release(), expect(sent=[["/a/mirror", ["off"]], ["/a/mirror", ["kaleido"]]]),
         target(2, 2), expect({"mirror_bypass_label.visible": True}, enabled=[False, True], visible=True, color=[0.5, 0.3, 0.7]),
         press(), release(), expect(sent=[["/b/mirror", ["off"]], ["/b/mirror", ["horizontal"]]])],
     around=[node("mirror", "RADIO"), node("mirror_line2", "RADIO"), label("mirror_bypass_label")])
case("OFF", "hidden for a Group without the choice", node("mirror_bypass", tag="off /a/mirror|- mirror horizontal",
                                                          messages=(True, False)), [
    init(), target(2, 2), expect({"mirror_bypass_label.visible": False}, visible=False, enabled=[False, False]),
    press(), expect(sent=[])],
     around=[label("mirror_bypass_label")])

# ------------------------------------------------------------ LABEL
NAME = "/lumensynth/a_mix/mix/label"
case("LABEL", "follows a rename without the words cut at export; a tab without it shows the export's text",
     label("ctl", tag=f"A \t{NAME}\tSide A mix\tSide A \tMix\n", text="A Mix"), [
         init(), hear(NAME, "Side A mix"), expect(took=[True], text="A Mix"),
         hear(NAME, "Side A wash"), expect(text="A Wash"), hear(NAME, "Glow"), expect(text="A Glow"),
         target(2, 2), expect(text="A Mix"), target(1, 2), expect(text="A Glow")])
case("LABEL", "an XY pad's two names", label("ctl", tag="\t/p/x/label\tPan\t\tPan\t/p/y/label\tTilt\t\tTilt",
                                             text="Pan / Tilt"), [
    init(), hear("/p/y/label", "Height"), expect(text="Pan / Height")])
case("LABEL", "a rename past the cut words starting with a letter Lua doesn't capitalise",
     label("ctl", tag=f"\t{NAME}\tSide mix\tSide \tMix", text="Mix"), [
         init(), hear(NAME, "Side élan"), expect(text="élan")])
case("LABEL", "the cut words compared as Lua's string.lower does: A-Z alone",
     label("ctl", tag=f"\t{NAME}\tCôté mix\tCôté \tMix", text="Mix"), [
         init(), hear(NAME, "CÔTÉ wash"), expect(text="CÔTÉ wash"), hear(NAME, "CôTé wash"), expect(text="Wash")])

# ------------------------------------------------------------ TAB
TABS = "tabs page_a:1:2:1a8c99 page_a:2:2:804db3 page_b:1:1:d98026"
TAB_TREE = [label("tab_memory"), node("page_a", "GROUP", tag="fx1 fx2|fx3", children=[node("c1")]),
            node("page_b", "GROUP", children=[node("tabs")])]
case("TAB", "picks a page, points its controls at the tab's Group, asks for its values and notes its step",
     node("tabs_main", "RADIO", tag=TABS, steps=3), [
         init(), update(),
         expect({"page_a.visible": True, "page_b.visible": False, "tab_memory.text": "tabs_main:0",
                 "c1.notified": [["target", [1, 2, *hexrgb("1a8c99")]]]}, color=hexrgb("1a8c99"), sent=[[SYNC, ["fx1", "fx2"]]]),
         hand("x", 1), expect({"c1.notified": [["target", [2, 2, *hexrgb("804db3")]]], "tab_memory.text": "tabs_main:1"},
                              color=hexrgb("804db3"), sent=[[SYNC, ["fx3"]]]),
         hand("x", 2), expect({"page_a.visible": False, "page_b.visible": True, "tabs.notified": [["resync"]],
                               "tab_memory.text": "tabs_main:2"}, color=hexrgb("d98026"), sent=[]),
         notify("resync"), expect({"tabs.notified": [["resync"]]})],
     elsewhere=TAB_TREE)
case("TAB", "a page of the user's own with tabs asks its own row, <page>_tabs (#836)",
     node("tabs_main", "RADIO", tag="tabs own_1:1:1:1a8c99", steps=1), [
         init(), update(), expect({"own_1.visible": True, "own_1_tabs.notified": [["resync"]]}, sent=[])],
     elsewhere=[label("tab_memory"), node("own_1", "GROUP", children=[node("own_1_tabs")])])
case("TAB", "a layout sent whole again: takes the step noted in the root's memory",
     node("tabs_main", "RADIO", tag=TABS, steps=3), [
         init(), update(), expect({"page_a.visible": True, "tab_memory.text": "other:1 tabs_main:1"}, x=1,
                                  sent=[[SYNC, ["fx3"]]])],
     elsewhere=[label("tab_memory", text="other:1 tabs_main:1"), *TAB_TREE[1:]])


# ------------------------------------------------------------ the top bar, menus and module cards (#727)
case("CARD", "a tab's target recolours it, as opaque as it was; other notifies leave it", node("ctl", color=(*BASE, 0.5)), [
    init(), target(2, 1), expect(color=[0.5, 0.3, 0.7], alpha=0.5),
    notify("target", [1, 1]), expect(color=[0.5, 0.3, 0.7]), notify("other", 3), expect(color=[0.5, 0.3, 0.7])])

CARD_AROUND = [label("ctl_label"), node("ctl_card"), node("ctl_card_edge"), node("ctl_card_shade", visible=False)]
case("BYPASS", "on, the fill goes, the label reads Bypassed outlined, the card dims and its shade shows",
     node("ctl", color=BASE), [
         init(), expect({"ctl_label.text": "Bypass", "ctl_label.outline": False, "ctl_card.alpha": 0.13,
                         "ctl_card_edge.alpha": 0.5, "ctl_card_shade.visible": False}, alpha=1),
         press(), expect({"ctl_label.text": "Bypassed", "ctl_label.outline": True, "ctl_card.alpha": 0.05,
                          "ctl_card_edge.alpha": 0.25, "ctl_card_shade.visible": True}, alpha=0, color=BASE),
         release(), expect({"ctl_label.text": "Bypass", "ctl_card.alpha": 0.13, "ctl_card_shade.visible": False}, alpha=1)],
     around=CARD_AROUND)
case("BYPASS", "a dropdown's own label is the Bypass: outlined while on, its text kept", node("ctl", color=BASE), [
         init(), expect({"ctl_name.outline": False}, alpha=1),
         press(), expect({"ctl_name.text": "Mirror", "ctl_name.outline": True}, alpha=0),
         release(), expect({"ctl_name.text": "Mirror", "ctl_name.outline": False}, alpha=1)],
     around=[label("ctl_name", text="Mirror")])

MENUS = [node("menu_inputs", "GROUP", visible=False), node("menu_setup", "GROUP"), node("master", "RADIO", steps=8),
         node("page_setup", "GROUP", children=[node("setup_tabs", "RADIO", steps=4)])]
case("MENU", "open: shows its menu and closes the others; pressed again, hides it", node("ctl", tag="open:menu_inputs"), [
    press(), expect({"menu_inputs.visible": True, "menu_setup.visible": False}), release(),
    press(), expect({"menu_inputs.visible": False, "menu_setup.visible": False, "master.x": 0})], elsewhere=MENUS)
case("MENU", "go: closes the menus and picks the master's step", node("ctl", tag="go:3"), [
    press(), expect({"menu_setup.visible": False, "master.x": 3, "setup_tabs.x": 0})], elsewhere=MENUS)
case("MENU", "go: with a row picks the inner tab first", node("ctl", tag="go:5:setup_tabs:2"), [
    press(), expect({"master.x": 5, "setup_tabs.x": 2}), release(), expect({"master.x": 5})], elsewhere=MENUS)


def bar(master, setup=0):
    items = [node("bar_perform_box"), node("bar_inputs_box"), node("bar_tab_box", visible=False),
             node("bar_tab", visible=False), label("bar_tab_label", visible=False)]
    return (node("ctl", "GROUP", tag="0 perform ff0000 Perform\n2 inputs 00ff00 Cam 1\n5:setup_tabs:1 setup 0000ff Dest",
                 children=items),
            [node("master", "RADIO", steps=8, x=master),
             node("page_setup", "GROUP", children=[node("setup_tabs", "RADIO", steps=4, x=setup)])])


control, around = bar(0)
case("BAR", "on Perform: its box lit, the others dim, the page tab kept dim", control, [
    init(), update(), expect({"bar_perform_box.alpha": 1, "bar_inputs_box.alpha": 0.5, "bar_tab_box.alpha": 0.5,
                              "bar_tab_box.visible": False})], elsewhere=around)
control, around = bar(2)
case("BAR", "a menu's page: its item lit, its own tab in the bar", control, [
    init(), update(), expect({"bar_perform_box.alpha": 0.5, "bar_inputs_box.alpha": 1, "bar_tab_box.color": [0, 1, 0],
                              "bar_tab_box.alpha": 1, "bar_tab_label.text": "Cam 1", "bar_tab.tag": "go:2",
                              "bar_tab_box.visible": True, "bar_tab.visible": True, "bar_tab_label.visible": True})],
     elsewhere=around)
control, around = bar(5, 1)
case("BAR", "a page of a tab row inside the master's step", control, [
    init(), update(), expect({"bar_inputs_box.alpha": 0.5, "bar_tab_box.color": [0, 0, 1], "bar_tab_label.text": "Dest",
                              "bar_tab.tag": "go:5:setup_tabs:1"})], elsewhere=around)


def bussed(tab=0, program=0, preview=1, master=0):
    """A bar whose page button follows the picked tab's Bus router: tab 1 of a shared page's plays Cam 1, Cam 2, then no page."""
    items = [node("bar_perform_box"), node("bar_inputs_box"), node("bar_tab_box", visible=False,
             tag="bus page1:1 page1_program page1_preview page4:1 page4:2 -"), node("bar_tab", visible=False), label("bar_tab_label", visible=False)]
    page = node("page1", "GROUP", children=[node("page1_program", "RADIO", steps=3, x=program), node("page1_preview", "RADIO", steps=3, x=preview)])
    return (node("ctl", "GROUP", tag="0 perform ff0000 Perform\n1 inputs 00ff00 Cam 1\n2 inputs 0000ff Cam 2", children=items),
            [node("master", "RADIO", steps=3, x=master, tag="tabs perform:1:1:ff0000 page4:1:2:00ff00 page4:2:2:0000ff"),
             node("perform", "GROUP", children=[node("tabs", "RADIO", steps=2, x=tab, tag="tabs page1:1:2:ff0000 page2:1:1:00ff00"), page])])


control, around = bussed()
case("BAR", "on Perform: the page of what its Bus router has on Program, or on Preview once that is touched", control, [
    init(), update(), expect({"bar_tab_label.text": "Cam 1", "bar_tab.tag": "go:1", "bar_tab_box.visible": True,
                              "bar_tab_box.color": [0, 1, 0], "bar_tab_box.alpha": 0.5}),
    notify("bus", "page1_preview"), update(), expect({"bar_tab_label.text": "Cam 2 (Preview)", "bar_tab.tag": "go:2"}),
    notify("bus", "page1_program"), update(), expect({"bar_tab_label.text": "Cam 1", "bar_tab.tag": "go:1"})], elsewhere=around)
control, around = bussed(program=2)
case("BAR", "on Perform: hidden for a source without a page", control, [
    init(), update(), expect({"bar_tab_box.visible": False, "bar_tab.visible": False}),
    notify("bus", "page1_preview"), update(), expect({"bar_tab_label.text": "Cam 2 (Preview)", "bar_tab.visible": True})], elsewhere=around)
control, around = bussed(program=1, preview=1)
case("BAR", "on Perform: Preview on what Program has is Program's", control, [
    init(), notify("bus", "page1_preview"), update(), expect({"bar_tab_label.text": "Cam 2"})], elsewhere=around)
control, around = bussed(tab=1)
case("BAR", "on Perform: hidden on a tab without a Bus router", control, [
    init(), update(), expect({"bar_tab_box.visible": False, "bar_tab_label.visible": False})], elsewhere=around)
control, around = bussed(master=2)
case("BAR", "on a source's page: its tab goes back to Perform", control, [
    init(), update(), expect({"bar_tab_label.text": "Cam 2", "bar_tab.tag": "go:0", "bar_tab_box.alpha": 1})], elsewhere=around)


def popping(tab=0, open_=False):
    """`bussed`'s bar, the Source panel's page4 popping out: its fader stands from 429 down, the pages' place is 56 to 400."""
    control, around = bussed(tab)
    control["children"][2]["tag"] += "\npop page4 64 400 450 page4_in"
    control["children"].append(node("bar_pop_back", "GROUP", visible=False))
    page = node("page4", "GROUP", tag="cam1|cam2", frame=(0, 26, 1024, 718), visible=False,
                children=[node("page4_in1"), node("page4_in1_ring", visible=False), node("fader", frame=(0, 429, 23, 256)), node("page4_popout1", "GROUP", frame=(0, 24, 1024, 399), visible=open_)])
    return control, [*around, node("pop_back", "GROUP", visible=False), page]


SHUT = {"page4.visible": False, "page4.frame": [0, 26, 1024, 718], "pop_back.visible": False, "bar_pop_back.visible": False,
        "page4_in1.visible": True, "page4_in1_ring.visible": False}
control, around = popping()
case("BAR", "the page button pops the source's page out over Perform, its faders under the bar, and puts it back", control, [
    init(), update(), expect({"bar_tab.tag": "pop", "page4.visible": False}, sent=[]),
    notify("pop"), expect({"page4.visible": True, "page4.frame": [0, -365, 1024, 765], "page4_in1.visible": False, "pop_back.visible": True, "bar_pop_back.visible": True,
                           "fader.notified": [["target", [1, 2, 0, 1, 0]]]}, sent=[[SYNC, ["cam1"]]]),
    update(), expect({"bar_tab_box.alpha": 1, "bar_tab.tag": "pop", "fader.notified": []}, sent=[]),
    notify("bus", "page1_preview"), update(),
    expect({"fader.notified": [["target", [2, 2, 0, 0, 1]]], "bar_tab_label.text": "Cam 2 (Preview)"}, sent=[[SYNC, ["cam2"]]]),
    notify("pop"), expect(SHUT, sent=[]), update(), expect({"bar_tab_box.alpha": 0.5, "bar_tab.tag": "pop"})], elsewhere=around)
control, around = popping()
case("BAR", "another tab picked closes the popout, and the button follows that tab", control, [
    init(), update(), notify("pop"), update(), expect({"page4.visible": True}),
    turn("tabs", 1), update(), expect({**SHUT, "bar_tab.visible": False}),
    turn("tabs", 0), update(), expect({"page4.visible": False, "bar_tab_label.text": "Cam 1"})], elsewhere=around)
control, around = popping()
case("BAR", "any page picked closes the popout", control, [
    init(), update(), notify("pop"), update(), notify("close"), expect(SHUT)], elsewhere=around)
control, around = popping(open_=True)
case("BAR", "with a panel of its own open, the page popped out stands where it always does, cut at the panel's foot", control, [
    init(), update(), notify("pop"), expect({"page4.frame": [0, 26, 1024, 423], "page4.visible": True})], elsewhere=around)
control, around = popping()
around[-1]["children"].append(node("made_picker_panel", "GROUP", frame=(0, 0, 1024, 344)))
case("BAR", "with a dropdown open, the page popped out stands so its choices are just under the bar", control, [
    init(), update(), notify("pop"), expect({"page4.frame": [0, 56, 1024, 344]})], elsewhere=around)
control, around = popping()
around[-1]["children"].append(node("added", frame=(200, 330, 60, 40)))
case("BAR", "a control put up among the source buttons is in the popout too, which is as tall as it takes", control, [
    init(), update(), notify("pop"), expect({"page4.frame": [0, -266, 1024, 685], "page4.visible": True})], elsewhere=around)
control, around = popping()
around[-1]["children"].append(node("added", frame=(200, 40, 60, 40)))
case("BAR", "a source whose controls take more room than the popout has opens its full page", control, [
    init(), update(), notify("pop"), expect({**SHUT, "master.x": 1}, sent=[])], elsewhere=around)
control, around = popping(tab=1)
case("BAR", "nothing pops out on a tab without a Bus router", control, [
    init(), update(), notify("pop"), update(), expect({"page4.visible": False, "pop_back.visible": False}, sent=[])], elsewhere=around)
case("MENU", "pop: closes the menus and has the bar pop the source out", node("ctl", tag="pop"), [
    press(), expect({"menu_setup.visible": False, "master.x": 0, "bar.notified": [["pop"]]})], elsewhere=[*MENUS, node("bar", "GROUP")])
case("MENU", "open: has the bar close what is open over a page", node("ctl", tag="open:menu_inputs"), [
    press(), expect({"menu_inputs.visible": True, "bar.notified": [["close"]]})], elsewhere=[*MENUS, node("bar", "GROUP")])
case("TIMING", "it tells the bar of the panel it opens, not of one it closes", node("ctl", tag="m_picker_panel"), [
    press(), expect({"bar.notified": [["opened", "m_picker_panel"]]}), release(), press(), expect({"bar.notified": []})],
     elsewhere=[node("m_picker_panel", "GROUP", visible=False), node("bar", "GROUP")])
case("POPOUT", "it tells the bar of itself as it opens, not as it closes", node("pop", tag=POP_TAG, color=BASE), [
    init(), press(), release(), expect({"bar.notified": [["opened", "pop"]]}), press(), release(), expect({"bar.notified": []})],
     around=panels(), elsewhere=[node("bar", "GROUP")])
for what, closing in (("a press in the bar", [notify("close")]), ("another tab", [turn("tabs", 1), update()]),
                      ("another page", [turn("master", 1), update()])):
    control, around = bussed()
    case("BAR", f"{what} closes each panel opened over a page, once", control, [
        init(), update(), notify("opened", "m_picker_panel"), notify("opened", "m_popout"), update(),
        expect({"m_picker_panel.visible": True, "m_popout.notified": []}), *closing,
        expect({"m_picker_panel.visible": False, "m_popout.notified": [["close"]]}), *closing, expect({"m_popout.notified": []})],
         elsewhere=[*around, node("m_picker_panel", "GROUP"), node("m_popout")])
case("MENU", "go: closes the popout", node("ctl", tag="go:3"), [
    press(), expect({"master.x": 3, "bar.notified": [["close"]]})], elsewhere=[*MENUS, node("bar", "GROUP")])
case("CHOICE+BUS", "a touch tells the bar which row, even on the choice it has", node("row", "RADIO", tag="inputs /a/program /a/inputs 1 2 3", steps=3), [
    init(), hand("touch", True), expect({"bar.notified": [["bus", "row"]]}), hand("touch", False),
    expect({"bar.notified": []}, sent=[["/a/program", [1.0]]])], elsewhere=[node("bar", "GROUP")])      # sent again: a cue may wait on it (cues.py)
case("CHOICE+BUS", "a Preview touched on the choice it has sends nothing", node("row", "RADIO", tag="inputs /a/preview /a/inputs 1 2 3", steps=3), [
    init(), hand("touch", True), hand("touch", False), expect({}, sent=[])], elsewhere=[node("bar", "GROUP")])
case("CHOICE", "a Program tapped on another input sends it once", node("row", "RADIO", tag="inputs /a/program /a/inputs 1 2 3", steps=3), [
    init(), hand("touch", True), hand("x", 2), hand("touch", False), expect({}, sent=[["/a/program", [3.0]]])])
control, around = bar(5, 0)
case("BAR", "a step none of its pages is: nothing changes", control, [
    init(), update(), expect({"bar_perform_box.alpha": 1, "bar_tab_box.visible": False})], elsewhere=around)
