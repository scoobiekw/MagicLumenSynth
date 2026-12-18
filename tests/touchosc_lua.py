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
