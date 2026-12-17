"""MilkDrop's expression language (ns-eel, docs/adr/0006): a preset's equations, parsed once and
compiled to Python (per-frame, per-point and init code, run on the CPU) or to GLSL (per-pixel
code, run in the warp mesh's vertex shader).

The language as MilkDrop presets use it: statements separated by `;`, every value a float,
variables named case-insensitively and created by being read (0 until set). Operators, loosest
first: `=` (and `+= -= *= /= %= ^= |= &=`), `?:`, `||` `&&`, comparisons (`== != < > <= >=`),
`|` `&` (on whole numbers), `+ -`, `* / %`, `^` (a power), unary `- + !`. A number divided by 0
is 0, as in MilkDrop; `%` is a whole-number remainder, 0 by 0. Functions: FUNCTIONS (the math
library, `if(c, a, b)` evaluating only the branch taken, `above`, `below`, `equal`, `band`,
`bor`, `bnot`, `sqr`, `sigmoid`, `rand`...), and on the CPU only `loop(n, code)`, `while(code)`,
`megabuf(i)` and `gmegabuf(i)` (memory, also written `x[i]`). Comments are `//` to the end of
the line and `/* */`.

    program = parse(text)                    # raises EelError for code it can't read
    run = python(program)                    # run(values: dict, memory) changes values in place
    glsl(program, "md_")                     # GLSL statements on floats md_<name>

`names(program)` lists the variables code reads or sets.
"""
import math
import random
import re

import numpy as np

FUNCTIONS = {
    # name: arguments
    "sin": 1, "cos": 1, "tan": 1, "asin": 1, "acos": 1, "atan": 1, "atan2": 2, "sqr": 1, "sqrt": 1,
    "pow": 2, "exp": 1, "log": 1, "log10": 1, "abs": 1, "sign": 1, "min": 2, "max": 2, "sigmoid": 2,
    "rand": 1, "int": 1, "floor": 1, "ceil": 1, "if": 3, "above": 2, "below": 2, "equal": 2, "band": 2,
    "bor": 2, "bnot": 1, "invsqrt": 1, "exec2": 2, "exec3": 3, "fmod": 2,
    # the CPU only
    "loop": 2, "while": 1, "megabuf": 1, "gmegabuf": 1,
}
CPU_ONLY = {"loop", "while", "megabuf", "gmegabuf"}
LOOP_LIMIT = 1 << 20            # MilkDrop's own cap on loop() and while()
CLOSE = 1e-5                    # == and equal(): closer than this is equal (ns-eel's g_closefact)
CONSTANTS = {"$pi": math.pi, "$e": math.e, "$phi": 1.618033988749895}


class EelError(ValueError):
    """Code that can't be read, or compiled for where it runs (a CPU-only function on the GPU)."""


# ----------------------------------------------------------------------------- reading
_TOKEN = re.compile(r"""
    (?P<space>\s+|//[^\n]*|/\*.*?\*/)
  | (?P<num>(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|\$[xX][0-9a-fA-F]+|\$'.'|\$[A-Za-z]+)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>\+=|-=|\*=|/=|%=|\^=|\|=|&=|==|!=|<=|>=|&&|\|\||[-+*/%^|&!<>=?:(),;\[\]])
""", re.VERBOSE | re.DOTALL)


def _tokens(text):
    out, at = [], 0
    while at < len(text):
        m = _TOKEN.match(text, at)
        if m is None:
            raise EelError(f"can't read {text[at:at + 12]!r}")
        at = m.end()
        kind = m.lastgroup
        if kind == "space":
            continue
        value = m.group()
        if kind == "num":
            low = value.lower()
            if low.startswith("$x"):
                value = float(int(low[2:], 16))
            elif low.startswith("$'"):
                value = float(ord(value[2]))
            elif low.startswith("$"):
                if low not in CONSTANTS:
                    raise EelError(f"no constant {value}")
                value = CONSTANTS[low]
            else:
                value = float(value)
        elif kind == "name":
            value = value.lower()
        out.append((kind, value))
    out.append(("end", None))
    return out


_ASSIGN = ("=", "+=", "-=", "*=", "/=", "%=", "^=", "|=", "&=")
_COMPARE = ("==", "!=", "<", ">", "<=", ">=")


class _Parser:
    """Recursive descent over the tokens. Nodes are tuples:
    ("num", v) ("var", name) ("mem", buffer, index) ("assign", op, target, value)
    ("bin", op, a, b) ("un", op, a) ("call", name, [args]) ("cond", c, a, b) ("seq", [nodes])"""

    def __init__(self, tokens):
        self.t, self.at = tokens, 0

    def peek(self):
        return self.t[self.at]

    def take(self, value=None):
        tok = self.t[self.at]
        if value is not None and tok[1] != value:
            raise EelError(f"expected {value!r}, found {tok[1]!r}")
        self.at += 1
        return tok

    def is_op(self, *values):
        kind, v = self.peek()
        return kind == "op" and v in values

    def sequence(self, closers=("end",)):
        items = []
        while True:
            while self.is_op(";"):
                self.take()
            kind, v = self.peek()
            if kind == "end" or (kind == "op" and v in closers):
                break
            items.append(self.assignment())
            if not self.is_op(";"):
                break
        return items[0] if len(items) == 1 else ("seq", items)

    def assignment(self):
        left = self.conditional()
        if self.is_op(*_ASSIGN):
            op = self.take()[1]
            if left[0] not in ("var", "mem"):
                raise EelError("only a variable or megabuf() can be assigned to")
            return ("assign", op, left, self.assignment())
        return left

    def conditional(self):
        c = self.binary(0)
        if self.is_op("?"):
            self.take()
            a = self.assignment()
            b = ("num", 0.0)
            if self.is_op(":"):
                self.take()
                b = self.assignment()
            return ("cond", c, a, b)
        return c

    LEVELS = (("||",), ("&&",), _COMPARE, ("|", "&"), ("+", "-"), ("*", "/", "%"))

    def binary(self, level):
        if level == len(self.LEVELS):
            return self.unary()
        left = self.binary(level + 1)
        while self.is_op(*self.LEVELS[level]):
            op = self.take()[1]
            left = ("bin", op, left, self.binary(level + 1))
        return left

    def unary(self):
        if self.is_op("-", "+", "!"):
            op = self.take()[1]
            return ("un", op, self.unary())
        return self.power()

    def power(self):
        base = self.postfix()
        if self.is_op("^"):
            self.take()
            return ("bin", "^", base, self.unary())
        return base

    def postfix(self):
        node = self.primary()
        while self.is_op("["):
            self.take()
            index = self.sequence(("]",))
            self.take("]")
            node = ("mem", "megabuf", ("bin", "+", node, index))
        return node

    def primary(self):
        kind, v = self.take()
        if kind == "num":
            return ("num", v)
        if kind == "name":
            if self.is_op("("):
                self.take()
                args = []
                while not self.is_op(")"):
                    args.append(self.sequence((",", ")")))
                    if self.is_op(","):
                        self.take()
                    elif not self.is_op(")"):
                        raise EelError(f"expected ',' or ')' in {v}()")
                self.take(")")
                if v not in FUNCTIONS:
                    raise EelError(f"no function {v}()")
                if len(args) != FUNCTIONS[v]:
                    raise EelError(f"{v}() takes {FUNCTIONS[v]} arguments, not {len(args)}")
                if v in ("megabuf", "gmegabuf"):
                    return ("mem", v, args[0])
                return ("call", v, args)
            return ("var", v)
        if kind == "op" and v == "(":
            node = self.sequence((")",))
            self.take(")")
            return node
        raise EelError(f"unexpected {v!r}")


def parse(text):
    """The code `text` as a tree (None for code with no statements). Raises EelError."""
    p = _Parser(_tokens(text or ""))
    try:
        node = p.sequence()
    except RecursionError:
        raise EelError("too deeply nested") from None
    if p.peek()[0] != "end":
        raise EelError(f"unexpected {p.peek()[1]!r}")
    if node == ("seq", []):
        return None
    return node


def names(node, out=None):
    """The variables `node` reads or sets, in the order first met."""
    out = {} if out is None else out
    if node is None:
        return list(out)
    kind = node[0]
    if kind == "var":
        out.setdefault(node[1], None)
    elif kind == "mem":
        names(node[2], out)
    elif kind == "assign":
        names(node[2], out)
        names(node[3], out)
    elif kind in ("bin",):
        names(node[2], out)
        names(node[3], out)
    elif kind == "un":
        names(node[2], out)
    elif kind == "call":
        for a in node[2]:
            names(a, out)
    elif kind == "cond":
        for a in node[1:]:
            names(a, out)
    elif kind == "seq":
        for a in node[1]:
            names(a, out)
    return list(out)


def uses_cpu_only(node):
    """Whether `node` uses what only the CPU runs (loop, while, megabuf)."""
    if node is None or node[0] in ("num", "var"):
        return False
    if node[0] == "mem" or (node[0] == "call" and node[1] in CPU_ONLY):
        return True
    kids = {"assign": node[2:], "bin": node[2:], "un": node[2:], "call": node[2] if node[0] == "call" else (),
            "cond": node[1:], "seq": node[1] if node[0] == "seq" else ()}[node[0]]
    return any(uses_cpu_only(k) for k in kids)


# ------------------------------------------------------------------------------ Python
def _div(a, b):
    return a / b if b != 0.0 else 0.0


def _mod(a, b):
    a, b = _int(a), _int(b)
    return float(math.fmod(a, b)) if b else 0.0


def _int(x):
    try:
        return int(x)
    except (OverflowError, ValueError):
        return 0


def _pow(a, b):
    try:
        v = math.pow(a, b)
    except (ValueError, OverflowError):
        return 0.0
    return v if math.isfinite(v) else 0.0


def _safe1(fn):
    def run(x):
        try:
            v = fn(x)
        except (ValueError, OverflowError):
            return 0.0
        return v if math.isfinite(v) else 0.0
    return run


def _rand(rng, x):
    x = float(x)
    if x >= 1.0:
        return float(rng.randrange(_int(x)))
    return rng.random() * x


def _sigmoid(x, c):
    t = x * c
    if t < -700:
        return 0.0
    return 1.0 / (1.0 + math.exp(-t))


def _fmod(a, b):
    try:
        v = math.fmod(a, b) if b else 0.0
    except ValueError:                  # fmod(inf, b)
        return 0.0
    return v if math.isfinite(v) else 0.0


_HELPERS = {
    "_div": _div, "_mod": _mod, "_pow": _pow, "_int": _int, "_rand": _rand, "_sigmoid": _sigmoid, "_fmod": _fmod,
    "_sin": _safe1(math.sin), "_cos": _safe1(math.cos), "_tan": _safe1(math.tan),
    "_asin": _safe1(lambda x: math.asin(min(max(x, -1.0), 1.0))),
    "_acos": _safe1(lambda x: math.acos(min(max(x, -1.0), 1.0))), "_atan": _safe1(math.atan),
    "_atan2": lambda y, x: math.atan2(y, x), "_sqrt": _safe1(lambda x: math.sqrt(abs(x))),
    "_exp": _safe1(math.exp), "_log": _safe1(lambda x: math.log(x) if x > 0 else 0.0),
    "_log10": _safe1(lambda x: math.log10(x) if x > 0 else 0.0),
    "_invsqrt": _safe1(lambda x: 1.0 / math.sqrt(abs(x)) if x else 0.0),
    "_floor": _safe1(lambda x: float(math.floor(x))), "_ceil": _safe1(lambda x: float(math.ceil(x))),
    "_sign": lambda x: (x > 0) - (x < 0) + 0.0, "_abs": abs, "_min": min, "_max": max,
    "_bor": lambda a, b: float(_int(a) | _int(b)), "_band": lambda a, b: float(_int(a) & _int(b)),
}
_SIMPLE = {"sin", "cos", "tan", "asin", "acos", "atan", "atan2", "sqrt", "exp", "log", "log10", "invsqrt",
           "floor", "ceil", "sign", "abs", "min", "max", "sigmoid", "fmod"}


def _num(v):
    v = float(v)
    if not math.isfinite(v):
        return "0.0"
    return repr(v)


class _Py:
    """Python source for a tree: statements (lines) and expressions."""

    def __init__(self):
        self.temp = 0

    def statements(self, node, indent):
        """Lines running `node` for its effects."""
        pre, expr = self.expr(node, indent)
        if node[0] == "assign" and node[2][0] == "var" and expr.startswith("(v_"):
            expr = expr[1:-1].replace(" := ", " = ", 1)     # a statement of its own: plain assignment
            return pre + [" " * indent + expr]
        if expr in ("0.0",) or expr.startswith("v_"):
            return pre
        return pre + [" " * indent + "_ = " + expr]

    def expr(self, node, indent):
        """(lines that must run first, an expression)."""
        kind = node[0]
        if kind == "num":
            return [], _num(node[1])
        if kind == "var":
            return [], "v_" + node[1]
        if kind == "mem":
            pre, i = self.expr(node[2], indent)
            buf = "_m" if node[1] == "megabuf" else "_g"
            return pre, f"{buf}.get(_int({i}), 0.0)"
        if kind == "seq":
            pre = []
            for item in node[1][:-1]:
                pre += self.statements(item, indent)
            more, last = self.expr(node[1][-1], indent)
            return pre + more, last
        if kind == "assign":
            op, target, value = node[1], node[2], node[3]
            pre, v = self.expr(value, indent)
            if target[0] == "var":
                name = "v_" + target[1]
                v = self._combine(op, name, v)
                return pre, f"({name} := {v})"
            more, i = self.expr(target[2], indent)
            buf = "_m" if target[1] == "megabuf" else "_g"
            self.temp += 1
            k = f"_k{self.temp}"
            pre = pre + more + [" " * indent + f"{k} = _int({i})"]
            current = f"{buf}.get({k}, 0.0)"
            v = self._combine(op, current, v)
            return pre, f"{buf}.__setitem__({k}, {v}) or {buf}[{k}]"
        if kind == "un":
            pre, a = self.expr(node[2], indent)
            if node[1] == "!":
                return pre, f"(1.0 if {a} == 0.0 else 0.0)"
            return pre, f"({node[1]}{a})"
        if kind == "bin":
            op = node[1]
            pa, a = self.expr(node[2], indent)
            if op in ("&&", "||"):
                test = "and" if op == "&&" else "or"
                pb, b = self.expr(node[3], indent + 4)
                if not pb:
                    return pa, f"(1.0 if ({a} != 0.0 {test} {b} != 0.0) else 0.0)"
                # the right side has statements of its own: they run only if it is read
                t = self._temp("_t")
                ind = " " * indent
                lines = pa + [ind + f"{t} = 1.0 if {a} != 0.0 else 0.0",
                              ind + (f"if {t} != 0.0:" if op == "&&" else f"if {t} == 0.0:")]
                lines += pb + [ind + f"    {t} = 1.0 if {b} != 0.0 else 0.0"]
                return lines, t
            pb, b = self.expr(node[3], indent)
            return pa + pb, self._binary(op, a, b)
        if kind == "cond":
            return self._choose(node[1], node[2], node[3], indent)
        if kind == "call":
            return self.call(node[1], node[2], indent)
        raise EelError(f"can't compile {kind}")

    def _temp(self, prefix):
        self.temp += 1
        return f"{prefix}{self.temp}"

    def _choose(self, cond, yes, no, indent):
        """`cond ? yes : no` (and if()): only the branch chosen runs, its statements too."""
        pc, c = self.expr(cond, indent)
        pa, a = self.expr(yes, indent + 4)                  # (indented for the if below, if needed)
        pb, b = self.expr(no, indent + 4)
        if not pa and not pb:
            return pc, f"({a} if {c} != 0.0 else {b})"
        t, ind = self._temp("_t"), " " * indent
        lines = pc + [ind + f"if {c} != 0.0:"] + pa + [ind + f"    {t} = {a}", ind + "else:"] + pb
        return lines + [ind + f"    {t} = {b}"], t

    @staticmethod
    def _combine(op, current, v):
        if op == "=":
            return v
        return _Py._binary(op[:-1], current, v)

    @staticmethod
    def _binary(op, a, b):
        if op in ("+", "-", "*"):
            return f"({a} {op} {b})"
        if op == "/":
            return f"_div({a}, {b})"
        if op == "%":
            return f"_mod({a}, {b})"
        if op == "^":
            return f"_pow({a}, {b})"
        if op == "|":
            return f"_bor({a}, {b})"
        if op == "&":
            return f"_band({a}, {b})"
        if op == "==":
            return f"(1.0 if abs({a} - {b}) < {CLOSE} else 0.0)"
        if op == "!=":
            return f"(0.0 if abs({a} - {b}) < {CLOSE} else 1.0)"
        return f"(1.0 if {a} {op} {b} else 0.0)"

    def call(self, name, args, indent):
        if name == "loop":
            pre, n = self.expr(args[0], indent)
            self.temp += 1
            pre = pre + [" " * indent + f"for _i{self.temp} in range(min(max(_int({n}), 0), {LOOP_LIMIT})):"]
            body = self.statements(args[1], indent + 4)
            return pre + (body or [" " * (indent + 4) + "pass"]), "0.0"
        if name == "while":
            self.temp += 1
            w = f"_w{self.temp}"
            lines = [" " * indent + f"{w} = 0", " " * indent + "while True:"]
            more, test = self.expr(args[0], indent + 4)
            lines += more + [" " * (indent + 4) + f"{w} += 1",
                             " " * (indent + 4) + f"if {test} == 0.0 or {w} >= {LOOP_LIMIT}:",
                             " " * (indent + 8) + "break"]
            return lines, "0.0"
        if name == "if":
            return self._choose(args[0], args[1], args[2], indent)
        pre, done = [], []
        for a in args:
            more, e = self.expr(a, indent)
            pre += more
            done.append(e)
        if name in ("exec2", "exec3"):
            return pre, f"({', '.join(done)},)[-1]"
        if name in _SIMPLE:
            return pre, f"_{name}({', '.join(done)})"
        a = done[0]
        b = done[1] if len(done) > 1 else None
        return pre, {
            "sqr": f"({a} * {a})", "pow": f"_pow({a}, {b})", "rand": f"_rand(_r, {a})",
            "int": f"_floor({a})", "above": f"(1.0 if {a} > {b} else 0.0)", "below": f"(1.0 if {a} < {b} else 0.0)",
            "equal": f"(1.0 if abs({a} - {b}) < {CLOSE} else 0.0)", "bnot": f"(1.0 if {a} == 0.0 else 0.0)",
            "band": f"(1.0 if ({a} != 0.0 and {b} != 0.0) else 0.0)",
            "bor": f"(1.0 if ({a} != 0.0 or {b} != 0.0) else 0.0)",
        }[name]


def python(node, extra=None):
    """A function run(values, megabuf=None, gmegabuf=None, rng=None) running the code `node` on
    `values` ({name: float}, changed in place; a variable not in it reads 0 and is added once
    set). `extra`: more variables to load and store (those the caller reads back)."""
    used = list(dict.fromkeys([*(names(node) if node is not None else []), *(extra or ())]))
    gen = _Py()
    body = gen.statements(node, 4) if node is not None else []
    lines = ["def _run(_v, _m, _g, _r):"]
    lines += [f"    v_{n} = _v.get({n!r}, 0.0)" for n in used]
    lines += body
    lines += [f"    _v[{n!r}] = v_{n}" for n in used]
    lines += ["    return _v"]
    source = "\n".join(lines)
    scope = dict(_HELPERS)
    try:
        exec(compile(source, "<milkdrop>", "exec"), scope)     # noqa: S102 - code we generated from the parse tree
    except (SyntaxError, RecursionError) as e:
        raise EelError(f"can't compile: {e}") from None
    run = scope["_run"]
    default_rng = random.Random(0)

    def call(values, megabuf=None, gmegabuf=None, rng=None):
        return run(values, {} if megabuf is None else megabuf, {} if gmegabuf is None else gmegabuf,
                   rng or default_rng)
    call.source = source
    return call


def python_loop(node, extra=()):
    """Like python(), for code run once per point (a custom wave's per-point code): the function
    run(values, points, megabuf, gmegabuf, rng) runs it once for each of `points` ([{name: value}]
    set before each run: sample, value1, value2), the variables carried from one point to the
    next, and returns [[the values of `extra` after each run]]."""
    feed = ("sample", "value1", "value2")
    used = list(dict.fromkeys([*(names(node) if node is not None else []), *extra, *feed]))
    gen = _Py()
    body = gen.statements(node, 8) if node is not None else []
    lines = ["def _run(_v, _points, _m, _g, _r):"]
    lines += [f"    v_{n} = _v.get({n!r}, 0.0)" for n in used]
    lines += ["    _out = []", "    for v_sample, v_value1, v_value2 in _points:"]
    lines += body
    lines += [f"        _out.append(({', '.join('v_' + n for n in extra)},))"]
    lines += [f"    _v[{n!r}] = v_{n}" for n in used]
    lines += ["    return _out"]
    source = "\n".join(lines)
    scope = dict(_HELPERS)
    try:
        exec(compile(source, "<milkdrop>", "exec"), scope)     # noqa: S102 - code we generated from the parse tree
    except (SyntaxError, RecursionError) as e:
        raise EelError(f"can't compile: {e}") from None
    run = scope["_run"]
    default_rng = random.Random(0)

    def call(values, points, megabuf=None, gmegabuf=None, rng=None):
        return run(values, points, {} if megabuf is None else megabuf, {} if gmegabuf is None else gmegabuf,
                   rng or default_rng)
    return call


# ------------------------------------------------------------------- Python, vectorized
# Code run once per point (a custom wave's per-point code) or per instance (a shape's per-frame
# code) run once over numpy arrays, a whole wave at once: what python_loop() does, point by point,
# but without Python's cost per point. Only code whose every run reads nothing an earlier run set
# can run so (vector()): no megabuf, loop, while or rand (their order between points matters), no
# assignment inside an expression (in ?:, if(), &&, ...), and a variable carried from one run to the
# next only as a running total (n = n + 1).
def _vfinite(x):
    return np.where(np.isfinite(x), x, 0.0)


def _vint(x):
    return np.where(np.isfinite(x), np.trunc(x), 0.0)


def _vdiv(a, b):
    ok = b != 0.0
    return np.where(ok, np.divide(a, np.where(ok, b, 1.0)), 0.0)


def _vmod(a, b):
    a, b = _vint(a), _vint(b)
    ok = b != 0.0
    return np.where(ok, np.fmod(a, np.where(ok, b, 1.0)), 0.0)


def _vbits(op):
    def run(a, b):
        a, b = (np.clip(_vint(x), -2.0 ** 62, 2.0 ** 62).astype(np.int64) for x in (a, b))  # (Python's ints have no end)
        return op(a, b).astype(np.float64)
    return run


def _vlog(fn):
    def run(x):
        return _vfinite(np.where(x > 0.0, fn(np.where(x > 0.0, x, 1.0)), 0.0))
    return run


def _vinvsqrt(x):
    ok = x != 0.0
    return _vfinite(np.where(ok, 1.0 / np.sqrt(np.abs(np.where(ok, x, 1.0))), 0.0))


_VHELPERS = {
    "np": np, "_div": _vdiv, "_mod": _vmod, "_int": _vint,
    "_pow": lambda a, b: _vfinite(np.power(a, b)), "_fmod": lambda a, b: _vfinite(np.where(b != 0.0, np.fmod(a, b), 0.0)),
    "_sigmoid": lambda x, c: np.where(x * c < -700, 0.0, 1.0 / (1.0 + np.exp(-(x * c)))),
    "_sin": lambda x: _vfinite(np.sin(x)), "_cos": lambda x: _vfinite(np.cos(x)), "_tan": lambda x: _vfinite(np.tan(x)),
    "_asin": lambda x: _vfinite(np.arcsin(np.clip(x, -1.0, 1.0))),
    "_acos": lambda x: _vfinite(np.arccos(np.clip(x, -1.0, 1.0))), "_atan": lambda x: _vfinite(np.arctan(x)),
    "_atan2": np.arctan2, "_sqrt": lambda x: _vfinite(np.sqrt(np.abs(x))), "_exp": lambda x: _vfinite(np.exp(x)),
    "_log": _vlog(np.log), "_log10": _vlog(np.log10), "_invsqrt": _vinvsqrt,
    "_floor": lambda x: _vfinite(np.floor(x)), "_ceil": lambda x: _vfinite(np.ceil(x)),
    "_sign": lambda x: np.where(x > 0.0, 1.0, 0.0) - np.where(x < 0.0, 1.0, 0.0), "_abs": np.abs,
    "_min": lambda a, b: np.where(b < a, b, a), "_max": lambda a, b: np.where(b > a, b, a),     # as Python's min, max
    "_bor": _vbits(np.bitwise_or), "_band": _vbits(np.bitwise_and),
}


class _NoVector(Exception):
    """Code that must run point by point (python_loop)."""


def _vexpr(node):
    """A numpy expression for `node`, which sets nothing (raises _NoVector otherwise)."""
    kind = node[0]
    if kind == "num":
        return _num(node[1])
    if kind == "var":
        return "v_" + node[1]
    if kind in ("mem", "assign", "seq"):
        raise _NoVector(kind)
    if kind == "un":
        a = _vexpr(node[2])
        if node[1] == "!":
            return f"np.where({a} == 0.0, 1.0, 0.0)"
        return f"({node[1]}{a})"
    if kind == "bin":
        op, a, b = node[1], _vexpr(node[2]), _vexpr(node[3])
        if op == "&&":
            return f"np.where(np.logical_and({a} != 0.0, {b} != 0.0), 1.0, 0.0)"
        if op == "||":
            return f"np.where(np.logical_or({a} != 0.0, {b} != 0.0), 1.0, 0.0)"
        return _vbinary(op, a, b)
    if kind == "cond":
        return f"np.where({_vexpr(node[1])} != 0.0, {_vexpr(node[2])}, {_vexpr(node[3])})"
    if kind == "call":
        name, args = node[1], [_vexpr(a) for a in node[2]]
        if name in CPU_ONLY or name == "rand":
            raise _NoVector(name)
        if name == "if":
            return f"np.where({args[0]} != 0.0, {args[1]}, {args[2]})"
        if name in ("exec2", "exec3"):
            return args[-1]
        if name in _SIMPLE:
            return f"_{name}({', '.join(args)})"
        a = args[0]
        b = args[1] if len(args) > 1 else None
        return {
            "sqr": f"({a} * {a})", "pow": f"_pow({a}, {b})", "int": f"_floor({a})",
            "above": f"np.where({a} > {b}, 1.0, 0.0)", "below": f"np.where({a} < {b}, 1.0, 0.0)",
            "equal": f"np.where(np.abs({a} - {b}) < {CLOSE}, 1.0, 0.0)", "bnot": f"np.where({a} == 0.0, 1.0, 0.0)",
            "band": f"np.where(np.logical_and({a} != 0.0, {b} != 0.0), 1.0, 0.0)",
            "bor": f"np.where(np.logical_or({a} != 0.0, {b} != 0.0), 1.0, 0.0)",
        }[name]
    raise _NoVector(kind)


def _vbinary(op, a, b):
    if op in ("+", "-", "*"):
        return f"({a} {op} {b})"
    named = {"/": "_div", "%": "_mod", "^": "_pow", "|": "_bor", "&": "_band"}
    if op in named:
        return f"{named[op]}({a}, {b})"
    if op == "==":
        return f"np.where(np.abs({a} - {b}) < {CLOSE}, 1.0, 0.0)"
    if op == "!=":
        return f"np.where(np.abs({a} - {b}) < {CLOSE}, 0.0, 1.0)"
    return f"np.where({a} {op} {b}, 1.0, 0.0)"


def _statements(node):
    """`node`'s statements in the order they run (nested sequences flattened)."""
    if node is None:
        return []
    if node[0] == "seq":
        return [s for item in node[1] for s in _statements(item)]
    return [node]


def _running_total(statement, name):
    """The step e of a statement `name = name + e` (or -, += and -=) whose e doesn't read `name`,
    as (sign, e); else None."""
    if statement[0] != "assign" or statement[2] != ("var", name):
        return None
    op, value = statement[1], statement[3]
    if op in ("+=", "-="):
        sign, step = op[0], value
    elif op == "=" and value[0] == "bin" and value[1] in ("+", "-") and value[2] == ("var", name):
        sign, step = value[1], value[3]
    elif op == "=" and value[0] == "bin" and value[1] == "+" and value[3] == ("var", name):
        sign, step = "+", value[2]
    else:
        return None
    return None if name in names(step) else (sign, step)


def _vtotal(start, sign, step, n):
    """start, then step (- step) added n times, each sum kept: as a loop adding it one by one."""
    step = np.broadcast_to(np.asarray(step, np.float64), (n,))
    return np.cumsum(np.concatenate([[start], -step if sign == "-" else step]))[1:]


def _vlast(x):
    return float(x[-1]) if getattr(x, "ndim", 0) else float(x)


def vector(node, feeds, extra, resets=()):
    """For code run over and over (once per point, or per instance) with the variables carried
    from one run to the next, as python_loop() runs it: a function run(values, columns, n) running
    it n times at once, column k of `columns` (float64 arrays of n) the variable feeds[k] set before each
    run; `resets`: variables set back to their value in `values` before each run. It changes
    `values` in place to what the last run left, and returns an (n, len(extra)) array of `extra`'s
    values after each run. None when the code can't run so (see above): run it point by point."""
    try:
        return _vector(node, tuple(feeds), tuple(extra), set(resets))
    except _NoVector:
        return None


def _vector(node, feeds, extra, resets):
    statements = _statements(node)
    assigned = {}                                           # name -> the statements setting it
    for k, s in enumerate(statements):
        if s[0] == "assign":
            if s[2][0] != "var":
                raise _NoVector("megabuf")
            assigned.setdefault(s[2][1], []).append(k)
    used = list(dict.fromkeys([*(names(node) if node is not None else []), *extra, *feeds]))
    lines = ["def _run(_v, _cols, _n):"]
    lines += [f"    v_{n} = _v.get({n!r}, 0.0)" for n in used if n not in feeds]
    lines += [f"    v_{n} = _cols[{k}]" for k, n in enumerate(feeds)]
    set_now = set(feeds)                                    # set in this run, so far
    for k, s in enumerate(statements):
        if s[0] != "assign":
            _vexpr(s)                                       # sets nothing: nothing to run, if it can run
            continue
        target = s[2][1]
        reads = set(names(s[3]))
        if s[1] != "=":
            reads.add(target)
        carried = {r for r in reads if r not in set_now and r in assigned and r not in resets}
        if carried:                                         # a value from the run before: a running total?
            total = _running_total(s, target) if carried == {target} and assigned[target] == [k] else None
            if total is None:
                raise _NoVector(f"{', '.join(sorted(carried))} carried from one run to the next")
            sign, step = total
            lines.append(f"    v_{target} = _total(v_{target}, {sign!r}, {_vexpr(step)}, _n)")
        else:
            value = _vexpr(s[3])
            if s[1] != "=":
                value = _vbinary(s[1][:-1], f"v_{target}", value)
            lines.append(f"    v_{target} = {value}")
        set_now.add(target)
    changed = set(feeds) | set(assigned)                    # arrays (or numpy values): the last run's value
    lines += [f"    _v[{n!r}] = _last(v_{n})" if n in changed else f"    _v[{n!r}] = v_{n}" for n in used]
    lines += [f"    _out = np.empty((_n, {len(extra)}))"]
    lines += [f"    _out[:, {k}] = v_{n}" for k, n in enumerate(extra)]
    lines += ["    return _out"]
    source = "\n".join(lines)
    scope = {**_VHELPERS, "_total": _vtotal, "_last": _vlast}
    try:
        exec(compile(source, "<milkdrop>", "exec"), scope)     # noqa: S102 - code we generated from the parse tree
    except (SyntaxError, RecursionError) as e:
        raise _NoVector(str(e)) from None
    run = scope["_run"]

    def call(values, columns, n):
        with np.errstate(all="ignore"):
            return run(values, columns, n)
    call.source = source
    return call


# -------------------------------------------------------------------------------- GLSL
GLSL_HELPERS = """float lumen_div(float a, float b) { return b != 0.0 ? a / b : 0.0; }
float lumen_mod(float a, float b) { int x = int(a), y = int(b); return y != 0 ? float(x - (x / y) * y) : 0.0; }
float lumen_pow(float a, float b) { float v = pow(abs(a), b); if (a < 0.0 && floor(b) == b && mod(b, 2.0) != 0.0) v = -v; return (a < 0.0 && floor(b) != b) ? 0.0 : v; }
float lumen_sqrt(float a) { return sqrt(abs(a)); }
float lumen_log(float a) { return a > 0.0 ? log(a) : 0.0; }
float lumen_log10(float a) { return a > 0.0 ? log(a) * 0.4342944819 : 0.0; }
float lumen_invsqrt(float a) { return a != 0.0 ? inversesqrt(abs(a)) : 0.0; }
float lumen_bitor(float a, float b) { return float(int(a) | int(b)); }
float lumen_bitand(float a, float b) { return float(int(a) & int(b)); }
float lumen_sigmoid(float x, float c) { return 1.0 / (1.0 + exp(-x * c)); }
float lumen_fmod(float a, float b) { return b != 0.0 ? a - b * trunc(a / b) : 0.0; }
float lumen_rand(float x, float seed) {
    float r = fract(sin(seed * 12.9898 + x * 78.233) * 43758.5453);
    return x >= 1.0 ? floor(r * floor(x)) : r * x;
}
"""


def glsl(node, prefix="md_"):
    """GLSL statements (one string) running `node` on float variables named prefix + name, which
    the caller declares (names()). `rand()` reads a float `lumen_seed` the caller sets. Raises
    EelError for code using what only the CPU runs (uses_cpu_only)."""
    if node is None:
        return ""
    if uses_cpu_only(node):
        raise EelError("loop, while and megabuf run only in per-frame code, not per-pixel")

    def e(n):
        kind = n[0]
        if kind == "num":
            return _num(n[1])
        if kind == "var":
            return prefix + n[1]
        if kind == "seq":
            return "(" + ", ".join(e(x) for x in n[1]) + ")"
        if kind == "assign":
            name, v = prefix + n[2][1], e(n[3])
            if n[1] != "=":
                v = binary(n[1][:-1], name, v)
            return f"({name} = {v})"
        if kind == "un":
            if n[1] == "!":
                return f"float({e(n[2])} == 0.0)"
            return f"({n[1]}{e(n[2])})"
        if kind == "bin":
            a, b = e(n[2]), e(n[3])
            if n[1] in ("&&", "||"):
                return f"float({a} != 0.0 {n[1]} {b} != 0.0)"
            return binary(n[1], a, b)
        if kind == "cond":
            return f"({e(n[1])} != 0.0 ? {e(n[2])} : {e(n[3])})"
        if kind == "call":
            return call(n[1], [e(a) for a in n[2]])
        raise EelError(f"can't compile {kind}")

    def binary(op, a, b):
        if op in ("+", "-", "*"):
            return f"({a} {op} {b})"
        named = {"/": "lumen_div", "%": "lumen_mod", "^": "lumen_pow", "|": "lumen_bitor", "&": "lumen_bitand"}
        if op in named:
            return f"{named[op]}({a}, {b})"
        if op == "==":
            return f"float(abs({a} - {b}) < {CLOSE})"
        if op == "!=":
            return f"float(abs({a} - {b}) >= {CLOSE})"
        return f"float({a} {op} {b})"

    def call(name, a):
        same = {"sin", "cos", "tan", "exp", "abs", "sign", "min", "max", "floor", "ceil"}
        if name in same:
            return f"{name}({', '.join(a)})"
        a = [*a, "0.0", "0.0"]                  # every entry below is built: pad the short calls
        if name in ("asin", "acos"):
            return f"{name}(clamp({a[0]}, -1.0, 1.0))"
        return {
            "atan": f"atan({a[0]})", "atan2": f"atan({a[0]}, {a[1]})", "sqr": f"({a[0]} * {a[0]})",
            "sqrt": f"lumen_sqrt({a[0]})", "pow": f"lumen_pow({a[0]}, {a[1]})", "log": f"lumen_log({a[0]})",
            "log10": f"lumen_log10({a[0]})", "invsqrt": f"lumen_invsqrt({a[0]})",
            "sigmoid": f"lumen_sigmoid({a[0]}, {a[1]})", "rand": f"lumen_rand({a[0]}, lumen_seed)",
            "int": f"floor({a[0]})", "if": f"({a[0]} != 0.0 ? {a[1]} : {a[2]})",
            "above": f"float({a[0]} > {a[1]})", "below": f"float({a[0]} < {a[1]})",
            "equal": f"float(abs({a[0]} - {a[1]}) < {CLOSE})", "band": f"float({a[0]} != 0.0 && {a[1]} != 0.0)",
            "bor": f"float({a[0]} != 0.0 || {a[1]} != 0.0)", "bnot": f"float({a[0]} == 0.0)",
            "exec2": f"({a[0]}, {a[1]})", "exec3": f"({a[0]}, {a[1]}, {a[2]})", "fmod": f"lumen_fmod({a[0]}, {a[1]})",
        }[name]

    items = node[1] if node[0] == "seq" else [node]
    return "".join(f"    {e(x)};\n" for x in items)
