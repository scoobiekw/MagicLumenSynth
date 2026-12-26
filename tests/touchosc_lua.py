"""A TouchOSC control's Lua script run in Lua 5.1 (lupa), as TouchOSC runs it, for the tests: the
control (self: its tag, values and OSC messages), its clock (getMillis) and sendOSC stood in for.
Tests that use it skip without lupa (pytest.importorskip("lupa.lua51"))."""
import importlib


class Control:
    """A TouchOSC control running `script`: its tag, values (x, y, touch) and OSC messages, each
    enabled or not (`enabled`, one flag a message), with a clock to move (at) and what it sent."""

    def __init__(self, script, tag, enabled=(True,)):
        self.lua = importlib.import_module("lupa.lua51").LuaRuntime()     # imported here: optional
        self.now, self.sent = 0, []
        g = self.lua.globals()
        g.getMillis = lambda: self.now
        g.sendOSC = lambda path, *args: self.sent.append((path, list(args)))
        self.lua.execute("self = {tag = '', name = 'fader', values = {x = 0, y = 0, touch = false},"
                         " messages = {OSC = {}}}")
        self.self = g.self
        self.self.tag = tag
        for k, on in enumerate(enabled, 1):
            self.self.messages.OSC[k] = self.lua.table(enabled=on)
        self.lua.execute(script)
        self.g = g

    def at(self, ms):
        self.now = ms
        return self

    def touch(self, on):
        self.self["values"]["touch"] = on
        self.g.onValueChanged("touch")
        return self

    def move(self, **values):
        for key, v in values.items():
            self.self["values"][key] = v
            self.g.onValueChanged(key)
        return self

    def tap(self, start, x, length=60):
        """A tap at `start` ms that lands the value at x (a fader's jump), `length` ms long."""
        self.at(start).touch(True).at(start + 5).move(x=x).at(start + length).touch(False)
        return self


# ------------------------------------------------------------ a scene, for the behaviour cases (#722)
# One scripted control in a tree of controls that only record what they're told (notify), as
# tests/touchosc_js.py stands them in for the page's ports: the same seam, so tests/script_cases.py
# runs in both. A value set (by the hand or a script) is clamped as the page clamps it and, when it
# changed, calls the scripted control's onValueChanged, as TouchOSC does.
SCENE = r"""
scene_now, scene_sent = 0, {}
function getMillis() return scene_now end
function sendOSC(path, ...) scene_sent[#scene_sent + 1] = {path, {...}} end
function Color(r, g, b, a) return {r = r, g = g, b = b, a = a or 1} end

function scene_set(n, key, v)
  if key == "touch" then v = v and true or false
  elseif key == "text" then v = tostring(v)
  else
    v = tonumber(v)
    if v == nil then return end
    if n.type == "RADIO" then v = math.max(-1, math.min(n.steps - 1, math.floor(v)))
    else v = math.max(0, math.min(1, v)) end
  end
  if n._store[key] == v then return end
  n._store[key] = v
  if n == self and onValueChanged ~= nil then onValueChanged(key) end
end

local function find(n, name, recursive)
  for _, c in ipairs(n.children) do if c.name == name then return c end end
  if recursive then
    for _, c in ipairs(n.children) do
      local f = find(c, name, true)
      if f ~= nil then return f end
    end
  end
  return nil
end

local function notify(n, key, value)
  if n == self then
    if onReceiveNotify ~= nil then onReceiveNotify(key, value) end
  else
    n._notified[#n._notified + 1] = {key, value}
  end
end

function scene_clear(n)                 -- what was sent and told: looked at by an expect, then gone
  if n == root then scene_sent = {} end
  n._notified = {}
  for _, c in ipairs(n.children) do scene_clear(c) end
end

function scene_node(spec, parent)
  local c, f = spec.color, spec.frame
  local n = {name = spec.name, tag = spec.tag, type = spec.type, visible = spec.visible,
             interactive = spec.interactive, steps = spec.steps, textSize = spec.textSize,
             orientation = spec.orientation,
             color = Color(c[1], c[2], c[3], c[4]), frame = {x = f[1], y = f[2], w = f[3], h = f[4]},
             parent = parent, children = {}, _notified = {}, findByName = find, notify = notify}
  local store = {}
  for k, v in pairs(spec.values) do store[k] = v end
  n._store = store
  n.values = setmetatable({}, {__index = store, __newindex = function(_, k, v) scene_set(n, k, v) end})
  local osc = {}
  for i, on in ipairs(spec.messages) do osc[i] = {enabled = on} end
  n.messages = {OSC = osc}
  for i, child in ipairs(spec.children) do n.children[i] = scene_node(child, n) end
  return n
end
"""


class Scene:
    """tests/script_cases.py's case run in Lua: `script` on the node named `case["self"]` of the
    case's tree. run() plays its steps and returns what each "expect" looked at, or an error."""

    def __init__(self, case):
        self.case = case
        self.lua = importlib.import_module("lupa.lua51").LuaRuntime()
        self.lua.execute(SCENE)
        self.g = self.lua.globals()
        self.g.root = self.g.scene_node(self.table(case["tree"]), None)
        self.g.self = self.find(case["self"])
        self.took = []

    def table(self, v):
        if isinstance(v, dict):
            return self.lua.table_from({k: self.table(x) for k, x in v.items()})
        if isinstance(v, (list, tuple)):
            return self.lua.table_from([self.table(x) for x in v])
        return v

    def plain(self, v):
        lua51 = importlib.import_module("lupa.lua51")
        if lua51.lua_type(v) != "table":
            return v
        keys = list(v.keys())
        if all(isinstance(k, int) for k in keys) and sorted(keys) == list(range(1, len(keys) + 1)):
            return [self.plain(v[k]) for k in range(1, len(keys) + 1)]
        return {k: self.plain(x) for k, x in v.items()}

    def find(self, name):
        root = self.g.root
        return root if name == root.name else root.findByName(root, name, True)

    def step(self, kind, *args):
        g = self.g
        if kind == "init":
            if g.init is not None:
                g.init()
        elif kind == "update":
            if g.update is not None:
                g.update()
        elif kind == "at":
            g.scene_now = args[0]
        elif kind == "set":
            g.scene_set(g.self, args[0], args[1])
        elif kind == "turn":
            g.scene_set(self.find(args[0]), "x", args[1])
        elif kind == "notify":
            g.self.notify(g.self, args[0], self.table(args[1]))
        elif kind == "osc":
            message = self.table([args[0], [{"tag": "s" if isinstance(a, str) else "f", "value": a} for a in args[1]]])
            self.took.append(g.onReceiveOSC is not None and g.onReceiveOSC(message, self.lua.table()) is True)
        else:
            raise ValueError(kind)

    def look(self, key):
        g = self.g
        if key == "sent":
            return [[p, list(a)] for p, a in self.plain(g.scene_sent)]
        if key == "took":
            return self.took
        name, _, what = key.rpartition(".")
        n = self.find(name) if name else g.self
        if what == "notified":
            return self.plain(n._notified)
        if what in ("x", "y", "touch", "text"):
            return n._store[what]
        if what == "color":
            return [n.color.r, n.color.g, n.color.b]
        if what == "alpha":
            return n.color.a
        if what == "frame":
            return [n.frame.x, n.frame.y, n.frame.w, n.frame.h]
        if what == "enabled":
            osc = n.messages.OSC
            return [osc[i].enabled for i in range(1, len(osc) + 1)]
        return self.plain(n[what])

    def run(self):
        """Each "expect" step's {key: what it saw}, in order; or {"error": ...} where the script failed."""
        seen = []
        try:
            self.lua.execute(self.case["script"])
            for kind, *args in self.case["steps"]:
                if kind == "expect":
                    seen.append({k: self.look(k) for k in args[0]})
                    self.took = []
                    self.g.scene_clear(self.g.root)
                else:
                    self.step(kind, *args)
        except Exception as e:                  # a Lua error: the case fails with it
            seen.append({"error": f"{type(e).__name__}: {e}"})
        return seen
