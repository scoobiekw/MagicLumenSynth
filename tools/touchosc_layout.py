"""Writes lumensynth/touchosc/MagicLumenSynth.tosc, the TouchOSC layout for the starter rig (#79).

    python tools/touchosc_layout.py

The layout is made here rather than in TouchOSC's editor so it stays in step with the rig: the
Routers' and the Mixer's choices are read from their manifests. It may be edited in TouchOSC and
saved over this file afterwards; tests/test_lumensynth_touchosc.py checks whatever is shipped.

A .tosc file is zlib-compressed XML. Faders and buttons send their own OSC message (buttons on
the press only, as Triggers fire on any message). A row of choices is a RADIO whose Lua script
(CHOICE_SCRIPT) does the OSC: its tag is "<names|numbers> <address> <choice> ...", one choice
per step; picking a step sends its choice, as a name or a number, and the host's feedback for
that address (a choice's name, a Router input's number) selects the step that matches it.
"""
import json
import os
import uuid
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULES = os.path.join(ROOT, "lumensynth", "modules")
OUT = os.path.join(ROOT, "lumensynth", "touchosc", "MagicLumenSynth.tosc")
SIZE = (1024, 768)                      # landscape tablet
MAX_INPUTS = 16                         # the most inputs a Router's row grows to (labels made up front)
FRAME_RATES = [("60", "60"), ("50", "50"), ("30", "30"), ("25", "25"), ("auto", "Auto")]   # live.RATES, live.AUTO
CLOCK_SOURCES = [("link", "Link"), ("pulse", "Pulse"), ("resolume", "Resolume"), ("rtpmidi", "rtpMIDI"), ("usb_midi", "USB MIDI")]

CHOICE_SCRIPT = """\
-- A row of choices for MagicLumenSynth. The tag is "<names|numbers> <address> <choice> ...",
-- one choice per step: picking a step sends its choice to the address, and the host's
-- feedback for the address selects the step whose choice it names.
-- A Router's inputs: "inputs <address> <count address> 1 2 ...": the host's feedback on the
-- count address (how many inputs the Router offers) gives the row that many steps, 1 to n
-- (up to MAX), and shows and spreads its step labels, named <row>_1 .. <row>_<MAX>, to match.
local MAX = %(max)d
local kind, address, count, choices = nil, nil, nil, {}
local quiet = false
local current = nil

local function parse()
  local words = {}
  for w in string.gmatch(self.tag, "%%S+") do words[#words + 1] = w end
  kind, address, count, choices = words[1], words[2], nil, {}
  local first = 3
  if kind == "inputs" then count, first = words[3], 4 end
  for i = first, #words do choices[#choices + 1] = words[i] end
end

local function select(value)
  for i, choice in ipairs(choices) do
    local same
    if kind == "names" then same = string.lower(choice) == string.lower(tostring(value))
    else same = tonumber(choice) == tonumber(value) end
    if same then
      quiet = true
      self.values.x = i - 1
      quiet = false
    end
  end
end

local function resize(n)
  n = math.max(1, math.min(MAX, math.floor(n)))
  choices = {}
  for i = 1, n do choices[i] = tostring(i) end
  quiet = true
  self.steps = n
  quiet = false
  local x, w = self.frame.x, self.frame.w / n
  for i = 1, MAX do
    local label = self.parent:findByName(self.name .. "_" .. i)
    if label ~= nil then
      label.visible = i <= n
      if i <= n then
        label.frame.x = math.floor(x + (i - 1) * w + 0.5)
        label.frame.w = math.floor(w + 0.5)
      end
    end
  end
  if current ~= nil then select(current) end
end

function init()
  parse()
end

function onValueChanged(key)
  if key ~= "x" or quiet then return end
  if address == nil then parse() end
  local choice = choices[math.floor(self.values.x) + 1]
  if choice == nil then return end
  if kind == "names" then sendOSC(address, choice) else sendOSC(address, tonumber(choice)) end
end

function onReceiveOSC(message, connections)
  if address == nil then parse() end
  local path = string.lower(message[1])
  local arg = message[2][1]
  if count ~= nil and path == string.lower(count) then
    if arg ~= nil then resize(tonumber(arg.value)) end
    return true
  end
  if path ~= string.lower(address) then return false end
  if arg == nil then return true end
  current = arg.value
  select(current)
  return true
end
"""

ROOT_SCRIPT = """\
-- MagicLumenSynth's layout: ask the host for every value as it opens (/lumensynth/sync), so the
-- Routers, the Mixer and the clock show where they are before anything is touched; then once
-- more a second later, in case the connection wasn't up yet.
local opened = 0
local asked = false

function init()
  opened = getMillis()
  sendOSC("/lumensynth/sync")
end

function update()
  if not asked and getMillis() - opened > 1000 then
    asked = true
    sendOSC("/lumensynth/sync")
  end
end
"""

COLOURS = {"a": (0.10, 0.55, 0.60), "b": (0.50, 0.30, 0.70), "mixer": (0.85, 0.50, 0.15),
           "clock": (0.45, 0.45, 0.50), "text": (1.0, 1.0, 1.0)}


def manifest(module):
    with open(os.path.join(MODULES, module, "manifest.json")) as f:
        return json.load(f)


def choices(module, param):
    return next(p["choices"] for p in manifest(module)["parameters"] if p["id"] == param)


def cdata(s):
    return "<![CDATA[" + s.replace("]]>", "]]]]><![CDATA[>") + "]]>"


def prop(key, kind, value):
    if kind == "s":
        v = cdata(value)
    elif kind == "r":
        v = "".join(f"<{k}>{n}</{k}>" for k, n in zip("xywh", value))
    elif kind == "c":
        v = "".join(f"<{k}>{n}</{k}>" for k, n in zip("rgba", (*value, 1)))
    elif kind == "b":
        v = str(int(bool(value)))
    else:
        v = str(value)
    return f"<property type='{kind}'><key>{cdata(key)}</key><value>{v}</value></property>"


def value(key, default):
    return (f"<value><key>{cdata(key)}</key><locked>0</locked><lockedDefaultCurrent>0</lockedDefaultCurrent>"
            f"<default>{cdata(str(default))}</default><defaultPull>0</defaultPull></value>")


def partial(type_, conversion, v, lo=0, hi=1):
    return (f"<partial><type>{type_}</type><conversion>{conversion}</conversion><value>{cdata(v)}</value>"
            f"<scaleMin>{lo}</scaleMin><scaleMax>{hi}</scaleMax></partial>")


def osc(address, condition, args="", receive=False, send=True):
    return (f"<osc><enabled>1</enabled><send>{int(send)}</send>"
            f"<receive>{int(receive)}</receive><feedback>0</feedback><connections>00001</connections>"
            f"<triggers><trigger><var>{cdata('x')}</var><condition>{condition}</condition></trigger></triggers>"
            f"<path>{partial('CONSTANT', 'STRING', address)}</path><arguments>{args}</arguments></osc>")


def node(type_, name, frame, props=(), values="", messages="", children=()):
    ident = uuid.uuid5(uuid.NAMESPACE_URL, "magiclumensynth-touchosc/" + name)
    body = prop("name", "s", name) + prop("frame", "r", frame) + "".join(props)
    kids = f"<children>{''.join(children)}</children>" if children else ""
    return (f"<node ID='{ident}' type='{type_}'><properties>{body}</properties><values>{values}</values>"
            f"<messages>{messages}</messages>{kids}</node>")


def label(name, text, frame, size=18, visible=True):
    """A label: TouchOSC shows its "text" value (the property alone shows "Label")."""
    return node("LABEL", name, frame, [prop("textSize", "i", size), prop("visible", "b", visible),
                                       prop("interactive", "b", False), prop("background", "b", False),
                                       prop("color", "c", COLOURS["text"])], values=value("text", text))


def button(name, text, address, frame, colour):
    """A momentary button that sends `address` (no arguments) when pressed."""
    return [node("BUTTON", name, frame, [prop("color", "c", colour), prop("buttonType", "i", 0)],
                 values=value("x", 0) + value("touch", "false"), messages=osc(address, "RISE")),
            label(name + "_label", text, frame, 22)]


def readout(name, address, frame, text, size=18):
    """A label whose text is the host's feedback on `address` (a string); `text` until it comes."""
    return node("LABEL", name, frame, [prop("textSize", "i", size), prop("interactive", "b", False),
                                       prop("background", "b", False), prop("color", "c", COLOURS["text"])],
                values=value("text", text),
                messages=osc(address, "ANY", partial("VALUE", "STRING", "text"), receive=True, send=False))


def fader(name, address, frame, colour):
    """A horizontal fader 0..1 that sends and follows `address`."""
    return node("FADER", name, frame, [prop("color", "c", colour), prop("orientation", "i", 1)],
                values=value("x", 0) + value("touch", "false"),
                messages=osc(address, "ANY", partial("VALUE", "FLOAT", "x", 0, 1), receive=True))


def row(name, kind, address, steps, frame, colour, count=None):
    """A RADIO of choices, `steps` [(choice, text)], left to right, with their names over it.
    `count`: for a Router's inputs ("numbers" 1..n), the address whose feedback gives how many it
    offers; the row then grows and shrinks to it, with MAX_INPUTS labels made, the rest hidden."""
    x, y, w, h = frame
    tag = " ".join(([kind, address] if count is None else ["inputs", address, count]) + [c for c, _ in steps])
    # receive only: TouchOSC hands the script (onReceiveOSC) only what a message receives
    messages = osc(address, "ANY", partial("VALUE", "FLOAT", "x"), receive=True, send=False)
    if count is not None:
        messages += osc(count, "ANY", receive=True, send=False)
    out = [node("RADIO", name, frame, [prop("color", "c", colour), prop("steps", "i", len(steps)),
                                       prop("orientation", "i", 1), prop("tag", "s", tag),
                                       prop("script", "s", CHOICE_SCRIPT % {"max": MAX_INPUTS})],
                values=value("x", 0) + value("touch", "false"), messages=messages)]
    step = w / len(steps)
    out += [label(f"{name}_{c}", text, (round(x + i * step), y, round(step), h), 16)
            for i, (c, text) in enumerate(steps)]
    if count is not None:
        out += [label(f"{name}_{i}", str(i), (round(x + w - step), y, round(step), h), 16, visible=False)
                for i in range(len(steps) + 1, MAX_INPUTS + 1)]
    return out


def router(rid, title, top, colour):
    names = {"immediate": "Now", "next_beat": "Beat", "next_bar": "Bar"}
    inputs = [("1", "1"), ("2", "2")]   # the rig's Groups, to start; the rows follow the Router's inputs
    return [label(rid + "_title", title, (10, top, 300, 36), 24),
            label(rid + "_program_label", "Program", (10, top + 44, 110, 64)),
            *row(rid + "_program", "numbers", f"/lumensynth/{rid}/program", inputs, (120, top + 44, 250, 64), colour,
                 count=f"/lumensynth/{rid}/inputs"),
            label(rid + "_preview_label", "Preview", (10, top + 116, 110, 64)),
            *row(rid + "_preview", "numbers", f"/lumensynth/{rid}/preview", inputs, (120, top + 116, 250, 64), colour,
                 count=f"/lumensynth/{rid}/inputs"),
            *button(rid + "_take", "Take", f"/lumensynth/{rid}/take", (390, top + 44, 150, 136), colour),
            label(rid + "_quantize_label", "Quantize", (560, top + 44, 454, 36)),
            *row(rid + "_quantize", "names", f"/lumensynth/{rid}/quantize",
                 [(c, names.get(c, c)) for c in choices("router", "quantize")], (560, top + 84, 454, 96), colour)]


def mixer(top):
    c = COLOURS["mixer"]
    modes = {"difference_inverted": "Diff inv", "xor": "XOR"}
    return [label("mixer_title", "Mixer", (10, top, 300, 36), 24),
            label("mixer_a", "A", (10, top + 44, 30, 80), 24),
            fader("mixer_crossfade", "/lumensynth/mixer/crossfade", (40, top + 44, 520, 80), c),
            label("mixer_b", "B", (560, top + 44, 30, 80), 24),
            *button("mixer_auto", "Auto", "/lumensynth/mixer/auto", (600, top + 44, 130, 80), c),
            *row("mixer_auto_length", "names", "/lumensynth/mixer/auto_length",
                 [(n, n) for n in choices("mixer", "auto_length")], (740, top + 44, 274, 80), c),
            *row("mixer_mode", "names", "/lumensynth/mixer/mode",
                 [(m, modes.get(m, m.capitalize())) for m in choices("mixer", "mode")], (10, top + 132, 1004, 64), c)]


def clock(top):
    c = COLOURS["clock"]
    return [*button("clock_tap", "Tap", "/lumensynth/tap", (10, top, 200, 56), c),
            label("clock_source_label", "Clock", (220, top, 90, 56)),
            *row("clock_source", "names", "/lumensynth/clock_priority", CLOCK_SOURCES, (310, top, 704, 56), c)]


def frame_rate(top):
    """The frame rate (File > Settings) and what the host says it runs at."""
    c = COLOURS["clock"]
    return [label("frame_rate_label", "FPS", (10, top, 90, 56)),
            *row("frame_rate", "names", "/lumensynth/frame_rate", FRAME_RATES, (100, top, 500, 56), c),
            readout("fps_readout", "/lumensynth/fps", (610, top, 404, 56), "fps")]


def layout():
    children = [*router("routera", "Router A", 4, COLOURS["a"]), *router("routerb", "Router B", 196, COLOURS["b"]),
                *mixer(392), *clock(640), *frame_rate(704)]
    root = node("GROUP", "MagicLumenSynth", (0, 0, *SIZE), [prop("color", "c", (0.08, 0.08, 0.09)),
                                                              prop("background", "b", True),
                                                              prop("script", "s", ROOT_SCRIPT)], children=children)
    return "<?xml version='1.0' encoding='UTF-8'?><lexml version='3'>" + root + "</lexml>"


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "wb") as f:
        f.write(zlib.compress(layout().encode("utf-8"), 9))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
