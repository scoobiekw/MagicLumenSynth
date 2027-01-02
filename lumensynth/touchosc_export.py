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
output, Take, Use take and Quantize) with their Group, or, for one outside the Groups, what is
played on a page of its own in Routing ▾ and Quantize and Use take, set once, on Setup's Routing
settings page (GLOSSARY.md, plan). A float is a fader on
its /norm address, a choice a row of its choices, a toggle an on/off button, a trigger a button, a
Bus router's Program and Preview a row of its inputs, named after what feeds them (a Matrix
output: its label, #551). Colours and text have no control, so they are left out (and counted);
nothing is left out for want of room. docs/touchosc-style.md has the rules the layout keeps
(the rig's): tab rows under what they pick, a colour per tab, X/Y pairs as XY pads (#568).

A Matrix feeding the sides' source pickers gets a Source panel instead (#548, see "The Source panel"):
a tab per output it feeds on the master row, the output's crosspoint as the rig's 5x5 grid, and faders
that follow what it routes. The inputs' Groups and the Routing settings go under Setup, a master
tab with a tab row of its own. Perform, the bar's way back to the show, takes the colour of the
Master's tab (Composition's), where there is one.

A Matrix's Salvos (matrix.py) are buttons that load them, lit for the one loaded last, a Safe one
set apart and held (#632, see "A Matrix's Salvo buttons"): on the Source panel a row under its grid;
on the page of its own that any other Matrix outside the Groups gets (the Destinations), over a
modal XY router panel (pick a destination, then a source).

A Matrix's crosspoint with any Feedback crosspoint (matrix.py; with every_route, as its routes
may change after the export) is a row of buttons instead, one per wired input (crosspoint_buttons):
a Feedback crosspoint's takes a 0.6 s hold, a ring filling while it is held, and sends the
confirmed form (confirmed); a tap does nothing.

Every fader and XY pad double-taps to reset (#652, DOUBLE_TAP_SCRIPT): two short, still touches close
together send its parameter's /reset (Host.reset: back to the patch as saved), its tag listing the
parameter of each block of its messages (reset_word). Its TouchOSC default is that saved value,
normalized (for_patch's `saved`), so the editor's own reset agrees.
"""
import copy
import itertools
import math
import re
import uuid
import zlib

from . import controller_flag
from . import groups
from . import masks
from . import matrix
from . import perform
from . import performance_marks
from . import routers
from . import saved_colours
from . import short_labels
from .background import give_way
from .bus_router import BUSES
from .bus_router import is_bus_router
from .controller_layout import TOUCH
from .host import BEATS_PER_BAR
from .host import BPM_ADDRESS
from .host import CLOCK_SOURCE
from .host import DOUBLE_TEMPO
from .host import FILTER_SET_ADDRESS
from .host import FILTER_SET_LOADED
from .host import HALVE_TEMPO
from .host import LABEL
from .host import LOOPS
from .host import OFFERED
from .host import PARAM_ADDRESS
from .host import PENDING
from .host import QUANTIZE_ADDRESS
from .host import RESYNC
from .host import ROUTER_INPUTS
from .host import ROUTER_LABELS
from .host import SALVO_ADDRESS
from .host import SALVO_LOADED
from .host import SHORT_LABEL
from .host import TAP
from .host import TEMPO_DOWN
from .host import TEMPO_UP
from .host import armable
from .manifest import BYPASS
from .manifest import MIX
from .matrix import SAFE
from .matrix import is_safe
from .messages import PREFIX
from .params import Values
from .params import to_norm
from .plain_copy import plain_copy
from .touchosc_palette import PALETTE

SIZE = (1024, 768)                      # landscape tablet
LABELS = ROUTER_LABELS[len(ROUTER_INPUTS):]    # "/labels", after a Router's inputs count: their labels (#526)
MAX_INPUTS = 16                         # the most inputs a Router's row grows to (labels made up front)
CHOICE_SCRIPT = """\
-- A row of choices for MagicLumenSynth. The tag is "<names|numbers> <address> <choice> ...",
-- one choice per step: picking a step sends its choice to the address, and the host's
-- feedback for the address selects the step whose choice it names.
-- A Router's inputs: "inputs <address> <count address> 1 2 ...": the host's feedback on the
-- count address (how many inputs the Router offers) gives the row that many steps, 1 to n
-- (up to MAX), and shows and spreads its step labels, named <row>_1 .. <row>_<MAX>, to match;
-- its feedback on <count address>/labels (the inputs' labels, MagicLumenSynth#526) names them.
-- Those of every Group are heard and kept (the third message of each block, all enabled), so a
-- shared row names the steps after the Group picked, or numbers them until its labels come.
-- On a page shared by several Groups (MagicLumenSynth#534) an address is one per Group,
-- "a1|a2|...", "-" for a Group without it, and its OSC messages come in one block per Group:
-- the tab row notifies "target" {t, n, r, g, b}, and the row follows Group t's address alone, in
-- tab t's colour, hidden for a Group without it.
-- A line of a grid of choices (a blend mode's) is "grid <address> <choice> ...", as "names", but
-- shows none (-1) when the host's choice is on another of its lines. A pick on one line clears the
-- others itself (notify "clear"): the host sends no value back to the controller that set it.
-- A grid whose "off" is a Bypass beside its name (<row>_bypass, OFF_SCRIPT): a pick tells the
-- Bypass (notify "picked" <choice>), and the Bypass shows the choice it puts back (notify "pick").
-- A Bus router's Program row sends the lit step again when it is tapped: a cue may wait on that
-- input (cues.py), and a tap that changes nothing would otherwise send nothing.
local MAX = %(max)d
local sent = true                       -- whether this touch has sent its choice
local kind, address, count, choices = nil, nil, nil, {}
local addresses, counts, active = {}, {}, 1
local quiet = false
local current = nil
local heard = {}                        -- <count address>/labels in lower case -> the labels

local function split(word)
  local out = {}
  for w in string.gmatch(word or "", "[^|]+") do out[#out + 1] = w end
  return out
end

local grid = false                      -- a line of a grid: none picked when the choice is on another
local function parse()
  local words = {}
  for w in string.gmatch(self.tag, "%%S+") do words[#words + 1] = w end
  kind, choices = words[1], {}
  if kind == "grid" then kind, grid = "names", true end
  addresses, counts = split(words[2]), {}
  local first = 3
  if kind == "inputs" then counts, first = split(words[3]), 4 end
  for i = first, #words do choices[#choices + 1] = words[i] end
  address, count = addresses[active], counts[active]
  if address == "-" then address = nil end
end

local function select(value)
  local picked = nil
  for i, choice in ipairs(choices) do
    local same
    if kind == "names" then same = string.lower(choice) == string.lower(tostring(value))
    else same = tonumber(choice) == tonumber(value) end
    if same then picked = i - 1 end
  end
  if picked == nil and grid then picked = -1 end
  if picked == nil then return end
  quiet = true
  self.values.x = picked
  quiet = false
end

local function resize(n)
  n = math.max(1, math.min(MAX, math.floor(n)))
  choices = {}
  for i = 1, n do choices[i] = tostring(i) end
  quiet = true
  self.steps = n
  quiet = false
  local down = self.orientation == 0 or self.orientation == 2     -- a column (the builder's Turn): its steps' names down it
  if Orientation ~= nil then down = down or self.orientation == Orientation.NORTH or self.orientation == Orientation.SOUTH end
  local x, w = self.frame.x, self.frame.w / n
  if down then x, w = self.frame.y, self.frame.h / n end
  for i = 1, MAX do
    local label = self.parent:findByName(self.name .. "_" .. i)
    if label ~= nil then
      label.visible = i <= n
      if i <= n and down then
        label.frame.y = math.floor(x + (i - 1) * w + 0.5)
        label.frame.h = math.floor(w + 0.5)
      elseif i <= n then
        label.frame.x = math.floor(x + (i - 1) * w + 0.5)
        label.frame.w = math.floor(w + 0.5)
      end
    end
  end
  if current ~= nil then select(current) end
end

local function relabel()                -- the steps named after the inputs' labels heard for this Group
  if count == nil then return end
  local got = heard[string.lower(count) .. "/labels"]
  if got == nil and #addresses < 2 then return end      -- a row of one Group keeps its names until they come
  for i = 1, MAX do
    local label = self.parent:findByName(self.name .. "_" .. i)
    if label ~= nil then
      if got ~= nil and got[i] ~= nil then label.values.text = got[i] else label.values.text = tostring(i) end
    end
  end
end

local function show(on)                 -- a row a Group lacks: hidden, with its labels
  self.visible = on
  local l = self.parent:findByName(self.name .. "_name")
  if l ~= nil then l.visible = on end
  local n = #choices
  if kind == "inputs" then n = MAX end
  for i = 1, n do
    local key = choices[i]
    if kind == "inputs" then key = tostring(i) end
    local s = self.parent:findByName(self.name .. "_" .. key)
    if s ~= nil then s.visible = on and (kind ~= "inputs" or i <= #choices) end
  end
end

function init()
  parse()
end

local function clear_lines()             -- a grid's other lines: <row>, <row>_line2, <row>_line3, ...
  local row = string.gsub(self.name, "_line%%d+$", "")
  for k = 1, MAX do
    local line = self.parent:findByName(k == 1 and row or row .. "_line" .. k)
    if line ~= nil and line.name ~= self.name then line:notify("clear") end
  end
end

function onReceiveNotify(key, value)
  if key == "pick" then                 -- the grid's Bypass put this choice back
    current = value
    select(value)
    return
  end
  if key == "clear" then                -- another line of this grid was picked
    if grid then
      quiet = true
      self.values.x = -1
      quiet = false
    end
    return
  end
  if key ~= "target" then return end
  local t, n = value[1], value[2]
  local msgs = self.messages.OSC
  local per = #msgs / n
  active = t
  if value[3] ~= nil then self.color = Color(value[3], value[4], value[5]) end
  parse()
  for i = 1, #msgs do
    local labels = kind == "inputs" and per == 3 and (i - 1) %% per == 2      -- every Group's labels: kept
    msgs[i].enabled = labels or (address ~= nil and math.floor((i - 1) / per) + 1 == t)
  end
  current = nil
  show(address ~= nil)
  relabel()
end

function onValueChanged(key)
  if key == "touch" and self.values.touch then sent = false end
  local again = key == "touch" and not self.values.touch and not sent
  if (key ~= "x" and not again) or quiet then return end
  if address == nil then parse() end
  if address == nil or (again and (kind ~= "inputs" or string.sub(address, -8) ~= "/program")) then return end
  sent = true
  local choice = choices[math.floor(self.values.x) + 1]
  if choice == nil then return end
  if kind == "names" then sendOSC(address, choice) else sendOSC(address, tonumber(choice)) end
  if grid then
    clear_lines()
    local bypass = self.parent:findByName((string.gsub(self.name, "_line%%d+$", "")) .. "_bypass")
    if bypass ~= nil then bypass:notify("picked", choice) end
  end
end

function onReceiveOSC(message, connections)
  if address == nil then parse() end
  local path = string.lower(message[1])
  local arg = message[2][1]
  if count ~= nil and path == string.lower(count) then
    if arg ~= nil then resize(tonumber(arg.value)) end
    return true
  end
  if string.sub(path, -7) == "/labels" then
    local got = {}
    for i, a in ipairs(message[2]) do got[i] = tostring(a.value) end
    heard[path] = got
    relabel()
    return true
  end
  if address == nil or path ~= string.lower(address) then return false end
  if arg == nil then return true end
  current = arg.value
  select(current)
  return true
end
"""

SPARE_SCRIPT = """\
-- A grid's last line of one choice for MagicLumenSynth (after CHOICE_SCRIPT): drawn as two steps,
-- since TouchOSC draws a row of one as two, the second an empty cell. Picked, it sends nothing and
-- the line shows again what it did.
local pick, shown, back = onValueChanged, self.values.x, false
function onValueChanged(key)
  if key == "x" then
    if back then return end
    if self.values.x >= 1 then
      back = true
      self.values.x = shown
      back = false
      return
    end
    shown = self.values.x
  end
  pick(key)
end
"""

SWITCH_SCRIPT = """\
-- A row that switches its card on for MagicLumenSynth (after CHOICE_SCRIPT, "switches" on its
-- Control): while the card's Bypass (SWITCH) is on none is picked, so any step can be, and
-- picking one lets the Bypass go. The Bypass tells it (SWITCHED_SCRIPT's notify "switched").
local SWITCH = "%(bypass)s"
local pick, told, received = onValueChanged, onReceiveNotify, onReceiveOSC
local bypassed = false

local function none()
  quiet = true
  self.values.x = -1
  quiet = false
end

function onReceiveNotify(key, value)
  if key == "clear" then current = nil end      -- picked on another line of its picker
  if key == "switched" then
    bypassed = value
    if bypassed then none() elseif current ~= nil then select(current) end
    return
  end
  told(key, value)
end

function onReceiveOSC(message, connections)
  local took = received(message, connections)
  if bypassed then none() end
  return took
end

function onValueChanged(key)
  if key ~= "x" or quiet or self.values.x < 0 then return end
  pick(key)
  current = choices[math.floor(self.values.x) + 1]
  if not bypassed then return end
  bypassed = false
  local b = self.parent:findByName(SWITCH) or root:findByName(SWITCH, true)      -- a picker's row is in its panel
  if b ~= nil then b.values.x = 0 end
end
"""

PICK_SCRIPT = """\
-- A picker's line of choices for MagicLumenSynth (after CHOICE_SCRIPT, _picker_nodes): a pick shows
-- on the picker's button (<row>_picked), and letting go closes the panel, on the choice it had too.
local picking = onValueChanged

function onValueChanged(key)
  picking(key)
  if key == "x" and self.values.x >= 0 then
    local picked = string.gsub(self.name, "_line%d+$", "") .. "_picked"
    local l = self.parent.parent:findByName(picked) or root:findByName(picked, true)     -- in a group of its source's
    if l ~= nil then l:notify("picked", choices[math.floor(self.values.x) + 1]) end
  elseif key == "touch" and not self.values.touch then
    self.parent.visible = false
  end
end
"""

BUS_SCRIPT = """\
-- A Bus router's Program or Preview row for MagicLumenSynth (after CHOICE_SCRIPT): a touch has the
-- top bar's page button follow it (BAR_SCRIPT), even one on the source it had.
local busing = onValueChanged

function onValueChanged(key)
  busing(key)
  if key ~= "touch" or not self.values.touch then return end
  local bar = root:findByName("bar")
  if bar ~= nil then bar:notify("bus", self.name) end
end
"""

PICKED_SCRIPT = """\
-- What a picker is on, on its button, for MagicLumenSynth: the tag is its address, then a line for
-- each choice, "<choice>=<text>"; the host's feedback names the choice, and so does a pick.
-- On a page shared by several Groups the address is one per Group, "a1|a2|...", "-" for a Group
-- without it, and every one is heard and kept. The tab row notifies "target" {t, n, r, g, b}: the
-- picker shows Group t's choice in tab t's colour, hidden for a Group without it, its panel closed
-- and its panel's rows told. With a Bypass for "off" beside it (<row>_bypass, OFF_SCRIPT), "off"
-- is no choice of its own: it goes on showing the choice that comes back, the first where none
-- was heard, and tells the Bypass of a pick ("picked") and of a tab's choice ("fold").
local addresses, texts, heard, active, first = {}, nil, {}, 1, nil

local function parse()
  if texts ~= nil then return end
  texts = {}
  for a in string.gmatch(string.match(self.tag, "^[^\\n]+"), "[^|]+") do addresses[#addresses + 1] = string.lower(a) end
  for c, t in string.gmatch(self.tag, "\\n([^=\\n]+)=([^\\n]*)") do
    first = first or string.lower(c)
    texts[string.lower(c)] = t
  end
end

local function show(choice)
  local t = choice ~= nil and texts[string.lower(tostring(choice))] or nil
  if t ~= nil then self.values.text = t end
end

local function retarget(value)
  active = value[1]
  local address = addresses[active]
  local has = address ~= nil and address ~= "-"
  local base = string.gsub(self.name, "_picked$", "")
  for _, suffix in ipairs({"_picker", "_name", "_picked", "_opens"}) do
    local part = self.parent:findByName(base .. suffix)
    if part ~= nil then
      part.visible = has
      if suffix == "_picker" and value[3] ~= nil then part.color = Color(value[3], value[4], value[5]) end
    end
  end
  local panel = self.parent:findByName(base .. "_picker_panel")
  if panel ~= nil then
    panel.visible = false
    local children = panel.children
    for i = 1, #children do children[i]:notify("target", value) end
  end
  if not has then return end
  local bypass = self.parent:findByName(base .. "_bypass")
  if bypass == nil then
    show(heard[address])
  else
    if heard[address] ~= nil then bypass:notify("fold", heard[address]) end
    show(heard[address] or first)
  end
end

function onReceiveNotify(key, value)
  parse()
  if key == "picked" then
    if addresses[active] ~= nil then heard[addresses[active]] = value end
    show(value)
    local bypass = self.parent:findByName((string.gsub(self.name, "_picked$", "_bypass")))
    if bypass ~= nil then bypass:notify("picked", value) end
  elseif key == "target" then
    retarget(value)
  end
end

function onReceiveOSC(message, connections)
  parse()
  local path = string.lower(message[1])
  for _, address in ipairs(addresses) do
    if address == path then
      local arg = message[2][1]
      if arg ~= nil and texts[string.lower(tostring(arg.value))] ~= nil then      -- "off" with a Bypass: none of them
        heard[path] = arg.value
        if addresses[active] == path then show(heard[path]) end
      end
      return true
    end
  end
  return false
end
"""

SWITCHED_SCRIPT = """\
-- A Bypass that a row of choices lifts for MagicLumenSynth (after BYPASS_SCRIPT): it tells the
-- row (ROW) whether it is on, whoever changed it (SWITCH_SCRIPT).
local ROW = "%(row)s"
local switched = onValueChanged

function onValueChanged(key)
  switched(key)
  if key ~= "x" then return end
  local row = self.parent:findByName(ROW) or root:findByName(ROW, true)
  local line = 1
  while row ~= nil do                   -- a picker's lines, each a row
    row:notify("switched", self.values.x > 0.5)
    line = line + 1
    row = row.parent:findByName(ROW .. "_line" .. line)
  end
end
"""

OFF_SCRIPT = """\
-- A grid's Bypass for MagicLumenSynth: the row's "off" choice as a button beside its name, the
-- grid offering only the others (Geometry's Mirror). The tag is "off <address> <row> <choice>":
-- the address, one per Group on a shared page ("a1|a2|...", "-" for a Group without it), the
-- row's name (its lines are <row>, <row>_line2, ...) and its first choice. It is lit while the
-- host's choice is "off". Pressed on, it sends "off" and clears the lines; pressed off, it sends
-- the choice last heard or picked for that address (the first, if none) and shows it on the
-- lines, as the host sends no value back to the controller that set it. Its messages only
-- receive, one block per Group: the tab row's "target" {t, n, r, g, b} enables Group t's and
-- picks the address it plays; the choice kept for each address stays. Beside a dropdown (<row>
-- its picker's name) the lines are in <row>_picker_panel, and its label tells it the choice it
-- shows for the tab picked (notify "fold"), which letting go puts back.
local addresses, active, address, row, first = {}, 1, nil, nil, nil
local last = {}                         -- an address in lower case -> the choice last heard or picked
local quiet = false

local function parse()
  local words = {}
  for w in string.gmatch(self.tag, "%S+") do words[#words + 1] = w end
  addresses = {}
  for a in string.gmatch(words[2] or "", "[^|]+") do addresses[#addresses + 1] = a end
  row, first = words[3], words[4]
  address = addresses[active]
  if address == "-" then address = nil end
end

local function lit(on)
  quiet = true
  if on then self.values.x = 1 else self.values.x = 0 end
  quiet = false
end

local function lines(key, value)
  local home = self.parent:findByName(row .. "_picker_panel") or self.parent      -- a dropdown's: in its panel
  for k = 1, 16 do
    local line = home:findByName(k == 1 and row or row .. "_line" .. k)
    if line ~= nil then line:notify(key, value) end
  end
end

function init()
  parse()
end

function onReceiveNotify(key, value)
  if row == nil then parse() end
  if key == "picked" then               -- a line picked a choice: on air, not bypassed
    if address ~= nil then last[string.lower(address)] = value end
    lit(false)
    return
  end
  if key == "fold" then                 -- what the dropdown beside it shows: on air once let go
    if address ~= nil then last[string.lower(address)] = value end
    return
  end
  if key ~= "target" then return end
  local t, n = value[1], value[2]
  local msgs = self.messages.OSC
  local per = #msgs / n
  active = t
  if value[3] ~= nil then self.color = Color(value[3], value[4], value[5]) end
  parse()
  for i = 1, #msgs do msgs[i].enabled = address ~= nil and math.floor((i - 1) / per) + 1 == t end
  self.visible = address ~= nil
  if address == nil then lit(false) end -- no Mirror on this tab: nothing bypassed to show
  for _, suffix in ipairs({"_label", "_name"}) do
    local l = self.parent:findByName(self.name .. suffix)
    if l ~= nil then l.visible = address ~= nil end
  end
  if retargeted ~= nil then retargeted() end    -- BYPASS_SCRIPT's look again, after the recolour (#736)
end

function onReceiveOSC(message)
  if row == nil then parse() end
  local path = string.lower(message[1])
  local arg = message[2][1]
  if arg == nil then return true end
  local v = tostring(arg.value)
  local off = string.lower(v) == "off"
  if not off then last[path] = v end
  if address ~= nil and path == string.lower(address) then lit(off) end
  return true
end

function onValueChanged(key)
  if key ~= "x" or quiet then return end
  if row == nil then parse() end
  if address == nil then return end
  if self.values.x > 0.5 then
    sendOSC(address, "off")
    lines("clear")
  else
    local v = last[string.lower(address)] or first
    sendOSC(address, v)
    lines("pick", v)
  end
end
"""

TARGET_SCRIPT = """\
-- A control on a page shared by several Groups (MagicLumenSynth#534): its OSC messages come in
-- one block per Group, and the tab row notifies "target" {t, n, r, g, b}: block t is enabled,
-- the rest not, so it sends to and follows Group t alone, in tab t's colour {r, g, b} (#568). The
-- tag marks the Groups that have this control, a "1" each: for one that hasn't, it is hidden, with its name.
-- A script after this one may define retargeted(), called after each change (a Take's blink),
-- and remembered(), how many messages at the end are its own, left on (MEMORY_SCRIPT's).
function onReceiveNotify(key, value)
  if key ~= "target" then return end
  local t, n = value[1], value[2]
  local msgs = self.messages.OSC
  local own = #msgs
  if remembered ~= nil then own = own - remembered() end
  local per = own / n
  local has = string.sub(self.tag, t, t) == "1"
  for i = 1, own do msgs[i].enabled = has and math.floor((i - 1) / per) + 1 == t end
  if value[3] ~= nil then self.color = Color(value[3], value[4], value[5]) end
  target = t
  self.visible = has
  for _, suffix in ipairs({"_name", "_label"}) do
    local l = self.parent:findByName(self.name .. suffix)
    if l ~= nil then l.visible = has end
  end
  if retargeted ~= nil then retargeted() end
end
"""

MEMORY_SCRIPT = """-- Remembered values (after TARGET_SCRIPT): the tag goes on "<var>=<a1>|<a2>|... ...", each
-- target's address for each of the control's values ("-" for a target without it), and the
-- control's last messages are one receive-only message per address listed, always on, as
-- TouchOSC hands a script only what its messages receive. The host's feedback for every target
-- is kept, the picked one's shown as usual; picking a tab shows that target's kept values at
-- once, before the host's resync answers. Messages are off while they're set, and back on the
-- next frame, so showing one never sends it to the host. Moving the control keeps its value too.
local memory = {}                       -- target -> var -> the value last heard or set
local where = nil                       -- an address in lower case -> {{var, target}, ...}: a control may play one on several tabs
local listed = 0                        -- the addresses listed: the receive-only messages at the end
local resume = nil                      -- the messages' enabled flags, restored next frame
local downs = ""                        -- "1" for each target whose Y the pad turns over (down_word)

local function learn()
  where, listed = {}, 0
  downs = string.match(self.tag, "ydown:(%d+)") or ""
  for word in string.gmatch(self.tag, "%S+") do
    local var, list = string.match(word, "^(%w+)=(.+)$")
    if var ~= nil then
      local t = 0
      for a in string.gmatch(list, "[^|]+") do
        t = t + 1
        if a ~= "-" then
          local at = string.lower(a)
          if where[at] == nil then where[at] = {} end
          where[at][#where[at] + 1] = {var, t}
          listed = listed + 1
        end
      end
    end
  end
end

function remembered()
  if where == nil then learn() end
  return listed
end

local function keep(t, var, v)
  if memory[t] == nil then memory[t] = {} end
  memory[t][var] = v
end

function onReceiveOSC(message)
  if where == nil then learn() end
  local places = where[string.lower(message[1])]
  if places == nil then return false end
  local arg, shown = message[2][1], false
  for _, w in ipairs(places) do
    if arg ~= nil then
      local v = arg.value
      if w[1] == "y" and string.sub(downs, w[2], w[2]) == "1" then v = 1 - v end
      keep(w[2], w[1], v)
    end
    if w[2] == (target or 1) then shown = true end
  end
  return not shown                      -- other targets' alone: kept, not shown
end

function onValueChanged(key)
  if resume == nil and (key == "x" or key == "y") then keep(target or 1, key, self.values[key]) end
end

function retargeted()
  local kept = memory[target or 1]
  if kept == nil then return end
  local msgs = self.messages.OSC
  local own = #msgs - remembered()      -- ours, at the end, stay on: they only receive
  resume = {}                           -- TARGET_SCRIPT has just set them for this target
  for i = 1, own do resume[i] = msgs[i].enabled end
  for i = 1, own do msgs[i].enabled = false end
  for var, v in pairs(kept) do self.values[var] = v end
end

function update()
  if resume == nil then return end
  local msgs = self.messages.OSC
  for i = 1, #resume do msgs[i].enabled = resume[i] end
  resume = nil
end
"""

DOUBLE_TAP_MS = 300                     # a double-tap's second touch starts this soon after its first ends
TAP_MS = 250                            # a tap is a touch this short, or shorter
TAP_STILL = 0.03                        # that moves its value no more than this (0..1), after it lands
DOUBLE_TAP_SCRIPT = """\
-- Double-tap to reset (MagicLumenSynth#652), after any other script of the control: two taps, each
-- a touch of at most TAP ms whose value moves no more than STILL once it lands (a tap jumps a
-- fader there), the second starting within GAP ms of the first's end, put the control's
-- parameters back to their values in the patch as saved. A drag, or a quick move, is no tap. The
-- tag's word "reset:<address>|<address>|..." lists the parameter's address for each block of the
-- control's messages ("-" for one without it; an XY pad's "<X's address>,<Y's address>"): the first
-- block enabled is the one it plays (TARGET_SCRIPT's tab, a Nest fader's routed input). It sends
-- that block back where the control was before the first tap, so the host's Undo takes the reset
-- back to there, then <address>/reset; the host's feedback moves the control.
local TAP, GAP, STILL = %(tap)d, %(gap)d, %(still)s
local resets, vars = nil, {"x"}
local down, tapped = nil, nil           -- when this touch began; when a first tap ended
local landed, moved = {}, false         -- this touch's values once landed; whether it moved since
local rest, prior, rest_at = {}, {}, -1000   -- where it rests (the host's feedback), and before that
local before = {}                       -- where it was before a double-tap's first tap
local downs = ""                        -- "1" for each block whose Y the pad turns over (down_word)

local function parse()
  resets = {}
  downs = string.match(self.tag or "", "ydown:(%%d+)") or ""
  local list = string.match(self.tag or "", "reset:(%%S+)")
  if list == nil then return end
  for entry in string.gmatch(list, "[^|]+") do
    local addresses = {}
    if entry ~= "-" then
      for a in string.gmatch(entry, "[^,]+") do addresses[#addresses + 1] = a end
    end
    if #addresses > 1 then vars = {"x", "y"} end
    resets[#resets + 1] = addresses
  end
end

local function reset()
  if resets == nil then parse() end
  local msgs = self.messages.OSC
  for i, addresses in ipairs(resets) do
    local first = msgs[(i - 1) * #vars + 1]
    if #addresses > 0 and first ~= nil and first.enabled then
      for j, address in ipairs(addresses) do
        local v = before[vars[j]]
        if v ~= nil and vars[j] == "y" and string.sub(downs, i, i) == "1" then v = 1 - v end
        if v ~= nil then sendOSC(address .. "/norm", v) end
      end
      for _, address in ipairs(addresses) do sendOSC(address .. "/reset") end
      return
    end
  end
end

local function touched(on)
  local now = getMillis()
  if on then
    if tapped == nil or now - tapped > GAP then
      tapped = nil                      -- a first touch: where it was, unless that changed just now
      local was = rest                  -- (its own jump, come before the touch)
      if now - rest_at < 40 then was = prior end
      before = {}
      for k, v in pairs(was) do before[k] = v end
    end
    down, landed, moved = now, {}, false
    return
  end
  local tap = down ~= nil and now - down <= TAP and not moved
  down = nil
  for _, k in ipairs(vars) do rest[k] = self.values[k] end
  rest_at = -1000
  if not tap then
    tapped = nil
  elseif tapped == nil then
    tapped = now
  else
    tapped = nil
    reset()
  end
end

local chained = onValueChanged
function onValueChanged(key)
  if chained ~= nil then chained(key) end
  if resets == nil then parse() end
  if key == "touch" then
    touched(self.values.touch)
  elseif key == "x" or key == "y" then
    local v = self.values[key]
    if down ~= nil then
      if landed[key] == nil then landed[key] = v
      elseif math.abs(v - landed[key]) > STILL then moved = true end
    else
      prior[key], rest[key], rest_at = rest[key], v, getMillis()
    end
  end
end
""" % {"tap": TAP_MS, "gap": DOUBLE_TAP_MS, "still": TAP_STILL}


def reset_word(entries):
    """DOUBLE_TAP_SCRIPT's tag word: "reset:" and, for each block of the control's messages, its
    parameter's address ("/lumensynth/<instance>/<param>"), an XY pad's two joined by ",", or
    None ("-"): a block that plays nothing."""
    return "reset:" + "|".join(",".join(e) if isinstance(e, (list, tuple)) else (e or "-") for e in entries)


def turned(ip):
    """Whether an XY pad turns `ip`'s value over, as its Y: one that counts down the picture
    (manifest "down"), where a pad counts up."""
    return ip is not None and ip[1].down


def down_word(ys):
    """" ydown:" and "1" for each block of an XY pad's messages whose Y, of `ys`, it turns over,
    "0" for the rest: for the scripts that hear or send one themselves; "" where none is."""
    return " ydown:" + "".join(str(int(turned(ip))) for ip in ys) if any(map(turned, ys)) else ""


def y_message(address, ip, enabled):
    """An XY pad's message for its Y, `ip`, at `address`."""
    return osc(address, "ANY", partial("VALUE", "FLOAT", "y", *((1, 0) if turned(ip) else (0, 1))), receive=True, enabled=enabled, var="y")


TAB_OFF = 0.5                           # a tab not picked: its colour, this opaque (picked: full)

TAB_SCRIPT = """\
-- A tab row (MagicLumenSynth#534), as on a rig's pager: the tag is "tabs <page>:<t>:<n>:<rrggbb>
-- ...", one per step, the last its colour (#568). Picking a step shows that page, hides the others,
-- takes the step's colour (each step's own shows dimmer behind it), and, on a page shared by n
-- tabs, points its controls at tab t's Group in tab t's colour (notify "target" {t, n, r, g, b}),
-- so one set of controls follows the tab row, then asks the host for the values of the
-- instances tab t shows again (the page's tag, "<tab 1's ids>|<tab 2's>|...": /lumensynth/sync <id> ...).
-- A served layout sent whole again (MagicLumenSynth#659) shows the pages the layout shows and starts
-- every script again; TouchOSC keeps the values of the root's own controls, not a row's inside a
-- page. So each row notes its step in the root's MEMORY label's text ("<row>:<step> ..."), and once
-- started takes the step noted there, if any, and shows its page, as when it was picked.
local MEMORY = "tab_memory"
local tabs = {}
local reshow = false

local function parse()
  tabs = {}
  for word in string.gmatch(self.tag, "%S+") do
    local page, t, n, hex = string.match(word, "^([^:]+):(%d+):(%d+):(%x%x%x%x%x%x)$")
    if page ~= nil then
      local c = {}
      for i = 1, 3 do c[i] = tonumber(string.sub(hex, 2 * i - 1, 2 * i), 16) / 255 end
      tabs[#tabs + 1] = {page, tonumber(t), tonumber(n), c}
    end
  end
end

function init()
  parse()
  reshow = true
end

local function noted()
  local m = root:findByName(MEMORY)
  if m == nil then return nil end
  for name, step in string.gmatch(m.values.text, "(%S+):(%d+)") do
    if name == self.name then return tonumber(step) end
  end
  return nil
end

local function note(step)
  local m = root:findByName(MEMORY)
  if m == nil then return end
  local kept = {}
  for name, at in string.gmatch(m.values.text, "(%S+):(%d+)") do
    if name ~= self.name then kept[#kept + 1] = name .. ":" .. at end
  end
  kept[#kept + 1] = self.name .. ":" .. step
  m.values.text = table.concat(kept, " ")
end

function update()
  if not reshow then return end
  reshow = false
  if #tabs == 0 then parse() end
  local step = noted()
  if step ~= nil and step < #tabs and step ~= math.floor(self.values.x) then
    self.values.x = step                                -- onValueChanged shows its page
  else
    onValueChanged("x")
  end
end

function onReceiveNotify(key)
  if key == "resync" then onValueChanged("x") end       -- the master row shows our page again
end

function onValueChanged(key)
  if key ~= "x" then return end
  if #tabs == 0 then parse() end
  local tab = tabs[math.floor(self.values.x) + 1]
  if tab == nil then return end
  if not reshow then note(math.floor(self.values.x)) end   -- not a step reset by a whole layout, before update() reads the note
  local c = tab[4]
  self.color = Color(c[1], c[2], c[3])
  local shown = {}
  for i = 1, #tabs do shown[tabs[i][1]] = false end
  shown[tab[1]] = true
  for name, on in pairs(shown) do
    local page = root:findByName(name, true)
    if page ~= nil then page.visible = on end
  end
  local page = root:findByName(tab[1], true)
  if page ~= nil and (page.tag or "") == "" then        -- Perform or Setup: its own tab row asks
    local inner = page:findByName("tabs") or page:findByName("setup_tabs") or page:findByName(page.name .. "_tabs")
    if inner ~= nil then
      inner:notify("resync")
      return
    end
  end
  if tab[3] > 1 then
    local children = page.children
    for i = 1, #children do children[i]:notify("target", {tab[2], tab[3], c[1], c[2], c[3]}) end
  end
  -- the values of the instances the picked tab shows alone, theirs first (the page's tag lists
  -- them, "<tab 1's ids>|<tab 2's>|..."): every value of a big patch is too much at each tab picked
  local ids, parts = {}, {}
  if page ~= nil then
    for part in string.gmatch(page.tag or "", "[^|]+") do parts[#parts + 1] = part end
  end
  local part = parts[math.min(tab[2], #parts)] or ""
  for id in string.gmatch(part, "[%w_]+") do ids[#ids + 1] = id end
  sendOSC("/lumensynth/sync", (table.unpack or unpack)(ids))
end
"""

CARD_SCRIPT = """\
-- A module's card for MagicLumenSynth (#727) on a page several Groups share: the tab row's notify
-- "target" {t, n, r, g, b} recolours it in tab t's colour, as opaque as it was (BYPASS_SCRIPT's).
function onReceiveNotify(key, value)
  if key ~= "target" or value[3] == nil then return end
  self.color = Color(value[3], value[4], value[5], self.color.a)
end
"""

BYPASS_SCRIPT = """\
-- A module's Bypass for MagicLumenSynth (#727), shown by more than colour while it is on (the
-- host's feedback): the button's fill goes and its label (<name>_label) reads "Bypassed" in a white
-- outline (one named for its choice, <name>_name, keeps its text); its card dims (<name>_card, <name>_card_edge), a shade (<name>_card_shade) dims its
-- controls and a hatch (<name>_card_hatch, #736) crosses them, clear of their names. After any other script of the
-- button: theirs run first.
local CARD = {{"_card", %(fill)s, %(dim_fill)s}, {"_card_edge", %(edge)s, %(dim_edge)s}}
local before_changed, before_retargeted = onValueChanged, retargeted

local function show()
  local on = self.values.x > 0.5
  local c = self.color
  if on then self.color = Color(c.r, c.g, c.b, 0) else self.color = Color(c.r, c.g, c.b, 1) end
  local l = self.parent:findByName(self.name .. "_label")
  if l ~= nil then
    if on then l.values.text = "Bypassed" else l.values.text = "Bypass" end
    l.outline = on
  end
  local own = self.parent:findByName(self.name .. "_name")      -- a dropdown's label, itself the Bypass
  if own ~= nil then own.outline = on end
  for i = 1, #CARD do
    local b = self.parent:findByName(self.name .. CARD[i][1])
    if b ~= nil then
      local k = b.color
      if on then b.color = Color(k.r, k.g, k.b, CARD[i][3]) else b.color = Color(k.r, k.g, k.b, CARD[i][2]) end
    end
  end
  for _, part in ipairs({"_card_shade", "_card_hatch"}) do
    local b = self.parent:findByName(self.name .. part)
    if b ~= nil then b.visible = on end
  end
end

function init()
  show()
end

function onValueChanged(key)
  if before_changed ~= nil then before_changed(key) end
  if key == "x" then show() end
end

function retargeted()
  if before_retargeted ~= nil then before_retargeted() end
  show()
end
""" % {"fill": 0.13, "dim_fill": 0.05, "edge": 0.5, "dim_edge": 0.25}

MENU_SCRIPT = """\
-- A top bar's button or a menu's tile for MagicLumenSynth (#727). Its tag says what a press does:
-- "open:<menu>" shows that menu (a hidden GROUP of the root's, "menu_..."), or hides it if shown;
-- "go:<step>[:<row>:<step>]" picks a step of the master pager (the hidden tab row "master",
-- TAB_SCRIPT), first that of a tab row inside its page (Setup's); "close", nothing more. Any press
-- closes the menus; "pop" opens or closes the source's popout over Perform (BAR_SCRIPT). "open" and
-- "go" close it, and any panel open over a page. The bar's own tab (BAR_SCRIPT) has its "go" set as a
-- page is shown.
local function close(except)
  local kids = root.children
  for i = 1, #kids do
    local c = kids[i]
    if string.sub(c.name, 1, 5) == "menu_" and c.name ~= except then c.visible = false end
  end
end

function onValueChanged(key)
  if key ~= "x" or self.values.x < 0.5 then return end
  local open = string.match(self.tag, "open:(%S+)")
  if open ~= nil then
    close(open)
    local m, over = root:findByName(open), root:findByName("bar")
    if over ~= nil then over:notify("close") end
    if m ~= nil then m.visible = not m.visible end
    return
  end
  close(nil)
  local step, rest = string.match(self.tag, "go:(%d+)(%S*)")
  local bar = root:findByName("bar")
  if bar ~= nil and (step ~= nil or self.tag == "pop") then bar:notify(step ~= nil and "close" or "pop") end
  if step == nil then return end
  local row, at = string.match(rest, "^:([^:]+):(%d+)$")
  if row ~= nil then
    local inner = root:findByName(row, true)
    if inner ~= nil then inner.values.x = tonumber(at) end
  end
  local master = root:findByName("master")
  if master ~= nil then master.values.x = tonumber(step) end
end
"""

BAR_SCRIPT = """\
-- MagicLumenSynth's top bar (#727): lights the item whose page the master pager shows (its BOX,
-- bar_<item>_box, full; the others dim), and while a menu's page is shown puts that page's own tab
-- in the bar (bar_tab: its colour, its text, MENU_SCRIPT's "go"), kept there after, dim, so going
-- back is one tap. Its tag: a line per page, "<go> <item> <rrggbb> <text>", <go> the master's step, or
-- "<step>:<row>:<its step>" for a page of a tab row inside it (Setup's).
-- On Perform the page button is instead the Source panel's tab of what the picked tab's Bus router
-- has: its box's tag has a line "bus <page>:<t> <Program row> <Preview row> <page>:<t>|- ..." per such tab, a page for
-- each of the Router's inputs ("-": none). It goes by Program, by Preview once that is touched
-- (BUS_SCRIPT), till another tab is picked, Program changes (a Take) or is touched; a tab with no such
-- page hides it. On that page it goes back to Perform. Where the box's tag has a line "pop <page>
-- <top> <foot> <most> <start of a name> ...", a press on Perform opens instead the page itself over Perform's: the
-- same controls in both places. It shows what the page has but its buttons for picking a source (the controls
-- whose names start so), wherever the user put it: the topmost at y <top>, cut at <foot> or, where they stand
-- further apart, their own foot, down to <most>; a source whose controls take more opens the full page.
-- Picking another tab closes it. While one of its
-- own panels is open (its colours, a dropdown's choices), that is what shows. Whatever opens a panel over
-- a page tells the bar ("opened", its name: TIMING_SCRIPT, POPOUT_SCRIPT), and a press in the bar,
-- another tab or another page closes it.
local pages, master, shown = {}, nil, nil
local buses, any, followed, back = {}, false, nil, nil
local tabs, at, line, program, preview, was, told = nil, nil, nil, nil, nil, nil, nil
local pops, popped, home, placed = {}, nil, nil, nil
local mine, picks, kept = {}, {}, {}                    -- the popped page's controls; its source buttons; those of them it showed
local opened = {}                                       -- the panels opened since they were last closed: a panel, or its button
local DIM = %(dim)s

local function parse()
  local box = self:findByName("bar_tab_box")
  pages, buses, any = {}, {}, false
  for l in string.gmatch(box ~= nil and box.tag or "", "[^\\n]+") do
    local words = {}
    for w in string.gmatch(string.match(l, "^bus (.+)$") or "", "%%S+") do words[#words + 1] = w end
    if #words > 3 then buses[words[1]], any = words, true end
    local popping, top, foot, most, starts = string.match(l, "^pop (%%S+) (%%d+) (%%d+) (%%d+)(.*)$")
    if popping ~= nil then pops[popping] = {tonumber(top), tonumber(foot), tonumber(most), starts} end
  end
  for l in string.gmatch(self.tag, "[^\\n]+") do
    local go, item, hex, text = string.match(l, "^(%%S+) (%%S+) (%%x%%x%%x%%x%%x%%x) (.*)$")
    if go ~= nil then
      local c = {}
      for i = 1, 3 do c[i] = tonumber(string.sub(hex, 2 * i - 1, 2 * i), 16) / 255 end
      pages[#pages + 1] = {go, item, c, text}
      if item == "perform" and back == nil then back = go end
    end
  end
end

local function current()
  local step = tostring(math.floor(master.values.x))
  for i = 1, #pages do
    local go = pages[i][1]
    local row = string.match(go, "^" .. step .. ":([^:]+):")
    if go == step then return pages[i] end
    if row ~= nil then
      local inner = root:findByName(row, true)
      if inner ~= nil and go == step .. ":" .. row .. ":" .. math.floor(inner.values.x) then return pages[i] end
    end
  end
  return nil
end

-- the page and the tab of it that step `step` of tab row `row` shows
local function picked(row, step)
  local n = -1                                          -- its tag's first word is "tabs"
  for word in string.gmatch(row.tag, "%%S+") do
    if n == step then return string.match(word, "^([^:]+):(%%d+):(%%d+)") end
    n = n + 1
  end
  return nil
end

-- the page of the source the picked tab's Bus router has on the bus followed, and whether that is Preview
local function source()
  local perform = root:findByName("perform")
  if perform == nil or not perform.visible then return nil, false end
  if tabs == nil then tabs = perform:findByName("tabs") end
  if tabs == nil then return nil, false end
  if tabs.values.x ~= at then
    at, line, program, preview, followed = tabs.values.x, nil, nil, nil, nil
    local page, t = picked(tabs, math.floor(at))
    if page ~= nil then line = buses[string.gsub(page, "_t%%d+$", "") .. ":" .. t] end
    local group = line ~= nil and root:findByName(page, true) or nil
    if group ~= nil then
      program, preview = group:findByName(line[2], true), group:findByName(line[3], true)
      was = program ~= nil and program.values.x or nil
    end
  end
  if line == nil then return nil, false end
  if program ~= nil and program.values.x ~= was then was, followed = program.values.x, nil end
  local by = preview ~= nil and followed == line[3] and (program == nil or preview.values.x ~= program.values.x)     -- the same: Program's
  local row = by and preview or program
  local want = row ~= nil and row.values.x >= 0 and line[math.floor(row.values.x) + 4] or nil
  if want == nil or want == "-" then return nil, false end
  for i = 1, #pages do
    local step = string.match(pages[i][1], "^%%d+$")
    if step ~= nil then
      local page, t, n = picked(master, tonumber(step))
      if page ~= nil and page .. ":" .. t == want then return pages[i], by, page, tonumber(t), tonumber(n) end
    end
  end
  return nil, false
end

local function show(name, on)
  local n = root:findByName(name, true)
  if n ~= nil then n.visible = on end
end

local function dismiss()
  for i = 1, #opened do
    local n = root:findByName(opened[i], true)
    if n ~= nil and string.find(opened[i], "_panel$") ~= nil then
      n.visible = false
    elseif n ~= nil then
      n:notify("close")
    end
  end
  opened = {}
end

-- puts the page popped out where its controls stand under the bar; false: they need more room than there is
local function place()
  local open, from, to = nil, nil, nil
  for i = 1, #picks do
    if picks[i].visible then kept[i], picks[i].visible = true, false end
  end
  for i = 1, #mine do
    local c = mine[i]
    if c.visible then
      local y, h = c.frame.y, c.frame.h
      if string.find(c.name, "_popout%%d+$") ~= nil or string.find(c.name, "_picker_panel$") ~= nil then
        open = c
      elseif h > 1 then
        from, to = math.min(from or y, y), math.max(to or y, y + h)
      end
    end
  end
  local top, foot, most = pops[popped.name][1], pops[popped.name][2], pops[popped.name][3]
  local y = top - (from or 0)
  if open ~= nil then
    local tall = open.frame.y + open.frame.h
    y = string.find(open.name, "_picker_panel$") ~= nil and foot - tall or home[1]      -- as tall as the pages' place: just under the bar
    foot = y + tall
  elseif to ~= nil then
    foot = math.max(foot, y + to)
    if foot > most then return false end
  end
  if placed == y .. " " .. foot then return true end
  placed = y .. " " .. foot
  popped.frame.y, popped.frame.h = y, foot - y
  local back = root:findByName("pop_back", true)
  if back ~= nil then
    back.frame.h = foot - back.frame.y
    for i = 1, #back.children do back.children[i].frame.h = foot - back.frame.y end
  end
  return true
end

local function shut(hide)
  if popped == nil then return end
  popped.frame.y, popped.frame.h = home[1], home[2]
  for i = 1, #picks do
    if kept[i] then picks[i].visible = true end
  end
  if hide then popped.visible = false end
  popped, home, placed, told = nil, nil, nil, nil
  mine, picks, kept = {}, {}, {}
  show("pop_back", false)
  show("bar_pop_back", false)
end

-- opens tab t (of n) of page `name`, or points the page open at it, as its tab does (TAB_SCRIPT); false: no room
local function pop(page, name, t, n)
  local group = root:findByName(name, true)
  if group == nil then return true end
  if popped ~= group then
    shut(true)
    popped, home = group, {group.frame.y, group.frame.h}
    for i = 1, #group.children do
      local c, is = group.children[i], false
      for start in string.gmatch(pops[name][4], "%%S+") do is = is or string.sub(c.name, 1, #start) == start end
      if is then picks[#picks + 1] = c else mine[#mine + 1] = c end
    end
  end
  local c, parts, ids = page[3], {}, {}
  for i = 1, #group.children do group.children[i]:notify("target", {t, n, c[1], c[2], c[3]}) end
  if not place() then
    shut(true)
    return false
  end
  for part in string.gmatch(group.tag or "", "[^|]+") do parts[#parts + 1] = part end
  for id in string.gmatch(parts[math.min(t, #parts)] or "", "[%%w_]+") do ids[#ids + 1] = id end
  sendOSC("/lumensynth/sync", (table.unpack or unpack)(ids))
  show("pop_back", true)
  show("bar_pop_back", true)
  group.visible = true
  return true
end

function init()
  parse()
end

function onReceiveNotify(key, value)
  if key == "bus" then followed = value end
  if key == "opened" then opened[#opened + 1] = value end
  if key == "close" or key == "pop" then dismiss() end
  if key == "close" or key == "pop" and popped ~= nil then
    shut(true)
  elseif key == "pop" and master ~= nil then
    local page, _, name, t, n = source()
    if page ~= nil and pops[name] ~= nil then
      if not pop(page, name, t, n) then master.values.x = tonumber(page[1]) end
      told = nil
    end
  end
end

local function follow(box, button, label)
  local on = at
  local page, by, name, t, n = source()
  if at ~= on then                                      -- another tab picked: that tab's own page
    dismiss()
    if popped ~= nil then shut(true) end
  end
  if popped ~= nil and not place() then shut(true) end
  local now = page ~= nil and page[1] .. (by and " preview" or "") or ""
  if now == told then return end
  local first = told == nil
  told = now
  if popped ~= nil and page == nil then
    shut(true)
    told = now
  elseif popped ~= nil and not first then
    pop(page, name, t, n)
    told = now
  end
  if page ~= nil then
    box.color = Color(page[3][1], page[3][2], page[3][3], popped ~= nil and 1 or DIM)
    label.values.text = page[4] .. (by and " (Preview)" or "")
    button.tag = pops[name] ~= nil and "pop" or "go:" .. page[1]
  end
  box.visible, button.visible, label.visible = page ~= nil, page ~= nil, page ~= nil
end

function update()
  if master == nil then master = root:findByName("master") end
  if master == nil then return end
  local page = current()
  if page == nil then return end
  if page == shown then
    if any and page[2] == "perform" then
      local box, button, label = self:findByName("bar_tab_box"), self:findByName("bar_tab"), self:findByName("bar_tab_label")
      if box ~= nil and button ~= nil and label ~= nil then follow(box, button, label) end
    end
    return
  end
  dismiss()
  shut(false)                                           -- the pager has shown and hidden the pages itself
  shown, told = page, nil
  local kids = self.children
  for i = 1, #kids do
    local name = kids[i].name
    local item = string.match(name, "^bar_(.+)_box$")
    if item ~= nil and item ~= "tab" then
      local c = kids[i].color
      if item == page[2] then kids[i].color = Color(c.r, c.g, c.b, 1) else kids[i].color = Color(c.r, c.g, c.b, DIM) end
    end
  end
  local box, button, label = self:findByName("bar_tab_box"), self:findByName("bar_tab"), self:findByName("bar_tab_label")
  if box == nil or button == nil or label == nil then return end
  if page[2] == "perform" then                          -- kept, dim, as an unpicked tab
    back = page[1]
    if any then
      follow(box, button, label)
      return
    end
    local c = box.color
    box.color = Color(c.r, c.g, c.b, DIM)
    return
  end
  box.color = Color(page[3][1], page[3][2], page[3][3], 1)
  label.values.text = page[4]
  button.tag = "go:" .. (any and back or page[1])
  box.visible, button.visible, label.visible = true, true, true
end
""" % {"dim": TAB_OFF}

SHADE = (0.0, 0.0, 0.0, 0.55)           # a bypassed card's shade over its controls (#727)
HATCH = (1.0, 1.0, 1.0, 0.22)           # a bypassed card's hatch: faint white slashes (#736)
HATCH_SIZE, HATCH_PITCH, HATCH_LINE = 16, 9, 17     # its text size, and about how wide a "/ " and how tall a row
HATCH_CLEAR = 2                         # and how far it stays from a line of text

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
-- (<take>/pending 1), the button blinks white (apart from every tab colour); at 0 it is its own colour again.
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
    if math.floor(getMillis() / 300) % 2 == 0 then self.color = Color(1, 1, 1) else self.color = base end
  end
end

function retargeted()
  armed = false
  base = self.color
end

"""

LABEL_SCRIPT = """\
-- A label that follows MagicLumenSynth's names (MagicLumenSynth#526). Its tag has a line per tab
-- its page plays (one, on a page of its own), empty for a tab without it; a line is split by tabs:
-- the text before the names, then for each name its feedback address, the name at export, the
-- words the export cut from its front, and the text it showed then (an XY pad has two names, " / "
-- between them). The host's feedback on an address (<parameter>/label <text>) is the name now:
-- unchanged, the label shows what it did at export; renamed, the new name without those words.
-- The tab row notifies "target" {t, n, r, g, b}: the label shows tab t's names.
local lines, active, names, exported = nil, 1, {}, nil

local function split(s, sep)
  local out, i = {}, 1
  while true do
    local j = string.find(s, sep, i, true)
    if j == nil then
      out[#out + 1] = string.sub(s, i)
      return out
    end
    out[#out + 1] = string.sub(s, i, j - 1)
    i = j + 1
  end
end

local function parse()
  lines = {}
  for n, line in ipairs(split(self.tag, "\\n")) do lines[n] = split(line, "\\t") end
end

local function shorten(text, cut)
  local n = string.len(cut)
  if n > 0 and string.len(text) > n and string.lower(string.sub(text, 1, n)) == string.lower(cut) then
    text = string.sub(text, n + 1)
    return string.upper(string.sub(text, 1, 1)) .. string.sub(text, 2)
  end
  return text
end

local function show()
  if lines == nil then parse() end
  local f = lines[active]
  if f == nil or #f < 5 then                  -- a tab without these names: the text it had at export
    if exported ~= nil then self.values.text = exported end
    return
  end
  local parts = {}
  for i = 2, #f - 3, 4 do
    local now = names[string.lower(f[i])]
    if now == nil or now == f[i + 1] then
      parts[#parts + 1] = f[i + 3]
    else
      parts[#parts + 1] = shorten(now, f[i + 2])
    end
  end
  self.values.text = f[1] .. table.concat(parts, " / ")
end

function init()
  parse()
  exported = self.values.text
end

function onReceiveNotify(key, value)
  if key ~= "target" then return end
  active = value[1]
  show()
end

function onReceiveOSC(message)
  local arg = message[2][1]
  if arg ~= nil then
    names[string.lower(message[1])] = tostring(arg.value)
    show()
  end
  return true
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


def osc(address, condition, args="", receive=False, send=True, enabled=True, var="x"):
    return (f"<osc><enabled>{int(enabled)}</enabled><send>{int(send)}</send>"
            f"<receive>{int(receive)}</receive><feedback>0</feedback><connections>00001</connections>"
            f"<triggers><trigger><var>{cdata(var)}</var><condition>{condition}</condition></trigger></triggers>"
            f"<path>{partial('CONSTANT', 'STRING', address)}</path><arguments>{args}</arguments></osc>")


def ident(name):
    """The id of the node `name`: the same each time the layout is made."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "magiclumensynth-touchosc/" + name))


def node(type_, name, frame, props=(), values="", messages="", children=()):
    give_way()                          # to a frame, as a layout is made beside them (background.py)
    body = prop("name", "s", name) + prop("frame", "r", frame) + "".join(props)
    kids = f"<children>{''.join(children)}</children>" if children else ""
    return (f"<node ID='{ident(name)}' type='{type_}'><properties>{body}</properties><values>{values}</values>"
            f"<messages>{messages}</messages>{kids}</node>")


def label(name, text, frame, size=18, visible=True, follow=None):
    """A label: TouchOSC shows its "text" value (the property alone shows "Label"). `follow`: (tag,
    addresses) of a label that follows the host's names (LABEL_SCRIPT, followed)."""
    props, messages = [], ""
    if follow is not None:
        props = [prop("tag", "s", follow[0]), prop("script", "s", LABEL_SCRIPT)]
        messages = "".join(osc(a, "ANY", receive=True, send=False) for a in follow[1])
    return node("LABEL", name, frame, [prop("outline", "b", False), prop("textSize", "i", size), prop("visible", "b", visible),
                                       prop("interactive", "b", False), prop("background", "b", False),
                                       prop("color", "c", COLOURS["text"])] + props,
                values=value("text", text), messages=messages)


def followed(names, shown):
    """The `follow` of a label showing names that feedback sends (LABEL_SCRIPT, #526): `names`, one
    entry per name the label shows (an XY pad's two), each a list over the tabs its page plays of
    (feedback address, the name now, the text before it) or None; `shown`, the text the label
    shows for each name. None when no tab has every name."""
    lines, addresses = [], []
    for t in range(len(names[0])):
        got = [n[t] for n in names]
        if any(g is None for g in got):
            lines.append("")
            continue
        before = got[0][2]
        fields = [before]
        for k, ((address, raw, _), text) in enumerate(zip(got, shown)):
            if k == 0 and before:
                if text.startswith(before):
                    text = text[len(before):]
                else:                                   # shown without it: so it stays
                    fields[0] = ""
            cut = raw[:len(raw) - len(text)] if len(raw) > len(text) and raw.lower().endswith(text.lower()) else ""
            fields += [address, raw, cut, text]
            addresses.append(address)
        lines.append("\t".join(fields))
    if not addresses:
        return None
    return "\n".join(lines), list(dict.fromkeys(addresses))


def button(name, text, address, frame, colour, pending=None, lit=False):
    """A momentary button that sends `address` (no arguments) when pressed. `pending`: a Take's
    /pending address, whose feedback makes it blink white while the Take waits (ARMED_SCRIPT).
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
    return node("LABEL", name, frame, [prop("outline", "b", False), prop("textSize", "i", size), prop("interactive", "b", False),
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
        messages += osc(count, "ANY", receive=True, send=False) + osc(count + LABELS, "ANY", receive=True, send=False)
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
-- does nothing. The host's feedback on the address lights it while the output shows its input;
-- its feedback on the Matrix's /inputs/labels (MagicLumenSynth#526) names it (<button>_label).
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
  local path = string.lower(message[1])
  if path == string.lower(string.match(address, "^(.*)/[^/]*$") .. "/inputs/labels") then
    local arg = message[2][input]
    local label = self.parent:findByName(self.name .. "_label")
    if arg ~= nil and label ~= nil then label.values.text = tostring(arg.value) end
    return true
  end
  if path ~= string.lower(address) then return false end
  local arg = message[2][1]
  if arg ~= nil and tonumber(arg.value) == input then
    self.color = Color(1, 1, 1)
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
                messages=osc(address, "ANY", receive=True, send=False)       # receive only: the script sends
                + osc(address.rsplit("/", 1)[0] + "/inputs" + LABELS, "ANY", receive=True, send=False))]
    if hold:
        side = max(8, min(w, h) - 8)
        out.append(node("RADIAL", name + "_ring", (x + (w - side) // 2, y + (h - side) // 2, side, side),
                        [prop("color", "c", (1.0, 1.0, 1.0)), prop("interactive", "b", False),
                         prop("background", "b", False), prop("grid", "b", False), prop("visible", "b", True)],
                        values=value("x", 0)))
    out.append(label(name + "_label", text, frame, 18))
    if hold:
        out.append(label(name + "_loop", LOOP_MARK, (x + w - 18, y + 2, 16, 16), 14))
    return out


def feedback_button(name, text, address, n, frame, colour):
    """A Feedback crosspoint's button: crosspoint_button with its hold."""
    return crosspoint_button(name, text, address, n, frame, colour, hold=True)


def crosspoint_buttons(name, address, inputs, loops, frame, colour, texts=None):
    """A Matrix crosspoint's row of buttons, one per input number in `inputs`, left to right: those
    in `loops` (its Feedback crosspoints) take a hold (crosspoint_button). `texts`: {input number:
    its button's text}, else the number."""
    x, y, w, h = frame
    step = w / max(1, len(inputs))
    out = []
    for i, n in enumerate(inputs):
        out += crosspoint_button(f"{name}_{n}", (texts or {}).get(n, str(n)), address, n,
                                 (round(x + i * step), y, round(step) - 2, h), colour, hold=n in loops)
    return out


# --- A Matrix's Salvo buttons (MagicLumenSynth#632)
#
# A Salvo (matrix.py) recalls a set of crosspoints at once: on a destination Matrix the panic
# buttons. A button per Salvo, in the patch's order, loads it (/lumensynth/<matrix>/salvo/load
# <name>) and lights white while the host's feedback names it the Salvo loaded last
# (/lumensynth/<matrix>/salvo/loaded <name>). A Safe Salvo (its name starts with the word Safe:
# "Safe: Logo") is set apart so it can't be hit by accident: at the far end of the row, a gap
# before it, red, and it loads only when held for HOLD_SECONDS, a ring filling as a Feedback
# crosspoint's does; a tap sends nothing.
SAFE_COLOUR = (0.80, 0.12, 0.12)
SALVO_MAX = 180                         # a Salvo button's widest
SALVO_SCRIPT = """\
-- A Salvo's button for MagicLumenSynth (#632). The tag is "<load address> <loaded address> <hold>"
-- then a line with the Salvo's name. With hold 0 a press sends "<load address> <name>"; a Safe
-- Salvo's has a hold in seconds: held that long, its ring (<button>_ring) fills and then it
-- sends; let go sooner and it sends nothing. The host's feedback on <loaded address> (the
-- Salvo loaded last) lights it white while it names this one.
local load, loaded, hold, name = nil, nil, 0, nil
local base, ring = nil, nil
local pressed, sent = nil, false

local function parse()
  local first, rest = string.match(self.tag, "^([^\\n]*)\\n(.*)$")
  local words = {}
  for w in string.gmatch(first or "", "%S+") do words[#words + 1] = w end
  load, loaded, hold, name = words[1], words[2], tonumber(words[3]) or 0, rest or ""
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
  if load == nil then parse() end
  if self.values.x > 0 then
    if hold <= 0 then
      sendOSC(load, name)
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
    sendOSC(load, name)
  else
    fill(t)
  end
end

function onReceiveOSC(message)
  if load == nil then parse() end
  if string.lower(message[1]) ~= string.lower(loaded) then return false end
  local arg = message[2][1]
  if arg ~= nil and tostring(arg.value) == name then
    self.color = Color(1, 1, 1)
  else
    self.color = base
  end
  return true
end
"""


def salvo_button(name, text, matrix_id, salvo, frame, colour, hold=False, addresses=None):
    """A button that loads Matrix `matrix_id`'s Salvo `salvo` (SALVO_SCRIPT), lit while the host
    says it was loaded last; with `hold` only when held for HOLD_SECONDS, a ring over it filling.
    `addresses`: (load, loaded) in place of the Salvo's, for a Filter set's (#640).
    Its nodes: the button, with `hold` its ring (`name`_ring), and its label."""
    x, y, w, h = frame
    load, loaded = addresses or (SALVO_ADDRESS.format(instance=matrix_id, action="load"),
                                 SALVO_LOADED.format(instance=matrix_id))
    tag = f"{load} {loaded} {HOLD_SECONDS if hold else 0}\n{salvo}"
    out = [node("BUTTON", name, frame, [prop("color", "c", colour), prop("buttonType", "i", 0),
                                        prop("tag", "s", tag), prop("script", "s", SALVO_SCRIPT)],
                values=value("x", 0) + value("touch", "false"),
                messages=osc(loaded, "ANY", receive=True, send=False))]      # receive only: the script sends
    if hold:                                        # at its right end, clear of its text: as a 44 px crosspoint's
        side = max(8, min(BUTTON, h) - 8)
        out.append(node("RADIAL", name + "_ring", (x + w - side - 4, y + (h - side) // 2, side, side),
                        [prop("color", "c", (1.0, 1.0, 1.0)), prop("interactive", "b", False),
                         prop("background", "b", False), prop("grid", "b", False)], values=value("x", 0)))
        w -= side + 4                               # its text beside the ring
    out.append(label(name + "_label", text, (x, y, w, h), big_text_size(text, w)))
    return out


def big_text_size(text, width):
    """A big button's text size: 18 where `text` fits `width`, else 14, else 11."""
    return 18 if width >= 9 * len(text) + 12 else 14 if width >= 7 * len(text) + 8 else 11


def salvo_frames(names, frame, columns=None):
    """Where each Salvo's button goes in `frame` (x, y, w, h), {name: (x, y, w, h)}: the Salvos in
    order from the left, the Safe ones (is_safe) from the right end, SAFE_GAP or more between,
    each as wide as the room shares out, up to SALVO_MAX, and BUTTON at the least. More than one
    line holds at that: as many lines as they need in the frame's height, BUTTON wide cells filled
    from the top left, the Safe ones from the bottom right, two cells (SAFE_GAP or more) free
    between. `columns`: [(x, w)] of a grid over them (the Source panel's): where they fit with a
    column free between the two kinds, one a column, so they line up with it."""
    x, y, w, h = frame
    plain = [n for n in names if not is_safe(n)]
    safe = [n for n in names if is_safe(n)]
    if columns and len(plain) + len(safe) + bool(plain and safe) <= len(columns):
        out = {n: (cx, y, cw, h) for n, (cx, cw) in zip(plain, columns)}
        out.update({n: (cx, y, cw, h) for n, (cx, cw) in zip(safe, columns[len(columns) - len(safe):])})
        return out
    gap = SAFE_GAP if plain and safe else 0
    if len(names) * (BUTTON + GAP) + gap > w + GAP:     # more than a line holds: lines of cells
        per = max(1, int((w + GAP) // (BUTTON + GAP)))
        free = 2 if plain and safe else 0
        lines = -(-(len(names) + free) // per)
        cw, ch = (w + GAP) / per, (h + GAP) / lines
        cells = [(round(x + (k % per) * cw), round(y + (k // per) * ch), round(cw) - GAP, round(ch) - GAP)
                 for k in range(per * lines)]
        out = dict(zip(plain, cells))
        out.update(zip(safe, cells[len(cells) - len(safe):]))
        return out
    step = max(BUTTON + GAP, min(SALVO_MAX + GAP, (w - gap + GAP) / max(1, len(names))))
    out = {n: (round(x + k * step), y, round(step) - GAP, h) for k, n in enumerate(plain)}
    right = x + w + GAP
    out.update({n: (round(right - (len(safe) - k) * step), y, round(step) - GAP, h) for k, n in enumerate(safe)})
    return out


def salvo_buttons(name, inst, frame, colour, columns=None):
    """Matrix `inst`'s Salvo buttons (salvo_button) laid out in `frame` (salvo_frames, `columns`
    its): the Safe ones in SAFE_COLOUR and held. Named <name>_salvo1, <name>_salvo2, ... in the
    patch's order."""
    names = list(matrix.salvos(inst))
    frames = salvo_frames(names, frame, columns)
    out = []
    for k, s in enumerate(names, 1):
        safe = is_safe(s)
        out += salvo_button(f"{name}_salvo{k}", s, inst.id, s, frames[s], SAFE_COLOUR if safe else colour, hold=safe)
    return out


# --- The Source panel (MagicLumenSynth#548)
#
# As the rig's Nest One and Nest Two pages (NestDrop's 5x5 queue over its deck's faders), for each
# output of a Matrix that feeds the sides' source pickers: one page the master row's slot tabs share
# (Cam 1, Cam 2, ..., Deck 1, ...; as the sides' shared pages, its controls follow the tab picked,
# notify "target" {t, n, r, g, b}). On it the output's crosspoint as a 5x5 grid of the Matrix's inputs 1-25
# (its Sources), named by their labels, then a row of the inputs after them (its Re-entries: those
# wired, and the next ones up to the grid's width), every place live (#651: one wired later names
# itself and routes, by the Matrix's /inputs/labels feedback, with no export; #660: where it feeds back it
# takes its hold, ring and loop mark from each crosspoint's /loops feedback, every place having them), and
# under them faders for what the output routes: each fader one block of OSC messages per Matrix
# input (that input's k-th parameter marked for performance, performance_marks.py), the block of
# the input the output shows enabled (its crosspoint's feedback), so the faders follow the routing.
# Positions are the rig's, scaled to the iPad (800 x 570 → 1024 x 730), the grid's rows 34 high on
# a 50 pitch (the rig's 40 on 60) so the Re-entries' row fits over the faders where the rig has them.
# An input that plays a PTZ camera has a panel of its own there instead (nest_camera): the camera's
# controls laid out as on its Group's Setup page, and its presets as buttons beside them.
# With Salvos (#632), a row of them under the Re-entries (nest_salvo_row), the faders shortened under it.
NEST_SCALE = 1.28
NEST_GRID = 5                           # 5 x 5: the rig's 25 queue buttons
NEST_FADERS = 14                        # the rig's faders under them
NEST_BUTTON = (20, 25, 120, 34, 160, 50)            # the rig's: x, y, w, h, column and row pitch
NEST_FADER = (20, 335, 18, 200, 57)                 # the rig's: x, y, w, h, pitch
NEST_NAME_Y, NEST_NAME_H = 540, 25                  # a fader's name under it, the rig's
NEST_PAGE_W = 800                                   # the rig's page width, which NEST_SCALE fits to the iPad
NEST_PITCH_MIN = 43                                 # the rig's layer pages' fader pitch: the closest the faders go
NEST_PAD_GAP = 5                                    # between XY pads (rig units)
NEST_POPOUT_W = 62                                  # the popout's button, at the faders' right (rig units)
NEST_EMPTY = (0.22, 0.22, 0.24)
NEST_SALVO_COLOUR = (0.45, 0.45, 0.5)               # its Salvos': the whole Matrix's, no slot tab's (Setup's grey)
NEST_FILTER_COLOUR = (0.25, 0.42, 0.3)              # its Filter sets' (#640), the page's Filter mode's green
FILTER_KEY = "\x00filter set:"                       # salvo_frames' key of a Filter set, apart from any Salvo's
NEST_BUTTON_SCRIPT = """\
-- A Nest page's button for MagicLumenSynth (#548): CROSSPOINT_SCRIPT's, on the page the master
-- row's slot tabs share. The tag is "<address>|<address>... <input>|<input>... <hold>|<hold>...
-- [<r>,<g>,<b>]", a crosspoint address, input and hold per tab (an input or hold given once: every
-- tab's), then the colour it takes when wired: the master row notifies "target" {t, n, r, g, b} and
-- the button routes tab t's input through tab t's crosspoint, lit while that output shows it, else
-- in tab t's colour. Where routing it feeds
-- back (hold above 0, seconds) it must be held that long, its ring (<button>_ring) filling, and then
-- sends the confirmed form; a tap does nothing; its ring and its mark (<button>_loop) show there only.
-- Its holds follow the wires (#660): each tab's crosspoint's /loops feedback lists the inputs that
-- feed back through it, and this place takes a hold of HOLD where its input is among them; until
-- that feedback comes, the tag's holds, as the export made them. Every place has its ring and mark.
-- Every place is live (#651): the Matrix's /inputs/labels feedback (an unwired input's label is its
-- number) names its input (<button>_label) and wakes it while something is wired there; with
-- nothing wired it is dim (EMPTY), untouchable, unnamed, and routes nothing. Until that feedback
-- comes, wired is as the export made it (an empty place is exported untouchable). A tab's input
-- 0 puts no input in this place on that tab: it looks and acts empty.
-- What a tab offers is the Matrix's to say (its Filter's work, #640, #941): each tab's crosspoint's
-- /offered feedback lists its inputs in order. A fifth tag word "<k>:<n>,<n>..." makes this grid
-- place k, which shows the k-th of them but for the Re-entries' row's, the numbers given;
-- "row:<n>" makes it input n's own place, empty on a tab that doesn't offer it. Until that feedback
-- comes, the tag's inputs, as the export placed them, named by the
-- tag's lines after the first ("<input>=<label>", one per input a tab shows here).
-- Its messages: one receive-only per tab's address, tab t's enabled, then any after (the labels',
-- each tab's /loops, each tab's /offered).
local addresses, inputs, holds, input = {}, {}, {}, nil
local loops, looping = {}, {}           -- tab -> {[input] = true} as /loops fed it; /loops path -> tab
local offers, offering = {}, {}         -- tab -> its inputs in order, as /offered fed them; /offered path -> tab
local place, own, row = nil, nil, {}    -- grid place k, or the row's input; the row's inputs
local given_names = {}                  -- each tab's input's label as exported (the tag's lines), till feedback names them
local active = 1
local base, ring, mark = nil, nil, nil
local pressed, sent = nil, false
local labels, names, exported, routed = nil, nil, true, nil
local EMPTY = Color(EMPTY_RGB)
local HOLD = HOLD_S

local function split(word)
  local out = {}
  for w in string.gmatch(word or "", "[^|]+") do out[#out + 1] = w end
  return out
end

local function current()                -- the input this place offers on the active tab
  local given = tonumber(inputs[active] or inputs[1])
  local offered = offers[active]
  if offered == nil or (place == nil and own == nil) then return given end     -- none heard yet: as exported
  local count = 0
  for _, n in ipairs(offered) do
    if place == nil then
      if n == own then return n end
    elseif not row[n] then
      count = count + 1
      if count == place then return n end
    end
  end
  return 0
end

local function parse()
  local words = {}
  local first, rest = string.match(self.tag, "^([^\\n]*)\\n?(.*)$")
  for w in string.gmatch(first or "", "%S+") do words[#words + 1] = w end
  addresses, inputs, holds = split(words[1]), split(words[2]), split(words[3])
  given_names = {}                      -- the tag's lines after the first: "<input>=<label>", as exported
  for n, text in string.gmatch(rest or "", "(%d+)=([^\\n]*)") do given_names[tonumber(n)] = text end
  local r, g, b = string.match(words[4] or "", "^([^,]+),([^,]+),([^,]+)$")
  if r ~= nil then base = Color(tonumber(r), tonumber(g), tonumber(b)) end
  if addresses[1] ~= nil then labels = string.lower(string.match(addresses[1], "^(.*)/[^/]*$") .. "/inputs/labels") end
  looping, offering = {}, {}
  for t, a in ipairs(addresses) do
    looping[string.lower(a .. "/loops")] = t
    offering[string.lower(a .. "/offered")] = t
  end
  place, own, row = nil, tonumber(string.match(words[5] or "", "^row:(%d+)$")), {}
  local k, list = string.match(words[5] or "", "^(%d+):([%d,]*)$")
  if k ~= nil then
    place = tonumber(k)
    for w in string.gmatch(list, "%d+") do row[tonumber(w)] = true end
  end
  input = current()
end

local function wired()
  if input == nil or input < 1 then return false end      -- none on this tab
  if names == nil then
    if next(given_names) == nil then return exported end
    return given_names[input] ~= nil    -- wired at export, on this tab
  end
  local text = names[input]
  return text ~= nil and text ~= tostring(input)
end

local function hold()
  if not wired() then return 0 end
  local fed = loops[active]
  if fed ~= nil then return fed[input] and HOLD or 0 end
  return tonumber(holds[active] or holds[1]) or 0
end

local function fill(v)
  if ring ~= nil then ring.values.x = v end
end

local function marked()
  local on = hold() > 0
  if ring ~= nil then ring.visible = on end
  if mark ~= nil then mark.visible = on end
end

local function show()                   -- as the place is now: woken or dim, lit, named
  local on = wired()
  self.interactive = on
  if not on then
    pressed = nil
    fill(0)
    self.color = EMPTY
  elseif routed == input then
    self.color = Color(1, 1, 1)
  else
    self.color = base
  end
  local label = self.parent:findByName(self.name .. "_label")
  local known = names or given_names
  if label ~= nil and next(known) ~= nil then label.values.text = on and known[input] or "" end
  marked()
end

function init()
  exported = self.interactive ~= false
  base = self.color
  parse()
  ring = self.parent:findByName(self.name .. "_ring")
  mark = self.parent:findByName(self.name .. "_loop")
  fill(0)
  marked()
end

function onReceiveNotify(key, value)
  if key ~= "target" then return end
  if input == nil then parse() end
  active = value[1]
  input = current()
  local msgs = self.messages.OSC
  for i = 1, math.min(#addresses, #msgs) do msgs[i].enabled = i == active end
  pressed, routed = nil, nil
  fill(0)
  if value[3] ~= nil then base = Color(value[3], value[4], value[5]) end
  show()
end

function onValueChanged(key)
  if key ~= "x" then return end
  if input == nil then parse() end
  if not wired() then return end
  if self.values.x > 0 then
    if hold() <= 0 then
      sendOSC(addresses[active], input)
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
  local t = (getMillis() - pressed) / (hold() * 1000)
  if t >= 1 then
    sent = true
    fill(1)
    sendOSC(addresses[active], input, "CONFIRM")
  else
    fill(t)
  end
end

function onReceiveOSC(message)
  if input == nil then parse() end
  local path = string.lower(message[1])
  if path == labels then
    names = {}
    for i, arg in ipairs(message[2]) do names[i] = tostring(arg.value) end
    input = current()
    show()
    return true
  end
  local f = offering[path]
  if f ~= nil then                      -- what tab f offers: placed again
    local offered = {}
    for _, arg in ipairs(message[2]) do
      local n = tonumber(arg.value)
      if n ~= nil then offered[#offered + 1] = math.floor(n + 0.5) end
    end
    offers[f] = offered
    if f == active then
      input = current()
      show()
    end
    return true
  end
  local t = looping[path]
  if t ~= nil then                      -- tab t's Feedback inputs: holds as the wires are now
    local fed = {}
    for _, arg in ipairs(message[2]) do
      local n = tonumber(arg.value)
      if n ~= nil then fed[math.floor(n + 0.5)] = true end
    end
    loops[t] = fed
    if t == active then show() end
    return true
  end
  local address = addresses[active]
  if address == nil or path ~= string.lower(address) then return false end
  local arg = message[2][1]
  routed = arg ~= nil and math.floor(tonumber(arg.value) + 0.5) or nil
  show()
  return true
end
""".replace("CONFIRM", matrix.CONFIRM).replace("EMPTY_RGB", ", ".join(str(c) for c in NEST_EMPTY)).replace(
    "HOLD_S", str(HOLD_SECONDS))
NEST_FADER_SCRIPT = """\
-- A Nest page's fader for MagicLumenSynth (#548): it plays what the output of the tab picked
-- routes. The tag's first line is the crosspoint address of each tab, "<address>|<address>...",
-- then a line "<input>=<name>" for each Matrix input with a parameter in this fader's place. Its
-- messages: one block per such input, in that order (the parameter, sent and followed; an XY pad's
-- block its X and its Y), then one receive-only per tab's crosspoint. The crosspoint's feedback (which input the output shows)
-- enables that input's block, names the fader (<fader>_name) after its parameter, and hides it
-- for an input with none here; the master row's "target" {t, n, r, g, b} switches to tab t's
-- output, in its colour. A line "at <input>=<x> <y> <w> <h>" (an XY pad's, frame_line) moves it
-- there for that input, its name under it (just after that input's own last fader). A tag
-- whose first word is "sync" asks the host for every value after a switch, so the faders show
-- where the newly routed parameters are (one fader per page asks).
local crosspoints, inputs, names, routed, frames = {}, {}, {}, {}, {}
local active, asks = 1, false

local function parse()
  crosspoints, inputs, names, frames = {}, {}, {}, {}
  local first = true
  for line in string.gmatch(self.tag, "[^\\n]+") do
    if first then
      first = false
      local words = {}
      for w in string.gmatch(line, "%S+") do words[#words + 1] = w end
      if words[1] == "sync" then asks = true; table.remove(words, 1) end
      for i, w in ipairs(words) do
        local t, n = string.match(w, "^(.-)=(%d+)$")
        if t ~= nil then w = t; routed[i] = tonumber(n) end
        crosspoints[i] = w
      end
    else
      local n, name = string.match(line, "^(%d+)=(.*)$")
      if n ~= nil then inputs[#inputs + 1] = tonumber(n); names[tonumber(n)] = name end
      local at, x, y, w, h = string.match(line, "^at (%d+)=(%S+) (%S+) (%S+) (%S+)$")
      if at ~= nil then frames[tonumber(at)] = {tonumber(x), tonumber(y), tonumber(w), tonumber(h)} end
    end
  end
end

local function name_size(length)                  -- nest_name_size
  if length <= 6 then return 15 elseif length <= 9 then return 12 elseif length <= 12 then return 10 else return 9 end
end

local function show(n)
  local msgs = self.messages.OSC
  local per = math.floor((#msgs - #crosspoints) / math.max(1, #inputs))
  local at = nil
  for i = 1, #inputs do
    for j = 1, per do msgs[(i - 1) * per + j].enabled = inputs[i] == n end
    if inputs[i] == n then at = i end
  end
  self.visible = at ~= nil
  local f = frames[n]
  if f ~= nil then
    self.frame.x, self.frame.y, self.frame.w, self.frame.h = f[1], f[2], f[3], f[4]
  end
  local l = self.parent:findByName(self.name .. "_name")
  if l ~= nil then
    l.visible = at ~= nil
    if f ~= nil then l.frame.x, l.frame.w = f[1], f[3] end
    if at ~= nil then
      l.values.text = names[n]
      local _, letters = string.gsub(names[n], "[^\\128-\\191]", "")    -- characters, not UTF-8 bytes
      l.textSize = name_size(letters)
    end
  end
end

function init()
  parse()
end

function onReceiveNotify(key, value)
  if key ~= "target" then return end
  if #crosspoints == 0 then parse() end
  active = value[1]
  if value[3] ~= nil then self.color = Color(value[3], value[4], value[5]) end
  show(routed[active])
end

function onReceiveOSC(message)
  if #crosspoints == 0 then parse() end
  local path = string.lower(message[1])
  for t, address in ipairs(crosspoints) do
    if path == string.lower(address) then
      local arg = message[2][1]
      if arg ~= nil then
        local n = math.floor(tonumber(arg.value) + 0.5)
        local was = routed[t]
        routed[t] = n
        if t == active and n ~= was then
          show(n)
          if asks then sendOSC("/lumensynth/sync") end
        end
      end
      return true
    end
  end
  return false
end
"""


NEST_PRESETS = 8                        # a PTZ camera's preset buttons on the Source panel (#668): presets 1-8
NEST_PRESET_ROWS = 4                    # in rows of this many columns' worth, down the faders' height
NEST_PRESET_COLUMNS = 2
NEST_CAMERA_LEAVES = ("preset", "recall", "store")      # a camera's Controls its preset buttons stand for
NEST_PRESET_W = 35                      # a preset button's width (rig units: 45 px, a touch target)
PRESET_SCRIPT = """\
-- A Nest page's PTZ preset button for MagicLumenSynth (#668), beside the camera's controls:
-- a tap recalls its preset on the camera the tab picked plays; held HOLD seconds, its ring
-- (<button>_ring) fills and it stores where that camera is as its preset. The tag's first line is
-- NEST_FADER_SCRIPT's (each tab's crosspoint address and the input it routes, "<address>=<n>"),
-- then a line "<input>=<camera>" (its instance's address, /lumensynth/<id>) for each Matrix
-- input that plays a PTZ camera, a line "at <input>=<x> <y> <w> <h>" for each (its frame for that
-- input, frame_line), then "preset <k>". It shows only while the output of the tab
-- picked routes one of those inputs; the master row's "target" {t, n, r, g, b} switches tabs, in
-- tab t's colour. Its messages: one receive-only per tab's crosspoint.
local HOLD = %(hold)s
local crosspoints, cameras, routed, frames = {}, {}, {}, {}
local active, preset, camera = 1, 1, nil
local pressed, sent = nil, false

local function parse()
  crosspoints, cameras, frames = {}, {}, {}
  local first = true
  for line in string.gmatch(self.tag, "[^\\n]+") do
    if first then
      first = false
      for w in string.gmatch(line, "%%S+") do
        local a, n = string.match(w, "^(.-)=(%%d+)$")
        if a ~= nil then
          crosspoints[#crosspoints + 1] = a
          routed[#crosspoints] = tonumber(n)
        end
      end
    else
      local n, address = string.match(line, "^(%%d+)=(%%S+)$")
      if n ~= nil then cameras[tonumber(n)] = address end
      local at, x, y, w, h = string.match(line, "^at (%%d+)=(%%S+) (%%S+) (%%S+) (%%S+)$")
      if at ~= nil then frames[tonumber(at)] = {tonumber(x), tonumber(y), tonumber(w), tonumber(h)} end
      local k = string.match(line, "^preset (%%d+)$")
      if k ~= nil then preset = tonumber(k) end
    end
  end
end

local function part(suffix)
  return self.parent:findByName(self.name .. suffix)
end

local function fill(v)
  local ring = part("_ring")
  if ring ~= nil then ring.values.x = v end
end

local function place(c, x, y, w, h)
  c.frame.x, c.frame.y, c.frame.w, c.frame.h = x, y, w, h
end

local function show()
  camera = cameras[routed[active] or -1]
  self.visible = camera ~= nil
  local f = frames[routed[active] or -1]
  if f ~= nil then place(self, f[1], f[2], f[3], f[4]) end
  for _, suffix in ipairs({"_ring", "_label"}) do
    local p = part(suffix)
    if p ~= nil then
      p.visible = camera ~= nil
      if f ~= nil and suffix == "_label" then place(p, f[1], f[2], f[3], f[4]) end
      if f ~= nil and suffix == "_ring" then                   -- as _nest_nodes centres it
        local side = math.max(8, math.min(f[3], f[4]) - 8)
        place(p, f[1] + math.floor((f[3] - side) / 2), f[2] + math.floor((f[4] - side) / 2), side, side)
      end
    end
  end
end

function init()
  parse()
  fill(0)
end

function onReceiveNotify(key, value)
  if key ~= "target" then return end
  if #crosspoints == 0 then parse() end
  active = value[1]
  if value[3] ~= nil then self.color = Color(value[3], value[4], value[5]) end
  show()
end

function onReceiveOSC(message)
  if #crosspoints == 0 then parse() end
  local path = string.lower(message[1])
  for t, address in ipairs(crosspoints) do
    if path == string.lower(address) then
      local arg = message[2][1]
      if arg ~= nil then
        routed[t] = math.floor(tonumber(arg.value) + 0.5)
        if t == active then show() end
      end
      return true
    end
  end
  return false
end

function onValueChanged(key)
  if key ~= "x" then return end
  if #crosspoints == 0 then parse() end
  if self.values.x > 0 then
    pressed, sent = getMillis(), false
  else
    if pressed ~= nil and not sent and camera ~= nil then sendOSC(camera .. "/recall", preset) end
    pressed = nil
    fill(0)
  end
end

function update()
  if pressed == nil or sent then return end
  local t = (getMillis() - pressed) / (HOLD * 1000)
  if t >= 1 then
    sent = true
    fill(1)
    if camera ~= nil then sendOSC(camera .. "/store", preset) end
  else
    fill(t)
  end
end
""" % {"hold": HOLD_SECONDS}
CAMERA_SCRIPT = """\
-- A Nest page's PTZ camera panel for MagicLumenSynth: this control, <panel>_routes, shows the group
-- beside it, <panel>, of the camera's controls laid out as on its Setup page, while the output of
-- the tab picked routes that camera's input, its controls in the tab's colour. (Not the group's own
-- script: the routes change, and a group that changed is served as the whole layout.) The tag's first line is each tab's crosspoint address and the
-- input it routes, "<address>=<n> ...", its second "input <n>", this camera's. Its messages: one
-- receive-only per tab's crosspoint. The master row's "target" {t, n, r, g, b} switches tabs.
local crosspoints, routed = {}, {}
local active, input = 1, nil

local function parse()
  crosspoints = {}
  for w in string.gmatch(self.tag, "%S+") do
    local a, n = string.match(w, "^(.-)=(%d+)$")
    if a ~= nil then
      crosspoints[#crosspoints + 1] = a
      routed[#crosspoints] = tonumber(n)
    end
  end
  input = tonumber(string.match(self.tag, "input (%d+)$"))
end

local function panel()
  return self.parent:findByName((string.gsub(self.name, "_routes$", "")))
end

local function show()
  local p = panel()
  if p ~= nil then p.visible = routed[active] == input end
end

function init()
  parse()
  show()
end

function onReceiveNotify(key, value)
  if key ~= "target" then return end
  if input == nil then parse() end
  active = value[1]
  local p = panel()
  if p ~= nil and value[3] ~= nil then
    for i = 1, #p.children do           -- its controls (a colour's button is in that colour), a wheel's or a rocker's bar and its card (as opaque as it was), not their names
      local c = p.children[i]
      if string.find(c.name, "_swatch$") == nil and (c.interactive or string.find(c.name, "_card") ~= nil
         or p:findByName(c.name .. "_wheel") ~= nil or p:findByName(c.name .. "_up") ~= nil) then
        c.color = Color(value[3], value[4], value[5], c.color.a)
      end
    end
  end
  show()
end

function onReceiveOSC(message)
  if input == nil then parse() end
  local path = string.lower(message[1])
  for t, address in ipairs(crosspoints) do
    if path == string.lower(address) then
      local arg = message[2][1]
      if arg ~= nil then
        routed[t] = math.floor(tonumber(arg.value) + 0.5)
        if t == active then show() end
      end
      return true
    end
  end
  return false
end
"""


POPOUT_SCRIPT = """\
-- A Nest page's popout button for MagicLumenSynth: shows, over the page's sources, the panel of what
-- the output of the tab picked routes: those of its controls the page's faders can't play (its
-- colours, ...). Its tag: "<crosspoint address>=<input> ...", a tab each; "labels <address>", the
-- Matrix's inputs' names; then a line per input that has any, "<input> <panel> <t> <n> <id>,... <name>", the instances it plays:
-- inputs of one kind share a panel, which this points at the t-th of its n (notify "target" {t, n,
-- r, g, b}, as a tab row does), so many patterns take no more controls than one. A press opens the
-- panel or closes it; open, it follows the routing and the tab picked, and closes on something with
-- no panel, where this button is hidden too. The panel's Close (POPOUT_CLOSE_SCRIPT) notifies "close".
local crosspoints, routed, panels, names = {}, {}, {}, {}
local labels, active, open, pointed = nil, 1, false, nil

local function parse()
  crosspoints = {}
  for line in string.gmatch(self.tag, "[^\\n]+") do
    local n, panel, t, count, id, name = string.match(line, "^(%d+) (%S+) (%d+) (%d+) (%S+) (.*)$")
    if n ~= nil then
      panels[tonumber(n)] = {panel, tonumber(t), tonumber(count), id}
      names[tonumber(n)] = name
    elseif string.sub(line, 1, 7) == "labels " then
      labels = string.lower(string.sub(line, 8))
    else
      for w in string.gmatch(line, "%S+") do
        local a, at = string.match(w, "^(.-)=(%d+)$")
        if a ~= nil then
          crosspoints[#crosspoints + 1] = a
          routed[#crosspoints] = tonumber(at)
        end
      end
    end
  end
end

local function find(name)
  return self.parent:findByName(name) or root:findByName(name, true)
end

local function show()
  local n = routed[active]
  local mine = panels[n]
  if mine == nil then open = false end
  self.visible = mine ~= nil
  local l = self.parent:findByName(self.name .. "_label")
  if l ~= nil then l.visible = mine ~= nil end
  for _, other in pairs(panels) do
    if not open or other[1] ~= mine[1] then
      local p = find(other[1])
      if p ~= nil then p.visible = false end
    end
  end
  if not open then
    pointed = nil
    return
  end
  local p = find(mine[1])
  if p == nil then return end
  local heading = p:findByName(mine[1] .. "_heading")
  if heading ~= nil then heading.values.text = names[n] or "" end
  if pointed ~= n then
    pointed = n
    local c = self.color
    for i = 1, #p.children do
      local k = p.children[i]
      if mine[3] > 1 then
        k:notify("target", {mine[2], mine[3], c.r, c.g, c.b})
      elseif string.find(k.name, "_card") ~= nil then
        k.color = Color(c.r, c.g, c.b, k.color.a)
      end
    end
    local ids = {}
    for id in string.gmatch(mine[4], "[^,]+") do ids[#ids + 1] = id end
    sendOSC("/lumensynth/sync", (table.unpack or unpack)(ids))
  end
  p.visible = true
end

function init()
  parse()
  show()
end

function onValueChanged(key)
  if key ~= "x" or self.values.x < 0.5 then return end
  if #crosspoints == 0 then parse() end
  open = not open
  show()
  local bar = root:findByName("bar")
  if open and bar ~= nil then bar:notify("opened", self.name) end
end

function onReceiveNotify(key, value)
  if #crosspoints == 0 then parse() end
  if key == "close" then
    open = false
  elseif key == "target" then
    active = value[1]
    if value[3] ~= nil then self.color = Color(value[3], value[4], value[5]) end
    pointed = nil
  else
    return
  end
  show()
end

function onReceiveOSC(message)
  if #crosspoints == 0 then parse() end
  local path = string.lower(message[1])
  if path == labels then
    for i, arg in ipairs(message[2]) do
      if names[i] ~= nil then names[i] = tostring(arg.value) end
    end
    if open then show() end
    return true
  end
  for t, address in ipairs(crosspoints) do
    if path == string.lower(address) then
      local arg = message[2][1]
      if arg ~= nil then
        routed[t] = math.floor(tonumber(arg.value) + 0.5)
        if t == active then show() end
      end
      return true
    end
  end
  return false
end
"""
POPOUT_CLOSE_SCRIPT = """\
-- A Nest page's popout's Close for MagicLumenSynth: its tag names the popout's button (POPOUT_SCRIPT).
function onValueChanged(key)
  if key ~= "x" or self.values.x < 0.5 then return end
  local b = self.parent.parent:findByName(self.tag) or root:findByName(self.tag, true)
  if b ~= nil then b:notify("close") end
end
"""


def preset_camera(pads):
    """The PTZ camera an input's XY pads play (nest_items' pads): the instance of its first pan
    and tilt pad whose module recalls and stores presets taking a preset number, else None."""
    for (_, (inst, x)), _ in pads:
        if x.id not in XY_PAIRS:
            continue
        triggers = [inst.manifest.parameter(t) for t in ("recall", "store")]
        if all(p is not None and p.type == "trigger" and p.takes == "preset" for p in triggers):
            return inst
    return None


def _nest(v):
    return round(v * NEST_SCALE)


def nest_name_size(text):
    """A fader's name size: the rig's 12 at NEST_SCALE (15), smaller for a longer name, so it stays in its
    73 px (NEST_FADER_SCRIPT sizes it again as the fader switches)."""
    n = len(text)
    return 15 if n <= 6 else 12 if n <= 9 else 10 if n <= 12 else 9


def nest_salvo_row():
    """The Source panel's row of Salvo buttons (#632), (x, y, w, h): under the Re-entries' row, across
    the grid's width, a touch target (BUTTON) tall."""
    x0, y0, w, h, dx, dy = NEST_BUTTON
    return (_nest(x0), _nest(y0 + NEST_GRID * dy + h) + GAP, _nest((NEST_GRID - 1) * dx + w), BUTTON)


def nest_frames(re_entries=NEST_GRID, faders=NEST_FADERS, pads=0, salvos=False, shapes=None, popout=False):
    """The Source panel's frames, the rig's positions scaled (NEST_SCALE): ([25 grid buttons, row by
    row], [`re_entries` buttons on the row under them, across the grid's width], [`faders` faders],
    [their names], [XY pads], [their names]), the last two one list per shape. `shapes`
    [(faders, pads)] is what each input plays (default: the one, `faders`, `pads`); the faders
    stand at one pitch from the rig's left for all of them, and each shape's pads follow just
    after its own last fader, so an input with fewer faders takes their room. The pads are as
    tall as the faders, square where they fit: the faders close up from the rig's pitch, as far as
    its layer pages' (NEST_PITCH_MIN), for the input that needs it most, then that input's pads
    narrow. With `salvos` the faders and pads start under the Salvos' row (nest_salvo_row), their
    bottoms where they were. With a `popout` they leave its button's column free at the right
    (nest_popout_button)."""
    x0, y0, w, h, dx, dy = NEST_BUTTON
    grid = [(_nest(x0 + c * dx), _nest(y0 + r * dy), _nest(w), _nest(h)) for r in range(NEST_GRID) for c in range(NEST_GRID)]
    if re_entries <= NEST_GRID:                         # in the grid's columns
        row = grid[:re_entries]
        row = [(x, _nest(y0 + NEST_GRID * dy), bw, bh) for x, _, bw, bh in row]
    else:                                               # more: across the grid's width
        step = ((NEST_GRID - 1) * dx + w) / re_entries
        row = [(_nest(x0 + k * step), _nest(y0 + NEST_GRID * dy), _nest(step - 4), _nest(h)) for k in range(re_entries)]
    fx, fy, fw, fh, pitch = NEST_FADER
    if salvos:                                          # under the Salvos' row: shorter, from the top
        _, sy, _, sh = nest_salvo_row()
        top = (sy + sh + GAP) / NEST_SCALE
        fy, fh = top, fy + fh - top
    shapes = [(faders, pads)] if shapes is None else shapes
    right = NEST_PAGE_W - fx                            # the row's right end, the rig's margin
    if popout:
        right -= NEST_POPOUT_W + NEST_PAD_GAP
        most = max(f for f, _ in shapes)
        if most and fx + most * pitch > right:          # its faders end before it too
            pitch = max(NEST_PITCH_MIN, (right - fx) / most)

    def tail(f, at):                                    # where a shape's pads start
        return fx + f * at if f else fx
    for f, p in shapes:                                 # close up for the input whose square pads need it
        if p and f and tail(f, pitch) + p * (fh + NEST_PAD_GAP) - NEST_PAD_GAP > right:
            pitch = max(NEST_PITCH_MIN, (right - fx - p * (fh + NEST_PAD_GAP) + NEST_PAD_GAP) / f)
    n_faders = max(f for f, _ in shapes)
    fader_frames = [(_nest(fx + k * pitch), _nest(fy), _nest(fw), _nest(fh)) for k in range(n_faders)]
    names = [(_nest(fx + fw / 2 + k * pitch - pitch / 2), _nest(NEST_NAME_Y), _nest(pitch), _nest(NEST_NAME_H))
             for k in range(n_faders)]
    pad_frames, pad_names = [], []
    for f, p in shapes:
        left = tail(f, pitch)
        side = min(fh, (right - left + NEST_PAD_GAP) / p - NEST_PAD_GAP) if p else fh
        xs = [left + j * (side + NEST_PAD_GAP) for j in range(p)]
        pad_frames.append([(_nest(x), _nest(fy), _nest(side), _nest(fh)) for x in xs])
        pad_names.append([(_nest(x), _nest(NEST_NAME_Y), _nest(side), _nest(NEST_NAME_H)) for x in xs])
    return grid, row, fader_frames, names, pad_frames, pad_names


def nest_popout_button(salvos):
    """The frame of the Source panel's popout's button: the last column of the faders' row, at its top."""
    return (_nest(NEST_PAGE_W - NEST_FADER[0] - NEST_POPOUT_W), _nest_faders_top(salvos), _nest(NEST_POPOUT_W), 2 * BUTTON)


def _nest_faders_top(salvos):
    if not salvos:
        return _nest(NEST_FADER[1])
    _, y, _, h = nest_salvo_row()
    return y + h + GAP


def _nest_more(pp, inst, port):
    """What a Matrix input's popout plays: [(key, name, (instance, parameter))], what is marked for
    performance of what _played plays and the page's faders can't: a colour, with its opacity's fader
    (<colour>_opacity) after it, a choice, a button, and the faders over NEST_FADERS (not a Group's:
    its own page has them)."""
    src = inst.wires.get(port)
    if src is None or src[0] not in pp.instances:
        return []
    gid = pp.group_of.get(src[0])
    if gid is not None and gid != pp.group_of.get(inst.id):
        every = [(c["id"], c.get("name") or _readable(c["id"]), pp.resolve(*c["param"]))
                 for c in pp.by_id[gid].get("controls", []) if groups.on_controller(c)]
        every = [(k, text, ip) for k, text, ip in every if ip is not None and ip[1].type != "float" and ip[1].id in _marked(ip[0])]
    else:
        fed = pp.instances[src[0]]
        every = [(p.id, p.name or _readable(p.id), (fed, p)) for p in map(fed.manifest.parameter, _marked(fed)) if p is not None]
    faders, pads = nest_items(_played(pp, inst, port))
    done = {(ip[0].id, ip[1].id) for _, ip in [*faders, *(axis for pad in pads for axis in pad)]}
    out = []
    for key, text, ip in every:
        if (ip[0].id, ip[1].id) in done or ip[1].type not in CONTROLS:
            continue
        done.add((ip[0].id, ip[1].id))
        out.append((key, text, ip))
        opacity = ip[0].manifest.parameter(f"{ip[1].id}_opacity") if ip[1].type == "color" else None
        if (opacity is not None and (ip[0].id, opacity.id) not in done
                and controller_flag.shown(ip[0].manifest, ip[0].extra, opacity.id)):
            done.add((ip[0].id, opacity.id))
            out.append((f"{key}_opacity", "Opacity", (ip[0], opacity)))
    return out


def _nest_popout(pp, name, inst, crosspoints, routed, more, salvos, colour):
    """The Source panel's popout: its button, <page>_popout (POPOUT_SCRIPT), and a panel over the sources for
    each kind of input in `more` {input number: _nest_more's}, hidden, the inputs of a kind (the same
    controls, a choice's steps too: many patterns) sharing one's controls, a target each, as a page shares its tabs'."""
    kinds = {}
    for n, items in more.items():
        kinds.setdefault(tuple((key, text, _kind(*ip), tuple(ip[1].choices or ())) for key, text, ip in items), []).append(n)
    button = f"{name}_popout"
    inputs = {p.number: p for p in inst.manifest.inputs}
    top = _nest(NEST_BUTTON[1]) - MARGIN
    w, h = SIZE[0], _nest_faders_top(salvos) - GAP - top
    panels, lines = [], {}
    for k, ns in enumerate(kinds.values(), 1):
        panel = f"{button}{k}"
        slots = [Slot(f"{panel}_{key}", text, [more[n][i][2] for n in ns], [pp.named(more[n][i][2]) for n in ns])
                 for i, (key, text, _) in enumerate(more[ns[0]])]
        body = h - BUTTON - GAP - 2 * MARGIN
        one = all(len({ip[0].id for _, _, ip in more[n]}) == 1 for n in ns)     # one module's: the heading names it, not
        placed, dropped = _arrange(slots, body + HEAD_H * one)                  # its card, whose name is the first's

        def lay_out(own, height=body + HEAD_H * one):
            items, left = _arrange(own, height)
            return [items], left
        placed = _popped(pp, slots, [placed], dropped, lay_out)[0][0]
        if one and not any(it[0] in ("bypass", "name_bar", "bypass_grid") for it, _ in placed):
            own = [(it, (x, y - HEAD_H, iw, ih)) for it, (x, y, iw, ih) in placed if it[0] not in ("card", "head")]
            placed = [_card([(("head", own[0][0][1]), own[0][1])] + own, None)] + own if own else []
        shown = routers.shown_input_label(inst, inputs[ns[0]].id, pp.instances, pp.groups, pp.patch.get("name"))
        kids = [node("BUTTON", f"{panel}_shield", (0, 0, w, h),             # the sources under it take no touch
                     [prop("color", "c", PANEL_COLOUR), prop("buttonType", "i", 0), prop("background", "b", False),
                      prop("outline", "b", False)], values=value("x", 0) + value("touch", "false")),
                node("BOX", f"{panel}_back", (0, 0, w, h), [prop("color", "c", PANEL_COLOUR), prop("interactive", "b", False),
                                                            prop("background", "b", True), prop("outline", "b", False)]),
                _edge(f"{panel}_edge", (0, 0, w, h)),
                label(f"{panel}_heading", shown, (MARGIN, GAP, w - 2 * MARGIN - TAKE_W - GAP, BUTTON), 16)]
        kids += [node("BUTTON", f"{panel}_close", (w - MARGIN - TAKE_W, GAP, TAKE_W, BUTTON),
                      [prop("color", "c", colour), prop("buttonType", "i", 0), prop("tag", "s", button),
                       prop("script", "s", POPOUT_CLOSE_SCRIPT)], values=value("x", 0) + value("touch", "false")),
                 label(f"{panel}_close_label", "Close", (w - MARGIN - TAKE_W, GAP, TAKE_W, BUTTON), 16)]
        low = [(item, (x, y + BUTTON + GAP, iw, ih)) for item, (x, y, iw, ih) in placed]
        kids += [c for item, frame in low for c in _item_nodes(pp, name, item, frame, colour)]
        kids += _picker_panels(pp, name, low, colour, (w, h))
        panels.append(node("GROUP", panel, (0, top, w, h), [prop("background", "b", False), prop("interactive", "b", True),
                                                            prop("visible", "b", False)], children=kids))
        for t, n in enumerate(ns, 1):
            ids = ",".join(dict.fromkeys(ip[0].id for _, _, ip in more[n]))
            text = routers.shown_input_label(inst, inputs[n].id, pp.instances, pp.groups, pp.patch.get("name"))
            lines[n] = f"{n} {panel} {t} {len(ns)} {ids} {text}"
    labels = ROUTER_INPUTS.format(instance=inst.id) + LABELS
    tag = "\n".join([" ".join(f"{a}={r}" for a, r in zip(crosspoints, routed)), f"labels {labels}"] + [lines[n] for n in sorted(lines)])
    frame, on = nest_popout_button(salvos), bool(routed) and routed[0] in more
    plain = all(ip[1].type == "color" or key.endswith("_opacity") for items in more.values() for key, _, ip in items)
    return [node("BUTTON", button, frame, [prop("color", "c", colour), prop("buttonType", "i", 0), prop("tag", "s", tag),
                                           prop("script", "s", POPOUT_SCRIPT), prop("visible", "b", on)],
                 values=value("x", 0) + value("touch", "false"),
                 messages="".join(osc(a, "ANY", receive=True, send=False) for a in [*crosspoints, labels])),
            label(f"{button}_label", "Colors" if plain else "More", frame, 15, visible=on), *panels]


def nest_camera(pp, name, inst, port, camera, salvos):
    """A PTZ `camera`'s panel on the Source panel (the maintainer's choice: its Setup page's layout,
    without the name over it): (its frame, [(item, frame in it)] laid out as there, the preset
    buttons' frames on the page). Its frame is its controls' alone, clear of the grid's touches.
    It holds the camera's Controls of the Group feeding Matrix `inst`'s `port` (of a camera in no
    Group: its parameters marked for performance and its choices of auto or manual); the
    preset buttons (#668) stand at its right in place of its Preset and Recall. Of more Controls
    than leave its faders MIN_BODY tall, those that fit, the ones marked for performance and the
    choices of auto or manual first: its Setup page has the rest."""
    first = {*_marked(camera), "focus_mode", "exposure"}
    src = inst.wires[port][0]
    gid = pp.group_of.get(src)
    if gid is not None and gid != pp.group_of.get(inst.id):
        controls = [(c.get("name") or _readable(c["id"]), pp.resolve(*c["param"]))
                    for c in pp.controls_on(pp.by_id[gid]) if groups.on_controller(c) and c["param"][0] == camera.id]
    else:
        controls = [(p.name or _readable(p.id), (camera, p)) for p in camera.manifest.parameters
                    if p.id in first]
    slots = [Slot(f"{name}_{camera.id}_{ip[1].id}", text, [ip], [pp.named(ip)]) for text, ip in controls
             if ip is not None and ip[1].type in CONTROLS and ip[1].id not in NEST_CAMERA_LEAVES]
    x0, y0, _, bh, _, dy = NEST_BUTTON
    top = _nest(y0 + NEST_GRID * dy + bh) + GROUP_GAP           # under the Re-entries' row, or the Salvos'
    if salvos:
        _, sy, _, sh = nest_salvo_row()
        top = sy + sh + GAP
    height = NEST_H - top
    pw = _nest(NEST_PRESET_W)
    presets_w = NEST_PRESET_COLUMNS * (pw + GAP) - GAP
    body = height - 2 * CARD_PAD + HEAD_H

    def fitted(some):                                   # laid out, or None when they don't all fit
        placed, left_out = _arrange(some, body, SIZE[0] - 2 * MARGIN - presets_w - GROUP_GAP)
        short = any(it[0] in ("fader", "xy") and f[3] < MIN_BODY for it, f in placed)
        return None if left_out or short or any(f[1] + f[3] > MARGIN + body for it, f in placed if it[0] != "card") else placed
    placed = fitted(slots)
    if placed is None:
        placed, kept = [], set()
        for s in sorted(slots, key=lambda s: s.present[0][1].id not in first):
            more = fitted([t for t in slots if id(t) in kept or t is s])
            if more is not None:
                placed = more
                kept.add(id(s))
        slots = [s for s in slots if id(s) in kept]

    def lay_out(some):
        items = fitted(some)
        return ([], some) if items is None else ([items], [])
    placed = _popped(pp, slots, [placed], [], lay_out)[0][0]
    own = [(it, f) for it, f in placed if it[0] not in ("card", "head", "bypass", "name_bar")]
    up = min((f[1] for _, f in own), default=0) - CARD_PAD              # over the room its name had
    own = [(it, (x, y - up, w, h)) for it, (x, y, w, h) in own]
    items = [_card([(("head", own[0][0][1]), own[0][1])] + own, None)] + own if own else []
    left = SIZE[0] - MARGIN - presets_w
    ph = (height + GAP) / NEST_PRESET_ROWS
    presets = [(left + k % NEST_PRESET_COLUMNS * (pw + GAP), round(top + k // NEST_PRESET_COLUMNS * ph), pw, round(ph) - GAP)
               for k in range(NEST_PRESETS)]
    return (0, top, left - GAP, height), items, presets


def nest_items(played, most=NEST_FADERS):
    """What an input plays on the Source panel as (faders, XY pads): `played` [(name, (instance,
    parameter))] with each X and its Y (xy_pair, either first) made one pad, ((name, ip), (name, ip))
    the X first, in order; at most `most` of them, a pad counting as one."""
    used, faders, pads = set(), [], []
    for i, (text, ip) in enumerate(played):
        if i in used:
            continue
        if len(faders) + len(pads) == most:
            break
        j = next((j for j in range(i + 1, len(played))
                  if j not in used and (xy_pair(ip, played[j][1]) or xy_pair(played[j][1], ip))), None)
        if j is None:
            faders.append((text, ip))
        else:
            used.add(j)
            pads.append(((text, ip), played[j]) if xy_pair(ip, played[j][1]) else (played[j], (text, ip)))
    return faders, pads


def _played(pp, inst, port):
    """What a Matrix input plays on the Source panel's faders: [(name, (instance, parameter))], its
    floats marked for performance (performance_marks.py); nest_items caps them. An input fed from a
    Group the Matrix isn't in: that Group's Controls whose parameters are marked, by Control name."""
    src = inst.wires.get(port)
    if src is None or src[0] not in pp.instances:
        return []
    gid = pp.group_of.get(src[0])
    if gid is not None and gid != pp.group_of.get(inst.id):
        out = []
        for c in pp.by_id[gid].get("controls", []):
            ip = pp.resolve(*c["param"])
            if ip is not None and ip[1].type == "float" and ip[1].id in _marked(ip[0]):
                out.append((c.get("name") or _readable(c["id"]), ip))
        return out
    fed = pp.instances[src[0]]
    out = [(p.name or _readable(p.id), (fed, p)) for p in (fed.manifest.parameter(pid) for pid in _marked(fed))
           if p is not None and p.type == "float"]
    return out


THUMB = "thumb"                         # a served control's pictures (#768): served_layout.THUMB


def thumb_word(inst, instances):
    """Router `inst`'s pictures, for a THUMB property: "<input number>=<picture> ..." of each input
    whose picture is known. A Source panel button carries its Matrix's, and shows the picture of whichever
    input it shows (its tab's, packed by a Filter: the page's port of NEST_BUTTON_SCRIPT works that
    out); a Bus router's row of inputs one per tab, "|" between them (CHOICE_SCRIPT's port).

    A picture is an instance id, whose static thumbnail (thumbs.py) shows the input, or, for an
    input fed by a Matrix output (a side's slot, a Re-entry), "@<Matrix id>:<output port>" (#788):
    a Matrix's thumbnail is one of its outputs, not necessarily that one, so the page shows the
    picture of the input that output routes now, from its crosspoint's feedback. Each such Matrix
    comes once after the inputs, "@<Matrix id>:<its input number>=<picture> ...", Matrices behind
    it too (a cycle of them ends: nothing new). "" for none."""
    matrices, under_way = {}, set()                 # {Matrix id: [(input number, picture)]}

    def picture(src):
        fed = instances.get(src[0]) if src is not None else None
        if fed is None:
            return None
        if not matrix.is_matrix(fed):
            return fed.id
        if fed.id not in matrices:
            matrices[fed.id] = []
            under_way.add(fed.id)                   # a cycle back to it refers to it
            matrices[fed.id] = [(p.number, w) for p in fed.manifest.inputs
                                if (w := picture(fed.wires.get(p.id))) is not None]
            under_way.discard(fed.id)
        return f"@{fed.id}:{src[1]}" if matrices[fed.id] or fed.id in under_way else None

    out = [f"{p.number}={w}" for p in inst.manifest.inputs if (w := picture(inst.wires.get(p.id))) is not None]
    out += [f"@{mid}:{n}={w}" for mid, pictured in matrices.items() for n, w in pictured]
    return " ".join(out)


def nest_places(inst, port, re_entries):
    """What a Source panel's 25 grid places show on output `port`'s slot tab, [input number or 0
    (none)]: the inputs that output offers (matrix.offered, its Filter's work: #640, #941) in order,
    but for the Re-entries' row's (`re_entries`). With no Filter that is inputs 1-25 in their places,
    as the rig's; with one, the Sources left in packed from the first place, past 25 too, so 25
    places serve a bigger Matrix. As NEST_BUTTON_SCRIPT places them again from feedback."""
    size = NEST_GRID * NEST_GRID
    shown = [n for n in matrix.offered(inst, port) if n not in set(re_entries)][:size]
    return shown + [0] * (size - len(shown))


def recall_buttons(name, inst, frame, colour, columns=None):
    """A Source panel's row of Matrix `inst`'s Salvos (salvo_buttons) then its Filter sets (#640): a
    button each that loads it (SALVO_SCRIPT, on the Filter set addresses), lit while the host says
    it was loaded last. Named <name>_salvo<k> and <name>_filterset<k>, in the patch's order."""
    salvos, sets = list(matrix.salvos(inst)), list(matrix.filter_sets(inst))
    keys = salvos + [FILTER_KEY + s for s in sets]
    frames = salvo_frames(keys, frame, columns)
    out = []
    for k, s in enumerate(salvos, 1):
        safe = is_safe(s)
        out += salvo_button(f"{name}_salvo{k}", s, inst.id, s, frames[s], SAFE_COLOUR if safe else colour, hold=safe)
    load = FILTER_SET_ADDRESS.format(instance=inst.id, action="load")
    loaded = FILTER_SET_LOADED.format(instance=inst.id)
    for k, s in enumerate(sets, 1):
        out += salvo_button(f"{name}_filterset{k}", s, inst.id, s, frames[FILTER_KEY + s], NEST_FILTER_COLOUR,
                            addresses=(load, loaded))
    return out


def _marked(inst):
    """The instance's Performance marks that are on the controller (controller_flag.py)."""
    off = controller_flag.off(inst.manifest, inst.extra)
    return [pid for pid in performance_marks.marked(inst.manifest, inst.extra) if pid not in off]


def frame_line(n, frame):
    """A Source panel control's tag line "at <input>=<x> <y> <w> <h>": its frame while the output routes
    input n (NEST_FADER_SCRIPT and PRESET_SCRIPT move it there, its name or ring and label too)."""
    return f"at {n}=" + " ".join(str(v) for v in frame)


def _nest_nodes(pp, name, inst, ports, colour):
    """The Source panel's controls for Matrix `inst`, played by the slot tabs of its outputs `ports`
    (in tab order): the grid, the Re-entries' row and the faders (see above)."""
    crosspoints = [PARAM_ADDRESS.format(instance=inst.id, param=port) for port in ports]
    loops = matrix.feedback(inst, pp.instances, every_route=True)
    routed = [int(round(inst.values.targets[port])) for port in ports]
    inputs = {p.number: p for p in inst.manifest.inputs}
    looped = {n for port in ports for n in loops.get(port, [])}
    after = sorted(n for n, p in inputs.items() if n > NEST_GRID * NEST_GRID and p.id in inst.wires
                   and (n in looped or not matrix.filtered(inst)))   # with a Filter, a Source past 25 is a grid's
    spare = (n for n in itertools.count(NEST_GRID * NEST_GRID + 1)
             if n not in after and not (n in inputs and inputs[n].id in inst.wires))
    re_entries = sorted(after + [next(spare) for _ in range(NEST_GRID - len(after))])   # the row's places, live
    places = {port: nest_places(inst, port, re_entries) for port in ports}       # each tab's grid (#640)
    played = {n: nest_items(_played(pp, inst, p.id)) for n, p in sorted(inputs.items()) if p.id in inst.wires}
    cameras = {n: cam for n, (_, x) in played.items() if (cam := preset_camera(x)) is not None}
    played.update({n: ([], []) for n in cameras})                   # a panel of its own instead (nest_camera)
    more = {n: items for n, p in sorted(inputs.items()) if n in played and n not in cameras and (items := _nest_more(pp, inst, p.id))}
    n_faders = max((len(f) for f, _ in played.values()), default=0)
    n_pads = max((len(x) for _, x in played.values()), default=0)
    salvos = bool(matrix.salvos(inst) or matrix.filter_sets(inst))     # the row of Salvos and Filter sets
    shapes = [(len(f), len(x)) for f, x in played.values()]
    grid, row, faders, under, pad_at, pad_names_at = nest_frames(len(re_entries), n_faders, n_pads, salvos, shapes or None, bool(more))
    pad_at = dict(zip(played, pad_at)) if shapes else {}                # each input's own: after its faders
    pad_names_at = dict(zip(played, pad_names_at)) if shapes else {}
    panels = {n: nest_camera(pp, name, inst, inputs[n].id, cam, salvos) for n, cam in cameras.items()}

    def shown_at(frames, k):                        # a control's frames per input that has it, and the one shown
        at = {n: fs[k] for n, fs in frames.items() if k < len(fs)}
        return at, at.get(routed[0] if routed else None, next(iter(at.values())))

    pads, pad_names, pad_moves = [], [], []
    for k in range(n_pads):
        at, shown = shown_at(pad_at, k)
        pads.append(shown)
        pad_names.append(shown_at(pad_names_at, k)[1])
        pad_moves.append(at)
    columns = [(x, w) for x, _, w, _ in grid[:NEST_GRID]]                  # in the grid's columns where they fit
    out = recall_buttons(name, inst, nest_salvo_row(), NEST_SALVO_COLOUR, columns) if salvos else []
    labels = ROUTER_INPUTS.format(instance=inst.id) + LABELS
    wake = ",".join(f"{c:.4g}" for c in colour)                         # its colour once something is wired
    row_word = ",".join(str(n) for n in re_entries)
    places_at = [(k, k + 1, frame) for k, frame in enumerate(grid)] + [(None, n, frame) for n, frame in zip(re_entries, row)]
    thumb = [prop(THUMB, "s", pictures)] if pp.thumbs and (pictures := thumb_word(inst, pp.instances)) else []
    for k, n, frame in places_at:
        if k is None:                                           # a Re-entry: its own input, on a tab that takes it
            tabs = [n if n in matrix.offered(inst, port) else 0 for port in ports]
            where = f"row:{n}"
        else:                                                   # a grid place: each tab's k-th Source
            tabs = [places[port][k] for port in ports]
            where = f"{k + 1}:{row_word}"
        first = tabs[0]
        p = inputs.get(first)
        bname = f"{name}_in{n}"
        wired = p is not None and p.id in inst.wires            # else an empty place: dim, untouchable, live
        holds = [HOLD_SECONDS if m in loops.get(port, []) else 0 for m, port in zip(tabs, ports)]
        tag = f"{'|'.join(crosspoints)} {'|'.join(str(m) for m in tabs)} {'|'.join(str(h) for h in holds)} {wake} {where}"
        named = {m: routers.shown_input_label(inst, inputs[m].id, pp.instances, pp.groups, pp.patch.get("name"))
                 for m in dict.fromkeys(tabs) if m in inputs and inputs[m].id in inst.wires}
        tag += "".join(f"\n{m}={text}" for m, text in named.items())     # each tab's, till feedback names them
        msgs = "".join(osc(a, "ANY", receive=True, send=False, enabled=t == 0) for t, a in enumerate(crosspoints))
        msgs += osc(labels, "ANY", receive=True, send=False)
        msgs += "".join(osc(a + LOOPS, "ANY", receive=True, send=False) for a in crosspoints)    # its holds, live (#660)
        msgs += "".join(osc(a + OFFERED, "ANY", receive=True, send=False) for a in crosspoints)  # what each tab offers, live
        out.append(node("BUTTON", bname, frame, [prop("color", "c", colour if wired else NEST_EMPTY),
                                                 prop("buttonType", "i", 0), prop("interactive", "b", wired),
                                                 prop("tag", "s", tag), prop("script", "s", NEST_BUTTON_SCRIPT)] + thumb,
                        values=value("x", 0) + value("touch", "false"), messages=msgs))
        x, y, w, h = frame
        side = max(8, min(w, h) - 8)                            # every place's ring and mark, shown where it holds
        out.append(node("RADIAL", bname + "_ring", (x + (w - side) // 2, y + (h - side) // 2, side, side),
                        [prop("color", "c", (1.0, 1.0, 1.0)), prop("interactive", "b", False),
                         prop("background", "b", False), prop("grid", "b", False), prop("visible", "b", holds[0] > 0)],
                        values=value("x", 0)))
        text = routers.shown_input_label(inst, p.id, pp.instances, pp.groups, pp.patch.get("name")) if wired else ""
        out.append(label(bname + "_label", text, frame, 16))       # as feedback names it
        out.append(label(bname + "_loop", LOOP_MARK, (x + w - 18, y + 2, 16, 16), 14, visible=holds[0] > 0))
    def norm(ip, var, enabled):
        return osc(PARAM_ADDRESS.format(instance=ip[0].id, param=ip[1].id) + "/norm", "ANY",
                   partial("VALUE", "FLOAT", var, 0, 1), receive=True, enabled=enabled, var=var)

    controls = [("fader", k, f, u) for k, (f, u) in enumerate(zip(faders, under))]
    controls += [("xy", k, f, u) for k, (f, u) in enumerate(zip(pads, pad_names))]
    for c, (kind, k, frame, below) in enumerate(controls):
        if kind == "fader":                         # each input's k-th fader, [(n, text, [ip])]
            here = [(n, f[k][0], [f[k][1]]) for n, (f, _) in played.items() if k < len(f)]
            fname = f"{name}_fader{k + 1}"
        else:                                       # its k-th XY pad: its X and its Y
            here = [(n, f"{x[k][0][0]} / {x[k][1][0]}", [x[k][0][1], x[k][1][1]]) for n, (_, x) in played.items() if k < len(x)]
            fname = f"{name}_xy{k + 1}"
        first = next((text for n, text, _ in here if routed and n == routed[0]), None)
        words = (["sync"] if c == 0 else []) + [f"{a}={r}" for a, r in zip(crosspoints, routed)]
        sticks = [kind == "xy" and is_joystick(ips[:1], ips[1:]) for _, _, ips in here]   # an input's PTZ head pan and tilt (#668)
        lines = [joystick_word([ips if stick else None for stick, (_, _, ips) in zip(sticks, here)])] if any(sticks) else []
        springs = [kind == "fader" and is_spring(ips[0]) for _, _, ips in here]           # its focus drive
        if any(springs):
            lines.append(spring_word([ips[0] if s else None for s, (_, _, ips) in zip(springs, here)]))
        lines += [reset_word([None if stick or spring else [PARAM_ADDRESS.format(instance=ip[0].id, param=ip[1].id) for ip in ips]
                             for stick, spring, (_, _, ips) in zip(sticks, springs, here)])    # (#652)
                  + (down_word([None if stick else ips[1] for stick, (_, _, ips) in zip(sticks, here)]) if kind == "xy" else "")]
        moves = [frame_line(n, pad_moves[k][n]) for n, _, _ in here] if kind == "xy" else []
        tag = "\n".join([" ".join(words)] + [f"{n}={text}" for n, text, _ in here] + moves + lines)

        def stick_block(ips, on):                   # the script sends the speeds: these only mark the block
            return "".join(osc(PARAM_ADDRESS.format(instance=sp[0].id, param=sp[1].id), "ANY",
                               partial("VALUE", "FLOAT", var, 0, 1), receive=False, send=False, enabled=on, var=var)
                           for var, sp in zip("xy", map(joystick, ips)))
        msgs = "".join(stick_block(ips, n == routed[0]) if stick else
                       norm(ips[0], "x", n == routed[0])
                       + (y_message(PARAM_ADDRESS.format(instance=ips[1][0].id, param=ips[1][1].id) + "/norm", ips[1], n == routed[0])
                          if kind == "xy" else "")
                       for stick, (n, _, ips) in zip(sticks, here))
        msgs += "".join(osc(a, "ANY", receive=True, send=False) for a in crosspoints)
        script = (NEST_FADER_SCRIPT + (JOYSTICK_SCRIPT if any(sticks) else "") + (SPRING_SCRIPT if any(springs) else "")
                  + DOUBLE_TAP_SCRIPT)
        props = [prop("color", "c", colour), prop("tag", "s", tag), prop("script", "s", script),
                 prop("visible", "b", first is not None)]
        shown = next((ips for n, _, ips in here if routed and n == routed[0]), [None, None])    # its saved value (#652)
        if kind == "fader":
            out.append(node("FADER", fname, frame, props + [prop("orientation", "i", 0)],
                            values=value("x", pp.saved_norm(shown[0])) + value("touch", "false"), messages=msgs))
        elif any(s for s, (n, _, _) in zip(sticks, here) if routed and n == routed[0]):     # a joystick: at rest in the middle
            out.append(node("XY", fname, frame, props, values=value("x", 0.5) + value("y", 0.5)
                            + value("touch", "false"), messages=msgs))
        else:
            out.append(node("XY", fname, frame, props, values=value("x", pp.saved_norm(shown[0]))
                            + value("y", pp.saved_y(shown[1])) + value("touch", "false"), messages=msgs))
        out.append(label(fname + "_name", first or "", below, nest_name_size(first or ""), visible=first is not None))
    routes = " ".join(f"{a}={r}" for a, r in zip(crosspoints, routed))
    for n, (where, items, _) in panels.items():     # a PTZ camera's own panel: its controls as on Setup
        out.append(node("BOX", f"{name}_camera{n}_routes", (where[0], where[1], 1, 1),       # shows it, by the routes
                        [prop("color", "c", colour), prop("background", "b", False), prop("interactive", "b", False),
                         prop("visible", "b", False), prop("tag", "s", f"{routes}\ninput {n}"), prop("script", "s", CAMERA_SCRIPT)],
                        messages="".join(osc(a, "ANY", receive=True, send=False) for a in crosspoints)))
        out.append(node("GROUP", f"{name}_camera{n}", where,
                        [prop("background", "b", False), prop("interactive", "b", True), prop("visible", "b", False)],
                        children=[c for item, frame in items for c in _item_nodes(pp, name, item, frame, colour)]
                        + _picker_panels(pp, name, items, colour, where[2:])))
    shows = bool(routed) and routed[0] in cameras
    for k in range(NEST_PRESETS if cameras else 0):  # a PTZ camera's presets (#668): a tap recalls, a hold stores
        at, frame = shown_at({n: frames for n, (_, _, frames) in panels.items()}, k)
        k += 1
        bname = f"{name}_preset{k}"
        tag = "\n".join([" ".join(f"{a}={r}" for a, r in zip(crosspoints, routed))]
                        + [f"{n}={PREFIX}/{cam.id}" for n, cam in sorted(cameras.items())]
                        + [frame_line(n, f) for n, f in sorted(at.items())] + [f"preset {k}"])
        out.append(node("BUTTON", bname, frame, [prop("color", "c", colour), prop("buttonType", "i", 0),
                                                 prop("tag", "s", tag), prop("script", "s", PRESET_SCRIPT),
                                                 prop("visible", "b", shows)],
                        values=value("x", 0) + value("touch", "false"),
                        messages="".join(osc(a, "ANY", receive=True, send=False) for a in crosspoints)))
        x, y, w, h = frame
        side = max(8, min(w, h) - 8)
        out.append(node("RADIAL", bname + "_ring", (x + (w - side) // 2, y + (h - side) // 2, side, side),
                        [prop("color", "c", (1.0, 1.0, 1.0)), prop("interactive", "b", False),
                         prop("background", "b", False), prop("grid", "b", False), prop("visible", "b", shows)],
                        values=value("x", 0)))
        out.append(label(bname + "_label", str(k), frame, 18, visible=shows))
    if more:                                        # last: its panel is drawn over the sources
        out += _nest_popout(pp, name, inst, crosspoints, routed, more, salvos, colour)
    return out


# --- A layout for the open patch (MagicLumenSynth#398, #534)
#
# One standard iPad, landscape, drawn the way the maintainer's hand-made rig is: pages above, and
# below them a part that stays on screen, as on the rig's Resolume page.
# - The tab row (TAB_SCRIPT) picks the page shown above it. Copies of one Group design that the
#   Perform view plays (side A, side B) get a tab per part, as the rig's 1, 2, FX A, Kaleido A,
#   5, 6, FX B, Kaleido B: a tab per source chain (a source picker and the members it feeds alone),
#   then the rest of the Group, a tab per page it fills. Tabs of one design share one page: its
#   controls carry one block of OSC messages per tab and follow the tab picked, so the rig's
#   layers 1, 2, 5 and 6 are one set of controls (what Resolume's /selected does, here in the
#   layout). Every other Group gets a tab each, the one holding the level named Master last. A Bus router outside the Groups that feeds one Group's members (a
#   side's source picker) goes with that Group.
# - Under it all, the master row along the screen's bottom (as the rig's outer pager, #568): the
#   Source panel's slot tabs (#548), Perform (the pages and the strip), then Setup: a page of its own for each Group feeding the source
#   pickers, directly or through the Matrix (the inputs: UVC Camera 1, ..., the FX return), then
#   Routing settings (the Quantize and Use take of the Bus routers and Matrices outside the Groups):
#   set up apart from the performance, no map to keep in mind, over a tab row of their own.
# - A colour per tab (#568, docs/touchosc-style.md): a tab, the level under it and its page's
#   controls share it; a shared page takes the colour of the tab picked.
# - Under the tab row, the Perform view: its floats as tall level faders, the Master's as the rest,
#   its choices and buttons in a line under them; along the bottom its first float as
#   the crossfader, Tap on its left and tap tempo's ÷2, ×2 and Pulse's Resync on its right, as the
#   rig's ÷2 and ×2 (#532).
# - On a page: rows of choices along the top, then left to right a group per instance, its name
#   over it: tall narrow faders named inside their foot, X and Y pairs as one XY pad, buttons; an
#   effect's Bypass beside its name (the maintainer's choice), so no row under the group.
# - A Group whose Bus router picks between chains of its members (#889: the FX return's four chains)
#   has that router's row and, under it, the controls of the chain on Program alone, in the room
#   the other chains' would take: a group per chain, shown by what is routed (CAMERA_SCRIPT, as the
#   Source panel's PTZ camera panel is), whoever changes Program.
# Labels are baked in at export, each named after its control (<control>_name, <control>_label,
# <row>_<step>), and those showing a Control's name, a Matrix output's label or a Router's inputs'
# follow feedback (#526: LABEL_SCRIPT; CHOICE_SCRIPT, CROSSPOINT_SCRIPT and NEST_BUTTON_SCRIPT for the inputs), so a
# rename relabels the layout with no export: what the export cut from a name it cuts from the new.
BUS_INPUTS = ("program", "preview")     # a Bus router's choice of input: a row of its inputs
OFF = "off"                             # a choice that turns its parameter's effect off: a group's grid's Bypass (_offable)
SHORT = {"immediate": "Now", "next_beat": "Beat", "next_bar": "Bar", "left_to_right": "L→R",
         "right_to_left": "R→L", "top_to_bottom": "T→B", "bottom_to_top": "B→T", "quad_flipped": "Quad flip",
         "kaleidoscope": "Kaleido", "difference": "Diff", "difference_inverted": "IDiff", "intersect": "Inter",
         "mask": "Mask", "mask_inverted": "IMask", "luma_mask": "Luma", "luma_mask_inverted": "ILuma",
         "add_50": "Add50", "difference_50": "Diff50", "difference_inverted_50": "IDiff50"}   # #530
# A blend mode (the Mixer's and the Compositor's mode) shows these, in this order, at most 8, so its
# grid stays 4 lines of 2 (the maintainer's choice): Alpha | Mask, then each Resolume mode with
# its 50 to its right. The app keeps every mode; a patch on another lights no step. A choice list
# is a blend mode's if it holds luma_mask. A Control with "reveal" (groups.reveals)
# has Reveal in Mask's place.
BLEND_STEPS = ("alpha", "mask", "add", "add_50", "difference", "difference_50",
               "difference_inverted", "difference_inverted_50")
CHAIN_BLENDS = ("alpha", "add", "difference", "difference_inverted")     # beside a panel of chains (_chain_panels)
CHAIN_COLUMN_W = 96                     # the column they stand in, a Take over them
BLEND_ROOM = 10                         # the steps a blend mode's row is as wide as (its ten modes before)
BUS_BASICS = ("program", "preview", "take")       # not its Quantize: the controller has the global one alone (#903)
MATRIX_BASICS = (matrix.TAKE, matrix.USE_TAKE)   # after its crosspoints
SETTINGS = (matrix.USE_TAKE,)           # a Router's basics set once: on Setup's Routing settings page
SETTINGS_TAB = "Routing settings"
COLOURS_TAB = "Colors"
CONTROLS = ("float", "choice", "toggle", "trigger", "color")             # the parameter types with a control
# A colour per tab (#568, docs/touchosc-style.md): touchosc_palette's, the rig's unless File >
# Settings > TouchOSC changed them. A tab continuing another's page ("Logo 2") keeps its colour.
MASTER_KINDS = ("slot", "matrix", "colours")      # plan's master tabs on the master row: the others go under Setup
STRIP_COLOUR = (0.85, 0.50, 0.15)      # the strip's own controls (the crossfader, its rows): no tab's

MARGIN, GAP = 8, 6
TOP_H = 56                              # the top bar (#727): Perform, Inputs ▾, Routing ▾, Setup ▾, its items
BAR_Y, BAR_ITEM_H = 6, 44               # 44 tall (a standard iPad's touch target), as iPadOS puts its tab bar
CLEAR = 20                              # the screen's bottom kept clear for the Home indicator (#686): nothing under
BODY_H = SIZE[1] - TOP_H - CLEAR        # a page under the bar (a Matrix's, Setup's), over that margin
NEST_H = 718                            # the Source panel: the rig's positions scaled, its grid's top clear of the bar
NEST_Y = SIZE[1] - CLEAR - NEST_H - 4   # (its names' foot in the margin's top: text, nothing to touch)
PAGE_H = 344                            # in Perform, the pages, under the bar, over the tab row (20 from the levels, for
                                        # taller faders: the maintainer, 2026-12-24)
SETUP_PAGE_H = BODY_H                   # a Setup page: Setup's tabs are its menu's (the bar's Setup ▾)
TAB_Y, TAB_H = TOP_H + PAGE_H + 4, 44   # the tab row (a tab row's steps: 44, a standard iPad's touch target)
LEVEL_Y = TAB_Y + TAB_H + 8             # the levels, each under its tab, down to the crossfader's row
BOTTOM_H = 52                           # the crossfader's row: the lowest control, the margin (CLEAR) under it
BOTTOM_Y = SIZE[1] - CLEAR - BOTTOM_H
LINE_H, NAME_W, STEP_MIN = 44, 84, 44   # a row of choices: its height, its name's width, its narrowest step
LINES_Y = BOTTOM_Y - GAP - LINE_H       # a line over the crossfader's row: the Perform view's rows, when it has any
LEVEL_H = LINES_Y - GAP - LEVEL_Y       # the levels over that line
PAIR_H = LINE_H + 3 + LINE_H * 2 // 3   # a Router's Program with its Preview under it, 2/3 as tall (the maintainer, #727)
TAKE_W = 72                             # a Router's Take beside them
TAKE_MAX = 144                          # a Take's widest, where its line has room for its name
INNER_STEP = 44                         # the narrowest step of a row inside its group's cluster (Mirror)
XY_MIN = 150                            # an XY pad's least width, counting a cluster's room
FULL_STEPS = 11                         # a source picker of this many inputs or more takes a whole line (10 share
                                        # it with a Bus's Quantize and Take, #727)
QUANTIZE_STEP = 48                      # a Quantize's steps on a line, unnamed: Now, Beat, Bar explain themselves (#727)
PITCH, LABEL_H = 48, 20                 # a vertical fader's narrowest column, a name's row (under a pad or a button)
NAME_OVER = 10                          # how far a fader's name inside its foot may run past its edges (the levels')
BUTTON = 44                             # a button: a standard iPad's touch target (44 pt, layout px)
PAGE_FADER_MAX = 40                     # a page fader: half its column, up to this wide, more room between,
                                        # as the rig's effect pages (20 on 40; the maintainer's ask)
XY_MAX = 360                            # an XY pad's largest side
PITCH_MAX, PITCH_STEP = 100, 4          # a page spreads its columns up to this wide (the rig's camera pages: 80, x1.28)
STEP_MAX = 80                           # a row's widest step, where its line has room
BAND_MIN = 280                          # a page this tall or more holds groups in bands, one under another
BYPASS_W, NAME_MIN = 72, 60                # an effect's Bypass beside its name, the least room left for the name
HEAD_H, GROUP_GAP = 20, 14              # a group's name over it (an instance's controls), the room between groups
HEAD_CHOICES, HEAD_NAME, HEAD_GAP = 3, 120, 36     # the most steps of a choice that stands beside its effect's Bypass, the
                                        # room kept for the effect's name before them, the gap after the Bypass (_beside_bypass)
CARD_PAD = 3                            # a card's edge round its instance's controls: cards 8 apart (#727)
CARD_FILL, CARD_EDGE = 0.13, 0.5        # a card: its Group's colour this opaque, its outline this (#727)
MIN_BODY = 150                          # the least height left for faders under a page's rows
PANEL_BODY = 110                        # the least height of a fader itself in a chain's panel (_chain_panels): under one row
                                        # of choices and its effect's Bypass it is about 146
GRID_COLUMNS, GRID_MOST = 2, 16         # a row of choices alone on its line: a grid at the page's right,
GRID_W, GRID_GAP = 150, 2               # 2 steps a line, up to 8 lines (a blend mode's), this wide, its lines
                                        # as close as a tab row's steps; one a page
LEVEL_W = 52
SAFE_GAP = 2 * BUTTON                   # a Safe Salvo's room from the others: two touch targets
SALVO_AREA = HEAD_H + 2 * BUTTON        # a Matrix page's Salvos: their names over them, buttons two targets tall
XY_PER_LINE = 8                         # a Matrix page's sources a line (an XY router panel's)
BYPASS_H = BUTTON                       # an effect group's Bypass button: its name bar, over it
MASTER = "master"                       # the Perform view's level of this name: at the right, under its Group's tab
TAP_W = 176                             # Tap, at the crossfader's right, with the tempo
TEMPO_BUTTONS = (("tempo_down", "−1", TEMPO_DOWN), ("tempo_up", "+1", TEMPO_UP), ("half_tempo", "÷2", HALVE_TEMPO),
                 ("double_tempo", "×2", DOUBLE_TEMPO), ("resync", "Resync", RESYNC))   # in the Timing popout (#532, #903)
TIMING = "timing"                       # the popout's button, at the crossfader's left; its panel, timing_panel
PICK_W, PICK_MIN, PICK_MAX = 128, 56, 92    # a picker's button: its width, its height at the least and the most
PICK_SIZES = (12, 11, 10)               # what it is on, written so big at the most
PICK_STEP_W, PICK_STEP_H = 152, 84      # a choice in its panel, at the most
PICKS = "_picker_panel"                 # its panel: <row>_picker_panel
BUTTONS_MOST = 3                        # the most choices that are plain buttons; more are a dropdown (rule 9)
TIMING_W = 120
TIMING_STEPS = (("immediate", "Now"), ("next_beat", "Beat"), ("next_bar", "Bar"))
TIMING_BARS = range(2, 9)               # the beats in a bar it offers
TIMING_NAME_W, TIMING_LINE_H = 150, 64  # its lines: their names' width, their height
TIMING_SCRIPT = """\
-- Shows and hides a panel for MagicLumenSynth (the Timing popout's button and its Close, #903): its tag names the panel,
-- which the top bar is told of as it opens, to close it (BAR_SCRIPT).
function onValueChanged(key)
  if key ~= "x" or self.values.x < 0.5 then return end
  local p, bar = self.parent:findByName(self.tag) or root:findByName(self.tag, true), root:findByName("bar")
  if p == nil then return end
  p.visible = not p.visible
  if p.visible and bar ~= nil then bar:notify("opened", self.tag) end
end
"""
TAP_COLOUR = (0.45, 0.45, 0.5)
XY = re.compile(r"^(.*)([xy])$")
XY_PAIRS = {"pan": "tilt"}              # pairs named otherwise: a PTZ head's pan (X) and tilt (Y)
STICK_DEAD = 0.12                       # a joystick's dead zone round its centre, a share of its half-width
JOYSTICK_SCRIPT = """\
-- A PTZ head's XY pad as a joystick for MagicLumenSynth (#668), after any other script of the pad.
-- The tag's word "joystick:<x>,<y>,<x mode>,<y mode>|...|-" gives, for each block of the pad's
-- messages (two each; the one enabled is the one it plays: a tab's, a Nest input's), its pan
-- speed's and tilt speed's addresses and their modes'. A touch puts both in speed mode; the pad's
-- distance from its centre past a dead zone (DEAD) sets the speeds, squared, so a small push moves
-- the camera slowly; letting go springs the pad back to its centre and sends 0: the camera stops.
-- A joystick block's messages neither send nor receive (the host's speeds don't move it): this
-- sends. A block that is "-" is an ordinary pad's (a Nest page's pad plays other inputs' X and Y
-- too): its own messages send, and the pad neither springs back nor sets a mode. When the tab or
-- the routing turns the pad from one of those into a joystick, it goes to its centre, and nothing
-- is sent: no feedback would move it from where the other input had it.
local DEAD = %(dead)s
local sticks, held = nil, false

local function parse_sticks()
  sticks = {}
  local list = string.match(self.tag or "", "joystick:(%%S+)")
  if list == nil then return end
  for entry in string.gmatch(list, "[^|]+") do
    local a = {}
    if entry ~= "-" then
      for w in string.gmatch(entry, "[^,]+") do a[#a + 1] = w end
    end
    sticks[#sticks + 1] = a
  end
end

local function stick()
  if sticks == nil then parse_sticks() end
  local msgs = self.messages.OSC
  for i, a in ipairs(sticks) do
    local m = msgs[(i - 1) * 2 + 1]
    if #a == 4 and m ~= nil and m.enabled then return a end
  end
  return nil
end

local function shaped(v)
  local s = v * 2 - 1
  local m = math.abs(s)
  if m <= DEAD then return 0 end
  m = (m - DEAD) / (1 - DEAD)
  m = math.min(m * m, 1)
  if s < 0 then return -m end
  return m
end

local driving = nil                    -- the stick a touch began on: it gets the speeds and the stop,
local function drive(x, y)              -- whatever the tab or the routing does mid-touch
  if driving == nil then return end
  sendOSC(driving[1], x)
  sendOSC(driving[2], y)
end

local stick_chained = onValueChanged
function onValueChanged(key)
  if stick_chained ~= nil then stick_chained(key) end
  if key == "touch" then
    if self.values.touch then
      driving = stick()                 -- nil: the block played is an ordinary pad's
      held = driving ~= nil
      if held then
        sendOSC(driving[3], "speed")
        sendOSC(driving[4], "speed")
        drive(shaped(self.values.x), shaped(self.values.y))
      end
    elseif held then
      held = false
      self.values.x = 0.5
      self.values.y = 0.5
      drive(0, 0)
      driving = nil
    end
  elseif (key == "x" or key == "y") and held then
    drive(shaped(self.values.x), shaped(self.values.y))
  end
end

local function centre()
  if not self.values.touch and stick() ~= nil then
    self.values.x = 0.5
    self.values.y = 0.5
  end
end

local notify_chained = onReceiveNotify
if notify_chained ~= nil then
  function onReceiveNotify(key, value)
    notify_chained(key, value)
    centre()
  end
end

local osc_chained = onReceiveOSC
if osc_chained ~= nil then
  function onReceiveOSC(message, connections)
    local done = osc_chained(message, connections)
    centre()
    return done
  end
end
""" % {"dead": STICK_DEAD}


SPRINGS = ("focus_speed",)              # speeds a fader drives while it is held: a PTZ camera's focus
SPRING_SCRIPT = """\
-- A fader that springs back for MagicLumenSynth: a speed, such as a PTZ camera's focus drive, that
-- runs only while the fader is held. Its messages send as any fader's; the tag's word
-- "spring:<address>|...|-" gives, for each block of them, the speed's address ("-": an ordinary
-- parameter's). Let go, the fader goes back to its middle and sends 0 to the one the touch began on.
-- "<address>/reset" is a parameter that is no speed, sprung in the builder (#688): let go, it is
-- reset to its value in the patch as saved, and the host's feedback moves the fader there.
local springs, driving = nil, nil

local function spring()
  if springs == nil then
    springs = {}
    local list = string.match(self.tag or "", "spring:(%S+)")
    for entry in string.gmatch(list or "", "[^|]+") do springs[#springs + 1] = entry end
  end
  for i, address in ipairs(springs) do
    local m = self.messages.OSC[i]
    if address ~= "-" and m ~= nil and m.enabled then return address end
  end
  return nil
end

local spring_chained = onValueChanged
function onValueChanged(key)
  if spring_chained ~= nil then spring_chained(key) end
  if key ~= "touch" then return end
  if self.values.touch then
    driving = spring()
  elseif driving ~= nil then
    local address = driving
    driving = nil
    if string.sub(address, -6) == "/reset" then
      sendOSC(address)
      return
    end
    if spring() == address then self.values.x = 0.5 end
    sendOSC(address, 0)
  end
end
"""

HOLD_SCRIPT = """\
-- A button held to act for MagicLumenSynth (#688), after any other script of the control: the
-- tag's word "hold:<seconds>:<toggle or press>:<address>|...|-" gives how long, and for each block of
-- its messages (which only receive) the address it plays ("-": none), the first block enabled the
-- one it plays now (TARGET_SCRIPT's). Held that long, its ring (<button>_ring) fills and it sends:
-- a toggle the other of 1 and 0, a press the address alone; let go sooner it sends nothing. A
-- toggle is lit while the host says it is on.
local wait, toggles, plays = nil, false, {}
local ring, pressed, sent = nil, nil, false
local quiet = false
local states = {}                       -- an address in lower case -> whether the host says it is on
local hold_init, hold_changed, hold_heard = init, onValueChanged, onReceiveOSC
local hold_update, hold_retargeted = update, retargeted

local function playing()
  if wait == nil then
    local seconds, what, list = string.match(self.tag or "", "hold:([%d%.]+):(%a+):(%S+)")
    wait, toggles, plays = tonumber(seconds) or 0, what == "toggle", {}
    for a in string.gmatch(list or "", "[^|]+") do plays[#plays + 1] = a end
  end
  local msgs = self.messages.OSC
  local per = #msgs / math.max(1, #plays)
  for i, a in ipairs(plays) do
    local m = msgs[(i - 1) * per + 1]
    if a ~= "-" and m ~= nil and m.enabled then return a end
  end
  return nil
end

local function fill(v)
  if ring == nil then ring = self.parent:findByName(self.name .. "_ring") end
  if ring ~= nil then ring.values.x = v end
end

local function lit()
  if pressed ~= nil then return end
  local a = playing()
  quiet = true
  if toggles and a ~= nil and states[string.lower(a)] then self.values.x = 1 else self.values.x = 0 end
  quiet = false
end

function init()
  if hold_init ~= nil then hold_init() end
  fill(0)
end

function onValueChanged(key)
  if quiet then return end
  if hold_changed ~= nil then hold_changed(key) end
  if key == "touch" then
    if self.values.touch then
      pressed, sent = getMillis(), false
    else
      pressed = nil
      fill(0)
      lit()
    end
  elseif key == "x" then
    lit()                               -- the button's own release, come after the touch ended
  end
end

function onReceiveOSC(message)
  playing()
  local path, arg = string.lower(message[1]), message[2][1]
  for _, a in ipairs(plays) do
    if string.lower(a) == path then
      if arg ~= nil then states[path] = (tonumber(arg.value) or 0) > 0.5 end
      lit()
      return true
    end
  end
  if hold_heard ~= nil then return hold_heard(message) end
  return false
end

function update()
  if hold_update ~= nil then hold_update() end
  if pressed == nil or sent then return end
  local a = playing()
  local t = 1
  if wait > 0 then t = (getMillis() - pressed) / (wait * 1000) end
  if t < 1 then
    fill(t)
    return
  end
  sent = true
  fill(1)
  if a == nil then return end
  if not toggles then
    sendOSC(a)
    return
  end
  local on = not states[string.lower(a)]
  states[string.lower(a)] = on
  if on then sendOSC(a, 1) else sendOSC(a, 0) end
end

function retargeted()
  if hold_retargeted ~= nil then hold_retargeted() end
  pressed = nil
  fill(0)
  lit()
end
"""


COLOUR_SCRIPT = """\
-- A control in a colour of its own for MagicLumenSynth (#688), after every other script of the
-- control: the tab row's notify "target" {t, n, r, g, b} points it at tab t's Group as ever, but
-- without tab t's colour, so it keeps the one it was given in the builder.
local coloured = onReceiveNotify
function onReceiveNotify(key, value)
  if key == "target" then value = {value[1], value[2]} end
  if coloured ~= nil then coloured(key, value) end
end
"""


COLOUR_PAD_SCRIPT = """\
-- A colour pad for MagicLumenSynth (#688), an XY pad that picks a colour, after any other script of
-- the control: its hue from left to right, and upwards from black through the full colour, halfway,
-- to white. The tag's word "colour:<address>|...|-" gives, for each block of its messages (which
-- only receive), the address it plays ("-": none), the first block enabled the one it plays now
-- (TARGET_SCRIPT's). Moved, it sends that address the red, green and blue, 0 to 1, and is drawn in
-- them; the host's colour ("#rrggbb") for each address is kept, and the one it plays shown.
-- A picker's (#867) has a fader beside it, <pad>_sat, how much colour there is over a grey as light
-- (SATURATION_SCRIPT: notify "saturation"), and the saved colours under it (SAVED_COLOUR_SCRIPT:
-- "pick" {r, g, b} picks one, "store" <address> sends that address the colour picked now). A pad
-- without that fader picks full colours alone. What is picked is kept as its hue, saturation and
-- lightness: a grey, black and white have no hue, so they keep the one that was picked before.
-- One in a panel tells the button that opens it, <pad>_swatch beside the panel, what it tells the
-- fader (SWATCH_SCRIPT: notify "shown").
local plays = nil
local heard = {}                        -- an address in lower case -> {hue, saturation, lightness}, 0 to 1, picked there
local quiet = false
local sat = nil                         -- the saturation's fader; false: none
local swatch = nil                      -- the button that opens its panel; false: none
local pad_heard, pad_notified = onReceiveOSC, onReceiveNotify

local function playing()
  if plays == nil then
    plays = {}
    for a in string.gmatch(string.match(self.tag or "", "colour:(%S+)") or "", "[^|]+") do plays[#plays + 1] = a end
  end
  local msgs = self.messages.OSC
  for i, a in ipairs(plays) do
    if a ~= "-" and msgs[i] ~= nil and msgs[i].enabled then return a end
  end
  return nil
end

local function saturation()
  if sat == nil then sat = self.parent:findByName(self.name .. "_sat") or false end
  return sat
end

local function within(v) return math.max(0, math.min(1, v)) end

local function mixed(p)
  local h, s, l = p[1] * 6, p[2], p[3]
  local c = {within(math.abs(h - 3) - 1), within(2 - math.abs(h - 2)), within(2 - math.abs(h - 4))}
  for i = 1, 3 do
    if l <= 0.5 then c[i] = c[i] * l * 2 else c[i] = c[i] + (1 - c[i]) * (l * 2 - 1) end
    c[i] = within(l + s * (c[i] - l))
  end
  return c
end

local function picked(c, was)            -- {r, g, b} as {hue, saturation, lightness}, `was` picked before
  local now = mixed(was)
  if math.max(math.abs(now[1] - c[1]), math.abs(now[2] - c[2]), math.abs(now[3] - c[3])) < 0.003 then
    return was                          -- the same, as the host rounds it
  end
  local most, least = math.max(c[1], c[2], c[3]), math.min(c[1], c[2], c[3])
  local d, l = most - least, (most + least) / 2
  if d == 0 then
    if l == 0 or l == 1 then return {was[1], was[2], l} end
    return {was[1], 0, l}
  end
  local h
  if most == c[1] then h = (c[2] - c[3]) / d
  elseif most == c[2] then h = 2 + (c[3] - c[1]) / d
  else h = 4 + (c[1] - c[2]) / d end
  if h < 0 then h = h + 6 end
  return {h / 6, within(d / (1 - math.abs(2 * l - 1))), l}
end

local function drawn(p)                 -- a near black still shows where the pad is
  local c = mixed(p)
  local low = math.max(0, 0.2 - math.max(c[1], c[2], c[3]))
  self.color = Color(c[1] + low, c[2] + low, c[3] + low)
  if saturation() then sat:notify("shown", {p[2], c[1] + low, c[2] + low, c[3] + low}) end
  if swatch == nil then
    local beside = self.parent.parent
    swatch = beside ~= nil and beside:findByName(self.name .. "_swatch") or false
  end
  if swatch then swatch:notify("shown", {p[2], c[1] + low, c[2] + low, c[3] + low}) end
end

local function at(a)                    -- what is picked at address a
  return heard[string.lower(a)] or {self.values.x, 1, self.values.y}
end

local function show()
  local a = playing()
  local p = a ~= nil and heard[string.lower(a)] or nil
  if p == nil or self.values.touch or (saturation() and sat.values.touch) then return end
  quiet = true
  self.values.x, self.values.y = p[1], p[3]
  quiet = false
  drawn(p)
end

local function send(a, p)
  heard[string.lower(a)] = p
  drawn(p)
  local c = mixed(p)
  sendOSC(a, c[1], c[2], c[3])
end

function onValueChanged(key)
  if quiet or (key ~= "x" and key ~= "y") then return end
  local a = playing()
  if a == nil then return end
  send(a, {self.values.x, saturation() and at(a)[2] or 1, self.values.y})
end

function onReceiveOSC(message)
  playing()
  local path, arg = string.lower(message[1]), message[2][1]
  for _, a in ipairs(plays) do
    if string.lower(a) == path then
      local r, g, b = string.match(tostring(arg ~= nil and arg.value or ""), "^#(%x%x)(%x%x)(%x%x)$")
      if r ~= nil then heard[path] = picked({tonumber(r, 16) / 255, tonumber(g, 16) / 255, tonumber(b, 16) / 255}, at(a)) end
      show()
      return true
    end
  end
  if pad_heard ~= nil then return pad_heard(message) end
  return false
end

function onReceiveNotify(key, value)
  if pad_notified ~= nil then
    if key == "target" then pad_notified(key, {value[1], value[2]}) else pad_notified(key, value) end
  end
  if key == "target" then
    show()
    return
  end
  local a = playing()
  if a == nil then return end
  local p = at(a)
  if key == "saturation" then
    send(a, {p[1], value, p[3]})
  elseif key == "pick" then
    send(a, picked(value, p))
    show()
  elseif key == "store" then
    local c = mixed(p)
    sendOSC(value, c[1], c[2], c[3])
  end
end
"""

SATURATION_SCRIPT = """\
-- A colour pad's saturation for MagicLumenSynth (#867): the fader <pad>_sat beside the pad, from a
-- grey at its foot to the full colour. Moved, it tells its pad (COLOUR_PAD_SCRIPT, notify
-- "saturation"), which sends the colour; the pad tells it what it shows, "shown" {saturation, r, g,
-- b}, and it stands there in that colour. The tab row's "target" {t, ...} hides it where its pad is.
local quiet = false

local function pad()
  return self.parent:findByName((string.gsub(self.name, "_sat$", "")))
end

function onValueChanged(key)
  if quiet or key ~= "x" then return end
  local p = pad()
  if p ~= nil then p:notify("saturation", self.values.x) end
end

function onReceiveNotify(key, value)
  if key == "shown" then
    self.color = Color(value[2], value[3], value[4])
    if self.values.touch then return end
    quiet = true
    self.values.x = value[1]
    quiet = false
  elseif key == "target" then
    local p = pad()
    self.visible = p == nil or string.sub(p.tag or "", value[1], value[1]) == "1"
  end
end
"""

SAVED_COLOUR_SCRIPT = """\
-- One of the patch's saved colours for MagicLumenSynth (#867), a button under a colour pad:
-- <pad>_colour<k>, drawn in that colour, which the host sends to the address its tag is. A tap has
-- its pad pick it (COLOUR_PAD_SCRIPT, notify "pick" {r, g, b}). Held HOLD seconds, it turns into the
-- colour the pad shows, and is stored as that ("store" <address>); let go sooner it turns back. The
-- tab row's "target" {t, ...} hides it where its pad is.
local HOLD = %(hold)s
local saved = nil                       -- {r, g, b}
local pressed, stored = nil, false
local quiet = false

local function pad()
  return self.parent:findByName((string.gsub(self.name, "_colour%%d$", "")))
end

local function drawn()
  if saved ~= nil then self.color = Color(saved[1], saved[2], saved[3]) end
end

function onValueChanged(key)
  if key == "x" then                    -- filled, whether it is pressed or not
    if quiet then return end
    quiet = true
    self.values.x = 1
    quiet = false
  elseif key == "touch" then
    if self.values.touch then
      pressed, stored = getMillis(), false
      return
    end
    local p = pad()
    if pressed ~= nil and not stored and saved ~= nil and p ~= nil then p:notify("pick", saved) end
    pressed = nil
    drawn()
  end
end

function update()
  if pressed == nil or stored then return end
  local p = pad()
  if p == nil then return end
  local t = math.min(1, (getMillis() - pressed) / (HOLD * 1000))
  local to = {p.color.r, p.color.g, p.color.b}
  if t < 1 then
    if saved ~= nil then
      self.color = Color(saved[1] + (to[1] - saved[1]) * t, saved[2] + (to[2] - saved[2]) * t, saved[3] + (to[3] - saved[3]) * t)
    end
    return
  end
  stored, saved = true, to
  drawn()
  p:notify("store", self.tag)
end

function onReceiveOSC(message)
  if string.lower(message[1]) ~= string.lower(self.tag or "") then return false end
  local arg = message[2][1]
  local r, g, b = string.match(tostring(arg ~= nil and arg.value or ""), "^#(%%x%%x)(%%x%%x)(%%x%%x)$")
  if r ~= nil then saved = {tonumber(r, 16) / 255, tonumber(g, 16) / 255, tonumber(b, 16) / 255} end
  if pressed == nil or stored then drawn() end
  return true
end

function onReceiveNotify(key, value)
  if key ~= "target" then return end
  pressed = nil
  drawn()
  local p = pad()
  self.visible = p == nil or string.sub(p.tag or "", value[1], value[1]) == "1"
end
""" % {"hold": HOLD_SECONDS}

SWATCH = "_swatch"                      # a colour's button: <pad>_swatch, its panel <pad>_picker_panel (PICKS)
SWATCH_SCRIPT = """\
-- A colour's button for MagicLumenSynth, <pad>_swatch: drawn in the colour its pad shows, which the
-- pad tells it (COLOUR_PAD_SCRIPT, notify "shown" {saturation, r, g, b}), filled whether it is
-- pressed or not. A press shows or hides the panel its picker is in, <pad>_picker_panel, which the
-- top bar is told of as it opens, to close it (BAR_SCRIPT). The tab row's "target" {t, ...} closes
-- the panel, is passed on to what is in it, and hides the button, with its name, where its pad is.
local quiet = false

local function part(suffix) return self.parent:findByName((string.gsub(self.name, "_swatch$", "")) .. suffix) end

function onValueChanged(key)
  if key == "x" then
    if quiet then return end
    quiet = true
    self.values.x = 1
    quiet = false
  elseif key == "touch" and self.values.touch then
    local p, bar = part("_picker_panel"), root:findByName("bar")
    if p == nil then return end
    p.visible = not p.visible
    if p.visible and bar ~= nil then bar:notify("opened", p.name) end
  end
end

function onReceiveNotify(key, value)
  if key == "shown" then
    self.color = Color(value[2], value[3], value[4])
    return
  end
  local p = part("_picker_panel")
  if key ~= "target" or p == nil then return end
  p.visible = false
  local children = p.children
  for i = 1, #children do children[i]:notify("target", value) end
  local pad = p:findByName((string.gsub(self.name, "_swatch$", "")))
  self.visible = pad == nil or string.sub(pad.tag or "", value[1], value[1]) == "1"
  local l = part("_name")
  if l ~= nil then l.visible = self.visible end
end
"""

PICKER_MAX = 300                        # a colour picker's width in its panel: four of its saved colours a line
SATURATION_W = 44


def colour_nodes(name, slot, frame, colour, text, follow=None, picker=True):
    """A colour's control in `frame`, its name's label under it (`text` None: none, as in a panel
    with a heading): a pad (COLOUR_PAD_SCRIPT); a `picker` (#867) with its saturation's fader at
    its right, <name>_sat, and the patch's saved
    colours in two lines under both, <name>_colour1 on."""
    x, y, w, h = frame
    pad, shown = frame, [prop("visible", "b", slot.params[0] is not None)]
    parts = []
    if picker:
        high = max(TOUCH, min(BUTTON, (h - 2 * GAP) // 4))      # a saved colour's, no more than half of the picker's all
        side = min(SATURATION_W, (w - GAP) // 3)
        over = h - 2 * (high + GAP)
        pad = (x, y, w - side - GAP, over)
        parts.append(node("FADER", name + "_sat", (x + w - side, y, side, over),
                          [prop("color", "c", colour), prop("orientation", "i", 0), prop("script", "s", SATURATION_SCRIPT)] + shown,
                          values=value("x", 1) + value("touch", "false")))
        step, line = (w + GAP) / (saved_colours.COUNT // 2), high + GAP
        for k in range(saved_colours.COUNT):
            row, column = divmod(k, saved_colours.COUNT // 2)
            left, right = round(x + column * step), round(x + (column + 1) * step) - GAP
            address = saved_colours.ADDRESS.format(number=k + 1)
            parts.append(node("BUTTON", f"{name}_colour{k + 1}", (left, y + over + GAP + row * line, right - left, high),
                              [prop("color", "c", colour), prop("buttonType", "i", 0), prop("tag", "s", address),
                               prop("script", "s", SAVED_COLOUR_SCRIPT)] + shown,
                              values=value("x", 1) + value("touch", "false"), messages=osc(address, "ANY", receive=True, send=False)))
    word = "colour:" + "|".join(a or "-" for a in slot.addresses())
    return [node("XY", name, pad, _shared_props(slot, colour, word=word) + _script(slot, COLOUR_PAD_SCRIPT),
                 values=value("x", 0) + value("y", 0.5) + value("touch", "false"),
                 messages=_blocks(slot.addresses(), lambda a, on: osc(a, "ANY", receive=True, send=False, enabled=on))),
            *parts, *([] if text is None else [_under(name, text, (x, y + h, w, LABEL_H), follow)])]


ROCKER_HOLD_MS = 400                    # a zoom rocker's button repeats once held this long
ROCKER_GAP = 2                          # between its two buttons
ROCKER_SCRIPT = """\
-- A zoom rocker's button for MagicLumenSynth (#688), which nudges a value up or down: the tag is
-- "rocker <fader> <step> <repeat>". A press moves the fader named <fader>, beside it, by <step> of
-- its range (its sign the way), and again every <repeat> ms (0: never) once held HOLD ms. The
-- fader, which takes no touch, sends the value and shows it, and stops at its ends. On a page
-- several Groups share, the tab row's notify "target" {t, n, r, g, b} gives it tab t's colour and
-- hides it, with its sign, for a Group without the fader (the fader's tag's mask, TARGET_SCRIPT's).
local HOLD = %(hold)d
local name, step, every = nil, 0, 0
local due = nil                         -- when a held button nudges again

local function fader()
  if name == nil then
    name, step, every = string.match(self.tag or "", "^rocker (%%S+) (%%S+) (%%S+)")
    step, every = tonumber(step) or 0, tonumber(every) or 0
  end
  if name == nil then return nil end
  return self.parent:findByName(name)
end

local function nudge()
  local f = fader()
  if f ~= nil then f.values.x = math.max(0, math.min(1, f.values.x + step)) end
end

function onValueChanged(key)
  if key ~= "x" then return end
  if self.values.x > 0.5 then
    nudge()
    due = getMillis() + HOLD
  else
    due = nil
  end
end

function update()
  if due == nil or every <= 0 then return end
  local now = getMillis()
  if now < due then return end
  nudge()
  due = now + every
end

function onReceiveNotify(key, value)
  if key ~= "target" then return end
  local f = fader()
  if value[3] ~= nil then self.color = Color(value[3], value[4], value[5]) end
  local has = f == nil or string.sub(f.tag or "", value[1], value[1]) == "1"
  self.visible = has
  local l = self.parent:findByName(self.name .. "_label")
  if l ~= nil then l.visible = has end
end
""" % {"hold": ROCKER_HOLD_MS}


def rocker(fader, frame, colour, step, repeat, lying, visible=True):
    """A zoom rocker's two buttons (ROCKER_SCRIPT) for the fader named `fader`, in `frame`: up
    (<fader>_up, "+") over down (<fader>_down, "\u2212"), or `lying`, down at the left of up; each
    nudges by `step` of the fader's range and repeats every `repeat` s while held. Each button,
    then its sign."""
    x, y, w, h = frame
    if lying:
        half = (w - ROCKER_GAP) // 2
        places = (("_up", "+", (x + w - half, y, half, h), step), ("_down", "\u2212", (x, y, half, h), -step))
    else:
        half = (h - ROCKER_GAP) // 2
        places = (("_up", "+", (x, y, w, half), step), ("_down", "\u2212", (x, y + h - half, w, half), -step))
    out = []
    for suffix, text, place, by in places:
        name = fader + suffix
        out += [node("BUTTON", name, place, [prop("color", "c", colour), prop("buttonType", "i", 0), prop("visible", "b", visible),
                                             prop("tag", "s", f"rocker {fader} {by:g} {round(repeat * 1000)}"),
                                             prop("script", "s", ROCKER_SCRIPT)],
                     values=value("x", 0) + value("touch", "false")),
                label(name + "_label", text, place, 22, visible=visible)]
    return out


WHEEL_BAR = 6                           # how thick the bar is that shows a wheel's or a zoom rocker's value beside it
# A PTZ camera's positions the generator makes zoom rockers (is_camera_rocker): how much of its range a
# press moves each, sharp being finer to find than a framing. Once, however long it is held (the
# maintainer's choice, until a hold is tuned): held steps pile up on a slow lens, which then runs on after
# the finger lifts (measured on the Tongveo: 1.3 s after a 2 s hold, even at its zoom's own pace).
CAMERA_ROCKERS = {"zoom": 0.02, "focus": 0.005}
WHEEL_LINES = 24                        # the lines across a wheel in TouchOSC (a fader's grid; the page draws its own, turning)
WHEEL_SCRIPT = """\
-- A wheel for MagicLumenSynth (#688): an endless control seen edge-on, dragged along its length
-- as a scroll wheel is. It is a fader whose own value is only where the finger is: the tag is
-- "wheel <fader> <sensitivity> <1: a double tap resets>", and each move of the finger nudges the
-- fader named <fader>, beside it, by the distance moved times <sensitivity> (how much of the
-- value's range a drag from one end of the wheel to the other covers). That fader, which takes no
-- touch, sends the value and shows it, and stops at its ends: the wheel has no position of its
-- own and no end, and let go its handle goes back to its middle.
-- The first value of a touch is where the finger landed, which moves nothing: TouchOSC jumps a
-- fader there, after the touch begins or just before it (within JUMP ms, as DOUBLE_TAP_SCRIPT finds).
-- Two taps (each a touch of at most TAP ms that travels no more than STILL, the second starting
-- within GAP ms of the first's end) reset the parameter the fader plays now: <its address>/reset,
-- the address from the fader's own tag's "reset:" word for its first enabled block of messages
-- (DOUBLE_TAP_SCRIPT's). A tap moves no value, so there is nothing to put back first.
-- On a page several Groups share, the tab row's notify "target" {t, n, r, g, b} gives it tab t's
-- colour and hides it for a Group without the fader (the fader's tag's mask, TARGET_SCRIPT's).
local TAP, GAP, STILL, JUMP = %(tap)d, %(gap)d, %(still)s, 40
local name, sensitivity, resets = nil, 0, false
local last = nil                        -- where the finger was, once it has landed
local jumped = -1000                    -- when the wheel's value last changed with no finger on it
local down, tapped, travelled = nil, nil, 0
local quiet = false

local function fader()
  if name == nil then
    local s, r
    name, s, r = string.match(self.tag or "", "^wheel (%%S+) (%%S+) (%%S+)")
    sensitivity, resets = tonumber(s) or 0, r == "1"
  end
  if name == nil then return nil end
  return self.parent:findByName(name)
end

local function reset()
  local f = fader()
  if f == nil or not resets then return end
  local list = string.match(f.tag or "", "reset:(%%S+)")
  local i = 0
  for address in string.gmatch(list or "", "[^|]+") do
    i = i + 1
    local m = f.messages.OSC[i]
    if address ~= "-" and m ~= nil and m.enabled then
      sendOSC(address .. "/reset")
      return
    end
  end
end

local function touched(on)
  local now = getMillis()
  if on then
    down, travelled, last = now, 0, nil
    if now - jumped < JUMP then last = self.values.x end       -- it jumped to the finger before the touch
    return
  end
  local tap = down ~= nil and now - down <= TAP and travelled <= STILL
  if not tap then
    tapped = nil
  elseif tapped ~= nil and down - tapped <= GAP then
    tapped = nil
    reset()
  else
    tapped = now
  end
  down, last = nil, nil
  quiet = true
  self.values.x = 0.5
  quiet = false
end

function onValueChanged(key)
  if key == "touch" then
    touched(self.values.touch)
  elseif key == "x" and not quiet then
    local x = self.values.x
    if not self.values.touch then
      jumped = getMillis()
    elseif last == nil then
      last = x
    else
      local f = fader()
      local by = x - last
      last, travelled = x, travelled + math.abs(by)
      if f ~= nil then f.values.x = math.max(0, math.min(1, f.values.x + by * sensitivity)) end
    end
  end
end

function onReceiveNotify(key, value)
  if key ~= "target" then return end
  local f = fader()
  if value[3] ~= nil then self.color = Color(value[3], value[4], value[5]) end
  self.visible = f == nil or string.sub(f.tag or "", value[1], value[1]) == "1"
end
""" % {"tap": TAP_MS, "gap": DOUBLE_TAP_MS, "still": TAP_STILL}


def wheel(fader, frame, colour, sensitivity, lying, reset=True, visible=True):
    """A wheel (WHEEL_SCRIPT) for the fader named `fader`: <fader>_wheel, a fader with no bar whose
    script nudges that one by `sensitivity` of its range for a drag from end to end; `lying`,
    across. `reset`: two taps reset what the fader plays."""
    return node("FADER", fader + "_wheel", frame,
                [prop("color", "c", colour), prop("orientation", "i", 1 if lying else 0), prop("bar", "b", False),
                 prop("gridSteps", "i", WHEEL_LINES), prop("visible", "b", visible),
                 prop("tag", "s", f"wheel {fader} {sensitivity:g} {int(bool(reset))}"), prop("script", "s", WHEEL_SCRIPT)],
                values=value("x", 0.5) + value("touch", "false"))


AUTO_SCRIPT = """\
-- A camera's focus while its autofocus is on, for MagicLumenSynth (#865): a shade over the focus
-- control, <control>_auto, with the word AUTO on it, <control>_auto_label, shown while the camera
-- focuses for itself, so that turning the control does nothing. Touches pass through it. The tag
-- "auto:<address>=<1 or 0>|...|-" gives, for each tab its page plays, the focus mode's address and
-- whether it was auto as the layout was made ("-": no such control on that tab). Its messages, one
-- for each address, only receive; the tab row's "target" {t, ...} switches tabs.
local modes, autos, active = nil, {}, 1

local function parse()
  modes = {}
  local list = string.match(self.tag or "", "auto:(%S+)")
  for entry in string.gmatch(list or "", "[^|]+") do
    local address, on = string.match(entry, "^(.-)=(%d)$")
    modes[#modes + 1] = string.lower(address or "-")
    autos[#modes] = on == "1"
  end
end

local function show()
  local on = autos[active] == true
  self.visible = on
  local l = self.parent:findByName(self.name .. "_label")
  if l ~= nil then l.visible = on end
end

function init()
  parse()
  show()
end

function onReceiveNotify(key, value)
  if key ~= "target" then return end
  if modes == nil then parse() end
  active = value[1]
  show()
end

function onReceiveOSC(message)
  if modes == nil then parse() end
  local path, arg = string.lower(message[1]), message[2][1]
  local ours = false
  for t, address in ipairs(modes) do
    if path == address then
      ours = true
      if arg ~= nil then autos[t] = string.lower(tostring(arg.value)) == "auto" end
    end
  end
  if ours then show() end
  return ours
end
"""


def auto_shade(name, slot, frame):
    """What says that a camera focuses for itself, over the control `name` of `slot` at `frame`
    (AUTO_SCRIPT), clear of its name in its foot; [] for a control that plays no camera's focus."""
    modes = [ip[0].manifest.parameter(f"{ip[1].id}_mode") if is_camera_rocker(ip) else None for ip in slot.params]
    modes = [p if p is not None and "auto" in (p.choices or ()) else None for p in modes]
    if not any(modes):
        return []
    entries = [None if p is None else (PARAM_ADDRESS.format(instance=ip[0].id, param=p.id), ip[0].values.targets[p.id] == "auto")
               for p, ip in zip(modes, slot.params)]
    word = "auto:" + "|".join("-" if e is None else f"{e[0]}={int(e[1])}" for e in entries)
    shown = entries[0] is not None and entries[0][1]
    x, y, w, h = frame
    room = (x, y, w, h - LABEL_H)
    return [node("BOX", name + "_auto", room, [prop("color", "c", SHADE), prop("background", "b", True), prop("outline", "b", False),
                                               prop("interactive", "b", False), prop("visible", "b", shown),
                                               prop("tag", "s", word), prop("script", "s", AUTO_SCRIPT)],
                 messages="".join(osc(a, "ANY", receive=True, send=False) for a in dict.fromkeys(e[0] for e in entries if e))),
            label(name + "_auto_label", "AUTO", room, 12, visible=shown)]


def is_camera_rocker(ip):
    """Whether `ip`, an (instance, parameter), is a PTZ camera's zoom or focus position (the PTZ
    module's, NDI In's): one with a speed and a mode beside it. The generator makes it a zoom rocker."""
    if ip is None or ip[1].id not in CAMERA_ROCKERS or ip[1].type != "float":
        return False
    return all(ip[0].manifest.parameter(f"{ip[1].id}_{part}") is not None for part in ("speed", "mode"))


def wheel_frames(frame, lying):
    """Where a wheel or a zoom rocker standing at `frame` has its parts: (the value's bar along its
    side, the room left for what is touched), a wheel `lying` across having the bar under it."""
    x, y, w, h = frame
    if lying:
        return (x, y + h - WHEEL_BAR, w, WHEEL_BAR), (x, y, w, h - WHEEL_BAR - 1)
    return (x + w - WHEEL_BAR, y, WHEEL_BAR, h), (x, y, w - WHEEL_BAR - 1, h)


def is_spring(ip):
    """Whether a fader of `ip`, an (instance, parameter), springs back (SPRING_SCRIPT)."""
    return ip is not None and ip[1].id in SPRINGS and ip[1].type == "float"


def spring_word(entries):
    """SPRING_SCRIPT's tag word: for each block of a fader's messages its (instance, parameter), or None."""
    return "spring:" + "|".join("-" if ip is None else PARAM_ADDRESS.format(instance=ip[0].id, param=ip[1].id)
                                for ip in entries)


def joystick(ip):
    """The speed parameter (instance, parameter) that drives `ip` as a joystick (#668): a PTZ
    head's pan or tilt (the PTZ module's, NDI In's) with a speed and a "speed" mode, else None."""
    if ip is None or ip[1].id not in XY_PAIRS and ip[1].id not in XY_PAIRS.values():
        return None
    inst, pid = ip[0], ip[1].id
    speed, mode = inst.manifest.parameter(f"{pid}_speed"), inst.manifest.parameter(f"{pid}_mode")
    if speed is None or speed.type != "float" or mode is None or "speed" not in (mode.choices or ()):
        return None
    return inst, speed


def joystick_word(entries):
    """JOYSTICK_SCRIPT's tag word: for each block of a pad's messages its (X, Y) (instance,
    parameter) pair, a pan and its tilt (or None: "-"), as their speeds' and modes' addresses."""
    def addresses(xy):
        if xy is None:
            return "-"
        out = [PARAM_ADDRESS.format(instance=ip[0].id, param=f"{ip[1].id}_{suffix}")
               for suffix in ("speed", "mode") for ip in xy]
        return ",".join(out)
    return "joystick:" + "|".join(addresses(e) for e in entries)


def is_joystick(xs, ys):
    """Whether every pair of a pad's (X, Y) params is a pan and its tilt that drive as a joystick."""
    pairs = [(a, b) for a, b in zip(xs, ys) if a is not None]
    return bool(pairs) and all(joystick(a) and joystick(b) for a, b in pairs)


def xy_pair(a, b):
    """Whether parameters `a` and `b` (each (instance, parameter)) are an X and its Y, one XY pad
    (docs/touchosc-style.md): floats of one instance whose ids differ only in a last x and y
    (position_x and position_y, dx and dy, iMouse.x and iMouse.y), or a pan and its tilt."""
    if a is None or b is None or a[0].id != b[0].id or a[1].type != "float" or b[1].type != "float":
        return False
    m = XY.match(a[1].id)
    return bool(m and m.group(2) == "x" and b[1].id == m.group(1) + "y") or XY_PAIRS.get(a[1].id) == b[1].id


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


def _kind(inst, p):
    return "inputs" if (is_bus_router(inst) and p.id in BUS_INPUTS) or _crosspoint(inst, p) else p.type


class Slot:
    """One control: `params`, its (instance, parameter) for each tab or Group its page plays
    (None for one without it; a single entry on a page that plays one). `names`: for each, where
    its text comes from a name feedback sends (#526), (that label's address, the name, the text
    before it in `text`), else None; None when no text of it does (the Perform view's own names).
    `member`: the instance whose card it is on, if not its first target's (_aligned).
    `reveal`: whether its Control has Reveal in Mask's place (_Patch.marked).
    `switch`: the instance whose Bypass its picks lift (groups.py, "switches"), or None.
    `lift`: on a card with such a row, (that instance, the row's key, the module the card is named after)."""

    reveal = False
    popout = False                      # a choice as one button that opens its choices (_popped)
    whose = None                        # its module's name, on a choice named as another module's in its Group (_whose)
    card = None                         # the instance its card is named after, where not its own
    switch = lift = None
    row = None                          # a Bypass's: the row that lifts it

    def __init__(self, key, text, params, names=None, member=None):
        self.key, self.text, self.params, self.names, self.member = key, text, params, names, member

    @property
    def present(self):
        return [ip for ip in self.params if ip is not None]

    @property
    def kind(self):
        return _kind(*self.present[0])

    def addresses(self, suffix=""):
        return [None if ip is None else PARAM_ADDRESS.format(instance=ip[0].id, param=ip[1].id) + suffix
                for ip in self.params]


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


def _common(texts):
    """What the texts of one control on a shared page say alike: "1 X" and "2 X", "X"."""
    words = [t.split() for t in texts if t]
    same = []
    while words and all(len(w) > len(same) for w in words) and len({w[-1 - len(same)] for w in words}) == 1:
        same.insert(0, words[0][-1 - len(same)])
    return " ".join(same) or (texts[0] if texts else "")


def _short_names(names):
    """Names without what they share in front: "Side A", "Side B" → "A", "B"."""
    if len(names) < 2:
        return names
    words = [n.split() for n in names]
    k = 0
    while all(len(w) > k + 1 for w in words) and len({w[k] for w in words}) == 1:
        k += 1
    return [" ".join(w[k:]) for w in words]


class _StillValues:
    """What a layout reads of an instance's values (params.Values): as set, and their Ranges."""
    __slots__ = ("targets", "ranges")
    range, coerce = Values.range, Values.coerce

    def __init__(self, values):
        self.targets, self.ranges = dict(values.targets), dict(values.ranges)


class Still:
    """What a layout reads of a running instance (graph.Instance), copied, so that no frame, edit or
    control message changes it while the layout is made off the Host's lock. Only its manifest is
    shared: a manifest never changes (an instance that changes takes another). It has nothing else, so
    that reading more of an instance fails until it is copied here too."""
    __slots__ = ("id", "manifest", "name", "wires", "extra", "values")

    def __init__(self, inst):
        self.id, self.manifest, self.name = inst.id, inst.manifest, inst.name
        self.wires, self.extra, self.values = dict(inst.wires), plain_copy(inst.extra), _StillValues(inst.values)


def snapshot(host):
    """(patch, {id: Still}, the patch as saved) of a Host's running patch, all as of one moment: what
    xml_for_patch makes a layout of, off the Host's lock (#894). None without a patch."""
    def taken():
        if host.graph is None:
            return None
        return host.patch(), {i: Still(inst) for i, inst in host.graph.instances.items()}, host.saved_patch()
    return host.read(taken)


class _Patch:
    """What the plan reads of the patch: its Groups, who is in which, and what feeds what."""

    def __init__(self, patch, instances, saved=None, thumbs=False):
        self.patch, self.instances = patch, instances
        self.thumbs = thumbs                    # the served layout's: buttons name their pictures (#768)
        self.saved = {i.get("id"): i.get("params") for i in (patch if saved is None else saved).get("instances", [])
                      if isinstance(i, dict)}     # the patch as saved's values, by instance (#652)
        self.groups = list(groups.of(patch))
        self.group_of = {m: g["id"] for g in self.groups for m in g.get("members", [])}
        self.by_id = {g["id"]: g for g in self.groups}
        self.wires = patch.get("wires", [])
        self.reveals = {tuple(c["param"]) for g in self.groups for c in g.get("controls", []) if groups.reveals(c)}
        self.switches = {}                      # a switching row's parameter -> the instance whose Bypass it lifts
        self.lifts = {}                         # the row's module and that instance, one card -> its Slot.lift
        for g in self.groups:
            for iid, pid in (c["param"] for c in g.get("controls", []) if groups.switches(c)):
                if iid not in instances or instances[iid].manifest.parameter(pid) is None:
                    continue
                mixers = {w["to"][0] for w in self.wires if w["from"][0] == iid and w["to"][0] in g["members"]
                          and w["to"][0] in instances and instances[w["to"][0]].manifest.id == "mixer"}
                over = mixers.pop() if len(mixers) == 1 else iid
                self.switches[(iid, pid)] = instances[over]
                self.lifts[iid] = self.lifts[over] = (instances[over], f"{iid}_{pid}", iid)
        self.control_names = {tuple(c["param"]): str(c.get("name") or groups.readable(c["id"]))
                              for g in self.groups for c in g.get("controls", [])}
        self.short_of = short_labels.labels(short_labels.of_patch(patch), self.groups, patch.get("name"))
        self.placed = {(c["param"][0], c["param"][1]) for g in self.groups for c in g.get("controls", [])   # #654
                       if groups.touchosc_page(c) in self.by_id and groups.touchosc_page(c) != g["id"]}

    def controls_on(self, g):
        """The Controls laid out on Group g's page: its own but those another Group's page takes
        ("touchosc_page", #654: the Composition's Logo blend on the Logo page), then those of other
        Groups that its page takes, in patch order, their ids told apart by their Group's."""
        def page(c):
            p = groups.touchosc_page(c)
            return p if p in self.by_id else None
        own = [c for c in g.get("controls", []) if page(c) in (None, g["id"])]
        return own + [{**c, "id": f"{o['id']}_{c['id']}"} for o in self.groups if o is not g
                      for c in o.get("controls", []) if page(c) == g["id"]]

    def marked(self, slot):
        """`slot`, told whether its Control has Reveal in Mask's place, whose Bypass its picks lift, and
        the card it is on where a switching row's Mixer shares its module's."""
        if len(slot.params) == 1 and slot.params[0] is not None:
            inst, p = slot.params[0]
            slot.switch = self.switches.get((inst.id, p.id))
            slot.lift = self.lifts.get(inst.id)
            if slot.lift is not None:
                slot.member = slot.card = slot.lift[2]
        slot.reveal = any((ip[0].id, ip[1].id) in self.reveals for ip in slot.present)
        return slot

    def named(self, ip):
        """A Control's parameter (instance, parameter)'s label as feedback sends it (Host._labels):
        (its address, its Control's name, ""), or None for one that isn't a Control."""
        if ip is None or (ip[0].id, ip[1].id) not in self.control_names:
            return None
        return PARAM_ADDRESS.format(instance=ip[0].id, param=ip[1].id) + LABEL, self.control_names[(ip[0].id, ip[1].id)], ""

    def resolve(self, iid, pid):
        inst = self.instances.get(iid)
        p = inst.manifest.parameter(pid) if inst is not None else None
        return None if p is None else (inst, p)

    def saved_norm(self, ip):
        """A float's value in the patch as saved, 0..1 as its /norm takes it: its control's TouchOSC
        default, where the host's reset puts it (#652). Where it is now for one the patch as saved
        hasn't (an instance added since); 0 for None."""
        if ip is None:
            return 0
        inst, p = ip
        v = inst.manifest.current_ids(self.saved.get(inst.id)).get(p.id) if inst.id in self.saved else None
        v = inst.values.coerce(p, [v]) if v is not None else None
        v = inst.values.targets[p.id] if v is None else v
        try:
            n = to_norm(p, v, inst.values.range(p))
        except (TypeError, ValueError, ZeroDivisionError):
            return 0
        return round(min(max(n, 0.0), 1.0), 6)

    def saved_y(self, ip):
        """saved_norm, as an XY pad stands for it as its Y."""
        n = self.saved_norm(ip)
        return round(1 - n, 6) if turned(ip) else n

    def short(self, iid):
        """An instance's or Group's short label (#581), as feedback sends it (Host._short_labels)."""
        return self.short_of.get(iid, iid)

    def shorts(self, ids):
        """The `follow` names (followed) of each id's short label, None for none: (its feedback
        address, the short label, "")."""
        return [None if i is None else (SHORT_LABEL.format(instance=i), self.short(i), "") for i in ids]

    def source_name(self, iid, port):
        """What feeds `port` of `iid`: a Matrix output's label (routers.source_name, #551), else
        the Group its source is in, or, inside the same Group (or none), the source's name
        (without the Group's name in front)."""
        inst = self.instances.get(iid)
        if inst is None or port not in inst.wires:
            return None
        return routers.shown_input_label(inst, port, self.instances, self.groups,     # as feedback
                                         self.patch.get("name"))                             # sends it (#526)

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

    def chains(self, g, pickers):
        """A source chain per picker: the picker, then each member it feeds alone, in turn (a
        Group's source 1: its picker, colour, geometry; the Mixer fed by both sources ends it)."""
        members, inside = set(g["members"]), set(g["members"]) | set(pickers)
        out = []
        for r in pickers:
            chain, cur = [r], r
            while True:
                nxt = {w["to"][0] for w in self.wires if w["from"][0] == cur and w["to"][0] in members}
                if len(nxt) != 1:
                    break
                m = nxt.pop()
                if m in chain or len({w["from"][0] for w in self.wires if w["to"][0] == m and w["from"][0] in inside}) != 1:
                    break
                chain.append(m)
                cur = m
            out.append(chain)
        return out


def picked_chains(pp, g):
    """(a Bus router of Group g, [each of its inputs' chain: its member ids, in signal order]) where
    one of g's Bus routers picks between chains of its members (#889), else None. Told by the wiring
    alone. An input's chain is every member its picture runs through: a member two inputs use is in
    both their chains, and an input nothing of the Group's feeds has an empty one, so no way of wiring
    one effect takes the others' panels away. It picks between effects when two chains or more take a
    picture from outside themselves (a picker of clips or of cameras, which take none, doesn't)."""
    members = set(g.get("members", []))
    into, out_of = {}, {}
    for w in pp.wires:
        into.setdefault(w["to"][0], []).append(w)
        out_of.setdefault(w["from"][0], set()).add(w["to"][0])

    def plain(iid):
        inst = pp.instances.get(iid)
        return iid in members and inst is not None and not basics(inst)

    def takes_a_picture(chain):
        return any(w["from"][0] not in chain and any(p.id == w["to"][1] and p.kind == "picture" for p in pp.instances[m].manifest.inputs)
                   for m in chain for w in into.get(m, []))
    for rid in g.get("members", []):
        inst = pp.instances.get(rid)
        if inst is None or not is_bus_router(inst):
            continue
        after, step = {rid}, {rid}                  # what the router feeds (the level its picture returns at): no chain's
        while step:
            step = {i for m in step for i in out_of.get(m, ()) if plain(i)} - after
            after |= step
        chains = []
        for n in range(1, routers.inputs_in_use(inst) + 1):
            src = inst.wires.get(routers.input_port(n))
            far, step, k = {}, [src[0]] if src is not None else [], 0     # each member's distance from the router
            while step:
                step = [i for i in dict.fromkeys(step) if plain(i) and i not in after and i not in far]
                far.update((i, k) for i in step)
                step, k = [w["from"][0] for i in step for w in into.get(i, [])], k + 1
            chains.append(sorted(far, key=lambda i: -far[i]))
        if sum(takes_a_picture(c) for c in chains) > 1:
            return rid, chains
    return None


def _chain_panels(pp, g, slots, taken, rank, height=PAGE_H - 2 * MARGIN, width=SIZE[0] - 2 * MARGIN):
    """Group g's page where one of its Bus routers picks between chains (picked_chains, #889):
    (the items of what every chain shares, [(item, frame)] as _arrange's: the router's Program over
    its Preview, the page's full width (room for many chains); under it the rows of the Group's
    other Controls, and at the right a column of its Take over the Group's first blend mode, its
    CHAIN_BLENDS one under another; {"router": its id, "frame": the panels' on the page,
    "chains": [(input, [(item, frame in the panel)])]}), each chain's `slots` laid out alone in the room left, so
    its controls are as big as a page of one chain's would have them; "more": the slots that have no
    room here (a Control of the Group's that isn't a row, what a chain has beyond its panel), for a page
    of their own after this one: one Control too many never costs the others their panels.
    None where there is no such router, or its chains have no Control."""
    found = picked_chains(pp, g)
    if found is None:
        return None
    rid, chains = found
    inside = {m for chain in chains for m in chain}
    shared = [s for s in slots if _member(s) not in inside]
    theirs = [[s for s in slots if _member(s) in chain] for chain in chains]
    if not any(theirs):
        return None
    basic = {s.present[0][1].id: s for s in shared if _member(s) == rid and s.present[0][1].id in BUS_BASICS}
    blend = next((s for s in shared if _blend_mode(s)), None)
    shared = [s for s in shared if s not in basic.values() and s is not blend]
    placed, top = [], MARGIN
    for pid, h in (("program", LINE_H), ("preview", PAIR_H - LINE_H - GAP // 2)):
        if pid in basic:
            placed.append(((pid, basic[pid]), (MARGIN, top, width, h)))
            top += h + GAP // 2
    top += GAP - GAP // 2 if placed else 0
    if blend is not None or "take" in basic:        # the column at the right, down to the page's foot
        x, y, w = MARGIN + width - CHAIN_COLUMN_W, top, CHAIN_COLUMN_W
        width -= CHAIN_COLUMN_W + GAP
        if "take" in basic:
            placed.append((("take", basic["take"]), (x, y, w, LINE_H)))
            y += LINE_H + GAP
        if blend is not None:
            placed.append((("blend", blend), (x, y, w, height + MARGIN - y)))
    lines = [s for s in shared if s.kind == "choice"]
    rows, more = _arrange(lines, PAIR_H * 2, width, taken, rank) if lines else ([], [])      # over the panels: two lines at most
    if any(item[0] not in ("row", "program", "preview", "quantize", "take") for item, _ in rows):
        rows, more = [], lines
    more = more + [s for s in shared if s not in lines]
    placed += [(item, (x, y + top - MARGIN, w, h)) for item, (x, y, w, h) in rows]
    top = max((f[1] + f[3] + top - MARGIN + GAP for _, f in rows), default=top)
    room = height + MARGIN - top
    panels = []

    def fitted(some):
        """`some` laid out in a panel, or None where they don't all stand there at a height to play."""
        items, left = _arrange(some, room, width, taken, rank)
        return None if left or any(item[0] in ("fader", "xy") and f[3] < PANEL_BODY for item, f in items) else items
    for k, mine in enumerate(theirs):
        items = fitted(mine) if mine else []
        if items is None:                           # too many: each that still has room, whatever before it had none
            items, held = [], []
            for s in mine:
                tried = fitted(held + [s])
                if tried is None:
                    more += [s] if s not in more else []
                else:
                    items, held = tried, held + [s]
        panels.append((k + 1, items))
    shown = {id(s) for _, items in panels for item, _ in items for s in item[1:]}
    more = [s for s in more if id(s) not in shown]  # in another chain's panel already
    return placed, {"router": rid, "more": more, "frame": (0, top - MARGIN, width + 2 * MARGIN, room + 2 * MARGIN), "chains": panels}


def _popped_panels(pp, g, slots, chosen, taken, rank):
    """_chain_panels' `chosen` with its choices as dropdowns (_popped); its blend column's stays."""
    blend = [s for _, items in [(0, chosen[0])] for item, _ in items if item[0] == "blend" for s in item[1:]]

    def lay_out(own):
        out = _chain_panels(pp, g, own, taken, rank)
        return [out], out[1]["more"]
    made, _ = _popped(pp, slots, [chosen], chosen[1]["more"], lay_out, keep=blend)
    return made[0]


def _every_item(page):
    """A planned page's items, those of its chains' panels (_chain_panels) with them."""
    return page["items"] + [x for _, items in page.get("panels", {}).get("chains", []) for x in items]


def _router_slots(pp, g, rid, key, shown):
    short = _short(pp.short(rid), g.get("name"))
    out = []
    for pid in BUS_BASICS:
        ip = pp.resolve(rid, pid)
        if ip is not None and (rid, pid) not in shown:
            out.append((f"{key}_{pid}", f"{short} {ip[1].name or _readable(pid)}".strip(), ip))
    return out


def _parts(pp, g, pickers):
    """A Group's slots in parts: ([chain slots per source chain], [(member, its slots)] for the
    rest, in the order of its Controls). Keys match between copies of one design: a chain's by
    place in the chain (m<n>_<parameter>), the rest by Control id; its own Bus routers' basics
    it doesn't show as Controls come last (inner<n>_<parameter>), then Controls of other Groups
    its page takes ("touchosc_page", #654), so a choice among them can be a grid. A Control of one input's port
    (a Compositor's mode3, of layer3) goes with the chain feeding that input (into_<id>), as the
    rig's Layer 2 has its blend mode."""
    controls = [(c, pp.resolve(*c["param"])) for c in pp.controls_on(g) if groups.on_controller(c)]
    controls = [(c, ip) for c, ip in controls if ip is not None]
    shown = {tuple(c["param"]) for c, _ in controls}
    chains = pp.chains(g, pickers)
    in_chain = {m for ch in chains for m in ch}
    chain_slots = []
    for ch in chains:
        slots = [(f"m0_{ip[1].id}", ip[1].name or _readable(ip[1].id), ip)
                 for _, _, ip in _router_slots(pp, g, ch[0], "m0", shown)]
        slots += [(f"m{ch.index(c['param'][0])}_{c['param'][1]}", c.get("name") or _readable(c["id"]), ip)
                  for c, ip in controls if c["param"][0] in ch[1:]]
        chain_slots.append(slots)
    feeds = {tuple(w["to"]): w["from"][0] for w in pp.wires}
    of_port = set()
    for c, ip in controls:
        port = ip[1].port
        src = feeds.get((ip[0].id, f"{port[2]}{port[1]}")) if port is not None and port[2] else None
        k = next((k for k, ch in enumerate(chains) if src in ch), None)
        if k is not None and c["param"][0] not in in_chain:
            chain_slots[k].append((f"into_{port[0]}", c.get("name") or _readable(c["id"]), ip))
            of_port.add(c["id"])
    rest, members = [], set(g.get("members", []))

    def add(theirs):                                # its members' Controls, or another Group's (theirs)
        for c, ip in controls:
            if c["param"][0] not in in_chain and c["id"] not in of_port and (c["param"][0] not in members) == theirs:
                if rest and rest[-1][0] == c["param"][0]:
                    rest[-1][1].append((c["id"], c.get("name") or _readable(c["id"]), ip))
                else:
                    rest.append((c["param"][0], [(c["id"], c.get("name") or _readable(c["id"]), ip)]))
    add(False)
    inner = [m for m in g.get("members", []) if m in pp.instances and is_bus_router(pp.instances[m])]
    for n, rid in enumerate(inner, 1):
        slots = _router_slots(pp, g, rid, f"inner{n}", shown)
        if slots:
            rest.append((rid, slots))
    add(True)                                       # another Group's Controls its page takes (#654): last
    return chain_slots, rest


def _level_only(run):
    """Whether a member's run of Controls is one Effect's level alone (its Mix, or the parameter that
    rests it: a Blur's Amount): a page of one member and such levels after it (a Kaleidoscope and
    its Blur, as the rig's Kaleido page has Fast Blur, #589) keeps that member's tab name."""
    if len(run) != 1:
        return False
    inst, p = run[0][2]
    return inst.manifest.mix and p.id in (MIX.id, inst.manifest.rests)


def _signature(slots):
    return tuple((key, _kind(*ip)) for key, _, ip in slots)


def _chain_design(slots):
    """A chain's design, without the Controls of the input it feeds (into_<id>): chains alike but
    for those share a page, the Controls greyed for a chain without them."""
    return _signature([s for s in slots if not s[0].startswith("into_")])


def _alike(a, b):
    """Whether two Groups' signatures are one design, one copy edited since: at least half of the
    larger's Controls the same, not counting the source pickers' own (m0_<parameter>), which any
    Group fed by a Bus router has."""
    a, b = ({s for s in x if not s[0].startswith("m0_")} for x in (a, b))
    return 2 * len(a & b) >= max(len(a), len(b))


def _aligned(rests, rank, members):
    """The copies' `rests` (_parts') told apart by the same keys, where one copy was edited (an effect
    removed, added or replaced): (the first copy's runs with the other copies' own Controls among
    them, [each copy's slots], rank). A Control matches the first copy's of the same id, module and
    parameter, else of the same module and parameter (an effect replaced by a new one of its module,
    its Controls' ids new), else of the same id and kind. A Control only another copy has goes on
    the card of its instance's counterpart, or on one of its own in its copy's signal order. The runs
    come in signal order, then those of instances not among the copies' `members` (#654)."""
    if all(_signature([s for _, run in rest for s in run]) == _signature([s for _, run in rests[0] for s in run])
           for rest in rests):
        return rests[0], [[s for _, run in rest for s in run] for rest in rests], rank
    order, rank, entries, copies = rank, dict(rank), [], []     # entries: [key, text, ip, its card's member]

    def what(ip):
        return ip[0].manifest.id, ip[1].id
    for rest in rests:
        slots = [(m, key, text, ip) for m, run in rest for key, text, ip in run]
        match, free = {}, list(entries)
        for same in (lambda e, key, ip: e[0] == key and what(e[2]) == what(ip),
                     lambda e, key, ip: what(e[2]) == what(ip),
                     lambda e, key, ip: e[0] == key and _kind(*e[2]) == _kind(*ip)):
            for n, (_, key, _, ip) in enumerate(slots):
                found = None if n in match else next((e for e in free if same(e, key, ip)), None)
                if found is not None:
                    match[n] = found
                    free.remove(found)
        card = {}                                   # this copy's members: the cards their Controls are on
        for n, e in sorted(match.items()):
            card.setdefault(slots[n][0], e[3])
        for m in sorted({m for m, *_ in slots} - set(card), key=lambda m: order.get(m, len(order))):
            if rests[0] is not rest and m in order:     # after the card of what comes before it in its copy
                before = [c for c in card if c in order and order[c] < order[m]]
                at = math.floor(rank.get(card[max(before, key=order.get)], 0)) if before else -1
                rank[m] = at + (order[m] + 1) / (len(order) + 2)
            card[m] = m
        mine, taken = [], {e[0] for e in entries}
        for n, (m, key, text, ip) in enumerate(slots):
            if n not in match:
                k = key
                while k in taken:
                    k += "_"
                taken.add(k)
                match[n] = [k, text, ip, card[m]]
                entries.append(match[n])
            mine.append((match[n][0], text, ip))
        copies.append(mine)
    runs = {}
    for key, text, ip, m in entries:
        runs.setdefault(m, []).append((key, text, ip))
    return sorted(runs.items(), key=lambda r: (r[0] not in members, rank.get(r[0], len(rank)))), copies, rank


# --- Fitting a page

def _steps(slot, bypassed=False):
    """A row's steps, [(choice, text)]: a Router's inputs numbered, else its parameter's choices;
    `bypassed`: but OFF, which its Bypass button picks (_offable)."""
    inst, p = slot.present[0]
    if slot.kind == "inputs":
        n = max(_inputs_in_use(i) for i, _ in slot.present)
        return [(str(k), str(k)) for k in range(1, n + 1)]
    choices = [c for c in p.choices if c not in p.retired_choices and not ((bypassed or slot.switch) and c == OFF)]
    if "luma_mask" in choices:                      # a blend mode: BLEND_STEPS, in their order
        # the Mixer's crossfader keeps its five: its 50 modes (#811) differ only on Linear and Equal power
        steps = [masks.REVEAL if c == "mask" and slot.reveal and masks.REVEAL in choices else c for c in BLEND_STEPS]
        choices = [c for c in steps if c in choices and not (inst.manifest.id == "mixer" and c.endswith("_50"))]
    return [(c, SHORT.get(c, _readable(c))) for c in choices]


def _offable(slot):
    """Whether a row of choices starts with OFF (Geometry's Mirror): as a group's own grid, its
    other choices make the grid and OFF is a Bypass beside its name (the maintainer's choice)."""
    if slot.kind != "choice" or not slot.present or slot.switch:
        return False
    p = slot.present[0][1]
    return bool(p.choices) and p.choices[0] == OFF and OFF not in p.retired_choices


def _blend_mode(slot):
    """Whether a row of choices is a blend mode's (BLEND_STEPS)."""
    return slot.kind == "choice" and bool(slot.present) and "luma_mask" in slot.present[0][1].choices


def _quantize(slot):
    """Whether a row of choices is a Router's or a Matrix's Quantize: on a line, unnamed and narrow (#727)."""
    return slot.kind == "choice" and bool(slot.present) and slot.present[0][1].id == "quantize"


def _row_width(slot, full, named=True):
    steps = len(_steps(slot))
    if _quantize(slot):                             # Now, Beat, Bar: no name, its steps a touch target each
        return min(full, steps * QUANTIZE_STEP)
    if _blend_mode(slot):                           # as wide as when it showed all ten modes, so pages
        steps = max(steps, BLEND_ROOM)              # keep their places (a grid where it was one)
    if slot.kind == "inputs" and steps >= FULL_STEPS:
        return full
    return min(full, NAME_W * named + steps * STEP_MIN)


def _items(slots):
    """The page's items in order: ("row", slot), ("fader", slot), ("xy", x slot, y slot),
    ("button", slot), ("colour", slot); an X and its Y (xy_pair, for every target alike) make one XY pad."""
    used, out = set(), []
    for i, s in enumerate(slots):
        if i in used:
            continue
        if s.kind in ("choice", "inputs"):
            out.append(("picker" if s.popout else "row", s))
        elif s.kind in ("toggle", "trigger"):
            out.append(("button", s))
        elif s.kind == "color":
            out.append(("colour", s))
        else:
            def pairs(x, y):
                return all((a is None) == (b is None) and (a is None or xy_pair(a, b)) for a, b in zip(x.params, y.params))
            pair = next((j for j in range(i + 1, len(slots)) if j not in used and slots[j].kind == "float"
                         and (pairs(s, slots[j]) or pairs(slots[j], s))), None)
            if pair is None:
                out.append(("fader", s))
            else:                                   # the X first, whichever came first
                used.add(pair)
                out.append(("xy", s, slots[pair]) if pairs(s, slots[pair]) else ("xy", slots[pair], s))
    return out


def _member(slot):
    """The instance a slot's control is on (its first target's): what its group on a page is."""
    return slot.member or slot.present[0][0].id


def _bypass_slot(slots, taken=frozenset()):
    """A group's Bypass, for each target the first effect (manifest "mix") among its controls'
    instances, or None for a group with no effect; not one `taken` (laid out already, as a Control
    or on the strip) or among `slots`."""
    lift = next((s.lift for s in slots if s.lift is not None), None)
    if lift is not None:                            # a row's picks lift it, wherever on the page the row is
        made = Slot(f"{_member(slots[0])}_bypass", "Bypass", [(lift[0], lift[0].manifest.parameter(BYPASS.id))])
        made.row = lift[1]
        return made
    params = [None] * len(slots[0].params)
    shown = set(taken) | {(ip[0].id, ip[1].id) for slot in slots for ip in slot.present}
    for slot in slots:
        for t, ip in enumerate(slot.params):
            if params[t] is None and ip is not None and ip[0].manifest.mix and (ip[0].id, BYPASS.id) not in shown:
                params[t] = (ip[0], ip[0].manifest.parameter(BYPASS.id))
    return None if all(p is None for p in params) else Slot(f"{_member(slots[0])}_bypass", "Bypass", params)


def _arrange(slots, height=PAGE_H - 2 * MARGIN, width=SIZE[0] - 2 * MARGIN, taken=frozenset(), rank=None):
    """Lay `slots` out on a page as the rig's: rows of choices in lines along the top (first fit),
    then, left to right in signal order (`rank`: {instance id: its place in the chain}), a group
    per instance, its name over it (an effect's Bypass beside it), its faders, XY pads and
    buttons in columns. ([(item, frame)], the slots that didn't fit); an item is ("row" | "fader" |
    "button" | "colour", slot), ("xy", x slot, y slot), ("head", first slot) or ("bypass", slot).
    The page is filled as the rig's are: of the layouts leaving out no more than the narrowest
    does, the one in the fewest bands (the tallest faders), then the widest columns (#590)."""
    return _fit(slots, height, width, taken, rank)[:2]


def _fit(slots, height, width, taken, rank, bands=None):
    """_arrange's layout and the bands it takes: (placed, left out, bands); `bands`: in just so
    many (a page continuing another, so its faders stand as tall). A page too full for all its
    slots has the widest columns that leave out just what the narrowest do. Of the pitches that fit, the widest whose
    clusters all have their XY pad at full height (big pads, as the maintainer asked), else the widest."""
    placed, left, used, _ = _place(slots, height, width, taken, rank, PITCH, bands)
    if left:                                        # too full: as wide as leaves out no more
        for pitch in range(PITCH_MAX, PITCH, -PITCH_STEP):
            p, rest, b, short = _place(slots, height, width, taken, rank, pitch, used)
            if rest == left and b <= used and not short:
                return p, left, used
        return placed, left, used
    for n in [bands] if bands else range(1, used + 1):
        fits = []
        for pitch in range(PITCH_MAX, PITCH - 1, -PITCH_STEP):
            p, rest, b, short = _place(slots, height, width, taken, rank, pitch, n)
            if not rest and b <= n:
                if not short:
                    return p, rest, n
                fits.append(p)
        if fits:
            return fits[0], [], n
    return placed, left, used


def _grids(slot, height, bypassed=False):
    """Whether a row of choices may be a grid `height` tall: GRID_COLUMNS steps a line, more than one
    line, each tall enough to touch (LINE_H); `bypassed`: its OFF a Bypass instead of a step."""
    if slot.kind != "choice" or slot.switch or any(ip and _crosspoint(*ip) for ip in slot.params):
        return False                                # (one that lifts its Bypass is one row: SWITCH_SCRIPT)
    steps = len(_steps(slot, bypassed))
    n = -(-steps // GRID_COLUMNS)
    return 1 < n and steps <= GRID_MOST and (height - HEAD_H + GRID_GAP) / n - GRID_GAP >= LINE_H


def _place(slots, height, width, taken, rank, pitch, bands_wanted):
    """_arrange's layout with columns `pitch` wide, in at most `bands_wanted` bands (None: as many
    as the page's height holds): (placed, the slots left out, the bands used, how many clusters had
    no room for their XY pad at full height)."""
    items = _items(slots)
    room = {}                                       # a cluster's own width at the narrowest: its columns, an
    for it in items:                                # XY pad's (so a wider pitch moves no row into its cluster)
        if it[0] in ("fader", "xy", "button", "colour", "picker"):
            room[_member(it[1])] = room.get(_member(it[1]), 0) + {"xy": XY_MIN, "picker": PICK_W + GAP}.get(it[0], PITCH)
    drawn = {m for m, w in room.items() if any(it[0] == "xy" and _member(it[1]) == m for it in items)}
    drawn |= {_member(it[1]) for it in items if it[0] == "row" and _member(it[1]) in room
              and NAME_W + len(_steps(it[1])) * INNER_STEP <= room[_member(it[1])]}
    # rows inside their cluster: a geometry cluster's (an XY pad's), as the rig's, and any that fit it
    rows = [it for it in items if it[0] == "row" and _member(it[1]) not in drawn]     # the rest: in their cluster
    on_top = {_member(it[1]) for it in rows}
    bodied = {_member(it[1]) for it in items if it[0] in ("fader", "xy", "colour")}
    takes = [it for it in items if it[0] == "button" and _member(it[1]) in on_top and _member(it[1]) not in bodied]
    body = [it for it in items if not (it[0] == "row" and _member(it[1]) not in drawn) and it not in takes]

    def targets(slot):
        return [None if ip is None else ip[0].id for ip in slot.params]
    under = {}                                      # a Router's Preview under its Program, half height, unnamed
    for it in rows:
        if it[1].present[0][1].id == "program":
            pv = next((r for r in rows if r[1].present[0][1].id == "preview" and targets(r[1]) == targets(it[1])), None)
            if pv is not None:
                under[id(it)] = pv
    paired = {id(pv) for pv in under.values()}
    line_items = []
    for it in rows:
        if id(it) in paired:
            continue
        line_items.append((it, _row_width(it[1], width, id(it) not in under), PAIR_H if id(it) in under else LINE_H))
        for t in takes:                             # its Take beside it
            if _member(t[1]) == _member(it[1]) and t not in [x[0] for x in line_items]:
                if not any(_member(r[1]) == _member(it[1]) for r in rows[rows.index(it) + 1:] if id(r) not in paired):
                    line_items.append((t, TAKE_W, LINE_H))
    lines, placed, rest = [], [], []
    for it, w, h in line_items:
        line = next((ln for ln in lines if ln["x"] + w <= width          # a Bus's line its own (its Program,
                     and (id(ln["items"][0][0]) not in under                  # Quantize, Take), as before #727
                          or _member(ln["items"][0][0][1]) == _member(it[1]))), None)
        if line is None:
            if sum(ln["h"] + GAP for ln in lines) + h + GAP > height - MIN_BODY * bool(body):
                rest += [it] + ([under[id(it)]] if id(it) in under else [])
                continue
            line = {"x": 0, "h": 0, "items": []}
            lines.append(line)
        line["items"].append((it, line["x"], w, h))
        line["h"] = max(line["h"], h)
        line["x"] += w + GAP
    def gridded(ln):                                # a choice alone on its line, each grid line tall enough to touch
        return bool(body) and len(ln["items"]) == 1 and _grids(ln["items"][0][0][1],
                                                               height - sum(o["h"] + GAP for o in lines if o is not ln))
    grid = next((ln for ln in lines if gridded(ln)), None)
    if grid is not None:                            # a grid at the page's right, under the other lines, the
        lines.remove(grid)                          # groups beside it taking the height its line had
    for ln in lines:                                # a line's spare width: its rows' steps wider, up to STEP_MAX,
        spare = width - ln["x"] + GAP               # and a Take as wide as its name needs, up to TAKE_MAX
        grow = [0 if it[0] == "row" and _quantize(it[1])
                else max(0, NAME_W * (id(it) not in under) + len(_steps(it[1])) * STEP_MAX - w) if it[0] == "row" and w < width
                else max(0, min(TAKE_MAX, _fits(it[1].text) + GAP) - w) if it[0] == "button" else 0
                for it, _, w, _ in ln["items"]]
        if spare > 0 and sum(grow):
            share = min(1, spare / sum(grow))
            x = 0
            for k, (it, _, w, h) in enumerate(ln["items"]):
                w += int(grow[k] * share)
                ln["items"][k] = (it, x, w, h)
                x += w + GAP
    y = MARGIN
    for ln in lines:
        for it, x, w, h in ln["items"]:
            w -= GAP * (x + w < width)
            if it[0] == "button":
                placed.append((("take", it[1]), (MARGIN + x, y, w, LINE_H)))
                continue
            if id(it) in under:                     # unnamed: full height over its Preview's 2/3 says which (#727)
                placed.append((("program", it[1]), (MARGIN + x, y, w, LINE_H)))
                placed.append((("preview", under[id(it)][1]), (MARGIN + x, y + LINE_H + GAP // 2,
                                                                w, PAIR_H - LINE_H - GAP // 2)))
            else:
                placed.append((("quantize", it[1]) if _quantize(it[1]) else it, (MARGIN + x, y, w, LINE_H)))
        y += ln["h"] + GAP
    top = y
    if grid is not None:
        placed.append((("grid", grid["items"][0][0][1]), (MARGIN + width - GRID_W, top, GRID_W, height + MARGIN - top)))
    whole = {}                                      # one card a module, wherever its Controls stand in the Group's list
    for it in body:
        whole.setdefault(_member(it[1]), []).append(it)
    groups = list(whole.items())
    rank = rank or {}
    groups.sort(key=lambda g: rank.get(g[0], len(rank)))     # left to right as the signal runs (#590)
    bypasses = [_bypass_slot([s for it in g for s in it[1:]], taken) for _, g in groups]
    offs = any(len(r) == 1 and _offable(r[0][1]) for r in ([it for it in g if it[0] == "row"] for _, g in groups))
    tall_heads = any(bypasses) or offs              # a grid's Bypass beside its name too (_offable)
    head_h = BYPASS_H if tall_heads else HEAD_H     # an effect's Bypass beside its name, in its name's row (the
    below = GAP if tall_heads else 0                # maintainer's choice): every such row on its page that tall,
                                                    # a gap under it
    room = height + MARGIN - top
    bands = max(1, room // BAND_MIN)                # a full-height page: bands, as the rig's Blow page
    if bands_wanted:
        bands = min(bands, bands_wanted)
    while bands > 1 and room // bands - head_h - below - GROUP_GAP < MIN_BODY:
        bands -= 1                                  # each band's faders still long
    band = room // bands
    body_h = band - head_h - below - GROUP_GAP * (bands > 1)      # cards apart (#727)
    end = MARGIN + width - (GRID_W + GAP if grid is not None else 0)
    b, x = 0, MARGIN
    n = short = 0
    while n < len(groups):
        group, bypass = groups[n][1], bypasses[n]
        inner = [it for it in group if it[0] == "row"]         # its own rows, stacked over it in its cluster
        group = [it for it in group if it[0] == "picker"] + [it for it in group if it[0] not in ("row", "picker")]
        side = (inner[0] if len(inner) == 1 and group and _grids(inner[0][1], body_h + HEAD_H, _offable(inner[0][1]))
                else None)
        if side is not None:                        # its one choice row a grid at its right end, the
            inner = []                              # maintainer's choice: its faders and pad the full height
        head_y = top + b * band
        lowest = PANEL_BODY if any(it[0] in ("fader", "colour", "button") for it in group) else 0      # its own rows leave
        fits = max(0, (body_h - lowest) // (LINE_H + GAP))                  # its controls a height to play; the rest of
        fits += fits < len(inner) and bypass is not None and _beside_bypass(inner, group, min(end - x, len(group) * pitch) - GAP) > 0
        rest += inner[fits:]                                                # them go on to the next page
        inner = inner[:fits]
        aside = _beside_bypass(inner, group, min(end - x, len(group) * pitch) - GAP) if bypass is not None else 0
        beside = inner.pop(0) if aside else None    # in the name's row, its own row's height the faders'
        body_top = head_y + head_h + below
        x0, column, mine = x, None, []
        rows_h = len(inner) * (LINE_H + GAP)
        gb = body_h - rows_h
        body_top += rows_h
        rows_x = x0                                 # its XY pad first: the cluster's full height, its rows beside
        tall = bool(inner) and bool(group) and group[0][0] == "xy"           # it (big pads), where both fit
        if tall and x + min(body_h - LABEL_H, XY_MAX) + GAP + max(NAME_W + len(_steps(r[1])) * INNER_STEP for r in inner) > end:
            tall, missed = False, True
        else:
            missed = False
        k = 0
        for k, it in enumerate(group):
            if tall and k == 0:
                w = min(body_h - LABEL_H, XY_MAX) + GAP
                if x + w > end:
                    break
                mine.append((it, (x, head_y + head_h + below, w - GAP, min(body_h, w - GAP + LABEL_H))))
                x += w
                rows_x = x
                continue
            if it[0] == "picker":                   # its buttons first, one over another, as tall as they share
                if k == 0:
                    stacks, tall_each = _pick_stacks([g for g in group if g[0] == "picker"], gb)
                if id(it) not in stacks:            # no room for it under its Bypass
                    break
                up, last = stacks[id(it)]
                if up == 0 and x + PICK_W + GAP > end:
                    break
                under = _pick_under(it[1])
                mine.append((it, (x, body_top + up, PICK_W, under + tall_each)))
                if last:
                    x += PICK_W + GAP + GAP
                continue
            if it[0] in ("button", "colour") and column is not None and column[1] < (gb + GAP) // (BUTTON + LABEL_H + GAP):
                mine.append((it, (column[0], body_top + column[1] * (BUTTON + LABEL_H + GAP), pitch, BUTTON + LABEL_H)))
                column[1] += 1
                continue
            w = min(gb - LABEL_H, XY_MAX) + GAP if it[0] == "xy" else pitch
            if x + w > end:
                break
            if it[0] in ("button", "colour"):
                column = [x, 1]
                mine.append((it, (x, body_top, pitch, BUTTON + LABEL_H)))
            else:
                column = None
                over = GAP if it[0] == "xy" else 0      # clear of the next
                h = min(gb, w - over + LABEL_H) if over else gb
                mine.append((it, (x, body_top, w - over, h)))
            x += w
        else:
            k = len(group)
        grid_x = None
        if side is not None and k == len(group):    # its grid after its columns, or it doesn't fit: beside
            if x + GRID_W <= end:                   # the others, the next band; first in a band, it goes on
                grid_x = x
                if _offable(side[1]):               # its name and its Bypass in its group's name row, its
                    mine.append((("bypass_grid", side[1]), (x, head_y, GRID_W, head_h + below + body_h)))   # lines
                else:                               # as tall as the group's faders
                    mine.append((("grid", side[1]), (x, head_y + head_h + below - HEAD_H, GRID_W, body_h + HEAD_H)))
                x += GRID_W + GAP                   # (its name in the foot of its group's name row)
            elif x0 > MARGIN:
                k = 0
        going_on = [side] if side is not None and grid_x is None else []
        if inner:                                   # wide enough for its rows: or it doesn't fit (a narrower pitch)
            need = rows_x + max(NAME_W + len(_steps(r[1])) * INNER_STEP for r in inner)
            if need > end and x0 > MARGIN:
                k = 0
            x = min(end, max(x, need))
        if k < len(group) and x0 > MARGIN:          # doesn't fit beside the others: the next band, or the next page
            if b + 1 < bands:
                b, x = b + 1, MARGIN
                groups[n] = (groups[n][0], ([beside] if aside else []) + inner + ([side] if side is not None else []) + group)
                continue
            rest += [it for _, g in groups[n:] for it in g]
            break
        mine += [(r, (rows_x, head_y + head_h + below + i * (LINE_H + GAP), x - rows_x, LINE_H)) for i, r in enumerate(inner)]
        bar = (x0, head_y, max(BUTTON, (x if grid_x is None else grid_x) - x0 - GAP), head_h)   # clear of its grid's name
        name = (("head", (inner + group or [side])[0][1]), bar)
        if bypass is None:
            own = mine + [name]
        elif aside:                                 # its name, its Bypass, its short choice (_beside_names closes them up)
            own = mine + [(name[0], (x0, head_y, HEAD_NAME, head_h)),
                          (("bypass", bypass), (x0 + HEAD_NAME + GAP, head_y, BYPASS_W, head_h)),
                          (beside, (x0 + HEAD_NAME + GAP + BYPASS_W + HEAD_GAP, head_y, aside, LINE_H))]
        elif bar[2] >= BYPASS_W + GAP + NAME_MIN:   # its name, its Bypass beside it at the row's right end
            own = mine + [(name[0], (x0, head_y, bar[2] - BYPASS_W - GAP, head_h)),
                          (("bypass", bypass), (x0 + bar[2] - BYPASS_W, head_y, BYPASS_W, head_h))]
        else:                                       # too narrow for both: the Bypass its name bar, the name over it
            own = mine + [(("name_bar", bypass), bar), name]
        placed += [_card(own, bypass)] + own        # its card first: behind its controls (#727)
        short += missed
        x += GROUP_GAP
        if k < len(group) or going_on:              # wider than a band: the rest of it goes on, its Bypass placed
            groups[n] = (groups[n][0], going_on + group[k:])
            bypasses[n] = None
            if b + 1 < bands:
                b, x = b + 1, MARGIN
                continue
            rest += [it for _, g in groups[n:] for it in g]
            break
        n += 1
    order = {id(s): i for i, s in enumerate(slots)}
    left = sorted({id(s): s for it in rest for s in it[1:]}.values(), key=lambda s: order[id(s)])
    return placed, left, b + 1, short


def _pick_under(slot):
    """How far under its frame's top a dropdown's button stands: its Bypass's height and a gap where
    it has one over it (_offable: its "off" no step of its own), else 0."""
    return BYPASS_H + GAP if _offable(slot) else 0


def _pick_stacks(pickers, height):
    """A card's dropdowns (`pickers`, items) in columns `height` tall, as many a column as fit at
    PICK_MIN, each button as tall as they can all be, up to PICK_MAX, a Bypass over one that has
    it: ({id(item): (its top in the column, whether the column's last)}, a button's height);
    one with no room for a button BUTTON tall under its Bypass is left out."""
    columns, used = [], 0
    for it in pickers:
        need = _pick_under(it[1]) + PICK_MIN
        if columns and used + GAP + need <= height:
            columns[-1].append(it)
            used += GAP + need
        else:
            columns.append([it])
            used = need
    full = max(len(c) for c in columns)
    tall = min([PICK_MAX] + [(height - sum(_pick_under(it[1]) for it in c) - GAP * (len(c) - 1)) // len(c)
                             for c in columns if len(c) == full or any(_pick_under(it[1]) for it in c)])
    out = {}
    for column in columns:
        up = 0
        for it in column:
            if _pick_under(it[1]) and tall < BUTTON:
                continue
            out[id(it)] = up, it is column[-1]
            up += _pick_under(it[1]) + tall + GAP
    return out, tall


def _beside_bypass(inner, group, width):
    """How wide the first of a group's own rows (`inner`) is in its name's row, beside its Bypass: a
    choice of HEAD_CHOICES steps at most over nothing but faders, with room for it in the group's
    `width` (the maintainer: two choices need no row of their own). 0: it keeps its row."""
    if not inner or not group or any(it[0] != "fader" for it in group):
        return 0
    steps = _steps(inner[0][1])
    if inner[0][1].kind != "choice" or len(steps) > HEAD_CHOICES:
        return 0
    room = width - HEAD_NAME - GAP - BYPASS_W - HEAD_GAP
    wide = NAME_W + len(steps) * max([STEP_MAX] + [_fits(text) for _, text in steps])
    return min(wide, room) if room >= NAME_W + len(steps) * STEP_MAX else 0


def _card(own, bypass):
    """An instance's card (#727): ("card", its name's slot[, its Bypass]) round its items
    `own` [(item, frame)], CARD_PAD out, so cards GROUP_GAP apart stand 8 or more apart."""
    xs = [f[0] for _, f in own] + [f[0] + f[2] for _, f in own]
    ys = [f[1] for _, f in own] + [f[1] + f[3] for _, f in own]
    head = next(it[1] for it, _ in own if it[0] == "head")
    return ("card", head) + ((bypass,) if bypass is not None else ()), (min(xs) - CARD_PAD, min(ys) - CARD_PAD,
                                    max(xs) - min(xs) + 2 * CARD_PAD, max(ys) - min(ys) + 2 * CARD_PAD)


def _picks(slot):
    """Whether the generator draws `slot`'s choice as a dropdown: more than BUTTONS_MOST choices,
    and not one the maintainer keeps as buttons (a Router's inputs, a Quantize, a Matrix's
    crosspoint; a chain-picking Router's row and blend column are _chain_panels', the Perform
    view's strip is the strip's)."""
    return (slot.kind == "choice" and not _quantize(slot) and len(_steps(slot)) > BUTTONS_MOST
            and not any(_crosspoint(*ip) for ip in slot.present))


def _popped(pp, slots, made, dropped, lay_out, keep=()):
    """`slots`, laid out as rows (`made` pages, `dropped` what didn't fit), with each choice of more
    than BUTTONS_MOST as a picker, one button that opens the choices (_picker_nodes), and a
    Compositor's layer on the card of the module that feeds it, in its Group: (the pages, what
    didn't fit). Each is one wherever the page lays it out leaving out no more and on no more
    pages; `keep`: slots that stay as they are."""
    changed = [s for s in slots if _picks(s) and s not in keep]
    if not changed:
        return made, dropped
    layers = {}
    for s in slots:
        inst, p = s.present[0]
        m = re.fullmatch(r"(?:opacity|mode)(\d+)", p.id) if inst.manifest.id == "compositor" else None
        fed = m and next((w["from"][0] for w in pp.wires if w["to"] == [inst.id, f"layer{m[1]}"]), None)
        if fed and s.member is None and pp.group_of.get(fed) == pp.group_of.get(inst.id) is not None:
            layers[id(s)] = fed

    def tried(picked, fed):
        for s in slots:
            s.popout = s in picked
            if id(s) in layers:
                s.member = s.card = layers[id(s)] if fed else None
        pages, left = lay_out(sorted(slots, key=lambda s: fed and id(s) in layers))    # a card's own, then its layer's
        return (pages, left) if len(left) <= len(dropped) and len(pages) <= len(made) else None
    for fed in (True, False) if layers else (False,):
        out = tried(changed, fed)
        if out is not None:
            return out
    picked, out = [], (made, dropped)               # not all of them: each that still fits, in turn
    for s in changed:
        more = tried([*picked, s], False)
        if more is not None:
            picked, out = [*picked, s], more
    tried(picked, False)                            # the slots as `out` drew them
    return out


def _pages_of(slots, height=PAGE_H - 2 * MARGIN, taken=frozenset(), rank=None):
    """`slots` cut into pages: ([[(item, frame)], ...], the slots too big for even a page of their own)."""
    out, dropped, bands = [], [], None
    while slots:
        placed, rest, n = _fit(slots, height, SIZE[0] - 2 * MARGIN, taken, rank, bands)
        bands = bands or n                              # its continuations in as many bands: faders alike
        if len(rest) == len(slots):                     # nothing fits: one too big, on a page of its own
            placed, alone = _arrange(slots[:1], height, taken=taken)
            dropped += alone
            rest = slots[1:]
        if placed:
            out.append(placed)
        slots = rest
    return out, dropped


# --- What goes where

def chain_rank(patch):
    """{instance id: its place in signal order}: each instance after those feeding it, ties (and
    a loop, broken at its first instance) in the patch's order. A page's groups run left to right
    in this order (#590)."""
    ids = [i["id"] for i in patch.get("instances", [])]
    feeds = {i: set() for i in ids}
    for w in patch.get("wires", []):
        if w["from"][0] in feeds and w["to"][0] in feeds and w["from"][0] != w["to"][0]:
            feeds[w["to"][0]].add(w["from"][0])
    order = {}
    while len(order) < len(ids):
        todo = [i for i in ids if i not in order]
        nxt = next((i for i in todo if feeds[i] <= order.keys()), todo[0])
        order[nxt] = len(order)
    return order


def _nests(pp, pickers):
    """{Matrix id: [its wired outputs, in order]} for each Matrix outside the Groups that feeds one
    of the sides' source pickers (`pickers`): a Source panel each (#548), a slot tab per output."""
    out = {}
    for i in pp.patch["instances"]:
        inst = pp.instances.get(i["id"])
        if inst is None or i["id"] in pp.group_of or not matrix.is_matrix(inst):
            continue
        fed = [w for w in pp.wires if w["from"][0] == i["id"]]
        if any(w["to"][0] in pickers for w in fed):
            wired = {w["from"][1] for w in fed}
            out[i["id"]] = [p.id for p in inst.manifest.outputs if p.id in wired]
    return out


def plan(patch, instances):
    """(strip slots, pages, tabs, master tabs, left out). A page is {"targets": n, "top": whether it
    is a master tab's (full height), "items": [(item, frame)]}, a Source panel's with "nest": (Matrix id,
    [its outputs, one per slot tab]), a Matrix's own page's (one with Salvos, not a Source panel's) with
    "matrix": (its id, [the Slots of its crosspoints in use, Take, Use take, Quantize]), the page
    of a Group whose Bus router picks between chains with "panels" (_chain_panels, #889); a
    tab is (text, page index, target 1..n), a master tab (text, page index, "slot" | "matrix" | "colours" |
    "input" | "routing", target 1..n): a slot tab, the Colours page's ("colours": True, Inputs ▾'s) and a Router's
    (Routing ▾'s) are on the master row (MASTER_KINDS), an input's or the Routing settings' on Setup's tab row. A Bus router's own page
    has "router": its id; the Routing settings page "settings": [(a Router's id, [its Slots of
    SETTINGS])]. Each parameter is laid out once: the strip first."""
    pp = _Patch(patch, instances)
    seen, left_out = set(), []
    rank = chain_rank(patch)

    def usable(slot):
        pp.marked(slot)
        fresh = [ip for ip in slot.present if (ip[0].id, ip[1].id) not in seen]
        if not fresh:
            return False
        if not any(controller_flag.shown(inst.manifest, inst.extra, p.id) for inst, p in slot.present):
            seen.update((inst.id, p.id) for inst, p in fresh)       # kept off the controller (#688): not left out
            return False
        if slot.present[0][1].type not in CONTROLS:
            left_out.extend((inst.id, p.id) for inst, p in fresh)
            seen.update((inst.id, p.id) for inst, p in fresh)
            return False
        seen.update((inst.id, p.id) for inst, p in slot.present)
        return True

    def shared(targets):
        """Slots for several targets' [(key, text, ip)]: keys in first-seen order, one per target each."""
        keys = {}
        for t, triples in enumerate(targets):
            for key, text, ip in triples:
                k = key if key not in keys or keys[key][0] == _kind(*ip) else f"{key}_{_kind(*ip)}"
                entry = keys.setdefault(k, (_kind(*ip), [None] * len(targets), [None] * len(targets)))
                entry[1][t], entry[2][t] = text, ip
        slots = [Slot(k, _common([x for x in texts if x]), params, [pp.named(ip) for ip in params])
                 for k, (_, texts, params) in keys.items()]
        return [s for s in slots if usable(s)]

    strip = []
    for e in perform.of(patch):
        ip = pp.resolve(*e["param"])
        if ip is not None and ip[1].type == "choice" and ip[0].id in pp.group_of:
            continue                                # a choice stays on its Group's page (the crossfader's blend
        if ip is not None:                          # on Composition's, as the rig's): the levels uncluttered
            slot = Slot(f"{ip[0].id}_{ip[1].id}", e.get("name") or f"{pp.short(ip[0].id)} · {ip[1].name or _readable(ip[1].id)}", [ip])
            if usable(slot):
                strip.append(slot)

    gathered = pp.gathered()
    parts = {g["id"]: _parts(pp, g, gathered.get(g["id"], [])) for g in pp.groups}
    flat = {gid: [s for ch in chains for s in ch] + [s for _, run in rest for s in run]
            for gid, (chains, rest) in parts.items()}
    performed = {pp.group_of[e["param"][0]] for e in perform.of(patch) if e["param"][0] in pp.group_of}
    designs = {}
    for g in pp.groups:
        if flat[g["id"]] and g["id"] in performed:
            own = [x for x in flat[g["id"]] if (x[2][0].id, x[2][1].id) not in pp.placed]   # #654: a Control
            design = _signature(own)                                                 # placed on one copy
            if parts[g["id"]][0]:               # with source chains (a side): its copy edited since is one still,
                n = len(parts[g["id"]][0])      # so an effect swapped on one side leaves the pages as they were
                design = next((d for d, gs in designs.items() if len(parts[gs[0]["id"]][0]) == n and _alike(d, design)),
                              design)
            designs.setdefault(design, []).append(g)
    copies = [gs for gs in designs.values() if len(gs) > 1]
    placed = {g["id"] for gs in copies for g in gs}
    pickers = {rid for gs in copies for g in gs for rid in gathered.get(g["id"], [])}
    nests = _nests(pp, pickers)                     # the Matrices feeding the pickers: {id: [their outputs fed]}
    for mid in nests:                               # their crosspoints are on the Source panel; a variadic Matrix's
        seen.update((mid, p.id) for p in instances[mid].manifest.parameters    # spare output (nothing wired
                    if _crosspoint(instances[mid], p))                          # from it): none to route
    def feeding(into):
        return {pp.group_of[w["from"][0]] for w in pp.wires if w["to"][0] in into and w["from"][0] in pp.group_of}
    after, step = set(nests), set(nests)            # what the Matrices feed, on and on
    while step:
        step = {w["to"][0] for w in pp.wires if w["from"][0] in step} - after
        after |= step
    reentries = {pp.group_of[i] for i in after if i in pp.group_of}
    # an input: a Group feeding the pickers or the Matrix, but not a Re-entry played on the Perform
    # view (the composition, the mirrors: downstream of the Matrix), whose page is there
    inputs = [g for g in pp.groups if g["id"] in feeding(pickers | set(nests)) and g["id"] not in placed
              and not (g["id"] in reentries and g["id"] in performed) and flat[g["id"]]]
    placed |= {g["id"] for g in inputs}

    pages, tabs, top = [], [], []

    def add(slots, n, full=False, rank=rank):
        """Pages for `slots` playing n targets (full: a Setup tab's, the height under Setup's tab
        row): their indices."""
        start = len(pages)
        height = (SETUP_PAGE_H if full else PAGE_H) - 2 * MARGIN
        for s in slots:                             # (one a chain's panel had no room for: a row again)
            s.popout = False
        made, dropped = _pages_of(slots, height, frozenset(seen), rank)
        made, dropped = _popped(pp, slots, made, dropped, lambda s: _pages_of(s, height, frozenset(seen), rank))
        for k, items in enumerate(made):              # more: a page continuing the one before (its colour)
            pages.append({"targets": n, "top": full, "items": items, "more": k > 0})
            seen.update((ip[0].id, ip[1].id) for item, _ in items if item[0] in ("bypass", "name_bar") for ip in item[1].present)
        left_out.extend((ip[0].id, ip[1].id) for s in dropped for ip in s.present)
        return list(range(start, len(pages)))

    def own(g):
        slots = [s for s in (Slot(f"{ip[0].id}_{ip[1].id}", text, [ip], [pp.named(ip)]) for _, text, ip in flat[g["id"]])
                 if usable(s)]
        named = {}
        for s in slots:
            if s.kind == "choice":
                named.setdefault(s.text.lower(), []).append(s)
        for alike in named.values():
            if len({_member(s) for s in alike}) > 1:
                for s in alike:
                    s.whose = pp.short(s.present[0][0].id)
        return slots

    for gs in copies:
        short = _short_names([pp.short(g["id"]) for g in gs])
        chains = [(gi, n, ch) for gi, g in enumerate(gs) for n, ch in enumerate(parts[g["id"]][0], 1)]
        by_design = {}
        for c in chains:
            by_design.setdefault(_chain_design(c[2]), []).append(c)
        chain_page = {}
        for group in by_design.values():
            slots = shared([ch for _, _, ch in group])
            if slots:
                ids = add(slots, len(group))
                for t, (gi, n, _) in enumerate(group, 1):
                    chain_page[(gi, n)] = (ids, t)
        rest_pages = []                             # the first copy's rest cut into pages; the others follow it
        runs, rests, order = _aligned([parts[g["id"]][1] for g in gs], rank, {m for g in gs for m in g["members"]})
        cards = {k: (n, m) for n, (m, k) in enumerate((m, k) for m, run in runs for k, _, _ in run)}
        cut, current = [], []
        for member, run in runs:
            keys = [k for k, _, _ in run]
            if current and _arrange(_probe(runs, current + keys, seen), taken=frozenset(seen), rank=order)[1]:
                cut.append(current)
                current = []
            current = current + keys
        if current:
            cut.append(current)
        for keys in cut:
            members = [m for m, run in runs if any(k in keys for k, _, _ in run)]
            followers = [run for m, run in runs if m in members[1:]]
            text = _tab_text(pp.short(members[0])) if all(_level_only(run) for run in followers) else "FX"
            slots = shared([[s for s in rest if s[0] in keys] for rest in rests])
            if slots:
                slots.sort(key=lambda s: cards[s.key][0])
                for s in slots:
                    s.member = cards[s.key][1]
                ids = add(slots, len(gs), rank=order)
                alike = next((made for named, made in rest_pages if named == text), None)
                if alike is None:
                    rest_pages.append((text, ids))
                else:                               # numbered on from the pages of its name ("A FX", "A FX 2")
                    alike += ids
        for gi, g in enumerate(gs):
            for n in range(1, len(parts[g["id"]][0]) + 1):
                if (gi, n) in chain_page:
                    ids, t = chain_page[(gi, n)]
                    tabs += [(f"{short[gi]}{n}" + (f" {k + 1}" if k else ""), i, t) for k, i in enumerate(ids)]
            for text, ids in rest_pages:
                tabs += [(f"{short[gi]} {text}" + (f" {k + 1}" if k else ""), i, gi + 1) for k, i in enumerate(ids)]

    master = next((pp.group_of.get(e["param"][0]) for e in perform.of(patch)
                   if (e.get("name") or "").lower() == MASTER), None)
    for g in pp.groups:
        if g["id"] not in placed and g["id"] != master:
            slots = own(g)
            chosen = _chain_panels(pp, g, slots, frozenset(seen), rank) if slots else None
            if chosen is not None:
                chosen = _popped_panels(pp, g, slots, chosen, frozenset(seen), rank)                  # the chain on Program's controls alone (#889)
                pages.append({"targets": 1, "top": False, "items": chosen[0], "more": False, "panels": chosen[1]})
                seen.update((ip[0].id, ip[1].id) for item, _ in _every_item(pages[-1])
                            if item[0] in ("bypass", "name_bar") for ip in item[1].present)
                tabs.append((_group_tab(pp, g, 0), len(pages) - 1, 1))
                if chosen[1]["more"]:
                    tabs += [(_group_tab(pp, g, k), i, 1) for k, i in enumerate(add(chosen[1]["more"], 1), 1)]
            elif slots:
                tabs += [(_group_tab(pp, g, k), i, 1) for k, i in enumerate(add(slots, 1))]
    for g in inputs:                                # a Setup tab each: an input is set up apart
        slots = own(g)
        if slots:
            top += [(_group_tab(pp, g, k), i, "input", 1) for k, i in enumerate(add(slots, 1, True))]
    master_tabs = []                                # before the Routers' pages, so its source pickers stay its own; its tab last
    if master is not None and master not in placed:
        g = next(g for g in pp.groups if g["id"] == master)
        slots = own(g)
        if slots:
            master_tabs = [(_group_tab(pp, g, k), i, 1) for k, i in enumerate(add(slots, 1))]
    def basic_slots(inst, before=True, pids=None):
        """Slots for a Router's basics (basics; `pids`: those alone), named "<its short label> · <what>"
        (`before`) or not."""
        out = []
        for pid in basics(inst) if pids is None else [p for p in basics(inst) if p in pids]:
            p = inst.manifest.parameter(pid)
            if p is not None:
                what = matrix.output_label(inst, pid) if _crosspoint(inst, p) else p.name or _readable(pid)
                front = f"{pp.short(inst.id)} · " if before else ""
                named = [(PARAM_ADDRESS.format(instance=inst.id, param=pid) + LABEL, what, front)
                         if _crosspoint(inst, p) else None]         # a Matrix output's label, as feedback sends it
                slot = Slot(f"{inst.id}_{pid}", f"{front}{what}", [(inst, p)], named)
                if usable(slot):
                    out.append(slot)
        return out

    # Routing ▾ and Setup's Routing settings (GLOSSARY.md): a Router outside the Groups that isn't a
    # Source panel's gets a page of its own in Routing ▾, what is played in a show (a Matrix's crosspoints in
    # use, a Bus router's Program and Preview, and Take, a Matrix's only where Use take is on); each
    # Matrix's Use take, set once, a line each on the Routing settings page (with a Source panel
    # Matrix's Take while its Use take is on: the Source panel has no room). touchosc_serve's
    # patch_signature keeps each Matrix's Use take, so the layout is made again as it flips
    own_pages, settings = {}, []
    for i in patch["instances"]:
        inst = instances.get(i["id"])
        if inst is None or i["id"] in pp.group_of or not basics(inst):
            continue
        if i["id"] not in nests:
            if matrix.is_matrix(inst):
                used = _outputs_used(pp, inst)
                seen.update((inst.id, p.id) for p in inst.manifest.parameters    # a spare output: none to route
                            if _crosspoint(inst, p) and p.id not in used)
                play = {p.id for p in inst.manifest.parameters if _crosspoint(inst, p)}
                if inst.values.targets.get(matrix.USE_TAKE):
                    play.add(matrix.TAKE)
            else:
                play = {"program", "preview", "take"}
            own_pages[inst.id] = basic_slots(inst, before=False, pids=play)
        nest_take = (matrix.TAKE,) if i["id"] in nests and inst.values.targets.get(matrix.USE_TAKE) else ()
        line = basic_slots(inst, before=False, pids=SETTINGS + nest_take)    # a Source panel's Take: no room on its page
        if line:
            settings.append((inst.id, line))
    matrix_tabs = []                                # a master tab each, in Routing ▾
    for rid, own_slots in own_pages.items():
        if not own_slots:
            continue
        if matrix.is_matrix(instances[rid]):        # its Salvos over its crosspoints, Take (#632)
            pages.append({"targets": 1, "top": True, "items": [], "matrix": (rid, own_slots)})
            ids = [len(pages) - 1]
        else:                                       # a Bus router's rows, as on a Group's page
            ids = add(own_slots, 1, True)
            for k in ids:
                pages[k]["router"] = rid
        matrix_tabs += [(_group_tab(pp, {"id": rid, "name": instances[rid].name}, k), n, "matrix", 1)
                        for k, n in enumerate(ids)]
    if settings:
        pages.append({"targets": 1, "top": True, "items": [], "settings": settings})
        top.append((SETTINGS_TAB, len(pages) - 1, "routing", 1))
    colours = []                                    # Inputs ▾'s Colours page (GLOSSARY.md): the Source panel has no room for them
    picked = [s for colour, *opacity in _input_colours(pp, nests) if usable(colour)     # laid out elsewhere: its opacity isn't here alone
              for s in (colour, *filter(usable, opacity))]
    order = {}                                      # its cards in _input_colours' order, not along the signal
    for s in picked:
        order.setdefault(s.present[0][0].id, len(order))
    for k, n in enumerate(add(picked, 1, True, {**dict.fromkeys(rank, len(order)), **order}) if picked else []):
        pages[n]["colours"] = True
        colours.append((COLOURS_TAB + (f" {k + 1}" if k else ""), n, "colours", 1))
    slots = []
    for mid, ports in nests.items():                # a Source panel each (last, so the others keep their names),
        pages.append({"targets": len(ports), "top": True, "nest": (mid, ports), "items": []})
        slots += [(matrix.output_label(instances[mid], port), len(pages) - 1, "slot", t)   # its slot tabs first,
                  for t, port in enumerate(ports, 1)]                                  # in patch order
    top = slots + matrix_tabs + colours + top
    return strip, pages, tabs + master_tabs, top, left_out


def _input_colours(pp, nests):
    """[[Slot, its opacity's (<colour>_opacity) where it has one]] for the colours marked for
    performance of what feeds the Matrices `nests`, in their inputs' order, then of every other
    module in no Group, which has no page of its own (a pattern wired past them, or to nothing yet)."""
    out = []
    feeding = [src[0] for mid in nests for port in pp.instances[mid].manifest.inputs
               if (src := pp.instances[mid].wires.get(port.id)) is not None]
    others = [i["id"] for i in pp.patch["instances"] if i["id"] not in pp.group_of] if nests else []
    for iid in dict.fromkeys([*feeding, *others]):
        fed = pp.instances.get(iid)
        if fed is None:
            continue
        marked = [p for p in map(fed.manifest.parameter, _marked(fed)) if p is not None and p.type == "color"]
        for p in marked:
            ip, opacity = (fed, p), fed.manifest.parameter(f"{p.id}_opacity")
            out.append([Slot(f"{fed.id}_{p.id}", pp.control_names.get((fed.id, p.id)) or p.name or _readable(p.id), [ip], [pp.named(ip)])])
            if opacity is not None:                 # beside the picker it belongs to: no need to say whose
                out[-1].append(Slot(f"{fed.id}_{opacity.id}", "Opacity", [(fed, opacity)]))
    return out


class _Followed(str):
    """A tab's text that is a Group's short label: `follow` its name for followed(), (feedback
    address, the short label, ""), so the tab relabels when the short label changes (#581);
    `name`, the Group's name, which a Perform view level may be named after."""

    def __new__(cls, text, follow, name):
        out = super().__new__(cls, text)
        out.follow, out.name = follow, name
        return out


def _names(tab, text):
    """Whether a tab's text (or, for a Group's tab, the Group's name) is `text`, ignoring case."""
    return text.lower() in (tab.lower(), getattr(tab, "name", "").lower())


def _group_tab(pp, g, k):
    """The text of Group g's tab for its page k (0 first): its short label, following it; a page
    continuing it numbered ("Logo 2"), which keeps what it was exported with."""
    if k:
        return f"{pp.short(g['id'])} {k + 1}"
    return _Followed(pp.short(g["id"]), pp.shorts([g["id"]])[0], str(g.get("name") or ""))


def _tab_text(text, longest=9):
    """A tab's text kept short: a long first word cut ("Kaleidoscope" → "Kaleido")."""
    word = text.split()[0] if text else text
    return word[:longest - 2] if len(word) > longest else word


def _probe(runs, keys, seen):
    """Slots of one copy's rest for `keys`, to try whether they fit a page: not those `seen` (on
    the strip already)."""
    return [Slot(k, text, [ip], member=m) for m, run in runs for k, text, ip in run if k in keys and (ip[0].id, ip[1].id) not in seen]


# --- Drawing it

def _blocks(addresses, block):
    """One message block per target: `block(address, enabled)`; the first target's enabled, a
    target without the control (None) repeats another's address, never enabled."""
    first = next(a for a in addresses if a)
    return "".join(block(a or first, n == 0 and a is not None) for n, a in enumerate(addresses))


def _source_texts(pp, slot, steps):
    """A row of a Router's inputs named after what feeds each, when that is alike for every target."""
    names = None
    for inst, _ in slot.present:
        here = [pp.source_name(inst.id, routers.input_port(int(c))) or c for c, _ in steps]
        if names is not None and here != names:
            return steps
        names = here
    return [(c, t) for (c, _), t in zip(steps, names)]


def _shared_props(slot, colour, mask=True, remember=(), word=None):
    """A control's colour, and on a shared page its tag (the targets that have it, then for each
    of `remember`'s (var, addresses) "<var>=<a1>|<a2>|...", which MEMORY_SCRIPT keeps the values
    of) and whether it shows (not when the first target lacks it). `word`: one more word for its
    tag, on any page (reset_word, DOUBLE_TAP_SCRIPT's)."""
    props = [prop("color", "c", colour)]
    words = []
    if len(slot.params) > 1 and mask:
        words = ["".join("0" if ip is None else "1" for ip in slot.params)]
        words += [f"{var}=" + "|".join(a or "-" for a in addrs) for var, addrs in remember]
    words += [word] if word else []
    if words:
        props.append(prop("tag", "s", " ".join(words)))
    if len(slot.params) > 1 and slot.params[0] is None:
        props.append(prop("visible", "b", False))
    return props


def _remembering(remember):
    """MEMORY_SCRIPT's messages, after the control's own: one receive-only per address `remember`
    lists, (var, addresses) each, always on, with no value of its own (the script keeps it)."""
    return "".join(osc(a, "ANY", receive=True, send=False) for _, addrs in remember for a in addrs if a)


def _script(slot, extra="", remember=False):
    """TARGET_SCRIPT on a shared page, and MEMORY_SCRIPT when it remembers each target's values."""
    text = (TARGET_SCRIPT + (MEMORY_SCRIPT if remember else "") if len(slot.params) > 1 else "") + extra
    return [prop("script", "s", text)] if text else []


def _follow(slots, shown):
    """followed for the names of `slots` (Slot.names) shown as `shown`, or None."""
    if any(s.names is None for s in slots):
        return None
    return followed([s.names for s in slots], shown)


def _under(name, text, frame, follow=None):
    """A control's name under it, smaller when long for its column, to stay within it."""
    return label(name + "_name", text, frame, _size_for(text, frame[2], (11, 9, 8, 7)), follow=follow)   # 7: a long
                                                    # name in the narrowest column, beside big pads


TEXT_PX = {12: 7, 11: 6, 10: 5.5, 9: 5, 8: 4.5, 7: 4}    # about how wide a character draws at each text size


def _size_for(text, width, sizes):
    """The largest of `sizes` at which `text` fits `width` (TEXT_PX), else the smallest."""
    return next((s for s in sizes if len(text) * TEXT_PX[s] <= width), sizes[-1])


def _fader_nodes(pp, name, slot, frame, colour, orientation=0, spring=False, bar=False):
    """A fader. `spring`: one that goes back to its parameter's saved value when let go, whatever
    it plays (the builder's setting; a speed, is_spring, always springs, to 0). `bar`: one that
    takes no touch, showing the value a wheel or a zoom rocker beside it plays."""
    msgs = _blocks(slot.addresses("/norm"), lambda a, e: osc(a, "ANY", partial("VALUE", "FLOAT", "x", 0, 1),
                                                             receive=True, enabled=e))
    remember = [("x", slot.addresses("/norm"))] if len(slot.params) > 1 else []
    msgs += _remembering(remember)
    springs = [is_spring(ip) for ip in slot.params]
    word = reset_word([None if s else a for s, a in zip(springs, slot.addresses())])
    if spring:
        word = "spring:" + "|".join("-" if a is None else a if s else a + "/reset" for s, a in zip(springs, slot.addresses())) + " " + word
    elif any(springs):
        word = spring_word([ip if s else None for s, ip in zip(springs, slot.params)]) + " " + word
    props = (_shared_props(slot, colour, remember=remember, word=word) + [prop("orientation", "i", orientation)]
             + _script(slot, (SPRING_SCRIPT if spring or any(springs) else "") + DOUBLE_TAP_SCRIPT, remember=bool(remember)))
    if bar:
        props += [prop(key, "b", False) for key in ("interactive", "cursor", "grid", "outline")]
    return node("FADER", name, frame, props,
                values=value("x", pp.saved_norm(slot.present[0])) + value("touch", "false"), messages=msgs)


def _xy_nodes(pp, name, xs, ys, frame, colour):
    if is_joystick(xs.params, ys.params):
        return _joystick_nodes(name, xs, ys, frame, colour)
    pairs = [None if a is None else (a, b, ip) for a, b, ip in zip(xs.addresses("/norm"), ys.addresses("/norm"), ys.params)]
    msgs = _blocks(pairs, lambda ab, e: osc(ab[0], "ANY", partial("VALUE", "FLOAT", "x", 0, 1), receive=True, enabled=e)
                   + y_message(ab[1], ab[2], e))
    remember = [("x", xs.addresses("/norm")), ("y", ys.addresses("/norm"))] if len(xs.params) > 1 else []
    msgs += _remembering(remember)
    word = reset_word([None if a is None else (a, b) for a, b in zip(xs.addresses(), ys.addresses())]) + down_word(ys.params)
    props = _shared_props(xs, colour, remember=remember, word=word) + _script(xs, DOUBLE_TAP_SCRIPT, remember=bool(remember))
    first = next(k for k, ip in enumerate(xs.params) if ip is not None)
    return node("XY", name, frame, props,
                values=value("x", pp.saved_norm(xs.params[first])) + value("y", pp.saved_y(ys.params[first]))
                + value("touch", "false"), messages=msgs)


def _joystick_nodes(name, xs, ys, frame, colour):
    """A PTZ head's pan and tilt as a joystick (#668, JOYSTICK_SCRIPT): at rest in the middle, its
    messages (a block per target, on the speeds) marking which target it plays; the script sends."""
    speeds = [None if a is None else (joystick(a), joystick(b)) for a, b in zip(xs.params, ys.params)]
    msgs = _blocks(speeds, lambda ab, e: "".join(
        osc(PARAM_ADDRESS.format(instance=ip[0].id, param=ip[1].id), "ANY", partial("VALUE", "FLOAT", var, 0, 1),
            receive=False, send=False, enabled=e, var=var) for var, ip in zip("xy", ab)))
    word = joystick_word([None if a is None else (a, b) for a, b in zip(xs.params, ys.params)])
    word += " " + reset_word([None] * len(xs.params))     # a double-tap resets nothing: it rests at 0 (#652)
    props = _shared_props(xs, colour, word=word) + _script(xs, JOYSTICK_SCRIPT + DOUBLE_TAP_SCRIPT)
    return node("XY", name, frame, props, values=value("x", 0.5) + value("y", 0.5) + value("touch", "false"),
                messages=msgs)


def _fits(text):
    """The width a button's name needs at its full size (14)."""
    return 8 * len(text) + 8


def _button_nodes(name, slot, frame, colour, text_inside=False, extra=""):
    inst, p = slot.present[0]
    toggle_ = slot.kind == "toggle"
    pending = not toggle_ and armable(inst, p)
    addrs = slot.addresses()
    if toggle_:
        msgs = _blocks(addrs, lambda a, e: osc(a, "ANY", partial("VALUE", "FLOAT", "x", 0, 1), receive=True, enabled=e))
    else:
        msgs = _blocks(addrs, lambda a, e: osc(a, "RISE", enabled=e) + (
            osc(a + PENDING, "RISE", receive=True, send=False, enabled=e) if pending else ""))
    remember = [("x", addrs)] if toggle_ and len(slot.params) > 1 else []
    msgs += _remembering(remember)
    out = [node("BUTTON", name, frame, _shared_props(slot, colour, remember=remember) + [prop("buttonType", "i", 2 if toggle_ else 0)]
                + _script(slot, (ARMED_SCRIPT if pending else "") + extra, remember=toggle_),
                values=value("x", 0) + value("touch", "false"), messages=msgs)]
    if text_inside:                                 # smaller where it would be cut off ("Bypas")
        size = 14 if frame[2] >= _fits(slot.text) else 11
        out.append(label(name + "_label", slot.text, frame, size, follow=_follow([slot], [slot.text])))
    return out


def _row_nodes(pp, name, slot, frame, colour, named=True, labelled=True, steps=None, down=False):
    """A row of choices: its name at its left, then its steps (a Router's inputs named after what
    feeds them); not `labelled`: without its steps' names (a Preview under its Program); `steps`:
    those of its choices alone (a line of its grid: none picked till the host says); `down`: its
    steps one under another, the first at the top."""
    x, y, w, h = frame
    out = []
    if named:
        out.append(label(name + "_name", slot.text, (x, y, NAME_W - GAP, h), _size_for(slot.text, NAME_W - GAP, (12, 10, 9, 8)),
                         follow=_follow([slot], [slot.text])))
        x, w = x + NAME_W, w - NAME_W
    line = steps is not None
    steps = steps or _steps(slot)
    addrs = slot.addresses()
    if len(slot.params) == 1 and slot.params[0] is not None and _crosspoint(*slot.params[0]):
        inst, p = slot.params[0]
        loops = matrix.feedback(inst, pp.instances, every_route=True).get(p.id, [])
        if loops or matrix.filtered(inst).get(p.id):    # it may feed back, or has a Filter: a button for each
            offered = matrix.offered(inst, p.id)        # input it offers, those that feed back held
            wired = [q for q in inst.manifest.inputs if q.id in inst.wires and q.number in offered]
            texts = {q.number: pp.source_name(inst.id, q.id) or str(q.number) for q in wired}
            return out + crosspoint_buttons(name, addrs[0], [q.number for q in wired], loops, (x, y, w, h), colour, texts)
    counts = None
    if slot.kind == "inputs":
        steps = _source_texts(pp, slot, steps)
        counts = [None if ip is None else ROUTER_INPUTS.format(instance=ip[0].id) for ip in slot.params]
    tag = " ".join(["grid" if line else "names" if slot.kind == "choice" else "inputs", "|".join(a or "-" for a in addrs)]
                   + (["|".join(c or "-" for c in counts)] if counts else []) + [c for c, _ in steps])
    pairs = [None if a is None else (a, c) for a, c in zip(addrs, counts or [None] * len(addrs))]
    msgs = _blocks(pairs, lambda ac, e: osc(ac[0], "ANY", partial("VALUE", "FLOAT", "x"), receive=True, send=False, enabled=e)
                   + (osc(ac[1], "ANY", receive=True, send=False, enabled=e) if counts else "")
                   + (osc(ac[1] + LABELS, "ANY", receive=True, send=False) if counts and labelled else ""))   # every Group's: kept
    props = _shared_props(slot, colour, mask=False) + [prop("steps", "i", len(steps)), prop("orientation", "i", 0 if down else 1),
                                                       prop("tag", "s", tag),
                                                       prop("script", "s", CHOICE_SCRIPT % {"max": MAX_INPUTS}
                                                            + (SWITCH_SCRIPT % {"bypass": f"{_member(slot)}_bypass"} if slot.switch else "")
                                                            + (PICK_SCRIPT if slot.popout else "")
                                                            + (BUS_SCRIPT if _bus(slot) else ""))]
    if counts and pp.thumbs:                        # a Bus router's inputs: each tab's pictures (#768)
        pictures = "|".join("" if ip is None else thumb_word(ip[0], pp.instances) for ip in slot.params)
        if pictures.strip("|"):
            props.append(prop(THUMB, "s", pictures))
    out.append(node("RADIO", name, (x, y, w, h), props, values=value("x", -1 if line else 0) + value("touch", "false"), messages=msgs))
    step = w / len(steps)
    if not labelled:
        return out
    size = 12 if step >= 46 or down else 10
    if down:
        step = h / len(steps)
        return out + [label(f"{name}_{c}", text, (x, round(y + i * step), w, round(step)), size) for i, (c, text) in enumerate(steps)]
    out += [label(f"{name}_{c}", text, (round(x + i * step), y, round(step), h), size) for i, (c, text) in enumerate(steps)]
    if counts:                                      # it grows to the inputs offered: the next one's label made,
        n = len(steps) + 1                          # hidden, as the Router keeps one spare (more: export again)
        out.append(label(f"{name}_{n}", str(n), (round(x + w - step), y, round(step), h), 12, visible=False))
    return out


def _grid_nodes(pp, name, slot, frame, colour, bypassed=False):
    """A row of choices as a grid (_place's "grid"): its name over it, then a line of GRID_COLUMNS
    steps under another, each line a row of its own on the one address (CHOICE_SCRIPT: the line
    holding the choice the host feeds back shows it, the others none); the first line is named as
    the row, the rest <row>_line2, <row>_line3, ... (no step's label: <row>_<choice>). `bypassed`
    (_place's "bypass_grid", _offable): its OFF not a step but a Bypass, <row>_bypass, over the
    grid's last column beside its name over the first, the two a name row tall (BYPASS_H), then a
    gap and the lines."""
    x, y, w, h = frame
    steps = _steps(slot, bypassed)
    lines = [steps[i:i + GRID_COLUMNS] for i in range(0, len(steps), GRID_COLUMNS)]
    if len(lines) > 1 and len(lines[-1]) == 1:      # a lone last step joins the line before: TouchOSC
        lines[-2:] = [lines[-2] + lines[-1]]        # draws a one-step radio as two
    if bypassed:
        bx = round(x + w * (GRID_COLUMNS - 1) / GRID_COLUMNS)         # over the last column, as wide
        out = [label(name + "_name", slot.text, (x, y, bx - x - GRID_GAP, BYPASS_H), 12, follow=_follow([slot], [slot.text])),
               *_off_nodes(name + "_bypass", name, slot, steps[0][0], (bx, y, x + w - bx, BYPASS_H), colour)]
        top = y + BYPASS_H + GAP
    else:
        out = [label(name + "_name", slot.text, (x, y, w, HEAD_H), 12, follow=_follow([slot], [slot.text]))]
        top = y + HEAD_H
    pitch = (y + h - top + GRID_GAP) / len(lines)
    tops = [round(top + k * pitch) for k in range(len(lines) + 1)]             # the last: under the frame by a gap
    for k, part in enumerate(lines):
        out += _row_nodes(pp, name if k == 0 else f"{name}_line{k + 1}", slot,
                          (x, tops[k], round(w * min(len(part), GRID_COLUMNS) / GRID_COLUMNS), tops[k + 1] - GRID_GAP - tops[k]),
                          colour, named=False, steps=part)
    if bypassed:                                    # while bypassed, its lines dimmed and hatched as a bypassed card
        lines_frame = (x, top, w, tops[-1] - GRID_GAP - top)       # (BYPASS_SCRIPT, <row>_bypass_card_shade, #736)
        shade = node("BOX", name + "_bypass_card_shade", lines_frame,
                     [prop("color", "c", SHADE), prop("background", "b", True), prop("outline", "b", False),
                      prop("interactive", "b", False), prop("visible", "b", False)])
        rest, texts = _texts_apart(out, lines_frame)
        out = [*rest, shade, _hatch(name + "_bypass_card_hatch", lines_frame, texts), *texts]
    return out


def _off_nodes(name, row, slot, first, frame, colour, title=None):
    """A grid's or a dropdown's Bypass (_grid_nodes, _drawn, OFF_SCRIPT): a toggle, lit while the
    host's choice is OFF, its name inside it; a receive-only message per target (_blocks), the first
    target's on. `title`: a dropdown's, its label itself the button, as a name bar's Bypass is (the
    title over it, <name>_name, not "Bypass"/"Bypassed")."""
    addrs = slot.addresses()
    tag = " ".join([OFF, "|".join(a or "-" for a in addrs), row, first])
    props = [prop("color", "c", colour), prop("tag", "s", tag), prop("buttonType", "i", 2),
             prop("script", "s", OFF_SCRIPT + BYPASS_SCRIPT)]      # the other modules' Bypass look (#736)
    if slot.params[0] is None:
        props.append(prop("visible", "b", False))
    msgs = _blocks(addrs, lambda a, e: osc(a, "ANY", receive=True, send=False, enabled=e))
    button = node("BUTTON", name, frame, props, values=value("x", 0) + value("touch", "false"), messages=msgs)
    if title is not None:
        return [button, label(name + "_name", title, frame, _size_for(title, frame[2] - 8, (12, 10, 9)),
                              visible=slot.params[0] is not None, follow=_follow([slot], [title])).replace(
                                  prop("outline", "b", False), prop("outline", "b", False) + prop("outlineStyle", "i", 0))]
    text = "Bypass"
    return [button,
            label(name + "_label", text, frame, 14 if frame[2] >= _fits(text) else 11).replace(
                prop("outline", "b", False), prop("outline", "b", False) + prop("outlineStyle", "i", 0))]


def _bus(slot):
    """"program" or "preview" for the row of a Bus router's, else None."""
    ids = {p.id for _, p in slot.present}
    return next(iter(ids)) if slot.kind == "inputs" and len(ids) == 1 and ids <= set(BUSES) else None


def _bus_lines(pp, pages, names, targets):
    """BAR_SCRIPT's line for each tab of Perform (`targets`: _tab_targets') whose Bus router picks
    between outputs of a Source panel's Matrix: its rows, and the panel's tab for each of its inputs."""
    panel = {(mid, port): f"{names[i]}:{t}" for i, page in enumerate(pages) if "nest" in page
             for mid, ports in [page["nest"]] for t, port in enumerate(ports, 1)}
    out = []
    for _, i, t, _ in targets:
        rows = {_bus(s): s for item, _ in pages[i]["items"] for s in item[1:] if isinstance(s, Slot) and _bus(s) and s.params[t - 1]}
        if set(rows) != set(BUSES) or len({s.params[t - 1][0].id for s in rows.values()}) != 1:
            continue
        inst = rows["program"].params[t - 1][0]
        ports = {p.number: p.id for p in inst.manifest.inputs}
        feeds = [tuple(inst.wires.get(ports.get(k)) or ()) for k in range(1, _inputs_in_use(inst) + 1)]
        goes = [panel.get(f, "-") if len(f) == 2 and f[0] in pp.instances else "-" for f in feeds]
        if set(goes) - {"-"}:
            out.append(" ".join(["bus", f"{names[i]}:{t}", *(_slot_name(names[i], rows[b]) for b in ("program", "preview")), *goes]))
    pops = {name for (_, _), go in panel.items() for name in [go.split(":")[0]] if any(f" {name}:" in line for line in out)}
    for i, page in enumerate(pages):                # its popout, in the pages' place: all but what picks a source
        if names[i] in pops:
            starts = " ".join(f"{names[i]}_{kind}" for kind in ("in", "salvo", "filterset"))
            out.append(f"pop {names[i]} {TOP_H + MARGIN} {TOP_H + PAGE_H} {LEVEL_Y - GAP} {starts}")
    return out


def _edge(name, frame):
    """The border of what opens over a page: a light line all round, whatever the colours under it."""
    return node("BOX", name, frame, [prop("color", "c", EDGE_COLOUR), prop("interactive", "b", False), prop("background", "b", False),
                                     prop("outline", "b", True), prop("outlineStyle", "i", 0)])


def _shielded(name, frame, edge=False):
    """A dark box, hidden, that takes the touches meant for what is under it; `edge`: with a border."""
    hidden = prop("visible", "b", False)
    return [node("GROUP", name, frame, [prop("background", "b", False), prop("interactive", "b", True), hidden], children=[
        node("BUTTON", f"{name}_shield", (0, 0, *frame[2:]), [prop("color", "c", PANEL_COLOUR), prop("buttonType", "i", 0),
                                                              prop("background", "b", False), prop("outline", "b", False)],
             values=value("x", 0) + value("touch", "false")),
        node("BOX", f"{name}_box", (0, 0, *frame[2:]), [prop("color", "c", PANEL_COLOUR), prop("interactive", "b", False),
                                                        prop("background", "b", True), prop("outline", "b", False)]),
        *([_edge(f"{name}_edge", (0, 0, *frame[2:]))] if edge else [])])]


def _slot_name(page, slot):
    return f"{page}_{slot.key}" if len(slot.params) > 1 else slot.key


def _beside_names(pp, items):
    """`items` with each effect's Bypass moved from its name row's right end to right after its
    group's name, the name's label as wide as its text (the maintainer's choice)."""
    heads = {(f[1], f[0] + f[2] + GAP): k for k, (it, f) in enumerate(items) if it[0] == "head"}
    out = list(items)
    for j, (it, f) in enumerate(items):
        k = heads.get((f[1], f[0])) if it[0] == "bypass" else None
        if k is None:
            continue
        head, (x, y, w, h) = out[k]                 # as wide as the longest name it may follow (each tab's)
        texts = [_head_text(pp, head[1])] + [n[1] for n in pp.shorts([None if ip is None else ip[0].id
                                                                      for ip in head[1].params]) if n is not None]
        tw = min(w, TEXT_PX[12] * max(map(len, texts)) + 2 * GAP)
        out[k] = (head, (x, y, tw, h))
        out[j] = (it, (x + tw + GAP, f[1], f[2], f[3]))
        for i, (other, o) in enumerate(items):      # and its short choice after it (_beside_bypass)
            if other[0] == "row" and (o[0], o[1]) == (f[0] + f[2] + HEAD_GAP, f[1]):
                out[i] = (other, (x + tw + GAP + f[2] + HEAD_GAP, *o[1:]))
    return out


def _headed(slot):
    """The instance a card is named after, for each target (None for one without it)."""
    return [None if ip is None else slot.card or ip[0].id for ip in slot.params]


def _head_text(pp, slot):
    """A group's name: its instance's short label (#581), without its Group's name in front
    ("Side A feedback", "Feedback"); on a shared page, what its targets' say alike ("S1 colour",
    "S2 colour": "Colour")."""
    texts = [pp.short(iid) for iid in _headed(slot) if iid is not None]
    words = [t.split() for t in texts]

    def alike(at):                          # the words all say alike, from the end (-1) or the start (0)
        same = []
        while all(len(w) > len(same) for w in words) and len({w[at - len(same) if at else len(same)] for w in words}) == 1:
            same.append(words[0][at - len(same) if at else len(same)])
        return " ".join(reversed(same) if at else same)
    text = alike(-1) or alike(0) or texts[0]                      # "Source 1", "Source 2": "Source"
    return text[:1].upper() + text[1:]


def _in_group(text, head, p=None):
    """A control's name under it, without its group's name in front: "Feedback decay" under
    Feedback, "Decay", or its first word ("Delay green" under Delay RGB, "Green"); one named as the
    group, its parameter's own name ("Mix"); a first word that shortens the group's ("Kaleido zoom"
    under Kaleidoscope, "Zoom"), as tabs shorten it (#590)."""
    if text.lower() == head.lower():
        return (p.name or _readable(p.id)) if p is not None else text
    first = head.split()[0] if head else ""
    short = text.split()[0] if " " in text else ""
    for front in (head, first, short if len(short) >= 4 and first.lower().startswith(short.lower()) else ""):
        if front and text.lower().startswith(front.lower() + " "):
            rest = text[len(front) + 1:]
            return rest[:1].upper() + rest[1:]
    return text


def _item_nodes(pp, page, item, frame, colour):
    """An item's nodes; on a shared page, those of a control the first tab lacks start hidden
    (TARGET_SCRIPT and CHOICE_SCRIPT show them on a tab that has it)."""
    nodes = _drawn(pp, page, item, frame, colour)
    if len(item[1].params) > 1 and item[1].params[0] is None and item[0] not in ("head", "bypass", "name_bar", "card"):
        nodes = [n.replace(prop("visible", "b", True), prop("visible", "b", False)) for n in nodes]
    return nodes


def _drawn(pp, page, item, frame, colour):
    x, y, w, h = frame
    kind = item[0]
    if kind == "row":
        return _row_nodes(pp, _slot_name(page, item[1]), item[1], frame, colour)
    if kind == "grid":
        return _grid_nodes(pp, _slot_name(page, item[1]), item[1], frame, colour)
    if kind == "bypass_grid":
        return _grid_nodes(pp, _slot_name(page, item[1]), item[1], frame, colour, bypassed=True)
    if kind == "preview":                           # under its Program: what each step is, the row above says
        return _row_nodes(pp, _slot_name(page, item[1]), item[1], frame, colour, named=False, labelled=False)
    if kind in ("program", "quantize"):             # unnamed (#727): its Preview under it, or Now, Beat, Bar
        return _row_nodes(pp, _slot_name(page, item[1]), item[1], frame, colour, named=False)
    if kind == "blend":                             # unnamed too, down the page's right (_chain_panels)
        steps = [(c, SHORT.get(c, _readable(c))) for c in CHAIN_BLENDS if c in item[1].present[0][1].choices]
        return _row_nodes(pp, _slot_name(page, item[1]), item[1], frame, colour, named=False, steps=steps, down=True)
    if kind == "card":
        return _card_nodes(page, item, frame, colour)
    slot = item[1]
    name = _slot_name(page, slot)
    if kind == "take":
        return _button_nodes(name, slot, frame, colour, text_inside=True)
    if kind == "head":
        text = _head_text(pp, slot)                 # following each tab's short label (#581) where it ends
        names = pp.shorts(_headed(slot))            # with the text drawn
        ends = all(n is None or n[1].lower().endswith(text.lower()) for n in names)    # ("S1 colour": "Colour")
        return [label(f"{name}_group", text, frame, 12, follow=followed([names], [text]) if ends else None)]
    if kind == "bypass":                            # beside its group's name, its page's colour, as the rig's
        nodes = _button_nodes(name, slot, frame, colour, text_inside=True,
                              extra=BYPASS_SCRIPT + (SWITCHED_SCRIPT % {"row": slot.row} if slot.row else ""))
        return nodes[:1] + [n.replace(prop("outline", "b", False), prop("outline", "b", False) + prop("outlineStyle", "i", 0))
                            for n in nodes[1:]]     # "Bypassed" in a white box, while on (BYPASS_SCRIPT)
    if kind == "name_bar":                          # a narrow group's: its name drawn over it (head)
        return _button_nodes(name, slot, frame, colour, extra=BYPASS_SCRIPT + (SWITCHED_SCRIPT % {"row": slot.row} if slot.row else ""))
    head = _head_text(pp, slot)
    text = _in_group(slot.text, head, slot.present[0][1])
    if kind == "picker" and not _offable(slot):
        return _picker_nodes(pp, name, slot, frame, colour, text)
    if kind == "picker":                            # its label a Bypass over it, its choices all but "off"
        under = _pick_under(slot)
        button = (x, y + under, w, h - under)
        out = [*_off_nodes(name + "_bypass", name, slot, _steps(slot, True)[0][0], (x, y, w, BYPASS_H), colour, text),
               *_picker_nodes(pp, name, slot, button, colour, None)]
        shade = node("BOX", name + "_bypass_card_shade", button,       # while bypassed, dimmed and hatched (BYPASS_SCRIPT)
                     [prop("color", "c", SHADE), prop("background", "b", True), prop("outline", "b", False),
                      prop("interactive", "b", False), prop("visible", "b", False)])
        rest, texts = _texts_apart(out[2:], button)
        return [*out[:2], *rest, shade, _hatch(name + "_bypass_card_hatch", button, texts), *texts]
    if kind == "fader":                             # half its column, up to PAGE_FADER_MAX (the rig's effect pages')
        fw = min(PAGE_FADER_MAX, round(w / 2))
        fx = x + (w - fw) // 2                      # its name inside its foot, as the levels', over its edges by
        under = _under(name, text, (fx - NAME_OVER, y + h - LABEL_H, fw + 2 * NAME_OVER, LABEL_H),  # NAME_OVER at most (the
                       _follow([slot], [text]))     # maintainer's choice over the rig's name under it)
        if not all(is_camera_rocker(ip) for ip in slot.present):
            return [_fader_nodes(pp, name, slot, (fx, y, fw, h), colour), under]
        fw = min(w, BUTTON + 1 + WHEEL_BAR)             # a PTZ camera's zoom or focus: a rocker, + over \u2212, each a
        fx = x + (w - fw) // 2                          # button wide, its name in its foot as a fader's
        bar, room = wheel_frames((fx, y, fw, h), False)
        return [_fader_nodes(pp, name, slot, bar, colour, bar=True),
                *rocker(name, room, colour, CAMERA_ROCKERS[slot.present[0][1].id], 0, False,
                        visible=slot.params[0] is not None),
                under, *auto_shade(name, slot, (fx, y, fw, h))]
    if kind == "xy":
        ys = item[2]
        texts = [text, _in_group(ys.text, head, ys.present[0][1])]
        return [_xy_nodes(pp, name, slot, ys, (x, y, w, h - LABEL_H), colour),
                _under(name, " / ".join(texts), (x, y + h - LABEL_H, w, LABEL_H), _follow([slot, ys], texts))]
    if kind == "colour":
        return _swatch_nodes(name, slot, (x + (w - BUTTON) // 2, y, BUTTON, BUTTON), text, _follow([slot], [text]), (x, w))
    bw = BUTTON                                     # a square, no more (the maintainer: "a lot of interior padding")
    return _button_nodes(name, slot, (x + (w - bw) // 2, y, bw, BUTTON), colour) + [
        _under(name, text, (x, y + BUTTON, w, LABEL_H), _follow([slot], [text]))]


def _whose(slot):
    """A choice with no card to say whose it is, named as another module's in its Group (two mirrors'
    "Edge"), with its module's name before its own; a rename still reaches it (Slot.names)."""
    front = f"{slot.whose} "
    if slot.text.lower().startswith(front.lower()):
        return slot
    out = copy.copy(slot)
    out.text, out.names = front + slot.text, [n and (*n[:2], front) for n in slot.names]
    return out


def _items_nodes(pp, page, items, colour, size=(SIZE[0], PAGE_H)):
    """(the nodes of a page's `items` [(item, frame)], the (instance id, parameter id) they lay out);
    `size`: of the group they go in, which a dropdown's panel is kept inside."""
    nodes, cards, laid = [], [], set()
    headed = {_member(item[1]) for item, _ in items if item[0] == "head"}
    for item, frame in _beside_names(pp, items):
        if item[0] in ("row", "picker") and item[1].whose and _member(item[1]) not in headed:
            item = (item[0], _whose(item[1]))
        nodes += _item_nodes(pp, page, item, frame, colour)
        if item[0] == "card" and len(item) > 2:
            cards.append((item, frame))
        if item[0] not in ("bypass", "name_bar", "card"):      # an effect's Bypass made for its group: not a Control laid out
            laid |= {(ip[0].id, ip[1].id) for s in item[1:] for ip in s.present}
    for item, frame in cards:                       # over the controls: a bypassed card's shade and hatch (#727),
        nodes, texts = _texts_apart(nodes, _under_head(frame))                  # and its names over those
        nodes += [_card_shade(page, item, frame), _card_hatch(page, item, frame, texts), *texts]
    nodes += _picker_panels(pp, page, items, colour, size)      # over everything of the page's
    return nodes, laid


def _picker_panels(pp, page, items, colour, size):
    return [_picker_panel(pp, _slot_name(page, item[1]), item[1], frame, colour, size, _offable(item[1])) if item[0] == "picker"
            else _swatch_panel(pp, _slot_name(page, item[1]), item[1], (*frame[:3], BUTTON), colour, size)
            for item, frame in items if item[0] in ("picker", "colour")]


def _swatch_nodes(name, slot, frame, text, follow=None, under=None):
    """A colour as one button (rule 12) in the colour it has now, which shows and hides its picker
    (_swatch_panel), its name under it, `under` (x, width) wide where that isn't the button's."""
    x, y, w, h = frame
    inst, p = slot.present[0]
    now = str(inst.values.targets.get(p.id, p.default))
    rgb = [int(now[k:k + 2], 16) / 255 for k in (1, 3, 5)] if re.fullmatch(r"#[0-9a-fA-F]{6}", now) else [0, 0, 0]
    low = max(0, 0.2 - max(rgb))                    # a near black still shows, as its pad draws it (COLOUR_PAD_SCRIPT)
    shown = slot.params[0] is not None
    lx, lw = under or (x, w)
    return [node("BUTTON", name + SWATCH, frame, [prop("color", "c", tuple(v + low for v in rgb)), prop("buttonType", "i", 0),
                                                  prop("script", "s", SWATCH_SCRIPT), prop("visible", "b", shown)],
                 values=value("x", 1) + value("touch", "false")),
            _under(name, text, (lx, y + h, lw, LABEL_H), follow)]


def _swatch_panel(pp, name, slot, frame, colour, size=(SIZE[0], PAGE_H)):
    """The panel a colour's button (at `frame`) opens, hidden: its picker (colour_nodes), as big as
    the page has room for up to PICKER_MAX wide. `size`: of the group it goes in, which it fills."""
    wide, high = size
    pw = min(wide - 2 * MARGIN, PICKER_MAX + 2 * MARGIN)
    tall = min(high - 2 * MARGIN - BUTTON + GAP - MARGIN, PICKER_MAX + BUTTON)
    kids, (px, py) = _panel_shell(name + PICKS, _panel_heading(pp, slot), frame, (pw, BUTTON - GAP + tall + MARGIN), size)
    kids += colour_nodes(name, slot, (px + MARGIN, py + BUTTON - GAP, pw - 2 * MARGIN, tall), colour, None)
    return _panel_group(name + PICKS, kids, size)


def _panel_heading(pp, slot):
    """What a control's panel is headed: its name, after its module's where that doesn't say it (which mirror's fold)."""
    head = _head_text(pp, slot)
    return slot.text if slot.text.lower().startswith(head.lower()) else f"{head} · {slot.text}"


def _panel_shell(panel, heading, frame, inside, size):
    """What a panel `inside` (width, height) big is drawn on, over a group of `size`: a shield that
    closes it at a tap anywhere else, a shade, its back, edge and `heading`; and its corner,
    beside its button at `frame` where there is room."""
    (x, y, w, _), (pw, ph), (wide, high) = frame, inside, size
    px = x + w + GAP if x + w + GAP + pw <= wide - MARGIN else x - GAP - pw if x - GAP - pw >= MARGIN else (wide - pw) // 2
    py = max(MARGIN, min(y - BUTTON, high - MARGIN - ph))
    return [node("BUTTON", f"{panel}_shield", (0, 0, wide, high),
                 [prop("color", "c", PANEL_COLOUR), prop("buttonType", "i", 0), prop("background", "b", False), prop("outline", "b", False),
                  prop("tag", "s", panel), prop("script", "s", TIMING_SCRIPT)], values=value("x", 0) + value("touch", "false")),
            node("BOX", f"{panel}_shade", (0, 0, wide, high), [prop("color", "c", SHADE), prop("interactive", "b", False),
                                                               prop("background", "b", True), prop("outline", "b", False)]),
            node("BOX", f"{panel}_back", (px, py, pw, ph), [prop("color", "c", PANEL_COLOUR), prop("interactive", "b", False),
                                                            prop("background", "b", True), prop("outline", "b", False)]),
            _edge(f"{panel}_edge", (px, py, pw, ph)),
            label(f"{panel}_heading", heading, (px + MARGIN, py, pw - 2 * MARGIN, BUTTON - GAP), 16)], (px, py)


def _panel_group(panel, kids, size):
    return node("GROUP", panel, (0, 0, *size), [prop("background", "b", False), prop("interactive", "b", True),
                                                prop("visible", "b", False)], children=kids)


def _picker_nodes(pp, name, slot, frame, colour, text):
    """A choice as one button (_popped): what it is over what it is on, and a mark that it opens; it
    shows and hides its panel (_picker_panel), as the Timing popout's does. `text` None: under its
    Bypass, which is its label, so it says what it is on alone, "off" none of its choices."""
    x, y, w, h = frame
    inst, p = slot.present[0]
    bare = text is None
    texts = dict(_steps(slot, bare))
    now = str(inst.values.targets.get(p.id, p.default))
    if bare and now not in texts:
        now = next(iter(texts))
    addresses = slot.addresses()
    size = min(_size_for(t, w - 24, PICK_SIZES) for t in texts.values())
    tag = "\n".join(["|".join(a or "-" for a in addresses)] + [f"{c}={t}" for c, t in texts.items()])
    hidden = [prop("visible", "b", False)] if slot.params[0] is None else []      # the first tab is without it
    shown = slot.params[0] is not None
    return [node("BUTTON", name + "_picker", frame, [prop("color", "c", colour), prop("buttonType", "i", 0), prop("tag", "s", name + PICKS),
                                                     prop("script", "s", TIMING_SCRIPT), *hidden],
                 values=value("x", 0) + value("touch", "false")),
            *([] if bare else [label(name + "_name", text, (x, y + 3, w, 18), _size_for(text, w - 8, (12, 10, 9)), visible=shown,
                                     follow=_follow([slot], [text]))]),
            node("LABEL", name + "_picked", (x, y + 2, w - 18, h - 4) if bare else (x, y + 18, w - 18, h - 20),
                 [prop("outline", "b", False), prop("textSize", "i", size), prop("interactive", "b", False), prop("background", "b", False),
                  prop("color", "c", COLOURS["text"]), prop("tag", "s", tag), prop("script", "s", PICKED_SCRIPT), *hidden],
                 values=value("text", texts.get(now, "")),
                 messages="".join(osc(a, "ANY", receive=True, send=False) for a in dict.fromkeys(filter(None, addresses)))),
            label(name + "_opens", "\u25be", (x + w - 22, y + 2 if bare else y + 18, 18, h - 4 if bare else h - 20), 14, visible=shown)]


def _picker_panel(pp, name, slot, frame, colour, size=(SIZE[0], PAGE_H), bare=False):
    """A picker's panel, hidden: its choices, big, a few a line, beside its button; a tap anywhere
    else on the page closes it. Its lines are a grid's (CHOICE_SCRIPT), named as the row they stand for.
    `size`: of the group it goes in, which it fills."""
    steps = _steps(slot, bare)
    across = max(3, -(-len(steps) // 4))
    lines = [steps[i:i + across] for i in range(0, len(steps), across)]
    if len(lines) > 1 and len(lines[-1]) == 1:      # TouchOSC draws a one-step radio as two
        lines[-2:] = [lines[-2] + lines[-1]]
    wide, high = size
    pw = min(wide - 2 * MARGIN, max(map(len, lines)) * PICK_STEP_W + 2 * MARGIN)
    each = min(PICK_STEP_H, (high - 2 * MARGIN - BUTTON - MARGIN) // len(lines) - GAP)
    ph = BUTTON - GAP + len(lines) * (each + GAP) + MARGIN
    kids, (px, py) = _panel_shell(name + PICKS, _panel_heading(pp, slot), frame, (pw, ph), size)
    for k, part in enumerate(lines):
        made = _row_nodes(pp, name if k == 0 else f"{name}_line{k + 1}", slot,
                          (px + MARGIN, py + BUTTON - GAP + k * (each + GAP), round((pw - 2 * MARGIN) * len(part) / max(map(len, lines))), each),
                          colour, named=False, steps=part)
        kids += made
    return _panel_group(name + PICKS, kids, size)


def _panel_nodes(pp, page, panels, colour):
    """A page's chains' panels (_chain_panels, #889): (their nodes, what they lay out). One group,
    <page>_chains, holds for each chain with Controls its group, <page>_chain<input>, and the box
    that shows it while the router's Program is that input, <page>_chain<input>_routes
    (CAMERA_SCRIPT, the tag as a Source panel's camera's: the one crosspoint is the router's
    Program). They are inside a group so the tab row's "target" isn't theirs (TAB_SCRIPT tells a
    page's own children): the script would give a bypassed card's shade the tab's colour. The
    panel of the chain on Program as the layout is made starts shown."""
    router = pp.instances[panels["router"]]
    address = PARAM_ADDRESS.format(instance=router.id, param="program")
    routed = int(round(router.values.targets["program"]))
    x, y, w, h = panels["frame"]
    inner, laid = [], set()
    for n, items in panels["chains"]:
        if not items:
            continue
        nodes, played = _items_nodes(pp, page, items, colour, (w, h))      # an effect two chains share is in both groups, by one name:
                                                                    # a control's script looks for its parts in its own
        laid |= played
        inner.append(node("BOX", f"{page}_chain{n}_routes", (0, 0, 1, 1),
                          [prop("color", "c", colour), prop("background", "b", False), prop("interactive", "b", False),
                           prop("visible", "b", False), prop("tag", "s", f"{address}={routed}\ninput {n}"),
                           prop("script", "s", CAMERA_SCRIPT)],
                          messages=osc(address, "ANY", receive=True, send=False)))
        inner.append(node("GROUP", f"{page}_chain{n}", (0, 0, w, h),
                          [prop("background", "b", False), prop("interactive", "b", True), prop("visible", "b", n == routed)],
                          children=nodes))
    return [node("GROUP", f"{page}_chains", (x, y, w, h), [prop("background", "b", False), prop("interactive", "b", True)],
                 children=inner)], laid


def _card_name(page, item):
    """A card's BOX: <its Bypass>_card (BYPASS_SCRIPT finds it so), else <its first control>_card,
    one a part: an instance wider than a band has a card per band, each named apart."""
    return _slot_name(page, item[2] if len(item) > 2 else item[1]) + "_card"


def _card_nodes(page, item, frame, colour):
    """An instance's card (#727), behind its controls: its fill (<card>, CARD_FILL) and its outline
    (<card>_edge, CARD_EDGE) in its Group's colour, following the tab on a shared page (CARD_SCRIPT)."""
    name = _card_name(page, item)
    script = [prop("script", "s", CARD_SCRIPT)] if len(item[1].params) > 1 else []
    common = [prop("interactive", "b", False)]
    return [node("BOX", name, frame, [prop("color", "c", (*colour[:3], CARD_FILL)), prop("background", "b", True),
                                      prop("outline", "b", False)] + common + script),
            node("BOX", name + "_edge", frame, [prop("color", "c", (*colour[:3], CARD_EDGE)), prop("background", "b", False),
                                                prop("outline", "b", True), prop("outlineStyle", "i", 0)] + common + script)]


def _card_shade(page, item, frame):
    """A bypassed card's shade over its controls, under its name row, hidden till its Bypass is on
    (BYPASS_SCRIPT, <card>_shade): drawn after the page's controls, touches passing through it."""
    return node("BOX", _card_name(page, item) + "_shade", _under_head(frame),
                [prop("color", "c", SHADE), prop("background", "b", True), prop("outline", "b", False),
                 prop("interactive", "b", False), prop("visible", "b", False)])


def _card_hatch(page, item, frame, texts):
    """A bypassed card's hatch (#736: not by colour alone, from across a dark room): rows of faint
    white slashes over its controls, under its name row and clear of its `texts` (labels' nodes),
    hidden till its Bypass is on (BYPASS_SCRIPT, <card>_hatch)."""
    return _hatch(_card_name(page, item) + "_hatch", _under_head(frame), texts)


def _under_head(frame):
    """A card's frame but its name row: what its shade and hatch cover."""
    x, y, w, h = frame
    top = CARD_PAD + BYPASS_H
    return x, y + top, w, h - top


def _texts_apart(nodes, frame):
    """(the other nodes, the labels whose text is in `frame`): a card's labels are drawn over its shade
    and hatch, so its controls' names stay bright and clear while it is bypassed."""
    x, y, w, h = frame
    texts = []
    for n in nodes:
        if " type='LABEL'>" in n[:n.index(">") + 1]:
            tx, ty, tw, th = _text_line(n)
            if tx < x + w and tx + tw > x and ty < y + h and ty + th > y:
                texts.append(n)
    return [n for n in nodes if n not in texts], texts


def _text_line(text):
    """Where a label's node has its line of text: its frame's width, its middle's height (any text: a
    label that follows a name changes it)."""
    x, y, w, h = (int(float(v)) for v in re.search(r"<x>([-\d.]+)</x><y>([-\d.]+)</y><w>([-\d.]+)</w><h>([-\d.]+)</h>", text).groups())
    tall = min(h, round(1.2 * int(re.search(r"<key>(?:<!\[CDATA\[)?textSize(?:\]\]>)?</key><value>(\d+)", text).group(1))))
    return x, y + (h - tall) // 2, w, tall


def _hatch(name, frame, texts=(), lines=()):
    """A hatch (_card_hatch), hidden: a GROUP of rows of slashes, each a label (<name>_<k>) a line high
    (TouchOSC draws a label's text on one line alone), every other row shifted half a step, the last
    clipped to the frame. A row stops short of the text lines of `texts` it would cross (or `lines`,
    as _text_line's): a label for each stretch between them."""
    x, y, w, h = frame
    lines, rows = [*lines, *map(_text_line, texts)], []
    for k in range(-(-h // HATCH_LINE)):
        top, tall = k * HATCH_LINE, min(HATCH_LINE, h - k * HATCH_LINE)
        start, stretches = 0, []
        for tx, _, tw, _ in sorted(t for t in lines if t[1] < y + top + tall and t[1] + t[3] > y + top):
            stretches.append((start, tx - x - HATCH_CLEAR))
            start = max(start, tx + tw - x + HATCH_CLEAR)
        for a, b in [*stretches, (start, w)]:
            a, b = max(a, 0), min(b, w)
            if b - a >= 2 * HATCH_PITCH:
                rows.append(node("LABEL", f"{name}_{len(rows) + 1}", (a, top, b - a, tall),
                                 [prop("outline", "b", False), prop("textSize", "i", HATCH_SIZE), prop("interactive", "b", False),
                                  prop("background", "b", False), prop("textClip", "b", True), prop("textAlignH", "i", 1),
                                  prop("color", "c", HATCH), prop("textColor", "c", HATCH)],
                                 values=value("text", ("/ " * ((b - a) // HATCH_PITCH + 2))[k % 2:])))
    return node("GROUP", name, frame, [prop("visible", "b", False), prop("interactive", "b", False),
                                       prop("background", "b", False), prop("outline", "b", False)],
                children=rows)


def _holds(pages, tabs, placed=frozenset()):
    """For each tab, the instances its controls play (on a page shared by n tabs, tab t's), but for
    a Control `placed` there from another Group's (#654: the Logo page doesn't play the Composition,
    so the Master stands under the Composition's tab alone, the Logo level under Logo's)."""
    out = []
    for _, i, t, n in tabs:
        ids = set()
        for item, _ in _every_item(pages[i]):
            for slot in item[1:]:
                ps = [slot.params[t - 1]] if n > 1 else slot.params
                ids |= {ip[0].id for ip in ps if ip is not None and (ip[0].id, ip[1].id) not in placed}
        out.append(ids)
    return out


def _master_level(pp, strip, tabs, holds):
    """The Perform view's level named Master and the tabs it stands under (its Group's), or (None, [])."""
    floats = [s for s in strip if s.kind == "float"]
    master = next((s for s in floats[1:] if s.text.lower() == MASTER), None)
    if master is None or not tabs:
        return master, []
    group = {pp.group_of.get(ip[0].id) for ip in master.present} - {None}
    ids = {m for m, g in pp.group_of.items() if g in group} | {ip[0].id for ip in master.present}
    columns = [k for k in range(len(tabs)) if ids & holds[k]] or [len(tabs) - 1]
    return master, list(range(min(columns), max(columns) + 1))


def perform_colours(pp, strip, tabs, holds, palette=PALETTE, more=None):
    """Perform's tab row's colours (tab_colours, `more` its continuations): the palette's layers'
    in turn (the rig's), the Master's tabs its master colour (the rig's magenta)."""
    _, columns = _master_level(pp, strip, tabs, holds)
    return tab_colours(more or [False] * len(tabs), palette["layers"], {k: palette["master"] for k in columns})


def _strip(pp, strip, tabs, page_names, holds, palette=PALETTE, more=None):
    """The part under the pages, as the rig's: the tab row, a colour per tab (perform_colours);
    under each tab its level (the Perform view's of the tab's text, else of an instance that tab
    alone plays), in its tab's colour; the level named Master at the right, under its Group's
    tabs, as the others; a line of the Perform view's choices and buttons; Timing (_timing), the
    crossfader (the Perform view's first number) and Tap along the bottom. ([nodes],
    the Perform view's slots it had no room for)."""
    out = []
    w = SIZE[0] - 2 * MARGIN
    step = w / len(tabs) if tabs else 0
    colours = perform_colours(pp, strip, tabs, holds, palette, more)
    if tabs:
        out += _tab_radio("tabs", [(text, page_names[i], t, n) for text, i, t, n in tabs], (MARGIN, TAB_Y, w, TAB_H), colours)
    floats = [s for s in strip if s.kind == "float"]
    crossfader = floats[0] if floats else None
    master, columns = _master_level(pp, strip, tabs, holds)
    under, overflow = {}, [s for s in strip if s.kind == "color"]      # a picker is higher than the strip
    for s in floats[1:]:
        if s is master:
            if not columns:
                overflow.append(s)
            continue
        free = [k for k in range(len(tabs)) if k not in under and k not in columns]
        k = next((k for k in free if _names(tabs[k][0], s.text)), None)
        if k is None:
            ids = {ip[0].id for ip in s.present}
            playing = [k for k in range(len(tabs)) if ids & holds[k]]
            k = playing[0] if len(playing) == 1 and playing[0] in free else None
        if k is None:
            overflow.append(s)
        else:
            under[k] = s
    colour = STRIP_COLOUR
    on_line = [s for s in strip if s.kind in ("choice", "inputs", "toggle", "trigger")]
    level_h = LEVEL_H if on_line else BOTTOM_Y - GAP - LEVEL_Y        # no line of rows: the levels take it
    levels = [(k, k + 1, s) for k, s in sorted(under.items())]
    if columns:                                     # the Master: as the others, centred under its Group's tabs
        levels.append((columns[0], columns[-1] + 1, master))
    for k0, k1, s in levels:
        x = MARGIN + (k0 + k1) * step / 2
        level_w = min(LEVEL_W, int(step) - 4)       # clear of the next tab's, however many tabs there are
        frame = (round(x - level_w / 2), LEVEL_Y, level_w, level_h)
        out.append(_fader_nodes(pp, s.key, s, frame, colours[k0]))
        if k1 - k0 > 1 or not _names(tabs[k0][0], s.text):
            out.append(label(s.key + "_name", s.text, (frame[0] - 10, LEVEL_Y + level_h - LABEL_H, LEVEL_W + 20, LABEL_H), 11))
    width, end = w, MARGIN + w
    x = MARGIN
    for s in strip:
        if s.kind in ("choice", "inputs"):
            rw = min(width, _row_width(s, width))
        elif s.kind in ("toggle", "trigger"):
            rw = 72
        else:
            continue
        if x + rw > end:
            overflow.append(s)
            continue
        if s.kind in ("choice", "inputs"):
            out += _row_nodes(pp, s.key, s, (x, LINES_Y, rw, LINE_H), colour, named=not _quantize(s))   # as wide (#727)
        else:
            out += _button_nodes(s.key, s, (x, LINES_Y, rw, LINE_H), colour, text_inside=True)
        x += rw + GAP
    tap = (SIZE[0] - MARGIN - TAP_W, BOTTOM_Y, TAP_W, BOTTOM_H)      # its label, the tempo
    opens, panel = _timing((MARGIN, BOTTOM_Y, TIMING_W, BOTTOM_H))
    out += opens
    out += button("tap", "Tap", TAP, tap, TAP_COLOUR)[:1] + [
        label("tap_label", "Tap", (tap[0] + GAP, tap[1] + 2, 60, 18), 11),
        readout("tap_bpm", BPM_ADDRESS, (tap[0], tap[1] + 10, tap[2], tap[3] - 10), "", 24)]
    if crossfader is not None:
        left = MARGIN + TIMING_W + 2 * GAP
        frame = (left, BOTTOM_Y, tap[0] - 2 * GAP - left, BOTTOM_H)
        out += [_fader_nodes(pp, crossfader.key, crossfader, frame, colour, orientation=1),
                label(crossfader.key + "_name", crossfader.text, frame, 14)]
    return out + [panel], overflow                  # last: over everything of Perform's


def _timing(frame):
    """The Timing popout (#903): its button at `frame`, showing the global Quantize, and its panel, hidden,
    over Perform's pages: the tab row, the levels, Tap and the crossfader stay in reach. A line each: the
    global Quantize; the tempo's steps, ÷2, ×2, Resync, the tempo and what leads the clock; the beats in a
    bar. ([the button's nodes], the panel)."""
    x, y, w, h = frame
    panel = f"{TIMING}_panel"

    def opens(name, text, at, size):
        return [node("BUTTON", name, at, [prop("color", "c", TAP_COLOUR), prop("buttonType", "i", 0), prop("tag", "s", panel),
                                          prop("script", "s", TIMING_SCRIPT)], values=value("x", 0) + value("touch", "false")),
                label(f"{name}_label", text, at if name != TIMING else (at[0], at[1] + 2, at[2], 18), size)]
    out = opens(TIMING, "Timing", frame, 11) + [
        readout(f"{TIMING}_shows", QUANTIZE_ADDRESS + LABEL, (x, y + 14, w, h - 14), "", 20)]
    pw, body = SIZE[0], (PAGE_H - BUTTON - 2 * GAP - 2 * MARGIN - 3 * TIMING_LINE_H) // 2
    kids = [node("BUTTON", f"{panel}_shield", (0, 0, pw, PAGE_H),       # the page under it takes no touch
                 [prop("color", "c", PANEL_COLOUR), prop("buttonType", "i", 0), prop("background", "b", False),
                  prop("outline", "b", False)], values=value("x", 0) + value("touch", "false")),
            node("BOX", f"{panel}_back", (0, 0, pw, PAGE_H), [prop("color", "c", PANEL_COLOUR), prop("interactive", "b", False),
                                                              prop("background", "b", True), prop("outline", "b", False)]),
            _edge(f"{panel}_edge", (0, 0, pw, PAGE_H)),
            label(f"{panel}_heading", "Timing", (MARGIN, GAP, pw - 2 * MARGIN - TAKE_W - GAP, BUTTON), 16),
            *opens(f"{panel}_close", "Close", (pw - MARGIN - TAKE_W, GAP, TAKE_W, BUTTON), 16)]
    x0, wide = MARGIN + TIMING_NAME_W, pw - 2 * MARGIN - TIMING_NAME_W

    def line(k, name, text):
        top = BUTTON + 2 * GAP + MARGIN + k * (TIMING_LINE_H + body)
        kids.append(label(f"{panel}_{name}_name", text, (MARGIN, top, TIMING_NAME_W - GAP, TIMING_LINE_H), 16))
        return top
    top = line(0, "quantize", "Quantize")
    kids.extend(row(f"{TIMING}_quantize", "names", QUANTIZE_ADDRESS, TIMING_STEPS, (x0, top, wide, TIMING_LINE_H), TAP_COLOUR))
    top = line(1, "tempo", "Tempo")
    each = wide * 0.7 / len(TEMPO_BUTTONS)
    for n, (name, text, address) in enumerate(TEMPO_BUTTONS):
        at = (round(x0 + n * each), top, round(each) - GAP, TIMING_LINE_H)
        kids.extend(button(name, text, address, at, TAP_COLOUR)[:1] + [label(name + "_label", text, at, 18)])
    left = round(x0 + len(TEMPO_BUTTONS) * each)
    kids += [readout(f"{TIMING}_bpm", BPM_ADDRESS, (left, top, pw - MARGIN - left, 40), "", 26),
             readout(f"{TIMING}_source", CLOCK_SOURCE, (left, top + 40, pw - MARGIN - left, TIMING_LINE_H - 40), "", 13)]
    top = line(2, "bar", "Beats in a bar")
    kids.extend(row(f"{TIMING}_bar", "numbers", BEATS_PER_BAR, [(str(n), str(n)) for n in TIMING_BARS],
                    (x0, top, wide, TIMING_LINE_H), TAP_COLOUR))
    return out, node("GROUP", panel, (0, TOP_H, pw, PAGE_H), [prop("background", "b", False), prop("interactive", "b", True),
                                                                prop("visible", "b", False)], children=kids)


def _tab_targets(pages, tabs):
    """The tab row's steps, (text, page, t, n): on a page n tabs share, tab t points its controls
    at its Group (TAB_SCRIPT)."""
    return [(t, i, k, pages[i]["targets"]) for t, i, k in tabs]


def _hex(colour):
    return "".join(f"{round(c * 255):02x}" for c in colour[:3])


def tab_colours(more, palette, fixed=None):
    """A colour per tab (docs/touchosc-style.md): the next of `palette` each, those `fixed`
    ({index: colour}) theirs, and a tab whose `more` is true (its page continues the one before's:
    "Logo 2" after "Logo") the same as the one before."""
    out, k = [], 0
    for i, cont in enumerate(more):
        if fixed and i in fixed:
            out.append(fixed[i])
        elif cont and out and not (fixed and i - 1 in fixed):
            out.append(out[-1])
        else:
            out.append(palette[k % len(palette)])
            k += 1
    return out


def _more(pages, tabs):
    """For each tab ((text, page, ...)), whether its page continues the one before's (plan's add)."""
    return [bool(pages[t[1]].get("more")) for t in tabs]


TAB_MEMORY = "tab_memory"


def tab_memory():
    """The hidden label, a child of the root, whose text the tab rows note their steps in
    (TAB_SCRIPT's MEMORY, #659): TouchOSC keeps it over a served layout sent whole again."""
    return label(TAB_MEMORY, "", (0, 0, 1, 1), visible=False)


def _tab_radio(name, steps, frame, colours, shown=0, hidden=False):
    """A tab row (TAB_SCRIPT) of `steps` [(text, page name, t, n)], its step `shown` picked, as the
    rig's pagers: each step in its colour of `colours`, dim (TAB_OFF) behind it (a BOX each,
    <name>_<k>_tab), the picked one full (the RADIO takes its colour). `hidden`: the RADIO alone,
    unseen, a pager the top bar's menus switch by script (MENU_SCRIPT, #727)."""
    x, y, w, h = frame
    step = w / len(steps)
    tag = " ".join(["tabs"] + [f"{page}:{t}:{n}:{_hex(c)}" for (_, page, t, n), c in zip(steps, colours)])
    if hidden:
        return [node("RADIO", name, frame, [prop("color", "c", colours[shown]), prop("background", "b", False),
                                            prop("steps", "i", len(steps)), prop("orientation", "i", 1),
                                            prop("visible", "b", False), prop("interactive", "b", False),
                                            prop("tag", "s", tag), prop("script", "s", TAB_SCRIPT)],
                     values=value("x", shown) + value("touch", "false"))]
    boxes = [node("BOX", f"{name}_{k + 1}_tab", (round(x + k * step) + 1, y, round(step) - 2, h),
                  [prop("color", "c", (*c[:3], TAB_OFF)), prop("interactive", "b", False), prop("background", "b", True)])
             for k, c in enumerate(colours)]
    return boxes + [node("RADIO", name, frame, [prop("color", "c", colours[shown]), prop("background", "b", False),
                                                prop("steps", "i", len(steps)), prop("orientation", "i", 1),
                                                prop("tag", "s", tag), prop("script", "s", TAB_SCRIPT)],
                         values=value("x", shown) + value("touch", "false"))] + [
        label(f"{name}_{k + 1}", text, (round(x + k * step), y, round(step), h), 13,
              follow=followed([[text.follow]], [str(text)]) if isinstance(text, _Followed) else None)
        for k, (text, _, _, _) in enumerate(steps)]


def _page_ids(page, nodes):
    """A page's tag: for each tab it plays, "|" between them, the ids its controls' OSC addresses (in
    `nodes`, XML) name for that tab, in order; ids no control of the page plays for one tab alone (a
    Group's, that labels follow) in each. Its tab row asks the host to sync the picked tab's (TAB_SCRIPT)."""
    named = list(dict.fromkeys(re.findall(r"/lumensynth/([A-Za-z0-9_]+)/", "".join(nodes))))
    n = page["targets"]
    owner = {}                                      # instance id -> the tabs it plays for
    for item, _ in _every_item(page):
        for slot in item[1:]:
            for t, ip in enumerate(getattr(slot, "params", ()) or ()):
                if ip is not None and t < n:
                    owner.setdefault(ip[0].id, set()).add(t)
    parts = [" ".join(i for i in named if i not in owner or t in owner[i]) for t in range(n)]
    return "|".join(p or " ".join(named) or "-" for p in parts)    # never empty: Lua's split skips one


def _outputs_used(pp, inst):
    """A Matrix's outputs in use, as ids: those wired from or named (a spare is neither)."""
    wired = {w["from"][1] for w in pp.wires if w["from"][0] == inst.id}
    return {p.id for p in inst.manifest.outputs if p.id in wired or p.id in matrix.labels(inst)}


XY_PANEL_SCRIPT = """\
-- A modal XY router panel's sources for MagicLumenSynth (#632), as a router's hardware panel:
-- this GROUP holds the source buttons (NEST_BUTTON_SCRIPT), hidden till a destination is picked.
-- Its tag: "<matrix id> <destinations group>" then a line per destination, its name. Notify
-- "pick" {t, n, r, g, b} (a destination's button): point the sources at destination t, name it
-- in the heading (<this group>_heading; the name its button shows, <destination>_label), show them and hide the destinations, and ask the host
-- for the Matrix's values (so the source it shows lights); notify "back" (a source punched, or
-- Back): the destinations again.
local id, dests, names = nil, nil, {}

local function parse()
  names = {}
  local first = true
  for line in string.gmatch(self.tag, "[^\\n]+") do
    if first then
      first = false
      id, dests = string.match(line, "^(%S+)%s+(%S+)")
    else
      names[#names + 1] = line
    end
  end
end

function init()
  parse()
end

function onReceiveNotify(key, value)
  if id == nil then parse() end
  local panel = self.parent:findByName(dests)
  if key == "pick" then
    local children = self.children
    for i = 1, #children do children[i]:notify("target", value) end
    local heading = self:findByName(self.name .. "_heading")
    local named = panel and panel:findByName(string.gsub(dests, "s$", "") .. value[1] .. "_label")
    local text = named and named.values.text or names[value[1]] or ""      -- as the label follows renames
    if heading ~= nil then heading.values.text = text .. ": pick a source" end
    self.visible = true
    if panel ~= nil then panel.visible = false end
    sendOSC("/lumensynth/sync", id)
  elseif key == "back" then
    self.visible = false
    if panel ~= nil then panel.visible = true end
  end
end
"""
XY_DEST_SCRIPT = """\
-- A modal XY router panel's destination button for MagicLumenSynth (#632): the tag is "<t> <n>
-- <sources group>"; a press picks destination t of n, telling the sources' GROUP (XY_PANEL_SCRIPT,
-- notify "pick" {t, n, r, g, b}), which shows them in its place.
function onValueChanged(key)
  if key ~= "x" or self.values.x <= 0 then return end
  local words = {}
  for w in string.gmatch(self.tag, "%S+") do words[#words + 1] = w end
  local sources = self.parent.parent:findByName(words[3])
  local c = self.color
  if sources ~= nil then sources:notify("pick", {tonumber(words[1]), tonumber(words[2]), c.r, c.g, c.b}) end
end
"""
XY_BACK_SCRIPT = """\
-- A modal XY router panel's Back (#632): the destinations again, nothing routed.
function onValueChanged(key)
  if key == "x" and self.values.x > 0 then self.parent:notify("back") end
end
"""
XY_SHOWS_SCRIPT = """\
-- What a destination shows, on its button (#632), as a router panel's display: the tag is
-- "<crosspoint address> <Matrix's /inputs/labels address>"; the crosspoint's feedback (an input
-- number) and the inputs' labels name the source routed there ("" for none).
local address, labels, routed, names = nil, nil, 0, {}

local function show()
  self.values.text = names[routed] or ""
end

function onReceiveOSC(message)
  if address == nil then
    address, labels = string.match(self.tag, "^(%S+)%s+(%S+)")
  end
  local path = string.lower(message[1])
  if path == string.lower(address) then
    local arg = message[2][1]
    routed = arg ~= nil and math.floor(tonumber(arg.value) + 0.5) or 0
  elseif path == string.lower(labels) then
    names = {}
    for i, arg in ipairs(message[2]) do names[i] = tostring(arg.value) end
  else
    return false
  end
  show()
  return true
end
"""
# a source button's punch goes back to the destinations
XY_SOURCE_SCRIPT = NEST_BUTTON_SCRIPT.replace(
    "      sendOSC(addresses[active], input)\n", "      sendOSC(addresses[active], input)\n      self.parent:notify(\"back\")\n").replace(
    '    sendOSC(addresses[active], input, "' + matrix.CONFIRM + '")\n',
    '    sendOSC(addresses[active], input, "' + matrix.CONFIRM + '")\n    self.parent:notify("back")\n')
assert XY_SOURCE_SCRIPT.count('self.parent:notify("back")') == 2, "NEST_BUTTON_SCRIPT's sends changed: XY_SOURCE_SCRIPT"


def _xy_area(count, frame, most=XY_PER_LINE):
    """The part of `frame` that `count` buttons in lines of up to `most` fill: their lines two touch
    targets tall each (fewer, down to one, where the frame is short), from its top."""
    x, y, w, h = frame
    lines = -(-count // max(1, min(count, most))) if count else 1
    tall = max(BUTTON, min(2 * BUTTON, (h - (lines - 1) * GAP) // lines))
    return x, y, w, lines * tall + (lines - 1) * GAP


def _button_like(name, text, frame, colour, script):
    """A momentary button that sends nothing itself, its `script` acting on the press, and its label."""
    return [node("BUTTON", name, frame, [prop("color", "c", colour), prop("buttonType", "i", 0), prop("script", "s", script)],
                 values=value("x", 0) + value("touch", "false")),
            label(name + "_label", text, frame, 16)]


def _xy_frames(count, frame, most=XY_PER_LINE):
    """`count` buttons in `frame` (x, y, w, h), up to `most` a line, as many lines as they need,
    left to right then down: [(x, y, w, h)]."""
    x, y, w, h = frame
    per = max(1, min(count, most))
    lines = -(-count // per)
    step, pitch = (w + GAP) / per, (h + GAP) / max(1, lines)
    return [(round(x + (k % per) * step), round(y + (k // per) * pitch), round(step) - GAP, round(pitch) - GAP)
            for k in range(count)]


def _matrix_page_nodes(pp, name, inst, slots, colour):
    """A Matrix's own page (#632), as an XY router panel: along its top its Salvos, "Salvos" over
    them from the left and "Safe: hold to load" over the Safe ones at the right (salvo_frames), a
    Safe one's text without its "Safe"; under them its Destinations (its outputs in use, by label),
    a row to pick one (XY_DEST_SCRIPT), and its Sources (its wired inputs), a button each that
    routes into the destination picked (NEST_BUTTON_SCRIPT: lit while it shows that source, held
    where it would feed back); last its Take, where `slots` has it. Without Salvos, the panel from
    the top. Buttons two touch targets tall where the page has room."""
    out = []
    frame = (MARGIN, MARGIN + HEAD_H, SIZE[0] - 2 * MARGIN, SALVO_AREA - HEAD_H)
    names = list(matrix.salvos(inst))
    salvo_area = SALVO_AREA if names else 0         # none: the panel from the top
    frames = salvo_frames(names, frame)
    for key, text, group in (("salvos", "Salvos", [n for n in names if not is_safe(n)]),
                             ("safe", "Safe: hold to load", [n for n in names if is_safe(n)])):
        if group:
            x0 = min(frames[n][0] for n in group)
            x1 = max(frames[n][0] + frames[n][2] for n in group)
            out.append(label(f"{name}_{key}_name", text, (x0, MARGIN, x1 - x0, HEAD_H), 12))
    for k, s in enumerate(names, 1):
        safe = is_safe(s)
        text = (SAFE.sub("", s.strip(), count=1).lstrip(" :-") or s) if safe else s
        out += salvo_button(f"{name}_salvo{k}", text, inst.id, s, frames[s], SAFE_COLOUR if safe else colour, hold=safe)
    crosspoints = [s for s in slots if _crosspoint(*s.present[0])]
    rest = [s for s in slots if not _crosspoint(*s.present[0])]
    ports = [s.present[0][1].id for s in crosspoints]
    addresses = [PARAM_ADDRESS.format(instance=inst.id, param=port) for port in ports]
    labels_address = ROUTER_INPUTS.format(instance=inst.id) + LABELS
    sources = [p for p in inst.manifest.inputs if p.id in inst.wires]
    width = SIZE[0] - 2 * MARGIN
    top = MARGIN + salvo_area + GROUP_GAP           # the panel: the destinations, or in their place the sources
    bottom = BODY_H - MARGIN - (LINE_H + GROUP_GAP if rest else 0)
    if crosspoints:
        dests_name, sources_name = f"{name}_destinations", f"{name}_sources"
        inner = (MARGIN, BUTTON + GAP, width, bottom - top - BUTTON - GAP)       # under a heading row
        panel_h = BUTTON + GAP + max(_xy_area(len(crosspoints), inner)[3], _xy_area(len(sources), inner)[3])
        dests = [label(f"{dests_name}_heading", "Destinations", (MARGIN, 0, width, BUTTON), 14)]
        for k, (bx, by, bw, bh) in enumerate(_xy_frames(len(crosspoints), _xy_area(len(crosspoints), inner))):
            bname = f"{name}_destination{k + 1}"
            text = matrix.output_label(inst, ports[k])
            dests.append(node("BUTTON", bname, (bx, by, bw, bh),
                              [prop("color", "c", colour), prop("buttonType", "i", 0),
                               prop("tag", "s", f"{k + 1} {len(crosspoints)} {sources_name}"),
                               prop("script", "s", XY_DEST_SCRIPT)], values=value("x", 0) + value("touch", "false")))
            follow = followed([[(addresses[k] + LABEL, text, "")]], [text])
            dests.append(label(bname + "_label", text, (bx, by, bw, bh * 2 // 3), big_text_size(text, bw), follow=follow))
            dests.append(node("LABEL", bname + "_shows", (bx, by + bh // 2, bw, bh // 2),
                              [prop("outline", "b", False), prop("textSize", "i", 12), prop("interactive", "b", False),
                               prop("background", "b", False), prop("color", "c", COLOURS["text"]),
                               prop("tag", "s", f"{addresses[k]} {labels_address}"),
                               prop("script", "s", XY_SHOWS_SCRIPT)], values=value("text", ""),
                              messages=osc(addresses[k], "ANY", receive=True, send=False)
                              + osc(labels_address, "ANY", receive=True, send=False)))
        out.append(node("GROUP", dests_name, (0, top, SIZE[0], panel_h),
                        [prop("background", "b", False), prop("outline", "b", False), prop("interactive", "b", True)],
                        children=dests))
        loops = matrix.feedback(inst, pp.instances, every_route=True)
        first = matrix.output_label(inst, ports[0])
        srcs = [label(f"{sources_name}_heading", f"{first}: pick a source", (MARGIN, 0, width - TAKE_W - GAP, BUTTON), 14)]
        srcs += _button_like(f"{sources_name}_back", "Back", (MARGIN + width - TAKE_W, 0, TAKE_W, BUTTON), colour, XY_BACK_SCRIPT)
        for p, (bx, by, bw, bh) in zip(sources, _xy_frames(len(sources), _xy_area(len(sources), inner))):
            bname = f"{name}_in{p.number}"
            holds = [HOLD_SECONDS if p.number in loops.get(port, []) else 0 for port in ports]
            wake = ",".join(f"{c:.4g}" for c in colour)         # its colour on a destination that offers it
            tag = f"{'|'.join(addresses)} {p.number} {'|'.join(str(h) for h in holds)} {wake} row:{p.number}"
            msgs = "".join(osc(a, "ANY", receive=True, send=False, enabled=t == 0) for t, a in enumerate(addresses))
            msgs += "".join(osc(a + OFFERED, "ANY", receive=True, send=False) for a in addresses)
            srcs.append(node("BUTTON", bname, (bx, by, bw, bh), [prop("color", "c", colour), prop("buttonType", "i", 0),
                                                                  prop("tag", "s", tag), prop("script", "s", XY_SOURCE_SCRIPT)],
                             values=value("x", 0) + value("touch", "false"), messages=msgs))
            if any(holds):
                side = max(8, min(BUTTON, bh) - 8)
                srcs.append(node("RADIAL", bname + "_ring", (bx + bw - side - 4, by + (bh - side) // 2, side, side),
                                 [prop("color", "c", (1.0, 1.0, 1.0)), prop("interactive", "b", False),
                                  prop("background", "b", False), prop("grid", "b", False),
                                  prop("visible", "b", holds[0] > 0)], values=value("x", 0)))
                srcs.append(label(bname + "_loop", LOOP_MARK, (bx + bw - 18, by + 2, 16, 16), 14, visible=holds[0] > 0))
            text = routers.shown_input_label(inst, p.id, pp.instances, pp.groups, pp.patch.get("name"))
            srcs.append(label(bname + "_label", text, (bx, by, bw, bh), big_text_size(text, bw)))
        tag = "\n".join([f"{inst.id} {dests_name}"] + [matrix.output_label(inst, port) for port in ports])
        out.append(node("GROUP", sources_name, (0, top, SIZE[0], panel_h),
                        [prop("background", "b", False), prop("outline", "b", False), prop("interactive", "b", True),
                         prop("visible", "b", False),
                         prop("tag", "s", tag), prop("script", "s", XY_PANEL_SCRIPT)], children=srcs))
        bottom = top + panel_h                      # Take and Quantize right under it
    y = bottom + GROUP_GAP
    x = MARGIN
    for slot in rest:                               # Take, Use take: buttons; Quantize: the rest of the line
        if slot.kind == "choice":
            out += _row_nodes(pp, slot.key, slot, (x, y, MARGIN + width - x, LINE_H), colour)
        else:
            out += _button_nodes(slot.key, slot, (x, y, TAKE_W, LINE_H), colour, text_inside=True)
            x += TAKE_W + GAP
    return out


SETTINGS_NAME_W = 200                   # the Routing settings page: a Router's name at a line's left,
SETTINGS_PITCH = LINE_H + 2 * GAP       # a line each Router


def _settings_page_nodes(pp, name, lines, colour):
    """Setup's Routing settings page (GLOSSARY.md): a line per Router, [(its id, [its Slots of SETTINGS])],
    top to bottom: its short label (following it), its Use take, a Matrix's, as an on/off button named
    inside, beside it, and a Source panel's Matrix's Take after that while its Use take is on."""
    out = []
    x_u = MARGIN + SETTINGS_NAME_W
    for k, (rid, slots) in enumerate(lines):
        y = MARGIN + k * SETTINGS_PITCH
        text = _group_tab(pp, {"id": rid, "name": pp.instances[rid].name}, 0)
        out.append(label(f"{name}_{rid}_name", str(text), (MARGIN, y, SETTINGS_NAME_W - GAP, LINE_H),
                         big_text_size(str(text), SETTINGS_NAME_W - GAP), follow=followed([[text.follow]], [str(text)])))
        for slot in slots:
            x = x_u if slot.kind == "toggle" else x_u + TAKE_MAX + 2 * GROUP_GAP
            out += _button_nodes(slot.key, slot, (x, y, TAKE_MAX, LINE_H), colour, text_inside=True)
    return out


def _master_steps(top, names, pages, palette=PALETTE):
    """The master row's steps (text, page name, t, n): Setup first, when there is any (the inputs'
    pages and the Routing settings, set up apart, under a tab row of their own), then the Source panel's slot tabs
    (as the rig's Nest One, Nest Two) and a tab for each Matrix's own page (Destinations: after
    the sources, as the rig's Stageflow comes after its sources' pages), then Perform (shown at the start), last: Setup and Perform
    each in a corner of the screen, the quickest places to hit (Fitts's law); and their colours."""
    steps = [(text, names[i], t, pages[i]["targets"]) for text, i, kind, t in top if kind in MASTER_KINDS]
    colours = tab_colours([False] * len(steps), palette["slots"]) + [palette["perform"]]
    steps.append(("Perform", "perform", 1, 1))
    if any(kind not in MASTER_KINDS for _, _, kind, _ in top):
        steps.insert(0, ("Setup", "setup", 1, 1))
        colours.insert(0, palette["setup"])
    return steps, colours


MENU_ITEMS = (("inputs", "Inputs"), ("routing", "Routing"), ("setup", "Setup"))   # the bar's menus (#727)
MENU_KINDS = {"slot": "inputs", "colours": "inputs", "matrix": "routing"}    # a master step's kind: the menu holding its page
BAR_W = 130                             # a bar item's width (the bar's own tab's: BAR_TAB_W)
BAR_TAB_W = 160
TILE_W, TILE_H, TILE_COLUMNS = 124, 58, 3               # a menu's tiles: a page each, in its tab's colour
TILE_GAP = 8
PANEL_COLOUR = (0.12, 0.12, 0.14)
EDGE_COLOUR = (0.75, 0.75, 0.8)         # the border of a panel, a menu or a popout over a page (_edge)


def _bar_item(name, text, frame, colour, tag, visible=True, boxed=""):
    """A top bar's item: a BOX in its colour (bar_<name>_box, dim till its page shows: BAR_SCRIPT),
    a button over it (MENU_SCRIPT) and its text. `boxed`: the box's tag."""
    shown = [] if visible else [prop("visible", "b", False)]
    marked = [prop("tag", "s", boxed)] if boxed else []
    return [node("BOX", f"bar_{name}_box", frame, [prop("color", "c", (*colour[:3], TAB_OFF)), prop("interactive", "b", False),
                                                   prop("background", "b", True), prop("outline", "b", False)] + marked + shown),
            node("BUTTON", f"bar_{name}", frame, [prop("color", "c", colour), prop("buttonType", "i", 0),
                                                  prop("background", "b", False), prop("outline", "b", False),
                                                  prop("tag", "s", tag), prop("script", "s", MENU_SCRIPT)] + shown,
                 values=value("x", 0) + value("touch", "false")),
            label(f"bar_{name}_label", text, frame, 15, visible=visible)]


def _tile(name, text, frame, colour, tag):
    """A menu's tile: <name>_tab, its BOX in its page's colour; <name>_go, its button; <name>, its text."""
    return [node("BOX", f"{name}_tab", frame, [prop("color", "c", (*colour[:3], 0.8)), prop("interactive", "b", False),
                                               prop("background", "b", True), prop("outline", "b", False)]),
            node("BUTTON", f"{name}_go", frame, [prop("color", "c", (1.0, 1.0, 1.0)), prop("buttonType", "i", 0),
                                                 prop("background", "b", False), prop("outline", "b", False),
                                                 prop("tag", "s", tag), prop("script", "s", MENU_SCRIPT)],
                 values=value("x", 0) + value("touch", "false")),
            label(name, text, frame, big_text_size(str(text), TILE_W), follow=followed([[text.follow]], [str(text)])
                  if isinstance(text, _Followed) else None)]


def _menu(item, x, tiles):
    """A bar item's menu (#727): menu_<item>, a GROUP of the root's shown by its button, holding a
    shade over the screen under the bar (a press there closes it) and a panel of `tiles`
    [(name, text, colour, tag)] under the item, TILE_COLUMNS a line."""
    lines = -(-len(tiles) // TILE_COLUMNS)
    columns = min(TILE_COLUMNS, len(tiles))
    w = columns * (TILE_W + TILE_GAP) + TILE_GAP
    h = lines * (TILE_H + TILE_GAP) + TILE_GAP
    x = max(MARGIN, min(x, SIZE[0] - MARGIN - w))
    y = 0                                           # it starts under the bar: TouchOSC gives a touch to the group
    under = (0, 0, SIZE[0], SIZE[1] - TOP_H)        # on top, empty there or not, so over the bar it would take the bar's
    kids = [node("BOX", f"menu_{item}_shade", under, [prop("color", "c", SHADE), prop("interactive", "b", False),
                                                      prop("background", "b", True), prop("outline", "b", False)]),
            node("BUTTON", f"menu_{item}_close", under, [prop("color", "c", SHADE), prop("buttonType", "i", 0),
                                                         prop("background", "b", False), prop("outline", "b", False),
                                                         prop("tag", "s", "close"), prop("script", "s", MENU_SCRIPT)],
                 values=value("x", 0) + value("touch", "false")),
            node("BOX", f"menu_{item}_panel", (x, y, w, h), [prop("color", "c", PANEL_COLOUR), prop("interactive", "b", False),
                                                             prop("background", "b", True), prop("outline", "b", False)])]
    kids.append(_edge(f"menu_{item}_edge", (x, y, w, h)))
    for k, (name, text, colour, tag) in enumerate(tiles):
        r, c = divmod(k, TILE_COLUMNS)
        kids += _tile(name, text, (x + TILE_GAP + c * (TILE_W + TILE_GAP), y + TILE_GAP + r * (TILE_H + TILE_GAP),
                                   TILE_W, TILE_H), colour, tag)
    return node("GROUP", f"menu_{item}", (0, TOP_H, SIZE[0], SIZE[1] - TOP_H), [prop("background", "b", False), prop("interactive", "b", True),
                                                         prop("visible", "b", False)], children=kids)


def _top_bar(steps, colours, kinds, setup_tabs, setup_colours, buses=()):
    """The top bar (#727), in place of the rig's master row along the bottom, as iPadOS puts its tab
    bar: Perform at its left, one tap; Inputs ▾ (the slot tabs' pages, Colours), Routing ▾ (each Router's own
    page) and Setup ▾ (Setup's tabs), at its right, each a menu of tiles; and, hidden till one of those
    pages shows, that page's own tab, kept after (BAR_SCRIPT). `steps`, `colours`, `kinds`: the master
    pager's steps, their colours and kinds ("perform", "setup", "slot", "matrix", "colours"). (bar, [menus])."""
    perform = kinds.index("perform")
    setup = kinds.index("setup") if "setup" in kinds else None
    pages = [(str(perform), "perform", colours[perform], "Perform")]
    pages += [(str(k), MENU_KINDS[kind], colour, text) for k, ((text, _, _, _), colour, kind) in enumerate(zip(steps, colours, kinds))
              if kind in MENU_KINDS]
    pages += [(f"{setup}:setup_tabs:{j}", "setup", colour, text) for j, ((text, _, _, _), colour) in enumerate(zip(setup_tabs, setup_colours))]
    return bar_of(pages, None if setup is None else colours[setup], buses)


def tile_name(go):
    """The name of the menu tile that shows the page at `go` ("<step>", or "<step>:<row>:<its step>"): that step's of its row."""
    row, step = ("master", go) if ":" not in go else go.split(":")[1:]
    return f"{row}_{int(step) + 1}"


def bar_of(pages, setup_colour, buses=()):
    """The top bar of `pages`, [(its "go", the item it is under: "perform" or one of MENU_ITEMS, its
    colour, its text)] in the order the menus list them: (bar, [menus]). `setup_colour`: the Setup
    item's own; Inputs and Routing have their first page's. `buses`: _bus_lines', on the page button's box."""
    lines = [f"{go} {item} {_hex(colour)} {text}" for go, item, colour, text in pages]
    tiles = {item: [(tile_name(go), text, colour, f"go:{go}") for go, i, colour, text in pages if i == item] for item, _ in MENU_ITEMS}
    go, _, main, called = next(p for p in pages if p[1] == "perform")
    y, h = BAR_Y, BAR_ITEM_H
    kids = _shielded("bar_pop_back", (0, 0, SIZE[0], TOP_H)) if any(line.startswith("pop ") for line in buses) else []
    kids += _bar_item("perform", called, (MARGIN, y, BAR_W, h), main, f"go:{go}")
    menus, x = [], MARGIN + BAR_W + MARGIN
    for item, text in MENU_ITEMS:
        if not tiles[item]:
            continue
        at = SIZE[0] - MARGIN - BAR_W if item == "setup" else x
        colour = setup_colour if item == "setup" and setup_colour else tiles[item][0][2]
        kids += _bar_item(item, text + " \u25be", (at, y, BAR_W, h), colour, f"open:menu_{item}")
        menus.append(_menu(item, at, tiles[item]))
        if item != "setup":
            x += BAR_W + MARGIN
    kids += _bar_item("tab", "", (x + MARGIN, y, BAR_TAB_W, h), main, "close", visible=False, boxed="\n".join(buses))
    bar = node("GROUP", "bar", (0, 0, SIZE[0], TOP_H), [prop("background", "b", False), prop("interactive", "b", True),
                                                        prop("tag", "s", "\n".join(lines)), prop("script", "s", BAR_SCRIPT)],
               children=kids)
    return bar, menus


def for_patch(patch, instances, title="MagicLumenSynth", palette=None, saved=None):
    """A .tosc layout (bytes) of `patch` for one iPad (landscape), drawn as the maintainer's rig
    is (see plan), and what it holds: (bytes, {"laid_out": n, "left_out": [(instance, parameter),
    ...], "pages": [tab texts], "master": [the master row's tabs], "setup": [Setup's tabs],
    "controls": n}). Nothing is dropped for want of room; left out are only parameters with no
    control (text). `instances`: {id: the Host's instance}, or off the Host's lock a Still of each
    (snapshot). `palette`: colours replacing PALETTE's ({"layers": [(r, g, b), ...],
    "master": (r, g, b), ...}). `saved`: the patch as last opened or saved (Host.saved_patch), whose
    values are the faders' and XY pads' TouchOSC defaults, where a double-tap puts them back (#652);
    None: `patch`'s."""
    xml, info = xml_for_patch(patch, instances, title, palette, saved)
    return packed(xml), info


def packed(xml):
    """A layout's XML (text) as a .tosc file's bytes."""
    return zlib.compress(xml.encode("utf-8"), 9)


def xml_for_patch(patch, instances, title="MagicLumenSynth", palette=None, saved=None, thumbs=False):
    """for_patch's layout as its XML (text), before it is compressed into a .tosc: what the
    TouchOSC server (touchosc_serve.py) serves, as touchosc_wire.tree reads it. (xml, info).
    `thumbs`: the served layout's, whose buttons may carry a THUMB property naming the
    instances whose pictures the web controller shows on them (#768); TouchOSC is never sent it
    (served_layout.for_touchosc), and a .tosc never has it."""
    palette = {**PALETTE, **{k: v for k, v in (palette or {}).items() if v}}      # an empty entry: the rig's
    pp = _Patch(patch, instances, saved, thumbs)
    strip, pages, tabs, top, left_out = plan(patch, instances)
    names = [f"page{n + 1}" for n in range(len(pages))]
    targets = _tab_targets(pages, tabs)
    base_pages, base_tabs, extra = list(pages), list(tabs), []
    on_strip = frozenset((ip[0].id, ip[1].id) for s in strip for ip in s.present)
    while True:                                     # the Perform view's beyond the strip's room: pages of their own,
        drawn = [s for s in strip if s not in extra]            # whose tabs narrow the strip: again till it holds
        strip_nodes, overflow = _strip(pp, drawn, targets, names, _holds(pages, targets, pp.placed), palette, _more(pages, targets))
        if not overflow:
            break
        extra += overflow
        made, dropped = _pages_of(extra, taken=on_strip)
        pages = base_pages + [{"targets": 1, "top": False, "items": items, "more": k > 0} for k, items in enumerate(made)]
        names = [f"page{n + 1}" for n in range(len(pages))]
        tabs = base_tabs + [("Perform" + (f" {k + 1}" if k else ""), len(base_pages) + k, 1) for k in range(len(made))]
        targets = _tab_targets(pages, tabs)
    left_out += [(ip[0].id, ip[1].id) for s in (dropped if extra else []) for ip in s.present]
    first = tabs[0][1] if tabs else 0
    setup_tabs = [(text, names[i], 1, 1) for text, i, kind, _ in top if kind not in MASTER_KINDS]
    setup_colours = tab_colours(_more(pages, [t for t in top if t[2] not in MASTER_KINDS]), palette["slots"])
    master_steps, master_colours = _master_steps(top, names, pages, palette)
    if _master_level(pp, drawn, targets, _holds(pages, targets, pp.placed))[1]:   # Perform: the Master's tab's
        master_colours[[s[1] for s in master_steps].index("perform")] = palette["master"]  # colour, the way back
    slot_tabs = [(i, t) for _, i, kind, t in top if kind in MASTER_KINDS]
    shows = [(i, t) for _, i, t, _ in targets] + slot_tabs + [(i, 1) for _, i, kind, _ in top if kind not in MASTER_KINDS]
    colours = (perform_colours(pp, drawn, targets, _holds(pages, targets, pp.placed), palette, _more(pages, targets))
               + [c for s, c in zip(master_steps, master_colours) if s[1] not in ("perform", "setup")]
               + setup_colours)                     # each tab's (its page, its target) and colour
    page_colour = {}                                # a page's controls: its first tab's colour (the tab row
    for (i, t), c in zip(shows, colours):           # recolours a shared page's as it points it at another)
        if t == 1:
            page_colour.setdefault(i, c)
    page_nodes, top_nodes, setup_nodes, laid = [], [], [], set()
    for n, page in enumerate(pages):
        colour = page_colour.get(n, palette["setup"])
        children = []
        if "nest" in page:                          # the Source panel: its outputs' crosspoints laid out
            mid, ports = page["nest"]
            children = _nest_nodes(pp, names[n], instances[mid], ports, colour)
            laid |= {(mid, p.id) for p in instances[mid].manifest.parameters    # its slot tabs' (a spare
                     if _crosspoint(instances[mid], p) and p.id in ports}   # output's: nothing to route)
        if "matrix" in page:                        # a Matrix's own page: its Salvos over its crosspoints
            mid, own_slots = page["matrix"]
            children = _matrix_page_nodes(pp, names[n], instances[mid], own_slots, colour)
            laid |= {(ip[0].id, ip[1].id) for s in own_slots for ip in s.present}
        own, played = _items_nodes(pp, names[n], page["items"], colour,      # its panels cover all of it
                                   (SIZE[0], PAGE_H if not page["top"] else NEST_H if "nest" in page else BODY_H))
        children += own
        laid |= played
        if "panels" in page:                        # a panel per chain its Bus router picks between (#889)
            own, played = _panel_nodes(pp, names[n], page["panels"], colour)
            children += own
            laid |= played
        if "settings" in page:                      # Setup's Routing settings: a line per Router
            children = _settings_page_nodes(pp, names[n], page["settings"], colour)
            laid |= {(ip[0].id, ip[1].id) for _, line in page["settings"] for s in line for ip in s.present}
        setup = page["top"] and not {"nest", "matrix", "router", "colours"} & set(page)
        if not page["top"]:                         # under the top bar (#727)
            frame, shown = (0, TOP_H, SIZE[0], PAGE_H), n == first
        elif setup:
            frame, shown = (0, 0, SIZE[0], SETUP_PAGE_H), names[n] == setup_tabs[0][1]
        elif "nest" in page:
            frame, shown = (0, NEST_Y, SIZE[0], NEST_H), False
        else:
            frame, shown = (0, TOP_H, SIZE[0], BODY_H), False
        group = node("GROUP", names[n], frame, [prop("background", "b", False), prop("interactive", "b", True),
                                                prop("visible", "b", shown), prop("tag", "s", _page_ids(page, children))],
                     children=children)
        (setup_nodes if setup else top_nodes if page["top"] else page_nodes).append(group)
    laid |= {(ip[0].id, ip[1].id) for s in drawn for ip in s.present}
    perform_node = node("GROUP", "perform", (0, 0, *SIZE),
                        [prop("background", "b", False), prop("interactive", "b", True)], children=page_nodes + strip_nodes)
    if setup_tabs:                                  # the inputs' pages, Routing settings: Setup ▾'s menu picks one
        top_nodes.append(node("GROUP", "setup", (0, TOP_H, SIZE[0], SETUP_PAGE_H),
                              [prop("background", "b", False), prop("interactive", "b", True), prop("visible", "b", False)],
                              children=setup_nodes + _tab_radio("setup_tabs", setup_tabs, (0, 0, SIZE[0], BAR_ITEM_H),
                                                                setup_colours, hidden=True)))
    kinds = ([kind for _, _, kind, _ in top if kind in MASTER_KINDS] + ["perform"])
    if master_steps[0][1] == "setup":
        kinds.insert(0, "setup")
    master_row = _tab_radio("master", master_steps, (0, 0, SIZE[0], BAR_ITEM_H), master_colours,
                            [s[1] for s in master_steps].index("perform"), hidden=True)
    bar, menus = _top_bar(master_steps, master_colours, kinds, setup_tabs, setup_colours, _bus_lines(pp, pages, names, targets))
    root = node("GROUP", title, (0, 0, *SIZE), [prop("color", "c", (0.08, 0.08, 0.09)), prop("background", "b", True),
                                                 prop("script", "s", ROOT_SCRIPT)],
                children=[perform_node] + _shielded("pop_back", (0, TOP_H, SIZE[0], PAGE_H), edge=True) + top_nodes + master_row + [bar] + menus + [tab_memory()])
    xml = "<?xml version='1.0' encoding='UTF-8'?><lexml version='3'>" + root + "</lexml>"
    return xml, {"laid_out": len(laid), "left_out": left_out,
                 "pages": [t for t, _, _ in tabs], "master": [s[0] for s in master_steps],
                 "setup": [t for t, _, _, _ in setup_tabs], "controls": xml.count("<node ")}
