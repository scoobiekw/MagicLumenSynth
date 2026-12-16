"""TouchOSC layouts (MagicLumenSynth#79, #398): the building blocks of a .tosc file, and a layout
made for the open patch (File > Export TouchOSC layout for this patch).

A .tosc file is zlib-compressed XML. Faders and buttons send their own OSC message (buttons on
the press only, as Triggers fire on any message). A row of choices is a RADIO whose Lua script
(CHOICE_SCRIPT) does the OSC: its tag is "<names|numbers> <address> <choice> ...", one choice
per step; picking a step sends its choice, as a name or a number, and the host's feedback for
that address (a choice's name, a Router input's number) selects the step that matches it.
tools/touchosc_layout.py builds the starter rig's layout (touchosc/MagicLumenSynth.tosc) from
the same blocks.

for_patch lays out, one row each, the parameters in the patch's Perform view (perform.py) or,
with none picked, each Bus router's Program, Preview, Take and Quantize, each Mixer's crossfade,
Auto and Bypass, and each Group's Controls: a float is a fader on its /norm address, a choice a row of
its choices, a toggle an on/off button, a trigger a button, a Bus router's Program and Preview a
row of its inputs. Colours and text have no control, so they are left out (and counted).

A Matrix's crosspoint with any Feedback crosspoint (matrix.py; with every_route, as its routes
may change after the export) is a row of buttons instead, one per wired input (crosspoint_buttons):
a Feedback crosspoint's takes a 0.6 s hold, a ring filling while it is held, and sends the
confirmed form (confirmed); a tap does nothing.
"""
import uuid
import zlib

from . import groups
from . import matrix
from . import perform
from .bus_router import is_bus_router
from .host import PARAM_ADDRESS
from .host import PENDING
from .host import ROUTER_INPUTS
from .host import armable

SIZE = (1024, 768)                      # landscape tablet
MAX_INPUTS = 16                         # the most inputs a Router's row grows to (labels made up front)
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

ARMED_SCRIPT = """\
-- A Take for MagicLumenSynth: while the host says it waits for its beat or bar
-- (<take>/pending 1), the button blinks amber; at 0 it is its own colour again.
local base = nil
local armed = false

function init()
  base = self.color
end

function onReceiveOSC(message)
  local path, args = message[1], message[2]
  if string.sub(path, -8) == "/pending" then
    armed = args[1] ~= nil and tonumber(args[1].value) == 1
    if not armed then self.color = base end
    return true
  end
end

function update()
  if armed then
    if math.floor(getMillis() / 300) % 2 == 0 then self.color = Color(1, 0.62, 0.1) else self.color = base end
  end
end
"""

COLOURS = {"a": (0.10, 0.55, 0.60), "b": (0.50, 0.30, 0.70), "mixer": (0.85, 0.50, 0.15),
           "clock": (0.45, 0.45, 0.50), "text": (1.0, 1.0, 1.0)}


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
LIT_SCRIPT = """\
-- MagicLumenSynth's Blackout: red while the host says it is on (feedback 1), its own colour at 0.
local base = nil

function init()
  base = self.color
end

function onReceiveOSC(message)
  local path, args = message[1], message[2]
  if path ~= "/lumensynth/blackout" then return end
  if args[1] ~= nil and tonumber(args[1].value) == 1 then self.color = Color(0.85, 0.12, 0.12) else self.color = base end
  return true
end
"""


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


def button(name, text, address, frame, colour, pending=None, lit=False):
    """A momentary button that sends `address` (no arguments) when pressed. `pending`: a Take's
    /pending address, whose feedback makes it blink amber while the Take waits (ARMED_SCRIPT).
    `lit`: the host's feedback on `address` turns it red while 1 (LIT_SCRIPT: the Blackout's)."""
    props = [prop("color", "c", colour), prop("buttonType", "i", 0)]
    messages = osc(address, "RISE")
    if pending is not None:
        props.append(prop("script", "s", ARMED_SCRIPT))
        messages += osc(pending, "RISE", receive=True, send=False)    # receive only: the script reads it
    elif lit:
        props.append(prop("script", "s", LIT_SCRIPT))
        messages += osc(address, "RISE", receive=True, send=False)
    return [node("BUTTON", name, frame, props, values=value("x", 0) + value("touch", "false"), messages=messages),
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




def toggle(name, text, address, frame, colour):
    """An on/off button that sends and follows `address` (1 on, 0 off)."""
    return [node("BUTTON", name, frame, [prop("color", "c", colour), prop("buttonType", "i", 2)],
                 values=value("x", 0) + value("touch", "false"),
                 messages=osc(address, "ANY", partial("VALUE", "FLOAT", "x", 0, 1), receive=True)),
            label(name + "_label", text, frame, 20)]


# --- A Feedback crosspoint's button (MagicLumenSynth#553)

HOLD_SECONDS = 0.6                      # how long a Feedback crosspoint's button must be held
LOOP_MARK = "\u21bb"                    # ↻, on a Feedback crosspoint's button
CROSSPOINT_SCRIPT = """\
-- A Matrix crosspoint's button for MagicLumenSynth. The tag is "<address> <input> <hold>".
-- With hold 0 a press routes the input: it sends "<address> <input>". A Feedback crosspoint's
-- (routing it feeds back into itself, one frame behind) has a hold in seconds: held that long,
-- its ring (the RADIAL named <button>_ring) fills, and when it is full the button sends the
-- confirmed form, "<address> <input> confirm"; let go sooner and it sends nothing, so a tap
-- does nothing. The host's feedback on the address lights it while the output shows its input.
local address, input, hold = nil, nil, 0
local base, ring = nil, nil
local pressed, sent = nil, false

local function parse()
  local words = {}
  for w in string.gmatch(self.tag, "%S+") do words[#words + 1] = w end
  address, input, hold = words[1], tonumber(words[2]), tonumber(words[3]) or 0
end

local function fill(v)
  if ring ~= nil then ring.values.x = v end
end

function init()
  parse()
  base = self.color
  ring = self.parent:findByName(self.name .. "_ring")
  fill(0)
end

function onValueChanged(key)
  if key ~= "x" then return end
  if address == nil then parse() end
  if self.values.x > 0 then
    if hold <= 0 then
      sendOSC(address, input)
    else
      pressed, sent = getMillis(), false
    end
  else
    pressed = nil
    fill(0)
  end
end

function update()
  if pressed == nil or sent then return end
  local t = (getMillis() - pressed) / (hold * 1000)
  if t >= 1 then
    sent = true
    fill(1)
    sendOSC(address, input, "CONFIRM")
  else
    fill(t)
  end
end

function onReceiveOSC(message)
  if address == nil then parse() end
  if string.lower(message[1]) ~= string.lower(address) then return false end
  local arg = message[2][1]
  if arg ~= nil and tonumber(arg.value) == input then
    self.color = Color(1, 0.62, 0.1)
  else
    self.color = base
  end
  return true
end
""".replace("CONFIRM", matrix.CONFIRM)


def confirmed(address, n):
    """The OSC message that routes input number n through a Matrix's crosspoint `address`
    (/lumensynth/<matrix>/output<k>) confirmed, as a Feedback crosspoint needs: (address, [n,
    "confirm"])."""
    return address, [n, matrix.CONFIRM]


def crosspoint_button(name, text, address, n, frame, colour, hold=False):
    """A button that routes input number n through a Matrix's crosspoint `address` (CROSSPOINT_SCRIPT),
    lit while the host's feedback says the output shows n. With `hold` (a Feedback crosspoint's,
    matrix.py) it routes only when held for HOLD_SECONDS, sending the confirmed form (confirmed):
    a ring over it fills while it is held, a small ↻ marks it, and a tap sends nothing. Its
    nodes: the button, with `hold` its ring (a RADIAL that takes no touch, `name`_ring) and
    mark (`name`_loop), and its label."""
    x, y, w, h = frame
    tag = f"{address} {int(n)} {HOLD_SECONDS if hold else 0}"
    out = [node("BUTTON", name, frame, [prop("color", "c", colour), prop("buttonType", "i", 0),
                                        prop("tag", "s", tag), prop("script", "s", CROSSPOINT_SCRIPT)],
                values=value("x", 0) + value("touch", "false"),
                messages=osc(address, "ANY", receive=True, send=False))]     # receive only: the script sends
    if hold:
        side = max(8, min(w, h) - 8)
        out.append(node("RADIAL", name + "_ring", (x + (w - side) // 2, y + (h - side) // 2, side, side),
                        [prop("color", "c", (1.0, 0.62, 0.1)), prop("interactive", "b", False),
                         prop("background", "b", False), prop("grid", "b", False)], values=value("x", 0)))
    out.append(label(name + "_label", text, frame, 18))
    if hold:
        out.append(label(name + "_loop", LOOP_MARK, (x + w - 18, y + 2, 16, 16), 14))
    return out


def feedback_button(name, text, address, n, frame, colour):
    """A Feedback crosspoint's button: crosspoint_button with its hold."""
    return crosspoint_button(name, text, address, n, frame, colour, hold=True)


def crosspoint_buttons(name, address, inputs, loops, frame, colour):
    """A Matrix crosspoint's row of buttons, one per input number in `inputs`, left to right: those
    in `loops` (its Feedback crosspoints) take a hold (crosspoint_button)."""
    x, y, w, h = frame
    step = w / max(1, len(inputs))
    out = []
    for i, n in enumerate(inputs):
        out += crosspoint_button(f"{name}_{n}", str(n), address, n,
                                 (round(x + i * step), y, round(step) - 2, h), colour, hold=n in loops)
    return out


# --- A layout for the open patch (MagicLumenSynth#398)

ROW_H, GAP, TOP = 64, 8, 52             # a row's height, the space between rows, the title's room
PATCH_COLOURS = [(0.10, 0.55, 0.60), (0.50, 0.30, 0.70), (0.85, 0.50, 0.15), (0.20, 0.55, 0.25), (0.65, 0.25, 0.30)]
BUS_INPUTS = ("program", "preview")     # a Bus router's choice of input: a row of its inputs
SHORT = {"immediate": "Now", "next_beat": "Beat", "next_bar": "Bar"}
BUS_BASICS = ("program", "preview", "take", "quantize")
MATRIX_BASICS = (matrix.TAKE, matrix.USE_TAKE, "quantize")       # after its crosspoints


def basics(inst):
    """The parameter ids of a Bus router's or a Matrix's basic controls, always in the layout: a Bus
    router's inputs on Program and Preview, Take and Quantize; a Matrix's input for each output,
    Take, Use take and Quantize. () for any other box."""
    if is_bus_router(inst):
        return BUS_BASICS
    if matrix.is_matrix(inst):
        return tuple(p.id for p in inst.manifest.parameters if _crosspoint(inst, p)) + MATRIX_BASICS
    return ()


def _crosspoint(inst, p):
    return matrix.is_matrix(inst) and p.port is not None and p.port[0] == matrix.CROSSPOINT


def picked(patch, instances=None):
    """The (instance, parameter, name or None) the layout lays out, each once: each Bus router's and
    Matrix's basics (`instances`: {id: the Host's instance}, to find them), then the Perform view's
    controls, then each Group's Controls (those it exposes). Nothing else."""
    out, seen = [], set()
    entries = [((i["id"], pid), None) for i in patch["instances"]
               for pid in basics(instances[i["id"]]) if instances and i["id"] in instances]
    entries += [(e["param"], e.get("name")) for e in perform.of(patch)]
    entries += [(c["param"], c.get("name")) for g in groups.of(patch) for c in g.get("controls", [])]
    for (iid, pid), name in entries:
        if (iid, pid) not in seen:
            seen.add((iid, pid))
            out.append((iid, pid, name))
    return out


def _readable(pid):
    words = pid.replace("_", " ")
    return words[:1].upper() + words[1:]


def _control(key, inst, p, frame, colour, instances):
    """The control for parameter p of `inst` in `frame`, or None for a type that has none.
    `instances`: the patch's, {id: the Host's instance}."""
    address = PARAM_ADDRESS.format(instance=inst.id, param=p.id)
    if _crosspoint(inst, p):
        loops = matrix.feedback(inst, instances, every_route=True).get(p.id, [])
        if loops:
            wired = [q.number for q in inst.manifest.inputs if q.id in inst.wires]
            return crosspoint_buttons(key, address, wired, loops, frame, colour)
    if (is_bus_router(inst) and p.id in BUS_INPUTS) or _crosspoint(inst, p):     # a row of its inputs
        return row(key, "numbers", address, [("1", "1"), ("2", "2")], frame, colour,
                   count=ROUTER_INPUTS.format(instance=inst.id))
    if p.type == "float":
        return [fader(key, address + "/norm", frame, colour)]
    if p.type == "choice":
        return row(key, "names", address, [(c, SHORT.get(c, _readable(c))) for c in p.choices], frame, colour)
    if p.type == "toggle":
        return toggle(key, _readable(p.id), address, frame, colour)
    if p.type == "trigger":
        return button(key, _readable(p.id), address, frame, colour,
                      pending=address + PENDING if armable(inst, p) else None)
    return None


def for_patch(patch, instances, title="MagicLumenSynth"):
    """A .tosc layout (bytes) of `patch`'s picked parameters (picked), one row each in two columns,
    and how many it left out: (bytes, {"laid_out": n, "left_out": [(instance, parameter), ...]}).
    `instances`: {id: the Host's instance} (its manifest and name)."""
    entries, left_out = [], []
    for iid, pid, name in picked(patch, instances):
        inst = instances.get(iid)
        p = inst.manifest.parameter(pid) if inst is not None else None
        if p is None or p.type not in ("float", "choice", "toggle", "trigger"):
            left_out.append((iid, pid))
            continue
        entries.append((inst, p, name or f"{inst.name} · {p.name or _readable(p.id)}"))
    per_column = max(1, (SIZE[1] - TOP) // (ROW_H + GAP))
    left_out += [(inst.id, p.id) for inst, p, _ in entries[2 * per_column:]]   # past two columns: no room
    entries = entries[:2 * per_column]
    colours = {}
    children = [label("title", title, (10, 6, SIZE[0] - 20, 40), 24)]
    col_w = (SIZE[0] - 30) // 2
    for n, (inst, p, text) in enumerate(entries):
        colour = colours.setdefault(inst.id, PATCH_COLOURS[len(colours) % len(PATCH_COLOURS)])
        x = 10 + (n // per_column) * (col_w + 10)
        y = TOP + (n % per_column) * (ROW_H + GAP)
        key = f"{inst.id}_{p.id}"
        children.append(label(key + "_name", text, (x, y, col_w * 2 // 5 - 6, ROW_H), 16))
        children += _control(key, inst, p, (x + col_w * 2 // 5, y, col_w - col_w * 2 // 5, ROW_H), colour, instances)
    root = node("GROUP", title, (0, 0, *SIZE), [prop("color", "c", (0.08, 0.08, 0.09)), prop("background", "b", True),
                                                 prop("script", "s", ROOT_SCRIPT)], children=children)
    xml = "<?xml version='1.0' encoding='UTF-8'?><lexml version='3'>" + root + "</lexml>"
    return zlib.compress(xml.encode("utf-8"), 9), {"laid_out": len(entries), "left_out": left_out}
