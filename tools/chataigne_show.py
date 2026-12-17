"""Writes docs/chataigne/MagicLumenSynth-show.noisette, the example Chataigne project for
docs/chataigne.md (#330).

    python tools/chataigne_show.py

A .noisette is Chataigne's project file, plain JSON. It is written here rather than saved from
Chataigne so it stays in step with the starter rig: tests/test_lumensynth_chataigne.py checks
that every message it sends is one the starter rig answers. It can be opened in Chataigne,
edited and saved over this file afterwards; the test checks whatever is shipped.

The project, against the starter rig on this computer (OSC in 9010, feedback 9011):
- an OSC module, "LumenSynth", sending to 127.0.0.1:9010 and listening on 9011;
- an Ableton Link module, so Chataigne joins the app's Link session;
- a Sound Card module with LTC on, which the sequence chases (pick its input and channel);
- one sequence, "Show", 40 s at 50 fps, Play at Load: a Mapping layer moves the Mixer's
  crossfade 0 -> 1 -> 0 at its /norm/now address (no glide: #328), a Trigger layer's cues
  fire a Take, a Swap and a Preset recall, each with a Transport locate to the cue's time,
  and a Mapping layer, off, that streams the show time to the Transport (for two computers).
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "chataigne", "MagicLumenSynth-show.noisette")
MODULE = "LumenSynth"                   # the OSC module's name; Chataigne's short name for it:
SHORT = "lumenSynth"
OSC_PORT, FEEDBACK_PORT = 9010, 9011
LENGTH = 40.0                           # seconds
FPS = 50

# The cues: (time, name, [(address, args), ...]). Each also locates the Transport to its time.
CUES = [
    (0.0, "Start", [("/lumensynth/link", [1]), ("/lumensynth/transport/play", [])]),
    (8.0, "Take", [("/lumensynth/routera/take", [])]),
    (16.0, "Swap", [("/lumensynth/group1/swap", ["Rings"])]),
    (24.0, "Preset", [("/lumensynth/pattern3/preset/recall", ["Default"])]),
    (36.0, "End", [("/lumensynth/transport/pause", [])]),
]
# The automation: (address, [(time, value), ...]), linear between keys, sent at FPS.
AUTOMATION = ("/lumensynth/mixer/crossfade/norm/now", [(0.0, 0.0), (16.0, 1.0), (32.0, 0.0)])
SHOW_TIME = "/lumensynth/transport/locate"     # the off-by-default layer: the show time, streamed


def p(address, value, **extra):
    """A Chataigne parameter."""
    return {"value": value, "controlAddress": address, **extra}


def view():
    return {"viewOffset": [0, 0], "viewZoom": 1.0}


def argument(i, value):
    kind = {bool: "Boolean", int: "Integer", float: "Float", str: "String"}[type(value)]
    param = p(f"/#{i}", value)
    return {"niceName": f"#{i}", "type": kind, "param": param, "parameters": [param]}


def custom_message(address, args, link=False):
    """An OSC Custom Message on the LumenSynth module. link: its first argument follows the
    Mapping's value."""
    items = [argument(i + 1, a) for i, a in enumerate(args)]
    if link:
        items[0]["paramLink"] = {"linkType": 1, "mappingValueIndex": 0}
    return {"commandModule": SHORT, "commandPath": "", "commandType": "Custom Message",
            "command": {"parameters": [p("/address", address)], "paramLinks": {},
                        "argManager": {"items": items, **view()}}}


def messages(cue_time, sends):
    return [(SHOW_TIME, [float(cue_time)])] + sends


def osc_module():
    return {"niceName": MODULE, "type": "OSC", "params": {"containers": {
        "oscInput": {"parameters": [p("/enabled", True), p("/localPort", FEEDBACK_PORT, hexMode=False)]},
        "oscOutputs": {"parameters": [p("/enabled", True)], "items": [{
            "niceName": "OSC Output", "type": "BaseItem",
            "parameters": [p("/enabled", True), p("/local", True), p("/remoteHost", "127.0.0.1"),
                           p("/remotePort", OSC_PORT, hexMode=False)]}], **view()},
        "pass_through": {}}}}


def link_module():
    return {"niceName": "Ableton Link", "type": "Ableton Link",
            "params": {"parameters": [p("/quantum", 4, hexMode=False), p("/beatsStartAt1", True)]}}


def sound_card_module(fps=None):
    """fps: the LTC frame rate to decode ("24", "25", "29.97" or "30"); None: Chataigne's default."""
    ltc = [p("/enabled", True)] + ([p("/fps", fps)] if fps else [])
    return {"niceName": "Sound Card", "type": "Sound Card", "params": {"containers": {
        "ltc": {"parameters": ltc}}}}


def mapping_layer(name, address, keys, value_range, enabled=True, length=LENGTH):
    """A Mapping layer: an automation curve through keys, sent to address at FPS, on a sequence
    `length` seconds long."""
    params = [p("/listSize", 120.0), p("/uiHeight", 120, hexMode=False)]
    if not enabled:
        params.append(p("/enabled", False))
    return {"niceName": name, "type": "Mapping", "parameters": params, "containers": {
        "automation": {"parameters": [p("/length", length), p("/viewValueRange", list(value_range)),
                                      p("/range", list(value_range), enabled=True)],
                       "hideInEditor": True, **view(),
                       "items": [{"niceName": f"Key {i}", "type": "Key", "containers": {"easing": {}},
                                  "parameters": [p("/position", t), p("/value", v), p("/easingType", "Linear")]}
                                 for i, (t, v) in enumerate(keys)]},
        "mapping": {"niceName": "Mapping", "type": "Mapping",
                    "im": {"hideInEditor": True, "items": [{"niceName": "Input Value", "type": "Input Value",
                                                             "parameters": [p("/inputValue", "")]}], **view()},
                    "params": {"parameters": [p("/updateRate", FPS, hexMode=False)], "editorIsCollapsed": True},
                    "filters": view(),
                    "outputs": {"items": [{"niceName": "MappingOutput", "type": "BaseItem",
                                           **custom_message(address, [float(keys[0][1])], link=True)}],
                                **view()}}}}


def trigger_layer():
    triggers = []
    for t, name, sends in CUES:
        consequences = [{"niceName": f"{name} {i + 1}", "type": "Consequence", **custom_message(a, args)}
                        for i, (a, args) in enumerate(messages(t, sends))]
        triggers.append({"niceName": name, "type": "TimeTrigger", "parameters": [p("/time", t)],
                         "consequences": {"items": consequences, **view()}})
    return {"niceName": "Cues", "type": "Trigger", "parameters": [p("/listSize", 60.0)],
            "triggers": {"items": triggers, **view()}}


def sequence():
    return {"niceName": "Show", "type": "Sequence", "parameters": [
        p("/totalTime", LENGTH), p("/fps", FPS, hexMode=False), p("/playAtLoad", True), p("/loop", False),
        p("/viewEndTime", LENGTH),
        p("/ltcSyncModule", "/soundCard", enabled=True), p("/ltcSyncTolerance", 0.05), p("/ltcMode", "Receive")],
        "layers": {"hideInEditor": True, **view(), "items": [
            mapping_layer("Crossfade", AUTOMATION[0], AUTOMATION[1], (0.0, 1.0)),
            trigger_layer(),
            mapping_layer("Show time", SHOW_TIME, [(0.0, 0.0), (LENGTH, LENGTH)], (0.0, LENGTH), enabled=False)]},
        "cues": {"hideInEditor": True, **view()}}


def project():
    return {"metaData": {"version": "1.10.0", "versionNumber": 68096},
            "projectSettings": {"containers": {"dashboardSettings": {"parameters": [
                p("/showDashboardOnStartup", "", enabled=False)]}, "customDefinitions": {}}},
            "dashboardManager": view(), "parrots": view(),
            "modules": {"items": [osc_module(), link_module(), sound_card_module()], **view()},
            "customVariables": view(),
            "states": {**view(), "transitions": {"hideInEditor": True, **view()},
                       "comments": {"hideInEditor": True, **view()}},
            "sequences": {"items": [sequence()], **view()},
            "routers": view()}


def sent(doc):
    """Every (address, args) the project sends: its cues' and its Mapping layers' (args as the
    first value they send). For the test."""
    out = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("commandType") == "Custom Message":
                address = node["command"]["parameters"][0]["value"]
                out.append((address, [a["param"]["value"] for a in node["command"]["argManager"]["items"]]))
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(doc)
    return out


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(project(), f, indent=1)
        f.write("\n")
    print(OUT)


if __name__ == "__main__":
    main()
