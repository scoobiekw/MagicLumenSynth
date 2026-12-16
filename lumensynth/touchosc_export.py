"""TouchOSC layouts (MagicLumenSynth#79, #398): the building blocks of a .tosc file, and a layout
made for the open patch (File > Export TouchOSC layout for this patch).

A .tosc file is zlib-compressed XML. Faders and buttons send their own OSC message (buttons on
the press only, as Triggers fire on any message). A row of choices is a RADIO whose Lua script
(CHOICE_SCRIPT) does the OSC: its tag is "<names|numbers> <address> <choice> ...", one choice
per step; picking a step sends its choice, as a name or a number, and the host's feedback for
that address (a choice's name, a Router input's number) selects the step that matches it.
tools/touchosc_layout.py builds the starter rig's layout (touchosc/MagicLumenSynth.tosc) from
the same blocks.

for_patch lays out the patch for one iPad, landscape (#534): its Perform view (perform.py) on a
strip along the bottom that stays on screen, with Tap and room for what later tickets bring; its
Groups' Controls on pages of a pager, Groups of one design sharing one page (see plan); each Bus
router's and Matrix's basics (Program, Preview, Take and Quantize; a Matrix's input for each
output, Take, Use take and Quantize) with their Group or on a Routing page. A float is a fader on
its /norm address, a choice a row of its choices, a toggle an on/off button, a trigger a button, a
Bus router's Program and Preview a row of its inputs, named after what feeds them. Colours and text
have no control, so they are left out (and counted); nothing is left out for want of room.
"""
import uuid
import zlib

from . import groups
from . import matrix
from . import perform
from . import routers
from .bus_router import is_bus_router
from .host import PARAM_ADDRESS
from .host import PENDING
from .host import ROUTER_INPUTS
from .host import TAP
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
-- On a page shared by several Groups (MagicLumenSynth#534) an address is one per Group,
-- "a1|a2|...", "-" for a Group without it, and its OSC messages come in one block per Group:
-- the page's selector notifies "target" {t, n}, and the row follows Group t's address alone.
local MAX = %(max)d
local kind, address, count, choices = nil, nil, nil, {}
local addresses, counts, active = {}, {}, 1
local quiet = false
local current = nil
local shade = nil

local function split(word)
  local out = {}
  for w in string.gmatch(word or "", "[^|]+") do out[#out + 1] = w end
  return out
end

local function parse()
  local words = {}
  for w in string.gmatch(self.tag, "%%S+") do words[#words + 1] = w end
  kind, choices = words[1], {}
  addresses, counts = split(words[2]), {}
  local first = 3
  if kind == "inputs" then counts, first = split(words[3]), 4 end
  for i = first, #words do choices[#choices + 1] = words[i] end
  address, count = addresses[active], counts[active]
  if address == "-" then address = nil end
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

function onReceiveNotify(key, value)
  if key ~= "target" then return end
  local t, n = value[1], value[2]
  local msgs = self.messages.OSC
  local per = #msgs / n
  active = t
  parse()
  for i = 1, #msgs do msgs[i].enabled = address ~= nil and math.floor((i - 1) / per) + 1 == t end
  current = nil
  if shade == nil then shade = self.color end
  self.interactive = address ~= nil
  if address ~= nil then self.color = shade else self.color = Color(shade.r, shade.g, shade.b, 0.2) end
end

function onValueChanged(key)
  if key ~= "x" or quiet then return end
  if address == nil then parse() end
  if address == nil then return end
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
  if address == nil or path ~= string.lower(address) then return false end
  if arg == nil then return true end
  current = arg.value
  select(current)
  return true
end
"""

TARGET_SCRIPT = """\
-- A control on a page shared by several Groups (MagicLumenSynth#534): its OSC messages come in
-- one block per Group, and the page's selector notifies "target" {t, n}: block t is enabled,
-- the rest not, so it sends to and follows Group t alone. The tag marks the Groups that have
-- this control, a "1" each: for one that hasn't, it is greyed out and takes no touches.
-- A script after this one may define retargeted(), called after each change (a Take's blink).
local shade = nil

function onReceiveNotify(key, value)
  if key ~= "target" then return end
  local t, n = value[1], value[2]
  local msgs = self.messages.OSC
  local per = #msgs / n
  local has = string.sub(self.tag, t, t) == "1"
  for i = 1, #msgs do msgs[i].enabled = has and math.floor((i - 1) / per) + 1 == t end
  if shade == nil then shade = self.color end
  self.interactive = has
  if has then self.color = shade else self.color = Color(shade.r, shade.g, shade.b, 0.2) end
  if retargeted ~= nil then retargeted() end
end
"""

SELECT_SCRIPT = """\
-- The Groups a shared page plays (MagicLumenSynth#534), one step each: picking one points every
-- control on the page at it (notify "target" {t, n}) and asks the host for every value again
-- (/lumensynth/sync), so the controls show where that Group is.
function onValueChanged(key)
  if key ~= "x" then return end
  local t, n = math.floor(self.values.x) + 1, self.steps
  local children = self.parent.children
  for i = 1, #children do
    if children[i] ~= self then children[i]:notify("target", {t, n}) end
  end
  sendOSC("/lumensynth/sync")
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

function retargeted()
  armed = false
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


def osc(address, condition, args="", receive=False, send=True, enabled=True):
    return (f"<osc><enabled>{int(enabled)}</enabled><send>{int(send)}</send>"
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


# --- A layout for the open patch (MagicLumenSynth#398, #534)
#
# One standard iPad, landscape: a pager of pages over an always-visible strip.
# - The strip: the Perform view's controls (its first float, the crossfader, full width), Tap, and
#   room kept for what later tickets bring: ×2 and ÷2 and Resync (#532), two rows of looks (#528).
# - Pages, chosen from the Groups: Groups of one design (the same Controls) that the Perform view
#   plays share one page, its controls pointed at one Group at a time by a selector (side A and
#   side B); the Groups wired into their source pickers share an Inputs page the same way (the
#   union of their Controls: one a Group lacks is greyed out for it); every other Group, then the
#   Bus routers and Matrices outside the Groups, fill pages in patch order. A Bus router outside
#   the Groups whose outputs feed one Group's members (a side's source picker) goes with that Group.
# Labels are baked in at export, each named after its control (<control>_name, <control>_label,
# <row>_<step>), so feedback can set their text later (#526).

PATCH_COLOURS = [(0.10, 0.55, 0.60), (0.50, 0.30, 0.70), (0.85, 0.50, 0.15), (0.20, 0.55, 0.25), (0.65, 0.25, 0.30)]
BUS_INPUTS = ("program", "preview")     # a Bus router's choice of input: a row of its inputs
SHORT = {"immediate": "Now", "next_beat": "Beat", "next_bar": "Bar", "left_to_right": "L→R",
         "right_to_left": "R→L", "top_to_bottom": "T→B", "bottom_to_top": "B→T", "quad_flipped": "Quad flip",
         "kaleidoscope": "Kaleido", "difference": "Diff", "difference_inverted": "Inv diff",
         "intersect": "Inter"}
BUS_BASICS = ("program", "preview", "take", "quantize")
MATRIX_BASICS = (matrix.TAKE, matrix.USE_TAKE, "quantize")       # after its crosspoints
CONTROLS = ("float", "choice", "toggle", "trigger")             # the parameter types with a control

COLS, MARGIN, GAP = 7, 8, 6             # a page's grid: its columns, its margin, the space between cells
CELL_W = (SIZE[0] - 2 * MARGIN - (COLS - 1) * GAP) / COLS
CELL_H, NAME_H = 46, 14                 # a cell's height, and its name's over a fader or a row
STEP_MIN = 44                           # the narrowest step of a row of choices
STRIP_H = 176                           # the strip along the bottom
PAGER_H = SIZE[1] - STRIP_H
TABBAR = 40
PAGE_ROWS = (PAGER_H - TABBAR - MARGIN) // (CELL_H + GAP)
STRIP_COLS, STRIP_ROWS, STRIP_CELL_H = 4, 3, 50
STRIP_LEFT_W = STRIP_COLS * CELL_W + (STRIP_COLS - 1) * GAP     # the Perform view's part of the strip
RESERVED = ("×2", "÷2", "Resync")       # #532 brings these (tap tempo ×2, ÷2 and Pulse's resync)
LOOKS = ("Looks A", "Looks B")          # #528: a row of 8 looks per side
DIM = (0.16, 0.16, 0.18)


def basics(inst):
    """The parameter ids of a Bus router's or a Matrix's basic controls: a Bus router's inputs on
    Program and Preview, Take and Quantize; a Matrix's input for each output, Take, Use take and
    Quantize. () for any other box."""
    if is_bus_router(inst):
        return BUS_BASICS
    if matrix.is_matrix(inst):
        return tuple(p.id for p in inst.manifest.parameters if _crosspoint(inst, p)) + MATRIX_BASICS
    return ()


def _crosspoint(inst, p):
    return matrix.is_matrix(inst) and p.port is not None and p.port[0] == matrix.CROSSPOINT


def _readable(pid):
    words = pid.replace("_", " ")
    return words[:1].upper() + words[1:]


def _is_inputs(inst, p):
    return (is_bus_router(inst) and p.id in BUS_INPUTS) or _crosspoint(inst, p)


def _kind(inst, p):
    return "inputs" if _is_inputs(inst, p) else p.type


class Slot:
    """One control on a page or the strip: `params`, its (instance, parameter) for each of the
    page's Groups (None for a Group without it; one entry on a page of no Groups)."""

    def __init__(self, key, text, params):
        self.key, self.text, self.params = key, text, params

    @property
    def present(self):
        return [ip for ip in self.params if ip is not None]

    @property
    def kind(self):
        inst, p = self.present[0]
        return _kind(inst, p)


def _inputs_in_use(inst):
    try:
        return max(2, routers.inputs_in_use(inst))
    except (AttributeError, TypeError):
        return 2


def _short(text, prefix):
    """`text` without `prefix` (a Group's name) in front: "Side A source 1" in Side A, "Source 1"."""
    if prefix and text.lower().startswith(prefix.lower() + " "):
        text = text[len(prefix) + 1:]
    return text[:1].upper() + text[1:]


class _Patch:
    """What the plan reads of the patch: its Groups, who is in which, and what feeds what."""

    def __init__(self, patch, instances):
        self.patch, self.instances = patch, instances
        self.groups = [g for g in groups.of(patch)]
        self.group_of = {m: g["id"] for g in self.groups for m in g.get("members", [])}
        self.by_id = {g["id"]: g for g in self.groups}
        self.wires = patch.get("wires", [])

    def resolve(self, iid, pid):
        inst = self.instances.get(iid)
        p = inst.manifest.parameter(pid) if inst is not None else None
        return None if p is None else (inst, p)

    def source_name(self, iid, port):
        """What feeds `port` of `iid`: the Group its source is in, or, inside the same Group (or
        none), the source's name (without the Group's name in front)."""
        for w in self.wires:
            if list(w["to"]) == [iid, port]:
                src, own = w["from"][0], self.group_of.get(iid)
                if src in self.group_of and self.group_of[src] != own:
                    return self.by_id[self.group_of[src]]["name"]
                inst = self.instances.get(src)
                return _short(inst.name if inst is not None and inst.name else src,
                              self.by_id[own]["name"] if own else None)
        return None

    def gathered(self):
        """{Group id: [Bus router ids]}: each Bus router outside the Groups whose outputs feed the
        members of one Group (and no other Group), in patch order."""
        out = {}
        for i in self.patch["instances"]:
            inst = self.instances.get(i["id"])
            if inst is None or i["id"] in self.group_of or not is_bus_router(inst):
                continue
            fed = {self.group_of[w["to"][0]] for w in self.wires
                   if w["from"][0] == i["id"] and w["to"][0] in self.group_of}
            if len(fed) == 1:
                out.setdefault(fed.pop(), []).append(i["id"])
        return out


def _group_slots(pp, g, gathered):
    """A Group's slots, keyed so copies of one design match: the Bus routers gathered into it (its
    source pickers) as router<n>_<parameter>, then its Controls by their ids, then the basics its
    own Bus routers don't show as Controls, as inner<n>_<parameter>; named without the Group's name."""
    out, shown = [], {tuple(c["param"]) for c in g.get("controls", [])}
    inner = [m for m in g.get("members", []) if m in pp.instances and is_bus_router(pp.instances[m])]

    def routing(prefix, rids):
        for n, rid in enumerate(rids, 1):
            inst = pp.instances[rid]
            short = _short(inst.name or rid, g.get("name"))
            for pid in BUS_BASICS:
                ip = pp.resolve(rid, pid)
                if ip is not None and (rid, pid) not in shown:
                    out.append((f"{prefix}{n}_{pid}", f"{short} {ip[1].name or _readable(pid)}".strip(), ip))

    routing("router", gathered.get(g["id"], []))
    for c in g.get("controls", []):
        ip = pp.resolve(*c["param"])
        if ip is not None:
            out.append((c["id"], c.get("name") or _readable(c["id"]), ip))
    routing("inner", inner)
    return out


def _signature(slots):
    return tuple((key, _kind(*ip)) for key, _, ip in slots)


def plan(patch, instances):
    """What goes where: (strip slots, pages, left out). A page is {"title", "targets": [Group names]
    or [None], "sections": [slots]}. Each parameter is laid out once: the strip first."""
    pp = _Patch(patch, instances)
    seen, left_out = set(), []

    def usable(slot):
        """Whether `slot` gets a control: a parameter type with one, and one not laid out already."""
        fresh = [ip for ip in slot.present if (ip[0].id, ip[1].id) not in seen]
        if not fresh:
            return False
        if slot.present[0][1].type not in CONTROLS:
            left_out.extend((inst.id, p.id) for inst, p in fresh)
            seen.update((inst.id, p.id) for inst, p in fresh)
            return False
        seen.update((inst.id, p.id) for inst, p in slot.present)
        return True

    strip = []
    for e in perform.of(patch):
        ip = pp.resolve(*e["param"])
        if ip is None:
            continue
        slot = Slot(f"{ip[0].id}_{ip[1].id}", e.get("name") or f"{ip[0].name} · {ip[1].name or _readable(ip[1].id)}", [ip])
        if usable(slot):
            strip.append(slot)

    gathered = pp.gathered()
    slots = {g["id"]: _group_slots(pp, g, gathered) for g in pp.groups}
    performed = {pp.group_of[e["param"][0]] for e in perform.of(patch) if e["param"][0] in pp.group_of}
    designs = {}
    for g in pp.groups:
        if slots[g["id"]] and g["id"] in performed:
            designs.setdefault(_signature(slots[g["id"]]), []).append(g)
    shared = [gs for gs in designs.values() if len(gs) > 1]
    placed = {g["id"] for gs in shared for g in gs}
    pickers = {rid for gs in shared for g in gs for rid in gathered.get(g["id"], [])}
    feeding = {pp.group_of[w["from"][0]] for w in pp.wires
               if w["to"][0] in pickers and w["from"][0] in pp.group_of}
    inputs = [g for g in pp.groups if g["id"] in feeding and g["id"] not in placed and slots[g["id"]]]
    placed |= {g["id"] for g in inputs}

    pages = []
    for gs, title in [(gs, " / ".join(g["name"] for g in gs)) for gs in shared] + ([(inputs, "Inputs")] if inputs else []):
        keys = {}
        for t, g in enumerate(gs):
            for key, text, ip in slots[g["id"]]:
                key = key if key not in keys or keys[key][0] == _kind(*ip) else f"{key}_{_kind(*ip)}"
                kind_params = keys.setdefault(key, (_kind(*ip), text, [None] * len(gs)))
                kind_params[2][t] = ip
        section = [Slot(k, text, params) for k, (_, text, params) in keys.items()]
        section = [s for s in section if usable(s)]
        pages.append({"title": title, "targets": [g["name"] for g in gs], "sections": [(title, section)]})

    rest = []
    for g in pp.groups:
        if g["id"] not in placed:
            section = [s for s in (Slot(f"{ip[0].id}_{ip[1].id}", text, [ip]) for _, text, ip in slots[g["id"]])
                       if usable(s)]
            if section:
                rest.append((g["name"], section))
    routing = []
    for i in patch["instances"]:
        inst = instances.get(i["id"])
        if inst is None or i["id"] in pp.group_of:
            continue
        for pid in basics(inst):
            p = inst.manifest.parameter(pid)
            if p is not None:
                slot = Slot(f"{inst.id}_{pid}", f"{inst.name or inst.id} · {p.name or _readable(pid)}", [(inst, p)])
                if usable(slot):
                    routing.append(slot)
    if routing:
        rest.append(("Routing", routing))
    if rest:
        pages.append({"title": None, "targets": [None], "sections": rest})
    return strip, pages, left_out


# --- Drawing it

def _cells(slot, cols=COLS):
    """How many cells of a row `slot` takes: a row of choices as many as its steps need."""
    kind = slot.kind
    if kind not in ("choice", "inputs"):
        return 1
    steps = len(_steps(slot))
    need = steps * STEP_MIN
    return min(cols, max(1, -(-(need + GAP) // int(CELL_W + GAP))))


def _steps(slot):
    """A row's steps, [(choice, text)]: a Router's inputs numbered and named after what feeds
    each (when that is the same for every Group of the page), else its parameter's choices."""
    inst, p = slot.present[0]
    if slot.kind == "inputs":
        n = max(_inputs_in_use(i) for i, _ in slot.present)
        return [(str(k), str(k)) for k in range(1, n + 1)]
    return [(c, SHORT.get(c, _readable(c))) for c in p.choices]


def _source_texts(pp, slot, steps):
    names = None
    for inst, p in slot.present:
        here = [pp.source_name(inst.id, routers.input_port(int(c))) or c for c, _ in steps]
        if names is not None and here != names:
            return steps
        names = here
    return [(c, t) for (c, _), t in zip(steps, names)]


def _fit(items, cols, rows):
    """First fit, row by row: [(item, column, row)] for those that fit, and the rest in order."""
    used = [[False] * cols for _ in range(rows)]
    placed, rest = [], []
    for item, width in items:
        spot = next(((c, r) for r in range(rows) for c in range(cols - width + 1)
                     if not any(used[r][c:c + width])), None)
        if spot is None:
            rest.append((item, width))
            continue
        c, r = spot
        for k in range(c, c + width):
            used[r][k] = True
        placed.append((item, c, r, width))
    return placed, rest


def _blocks(addresses, block):
    """One message block per Group: `block(address, enabled)`; Group 1's enabled, a Group without
    the control (None) repeats another's address, never enabled."""
    first = next(a for a in addresses if a)
    return "".join(block(a or first, n == 0 and a is not None) for n, a in enumerate(addresses))


def _slot_nodes(pp, name, slot, frame, colour):
    """The control (and its labels) for `slot` in `frame` (x, y, w, h)."""
    x, y, w, h = frame
    kind = slot.kind
    addrs = [None if ip is None else PARAM_ADDRESS.format(instance=ip[0].id, param=ip[1].id) for ip in slot.params]
    shared = len(addrs) > 1
    has = "".join("0" if a is None else "1" for a in addrs)
    common = [prop("color", "c", colour)]
    if shared and addrs[0] is None:
        common.append(prop("interactive", "b", False))
    if kind in ("toggle", "trigger"):
        inst, p = slot.present[0]
        pending = kind == "trigger" and armable(inst, p)
        script = (TARGET_SCRIPT if shared else "") + (ARMED_SCRIPT if pending else "")
        props = common + [prop("buttonType", "i", 2 if kind == "toggle" else 0)]
        if shared:
            props.append(prop("tag", "s", has))
        if script:
            props.append(prop("script", "s", script))
        if kind == "toggle":
            msgs = _blocks(addrs, lambda a, e: osc(a, "ANY", partial("VALUE", "FLOAT", "x", 0, 1), receive=True, enabled=e))
        else:
            msgs = _blocks(addrs, lambda a, e: osc(a, "RISE", enabled=e) + (
                osc(a + PENDING, "RISE", receive=True, send=False, enabled=e) if pending else ""))
        return [node("BUTTON", name, frame, props, values=value("x", 0) + value("touch", "false"), messages=msgs),
                label(name + "_label", slot.text, frame, 14)]
    out = [label(name + "_name", slot.text, (x, y, w, NAME_H), 12)]
    box = (x, y + NAME_H, w, h - NAME_H)
    if kind == "float":
        props = common + [prop("orientation", "i", 1)]
        if shared:
            props += [prop("tag", "s", has), prop("script", "s", TARGET_SCRIPT)]
        msgs = _blocks(addrs, lambda a, e: osc(a + "/norm", "ANY", partial("VALUE", "FLOAT", "x", 0, 1),
                                                receive=True, enabled=e))
        return out + [node("FADER", name, box, props, values=value("x", 0) + value("touch", "false"), messages=msgs)]
    steps = _steps(slot)
    counts = None
    if kind == "inputs":
        steps = _source_texts(pp, slot, steps)
        counts = [None if ip is None else ROUTER_INPUTS.format(instance=ip[0].id) for ip in slot.params]
    word = "|".join(a or "-" for a in addrs)
    tag = " ".join(["names" if kind == "choice" else "inputs", word]
                   + (["|".join(c or "-" for c in counts)] if counts else []) + [c for c, _ in steps])
    pairs = [None if a is None else (a, c) for a, c in zip(addrs, counts or [None] * len(addrs))]
    msgs = _blocks(pairs, lambda ac, e: osc(ac[0], "ANY", partial("VALUE", "FLOAT", "x"), receive=True, send=False,
                                            enabled=e)
                   + (osc(ac[1], "ANY", receive=True, send=False, enabled=e) if counts else ""))
    out.append(node("RADIO", name, box, common + [prop("steps", "i", len(steps)), prop("orientation", "i", 1),
                                                  prop("tag", "s", tag),
                                                  prop("script", "s", CHOICE_SCRIPT % {"max": MAX_INPUTS})],
                    values=value("x", 0) + value("touch", "false"), messages=msgs))
    bx, by, bw, bh = box
    step = bw / len(steps)
    out += [label(f"{name}_{c}", text, (round(bx + i * step), by, round(step), bh), 12)
            for i, (c, text) in enumerate(steps)]
    return out


def _cell_frame(col, row, width, top, left=MARGIN, cell_h=CELL_H):
    x = left + col * (CELL_W + GAP)
    return (round(x), top + row * (cell_h + GAP), round(width * CELL_W + (width - 1) * GAP), cell_h)


def _page_nodes(pp, n, page, items, colour):
    """A page's GROUP: its selector (on a shared page) and its slots, placed."""
    name = f"page{n}"
    children = []
    targets = page["targets"]
    for item, c, r, width in items:
        frame = _cell_frame(c, r, width, MARGIN)
        if item == "select":
            x, y, w, h = frame
            children.append(label(name + "_select_name", "Playing", (x, y, w, NAME_H), 12))
            box = (x, y + NAME_H, w, h - NAME_H)
            children.append(node("RADIO", name + "_select", box,
                                 [prop("color", "c", colour), prop("steps", "i", len(targets)),
                                  prop("orientation", "i", 1), prop("tag", "s", "targets"),
                                  prop("script", "s", SELECT_SCRIPT)],
                                 values=value("x", 0) + value("touch", "false")))
            step = box[2] / len(targets)
            children += [label(f"{name}_select_{i + 1}", t, (round(box[0] + i * step), box[1], round(step), box[3]), 14)
                         for i, t in enumerate(targets)]
            continue
        key = f"{name}_{item.key}" if len(targets) > 1 else item.key
        children += _slot_nodes(pp, key, item, frame, colour)
    return node("GROUP", name, (0, 0, SIZE[0], PAGER_H - TABBAR),
                [prop("tabLabel", "s", page["title"]), prop("background", "b", False),
                 prop("interactive", "b", False)], children=children)


def _paginate(page):
    """`page` cut into pages of the grid, nothing dropped: [(page, [(item, col, row, width)])]."""
    out = []
    shared = len(page["targets"]) > 1
    queue = [(s, _cells(s)) for _, section in page["sections"] for s in section]
    titles = {id(s): t for t, section in page["sections"] for s in section}
    while queue:
        head = [("select", min(COLS, max(2, -(-len(page["targets"]) * 90 // int(CELL_W)))))] if shared else []
        placed, queue = _fit(head + queue, COLS, PAGE_ROWS)
        if not [p for p in placed if p[0] != "select"]:          # one too wide for a page: give it all
            item, width = queue.pop(0)
            placed = [(item, 0, 0, COLS)]
        named = []
        for p in placed:
            t = titles.get(id(p[0]))
            if t and t not in named:
                named.append(t)
        title = page["title"] or " · ".join(named)
        out.append(({**page, "title": title if len(out) == 0 else f"{title} {len(out) + 1}"}, placed))
    return out


def _strip(pp, strip):
    """The strip's nodes, and the Perform view's slots it had no room for."""
    top = PAGER_H + MARGIN
    items = []
    for n, s in enumerate(strip):
        width = STRIP_COLS if n == 0 and s.kind == "float" else min(STRIP_COLS, _cells(s, STRIP_COLS))
        items.append((s, width))
    placed, rest = _fit(items, STRIP_COLS, STRIP_ROWS)
    colour = COLOURS["mixer"]
    children = []
    for s, c, r, width in placed:
        children += _slot_nodes(pp, s.key, s, _cell_frame(c, r, width, top, cell_h=STRIP_CELL_H), colour)
    left = MARGIN + STRIP_LEFT_W + 3 * GAP
    right_w = SIZE[0] - MARGIN - left
    w = (right_w - len(RESERVED) * GAP) / (len(RESERVED) + 1)
    children += button("tap", "Tap", TAP, (round(left), top, round(w), STRIP_CELL_H), COLOURS["clock"])
    for n, text in enumerate(RESERVED, 1):
        children.append(_reserved(f"reserved_{n}", text, (round(left + n * (w + GAP)), top, round(w), STRIP_CELL_H)))
    for n, text in enumerate(LOOKS, 1):
        children.append(_reserved(f"reserved_looks_{n}", text,
                                  (round(left), top + n * (STRIP_CELL_H + GAP), round(right_w), STRIP_CELL_H)))
    return children, [s for s, _ in rest]


def _reserved(name, text, frame):
    """Room kept for a later ticket's control: a dim label, no control."""
    return node("LABEL", name, frame, [prop("textSize", "i", 14), prop("interactive", "b", False),
                                       prop("background", "b", True), prop("color", "c", DIM),
                                       prop("textColor", "c", (0.45, 0.45, 0.5))], values=value("text", text))


def for_patch(patch, instances, title="MagicLumenSynth"):
    """A .tosc layout (bytes) of `patch` for one iPad (landscape): pages over the strip (plan),
    and what it laid out: (bytes, {"laid_out": n, "left_out": [(instance, parameter), ...],
    "pages": [titles], "controls": n}). Nothing is dropped for want of room; left out are only
    parameters with no control (colours, text). `instances`: {id: the Host's instance}."""
    pp = _Patch(patch, instances)
    strip, pages, left_out = plan(patch, instances)
    strip_nodes, overflow = _strip(pp, strip)
    if overflow:
        pages.append({"title": "Perform", "targets": [None], "sections": [("Perform", overflow)]})
    page_nodes, titles = [], []
    laid = set()
    for page in pages:
        for cut, placed in _paginate(page):
            colour = PATCH_COLOURS[len(page_nodes) % len(PATCH_COLOURS)]
            page_nodes.append(_page_nodes(pp, len(page_nodes) + 1, cut, placed, colour))
            titles.append(cut["title"])
            laid |= {(ip[0].id, ip[1].id) for item, *_ in placed if item != "select" for ip in item.present}
    laid |= {(ip[0].id, ip[1].id) for s in strip if s not in overflow for ip in s.present}
    pager = node("PAGER", "pages", (0, 0, SIZE[0], PAGER_H),
                 [prop("color", "c", (0.12, 0.12, 0.14)), prop("background", "b", True),
                  prop("tabbar", "b", True), prop("tabLabels", "b", True), prop("tabbarSize", "i", TABBAR),
                  prop("textSizeOff", "i", 15), prop("textSizeOn", "i", 17)],
                 values=value("page", 0), children=page_nodes)
    children = [pager] + strip_nodes
    root = node("GROUP", title, (0, 0, *SIZE), [prop("color", "c", (0.08, 0.08, 0.09)), prop("background", "b", True),
                                                 prop("script", "s", ROOT_SCRIPT)], children=children)
    xml = "<?xml version='1.0' encoding='UTF-8'?><lexml version='3'>" + root + "</lexml>"
    return zlib.compress(xml.encode("utf-8"), 9), {"laid_out": len(laid), "left_out": left_out,
                                                    "pages": titles, "controls": xml.count("<node ")}
