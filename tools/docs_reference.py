"""The parts of the HTML docs made from the code, so they can't fall behind it (tools/build_docs.py
puts each where a page has its marker, <!-- generated: NAME -->):

    osc           the OSC addresses, from lumensynth/osc.py's docstring (what Help > OSC addresses shows)
    http          the HTTP routes, from lumensynth/app.py's docstring
    command_line  the options, from python -m lumensynth's own parser
    modules       every module's ports and parameters, from the manifests
    shortcuts     the default keys, from lumensynth/keys.py
    ports         the network ports as they come, from lumensynth/settings.py

GENERATED maps each name to the function that returns its HTML. The docstrings are prose, so
tests/test_docs_site.py checks them against the code that answers (code_routes, host_addresses).
"""
import ast
import html
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from lumensynth import app
from lumensynth import host
from lumensynth import keys
from lumensynth import menu
from lumensynth import node_graph
from lumensynth import osc
from lumensynth import settings
from lumensynth.__main__ import parser
from lumensynth.manifest import Registry

EVERY_MODULE = ("bypass", "half_size")       # the host's own, on every module that draws: said once, not in each table
OSC_SECTIONS = [                             # the first whose pattern an address starts with
    ("Whole app", r"/lumensynth/(sync|blackout|canvas|frame_rate|stage_white|saved_color|fullscreen|undo|patch)\b"),
    ("Cue list", r"/lumensynth/cues\b"),
    ("Clock and transport", r"/lumensynth/(tap|halve_tempo|tempo_up|quantize|clock_source|resync|beats_per_bar|restart_on_bar|clock_priority|link"
                            r"|resolume_\w+|transport)\b|/(beat|composition)\b"),
    ("Measurements", r"/lumensynth/measure/"),
    ("Editing the patch", r"/lumensynth/(instance|wire|library)/"),
    ("Routers and Groups", r"/lumensynth/<(router|group)>"),
    ("Matrix routers", r"/lumensynth/<matrix>"),
    ("Mapping, Compositor, Tracker and PTZ", r"/lumensynth/<(mapping|compositor|tracker|ptz)>"),
    ("Parameters and instances", r"/lumensynth/<instance>"),
]
OSC_ORDER = ["Parameters and instances", "Routers and Groups", "Matrix routers", "Whole app", "Cue list", "Clock and transport",
             "Mapping, Compositor, Tracker and PTZ", "Measurements", "Editing the patch"]


def esc(text):
    return html.escape(str(text), quote=False)


def slug(text):
    """A heading's anchor, as GitHub makes it, so a link works there and on the site."""
    return re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", text.lower()).strip())


def heading(level, text, code=False):
    label = f"<code>{esc(text)}</code>" if code else esc(text)
    return f'<h{level} id="{slug(text)}">{label}</h{level}>'


def prose(text):
    """A docstring's words as HTML: "quoted" names and /addresses as code."""
    out = esc(" ".join(text.split()))
    out = re.sub(r'"([^"\s]{1,40})"', r"<code>\1</code>", out)
    return re.sub(r"(?<![\w/>.])(/(?:lumensynth|api)/[\w/.\-]+|/(?:norm/now|now|norm|reset|defaults)\b)", r"<code>\1</code>", out)


def table(head, rows):
    cells = "".join(f"<th>{esc(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{cells}</tr></thead><tbody>{body}</tbody></table>"


# ---------------------------------------------------------------- OSC

def _address_entries(doc):
    """[(address with its arguments, what it does)] of a docstring's list: a line four spaces in that
    starts with a slash is an address, then two spaces or more, then words that run on below."""
    found = []
    for line in doc.splitlines():
        m = re.match(r" {4}(/\S.*)$", line)
        if m:
            address, *rest = re.split(r" {2,}", m.group(1), maxsplit=1)
            found.append([address.strip(), rest[0] if rest else ""])
        elif found and re.match(r" {20,}\S", line):
            found[-1][1] += " " + line.strip()
        elif found and line.strip():
            break                            # the list is over
    return [tuple(e) for e in found]


def osc_entries():
    return _address_entries(osc.__doc__)


def osc_section(address):
    return next((name for name, pattern in OSC_SECTIONS if re.match(pattern, address)), None)


def osc_html():
    sections = {name: [] for name in OSC_ORDER}
    for address, words in osc_entries():
        shown = esc(address).replace("/", "<wbr>/")          # a long address breaks before a slash
        sections[osc_section(address)].append((f"<code>{shown}</code>", prose(words)))
    return "\n".join(heading(3, name) + table(("Address", "What it does"), rows) for name, rows in sections.items())


def _shapes(address):
    """The plain addresses in an entry, arguments left out: "/a/x <n>, /y" -> {"/a/x", "/a/y"};
    save|load|remove counts as each."""
    out = set()
    first = None
    for part in re.findall(r"(?:^|(?<=, ))(/\S+?)(?=[\s,]|$)", address):
        part = re.sub(r"\[/norm\]$", "", part)
        if first is None:
            first = part
        elif not part.startswith("/lumensynth/") and first.startswith("/lumensynth/"):
            part = first.rsplit("/", 1)[0] + part
        head, _, last = part.rpartition("/")
        names = [last] if "<" in last else last.split("|")
        out |= {f"{head}/{name}" for name in names}
    return out


def osc_addresses():
    """Every address the reference lists."""
    return set().union(*(_shapes(a) for a, _ in osc_entries()))


def host_addresses():
    """Every address lumensynth/host.py's docstring says the host answers or sends."""
    lines = re.findall(r"^ {4}(/lumensynth/\S.*)$", host.__doc__, re.M)
    return set().union(*(_shapes(re.split(r" {2,}", line)[0]) for line in lines))


# ---------------------------------------------------------------- HTTP

def http_entries():
    """[(method, route, query, what it does)] from app.py's docstring; a route listed twice is one entry."""
    text = app.__doc__.split("HTTP API (JSON in and out):", 1)[1]
    found = []
    for line in text.splitlines():
        m = re.match(r"  (GET|POST) +(/[^\s?\[]*)(\S*)\s*(.*)$", line)
        if m:
            found.append([m.group(1), m.group(2), m.group(3).strip("[]"), m.group(4)])
        elif found and line.startswith("   "):
            found[-1][3] += " " + line.strip()
    out = {}
    for method, route, query, words in found:
        if (method, route) in out:
            out[method, route][1] += f". With {query}: {words}"
        else:
            out[method, route] = [query, words]
    return [(method, route, query, words) for (method, route), (query, words) in out.items()]


def http_html():
    parts = []
    for method, route, query, words in http_entries():
        parts.append(f'<h3 id="{slug(method + " " + route)}"><span class="method">{method}</span> '
                     f"<code>{esc(route + query)}</code></h3><p>{prose(words)}</p>")
    return "\n".join(parts)


def _names(node):
    """The routes an expression stands for: a string, a tuple of them, or a constant of app.py's or menu.py's."""
    if isinstance(node, ast.Constant):
        return [node.value]
    if isinstance(node, ast.Tuple):
        return [n for e in node.elts for n in _names(e)]
    if isinstance(node, ast.Name):
        return [getattr(app, node.id)]
    if isinstance(node, ast.Attribute) and node.value.id == "menu":
        return [getattr(menu, node.attr)]
    raise ValueError(f"line {node.lineno}: a route this can't read")


def code_routes():
    """{(method, route)} the page's server answers, read from app.py's handler itself: what it
    compares `path` with, and the prefixes it asks for (ending in a slash)."""
    with open(app.__file__, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    out = set()
    for function in ast.walk(tree):
        method = {"do_GET": "GET", "_post": "POST"}.get(getattr(function, "name", None))
        if not method:
            continue
        for node in ast.walk(function):
            if (isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == "path"
                    and isinstance(node.ops[0], (ast.Eq, ast.In))):
                out |= {(method, r) for r in _names(node.comparators[0])}
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "startswith"
                  and isinstance(node.func.value, ast.Name) and node.func.value.id == "path"):
                out |= {(method, r) for r in _names(node.args[0])}
    return out


# ---------------------------------------------------------------- the command line, keys, ports

def command_line_html():
    rows = []
    for a in parser()._actions:
        name = ", ".join(a.option_strings) + (f" {a.metavar or a.dest.upper()}" if a.nargs != 0 else "")
        rows.append((f"<code>{esc(name)}</code>", esc((a.help or "") % {"default": a.default, "prog": "lumensynth"})))
    return table(("Option", "What it does"), rows)


def shortcuts_html():
    parts = []
    for scope in keys.SCOPES:
        rows = [(", ".join(f"<kbd>{esc(keys.display(b))}</kbd>" for b in a["keys"]), esc(a["label"]))
                for a in keys.table() if a["scope"] == scope and a["keys"]]
        parts.append(heading(3, keys.SCOPE_NAMES[scope]) + table(("Keys", "What they do"), rows))
    return "\n".join(parts)


PORT_NAMES = {"http": ("The app's page (HTTP)", "TCP, on this computer only; the next free of 20 if it is taken"),
              "osc": ("OSC in", "UDP"),
              "feedback": ("OSC feedback out", "UDP, to each controller that sent OSC lately"),
              "rtpmidi": ("rtpMIDI", "UDP, and the port after it"),
              "oscquery": ("OSCQuery", "TCP, on every network"),
              "controller": ("Web controller", "TCP, on every network, while it is on")}


def ports_html():
    return table(("Port", "For", "How"),
                 [(str(n), *map(esc, PORT_NAMES[key])) for key, n in settings.DEFAULT_PORTS.items()])


# ---------------------------------------------------------------- modules

def registry():
    return Registry()


def shown_parameters(m):
    """A module's own parameters as the reference lists them."""
    return [p for p in m.parameters if p.id not in EVERY_MODULE]


def _number(x):
    return f"{x:g}" if isinstance(x, (int, float)) and not isinstance(x, bool) else str(x)


def _values(p):
    if p.type == "choice":
        return ", ".join(f"<code>{esc(c)}</code>" for c in p.choices)
    if p.range:
        return esc(f"{_number(p.range[0])} to {_number(p.range[1])}" + (f" {p.unit}" if p.unit else ""))
    return {"toggle": "on or off", "trigger": "a Trigger", "color": "a color, <code>#rrggbb</code>"}.get(p.type, esc(p.type))


def _default(p):
    if p.type == "trigger" or p.default is None or p.default == "":
        return ""
    return ("on" if p.default else "off") if p.type == "toggle" else esc(_number(p.default))


def _ports(ports):
    return ", ".join(f"<strong>{esc(p.name)}</strong> (<code>{esc(p.id)}{'&lt;n&gt;' if p.grows else ''}</code>, "
                     f"{esc(p.kind)})" for p in ports) or "none"


def modules_html():
    reg, parts = registry(), []
    found = [reg.get(i) for i in reg.ids()]
    for category in node_graph.CATEGORIES:
        inside = sorted((m for m in found if node_graph.category(m) == category), key=lambda m: m.name.lower())
        if not inside:
            continue                         # Shaders: none ship with the app
        parts.append(heading(2, category))
        for m in inside:
            parts.append(heading(3, m.name))
            parts.append(f"<p>Module <code>{esc(m.id)}</code>, version {esc(m.version)}. "
                         f"Inputs: {_ports(m.inputs)}. Outputs: {_ports(m.outputs)}.</p>")
            rows = []
            for p in shown_parameters(m):
                name = f"<code>{esc(p.id)}{'&lt;n&gt;' if p.per_port else ''}</code>"
                rows.append((name + (' <span class="tag">field</span>' if p.field else ""), _values(p), _default(p),
                             esc(p.tip)))
            if rows:
                parts.append(table(("Parameter", "Values", "Default", "What it does"), rows))
    return "\n".join(parts)


GENERATED = {"osc": osc_html, "http": http_html, "command_line": command_line_html, "modules": modules_html,
             "shortcuts": shortcuts_html, "ports": ports_html}
