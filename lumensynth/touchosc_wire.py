"""A TouchOSC layout as TouchOSC's editor sends it over the network (MagicLumenSynth#583): the
same tree as a .tosc file's XML (touchosc_export.py), in MessagePack, as the editor's network
server serves it to a TouchOSC that connects to it (touchosc_serve.py).

Read off a capture of the editor serving our own exported layout to an iPad (2026-12-16):

    document   ["lx", 5, <root node>, []]
    node       [id, type, properties, values, messages, children]
    type       BOX 0, BUTTON 1, LABEL 2, FADER 4, XY 5, RADIAL 6, RADIO 9, GROUP 100
    property   [kind, key, value]: kind "b" a bool, "c" a colour [r, g, b, a], "f" a float,
               "i" an int, "r" a rect [x, y, w, h], "s" a string. Every property of its type, by
               key, those the XML leaves out at the editor's defaults (DEFAULTS)
    value      [key, locked, lockedDefaultCurrent, default, default again, defaultPull]: the
               default as text, as the XML's; "touch" after the rest when the XML has none
    messages   [[], [OSC message...], [], []]: only OSC ones here, the second of four lists
    OSC        [enabled, send, receive, feedback, False, connections (10 digits),
               [[trigger var, condition]], [path partial...], [argument partial...]]
    partial    [type, conversion, value, scaleMin, scaleMax]

Numbers go as MessagePack's smallest form, floats as 32 bits: what the editor sends, byte for
byte (tests/test_lumensynth_touchosc_wire.py checks a slice of the capture).

`tree` turns the XML into the node tree; `document` packs it whole and `node` one node, for
the server's "s" and "u" messages; `changed` says which nodes differ between two trees of the
same shape, so a label renamed or a colour changed goes as a "u" of that node alone.

No extra dependencies: MessagePack's few types we use are written and read here (pack, unpack).
"""
import gc
import struct
import xml.etree.ElementTree as ET
from xml.sax.saxutils import quoteattr

from .background import give_way

VERSION = 5                                         # the document's, after "lx"
TYPES = {"BOX": 0, "BUTTON": 1, "LABEL": 2, "TEXT": 3, "FADER": 4, "XY": 5, "RADIAL": 6, "ENCODER": 7,
         "RADAR": 8, "RADIO": 9, "GROUP": 100, "PAGER": 101, "GRID": 102}
CONDITIONS = {"ANY": 0, "RISE": 1}                  # a trigger's (only those the capture showed)
PARTIALS = {"CONSTANT": 0, "VALUE": 1}
CONVERSIONS = {"FLOAT": 2, "STRING": 3}
CONNECTIONS = 10                                    # digits of an OSC message's connections
PIECE = 1 << 16                                     # characters of a layout's XML read at a time

# Each type's properties in the order the editor sends them (by key), with its default for those
# a .tosc may leave out: None where every node of ours sets it (the capture showed no default).
DEFAULTS = {
    "BOX": (("b", "background", None), ("c", "color", None), ("f", "cornerRadius", 1.0), ("r", "frame", None),
            ("b", "grabFocus", True), ("b", "interactive", None), ("b", "locked", False), ("s", "name", None),
            ("i", "orientation", 0), ("b", "outline", False), ("i", "outlineStyle", 1), ("i", "pointerPriority", 0),
            ("s", "script", ""), ("i", "shape", 1), ("s", "tag", ""), ("b", "visible", True)),
    "BUTTON": (("b", "background", True), ("i", "buttonType", None), ("c", "color", None), ("f", "cornerRadius", 1.0),
               ("r", "frame", None), ("b", "grabFocus", True), ("b", "interactive", True), ("b", "locked", False),
               ("s", "name", None), ("i", "orientation", 0), ("b", "outline", True), ("i", "outlineStyle", 1),
               ("i", "pointerPriority", 0), ("b", "press", True), ("b", "release", True), ("s", "script", ""),
               ("i", "shape", 1), ("s", "tag", ""), ("b", "valuePosition", False), ("b", "visible", True)),
    "FADER": (("b", "background", True), ("b", "bar", True), ("i", "barDisplay", 0), ("b", "centered", False),
              ("c", "color", None), ("f", "cornerRadius", 1.0), ("b", "cursor", True), ("i", "cursorDisplay", 0),
              ("r", "frame", None), ("b", "grabFocus", True), ("b", "grid", True), ("c", "gridColor", (0.0, 0.0, 0.0, 0.25)),
              ("i", "gridSteps", 13), ("b", "interactive", True), ("b", "locked", False), ("s", "name", None),
              ("i", "orientation", None), ("b", "outline", True), ("i", "outlineStyle", 1), ("i", "pointerPriority", 0),
              ("i", "response", 0), ("i", "responseFactor", 100), ("s", "script", ""), ("i", "shape", 1),
              ("s", "tag", ""), ("b", "visible", True)),
    "GROUP": (("b", "background", None), ("c", "color", (0.0, 0.0, 0.0, 1.0)), ("f", "cornerRadius", 1.0),
              ("r", "frame", None), ("b", "grabFocus", False), ("b", "interactive", False), ("b", "locked", False),
              ("s", "name", None), ("i", "orientation", 0), ("b", "outline", True), ("i", "outlineStyle", 0),
              ("i", "pointerPriority", 0), ("s", "script", ""), ("i", "shape", 1), ("s", "tag", ""), ("b", "visible", True)),
    "LABEL": (("b", "background", None), ("c", "color", None), ("f", "cornerRadius", 1.0), ("i", "font", 0),
              ("r", "frame", None), ("b", "grabFocus", True), ("b", "interactive", None), ("b", "locked", False),
              ("s", "name", None), ("i", "orientation", 0), ("b", "outline", True), ("i", "outlineStyle", 1),
              ("i", "pointerPriority", 0), ("s", "script", ""), ("i", "shape", 1), ("s", "tag", ""),
              ("i", "textAlignH", 2), ("i", "textAlignV", 2), ("b", "textClip", True),
              ("c", "textColor", (1.0, 1.0, 1.0, 1.0)), ("i", "textLength", 0), ("i", "textSize", None),
              ("b", "visible", True)),
    "RADIAL": (("b", "background", None), ("b", "centered", False), ("c", "color", None), ("f", "cornerRadius", 1.0),
               ("r", "frame", None), ("b", "grabFocus", True), ("b", "grid", None), ("c", "gridColor", (0.0, 0.0, 0.0, 0.25)),
               ("i", "gridSteps", 20), ("b", "interactive", None), ("b", "inverted", False), ("b", "locked", False),
               ("s", "name", None), ("i", "orientation", 0), ("b", "outline", True), ("i", "outlineStyle", 0),
               ("i", "pointerPriority", 0), ("i", "response", 0), ("i", "responseFactor", 100), ("s", "script", ""),
               ("i", "shape", 2), ("s", "tag", ""), ("b", "visible", True)),
    "RADIO": (("b", "background", True), ("c", "color", None), ("f", "cornerRadius", 1.0), ("r", "frame", None),
              ("b", "grabFocus", True), ("b", "interactive", True), ("b", "locked", False), ("s", "name", None),
              ("i", "orientation", None), ("b", "outline", True), ("i", "outlineStyle", 1), ("i", "pointerPriority", 0),
              ("i", "radioType", 0), ("s", "script", None), ("i", "shape", 1), ("i", "steps", None), ("s", "tag", None),
              ("b", "visible", True)),
    "XY": (("b", "background", True), ("c", "color", None), ("f", "cornerRadius", 1.0), ("b", "cursor", True),
           ("i", "cursorDisplay", 0), ("r", "frame", None), ("b", "grabFocus", True), ("c", "gridColor", (0.0, 0.0, 0.0, 0.25)),
           ("i", "gridStepsX", 10), ("i", "gridStepsY", 10), ("b", "gridX", True), ("b", "gridY", True),
           ("b", "interactive", True), ("b", "lines", True), ("i", "linesDisplay", 0), ("b", "lockX", False),
           ("b", "lockY", False), ("b", "locked", False), ("s", "name", None), ("i", "orientation", 0),
           ("b", "outline", True), ("i", "outlineStyle", 1), ("i", "pointerPriority", 0), ("i", "response", 0),
           ("i", "responseFactor", 100), ("s", "script", ""), ("i", "shape", 1), ("s", "tag", ""), ("b", "visible", True)),
}
TOUCH = ["touch", False, False, "false", "false", 0]     # the value every control has


class Float(float):
    """A float as 32 bits hold it, as the editor sends every float: so a tree equals the one
    unpacked from what it sends."""

    def __new__(cls, value):
        return super().__new__(cls, struct.unpack(">f", struct.pack(">f", value))[0])


# ------------------------------------------------------------ MessagePack
def pack(obj):
    """MessagePack of `obj` (None, bool, int, Float/float, str, bytes, list/tuple), each in its
    smallest form; a Float (and any float) in 32 bits."""
    out = bytearray()
    _pack(obj, out)
    return bytes(out)


def _pack(o, out):
    if o is None:
        out.append(0xC0)
    elif o is True:
        out.append(0xC3)
    elif o is False:
        out.append(0xC2)
    elif isinstance(o, int):
        if 0 <= o < 0x80:
            out.append(o)
        elif -32 <= o < 0:
            out.append(o & 0xFF)
        elif o >= 0:
            for code, fmt, top in ((0xCC, ">B", 0xFF), (0xCD, ">H", 0xFFFF), (0xCE, ">I", 0xFFFFFFFF),
                                   (0xCF, ">Q", 0xFFFFFFFFFFFFFFFF)):
                if o <= top:
                    out.append(code)
                    out += struct.pack(fmt, o)
                    return
            raise ValueError(f"{o} is too big for MessagePack")
        else:
            for code, fmt, low in ((0xD0, ">b", -0x80), (0xD1, ">h", -0x8000), (0xD2, ">i", -0x80000000),
                                   (0xD3, ">q", -0x8000000000000000)):
                if o >= low:
                    out.append(code)
                    out += struct.pack(fmt, o)
                    return
            raise ValueError(f"{o} is too small for MessagePack")
    elif isinstance(o, float):
        out.append(0xCA)
        out += struct.pack(">f", o)
    elif isinstance(o, str):
        raw = o.encode("utf-8")
        n = len(raw)
        if n < 32:
            out.append(0xA0 | n)
        elif n <= 0xFF:
            out += bytes((0xD9, n))
        elif n <= 0xFFFF:
            out.append(0xDA)
            out += struct.pack(">H", n)
        else:
            out.append(0xDB)
            out += struct.pack(">I", n)
        out += raw
    elif isinstance(o, (bytes, bytearray)):
        n = len(o)
        if n <= 0xFF:
            out += bytes((0xC4, n))
        elif n <= 0xFFFF:
            out.append(0xC5)
            out += struct.pack(">H", n)
        else:
            out.append(0xC6)
            out += struct.pack(">I", n)
        out += o
    elif isinstance(o, (list, tuple)):
        n = len(o)
        if n < 16:
            out.append(0x90 | n)
        elif n <= 0xFFFF:
            out.append(0xDC)
            out += struct.pack(">H", n)
        else:
            out.append(0xDD)
            out += struct.pack(">I", n)
        for item in o:
            _pack(item, out)
    else:
        raise TypeError(f"can't pack {type(o).__name__} as MessagePack")


def unpack(data):
    """The object MessagePack `data` holds (maps as dicts, floats as float, strings as str).
    Raises ValueError for data that isn't one whole MessagePack object."""
    try:
        obj, at = _unpack(memoryview(data), 0)
    except (IndexError, struct.error, UnicodeDecodeError) as e:
        raise ValueError(f"not MessagePack: {e}") from None
    if at != len(data):
        raise ValueError(f"{len(data) - at} bytes after the MessagePack object")
    return obj


_FIXED = {0xC0: None, 0xC2: False, 0xC3: True}
_INTS = {0xCC: ">B", 0xCD: ">H", 0xCE: ">I", 0xCF: ">Q", 0xD0: ">b", 0xD1: ">h", 0xD2: ">i", 0xD3: ">q",
         0xCA: ">f", 0xCB: ">d"}


def _unpack(b, i):
    t = b[i]
    i += 1
    if t < 0x80:
        return t, i
    if t >= 0xE0:
        return t - 0x100, i
    if 0x80 <= t <= 0x8F:
        return _map(b, i, t & 0x0F)
    if 0x90 <= t <= 0x9F:
        return _array(b, i, t & 0x0F)
    if 0xA0 <= t <= 0xBF:
        n = t & 0x1F
        return bytes(b[i:i + n]).decode("utf-8"), i + n
    if t in _FIXED:
        return _FIXED[t], i
    if t in _INTS:
        fmt = _INTS[t]
        n = struct.calcsize(fmt)
        return struct.unpack(fmt, b[i:i + n])[0], i + n
    if t in (0xD9, 0xDA, 0xDB, 0xC4, 0xC5, 0xC6):
        w = {0xD9: 1, 0xDA: 2, 0xDB: 4, 0xC4: 1, 0xC5: 2, 0xC6: 4}[t]
        n = int.from_bytes(b[i:i + w], "big")
        raw = bytes(b[i + w:i + w + n])
        if len(raw) != n:
            raise IndexError("cut short")
        return (raw if t in (0xC4, 0xC5, 0xC6) else raw.decode("utf-8")), i + w + n
    if t in (0xDC, 0xDD):
        w = 2 if t == 0xDC else 4
        return _array(b, i + w, int.from_bytes(b[i:i + w], "big"))
    if t in (0xDE, 0xDF):
        w = 2 if t == 0xDE else 4
        return _map(b, i + w, int.from_bytes(b[i:i + w], "big"))
    raise ValueError(f"MessagePack type {t:#04x} isn't read here")


def _array(b, i, n):
    out = []
    for _ in range(n):
        v, i = _unpack(b, i)
        out.append(v)
    return out, i


def _map(b, i, n):
    out = {}
    for _ in range(n):
        k, i = _unpack(b, i)
        v, i = _unpack(b, i)
        out[k] = v
    return out, i


# ------------------------------------------------------------ the tree
def _text(el, tag, default=""):
    found = el.find(tag)
    return default if found is None or found.text is None else found.text


def _flag(el, tag):
    return _text(el, tag, "0").strip() == "1"


def _number(text):
    return float(text)


def _prop_value(kind, v):
    """A property's value from its XML <value> element."""
    if kind == "s":
        return v.text or ""
    if kind == "b":
        return (v.text or "0").strip() == "1"
    if kind == "i":
        return int(float(v.text))
    if kind == "f":
        return Float(_number(v.text))
    if kind == "r":
        return [Float(_number(_text(v, k, "0"))) for k in "xywh"]
    if kind == "c":
        return [Float(_number(_text(v, k, "1" if k == "a" else "0"))) for k in "rgba"]
    raise ValueError(f"a property of kind {kind!r} isn't known here")


def _properties(el, type_):
    """Every property of the node's type, by key: the XML's, the rest at their defaults."""
    given = {}
    for p in el.findall("./properties/property"):
        kind, key = p.get("type"), _text(p, "key")
        given[key] = [kind, key, _prop_value(kind, p.find("value"))]
    known = DEFAULTS.get(type_)
    if known is None:
        raise ValueError(f"no defaults known for a {type_}")
    out = []
    for kind, key, default in known:
        if key in given:
            out.append(given.pop(key))
        elif default is None:
            raise ValueError(f"a {type_} without {key!r}, whose default isn't known")
        else:
            out.append([kind, key, _prop_value_default(kind, default)])
    return sorted(out + list(given.values()), key=lambda p: p[1])


def _prop_value_default(kind, default):
    if kind in ("c", "r"):
        return [Float(x) for x in default]
    if kind == "f":
        return Float(default)
    return default


def _values(el):
    out = []
    for v in el.findall("./values/value"):
        default = _text(v, "default")
        out.append([_text(v, "key"), _flag(v, "locked"), _flag(v, "lockedDefaultCurrent"), default, default,
                    int(_text(v, "defaultPull", "0") or 0)])
    if not any(v[0] == "touch" for v in out):
        out.append(list(TOUCH))
    return out


def _partials(el):
    out = []
    for p in el.findall("./partial"):
        type_, conversion = _text(p, "type"), _text(p, "conversion")
        if type_ not in PARTIALS or conversion not in CONVERSIONS:
            raise ValueError(f"a partial {type_}/{conversion} isn't known here")
        out.append([PARTIALS[type_], CONVERSIONS[conversion], _text(p, "value"),
                    Float(_number(_text(p, "scaleMin", "0"))), Float(_number(_text(p, "scaleMax", "1")))])
    return out


def _osc(m):
    triggers = []
    for t in m.findall("./triggers/trigger"):
        condition = _text(t, "condition")
        if condition not in CONDITIONS:
            raise ValueError(f"a trigger condition {condition!r} isn't known here")
        triggers.append([_text(t, "var"), CONDITIONS[condition]])
    return [_flag(m, "enabled"), _flag(m, "send"), _flag(m, "receive"), _flag(m, "feedback"), False,
            _text(m, "connections", "00001").zfill(CONNECTIONS), triggers,
            _partials(m.find("path")) if m.find("path") is not None else [],
            _partials(m.find("arguments")) if m.find("arguments") is not None else []]


def _messages(el):
    holder = el.find("messages")
    if holder is None:
        return [[], [], [], []]
    others = [m.tag for m in holder if m.tag != "osc"]
    if others:
        raise ValueError(f"{others[0]} messages aren't served yet")
    return [[], [_osc(m) for m in holder.findall("osc")], [], []]


def _node(el):
    type_ = el.get("type")
    if type_ not in TYPES:
        raise ValueError(f"a {type_!r} node isn't known here")
    give_way()
    return [el.get("ID"), TYPES[type_], _properties(el, type_), _values(el), _messages(el),
            [_node(c) for c in el.findall("./children/node")]]


def _parsed(xml):
    """ET.fromstring(xml), read a piece at a time: a big patch's, whole, is 0.1 s in one call, which
    lets no other thread run, the frames' included (#894)."""
    parser = ET.XMLParser()
    for at in range(0, len(xml), PIECE):
        give_way()
        parser.feed(xml[at:at + PIECE])
    return parser.close()


def tree(xml):
    """The root node of a .tosc's XML (text or bytes), as the editor sends it. Raises
    ValueError for XML it can't serve (a node type, kind or message not known here)."""
    # garbage collection waits: a big patch's objects, none of them garbage, set off full
    # collections, each of which stops every thread for 40 to 80 ms (#894)
    collecting = gc.isenabled()
    gc.disable()
    try:
        root = _parsed(xml)
        top = root.find("node")
        if root.tag != "lexml" or top is None:
            raise ValueError("not a TouchOSC layout: no <lexml> with a node")
        return _node(top)
    except ET.ParseError as e:
        raise ValueError(f"not a TouchOSC layout: {e}") from None
    finally:
        if collecting:
            gc.enable()


def copied(n):
    """Node `n` (`tree`'s) and its children as nodes of their own, with their own values, for a copy to
    be changed: a property or a message is shared, so it is replaced there, never changed in place."""
    give_way()
    return [n[0], n[1], n[2][:], [v[:] for v in n[3]], n[4][:], [copied(c) for c in n[5]]]


def node_of(xml):
    """One node's tree, its children with it, from its own XML (touchosc_export.node's): a control
    made for a layout after it was generated (layout_tree.arrange). Raises ValueError as `tree`."""
    return _node(ET.fromstring(xml))


# ------------------------------------------------------------ the tree, as a .tosc's XML again
_NAMES = {v: k for k, v in TYPES.items()}
_CONDITION_NAMES = {v: k for k, v in CONDITIONS.items()}
_PARTIAL_NAMES = {v: k for k, v in PARTIALS.items()}
_CONVERSION_NAMES = {v: k for k, v in CONVERSIONS.items()}
_FEWEST_CONNECTIONS = 5                             # digits of an OSC message's connections as the export writes them


def _cdata(s):
    return "<![CDATA[" + str(s).replace("]]>", "]]]]><![CDATA[>") + "]]>"


def _written(v):
    """A number as XML text: whole where it is, else the shortest that reads back as the same 32 bits."""
    v = float(v)
    if v.is_integer():
        return str(int(v))
    for digits in range(1, 10):
        text = f"{v:.{digits}g}"
        if Float(float(text)) == Float(v):
            break
    return text if "e" not in text else f"{float(text):.12f}".rstrip("0")


def _property_xml(kind, key, v):
    if kind == "s":
        body = _cdata(v)
    elif kind == "b":
        body = str(int(bool(v)))
    elif kind == "i":
        body = str(int(v))
    elif kind == "f":
        body = _written(v)
    elif kind in ("r", "c"):
        body = "".join(f"<{k}>{_written(n)}</{k}>" for k, n in zip("xywh" if kind == "r" else "rgba", v))
    else:
        raise ValueError(f"a property of kind {kind!r} isn't known here")
    return f"<property type='{kind}'><key>{_cdata(key)}</key><value>{body}</value></property>"


def _partials_xml(partials):
    out = []
    for type_, conversion, v, low, high in partials:
        if type_ not in _PARTIAL_NAMES or conversion not in _CONVERSION_NAMES:
            raise ValueError(f"a partial {type_}/{conversion} isn't known here")
        out.append(f"<partial><type>{_PARTIAL_NAMES[type_]}</type><conversion>{_CONVERSION_NAMES[conversion]}</conversion>"
                   f"<value>{_cdata(v)}</value><scaleMin>{_written(low)}</scaleMin><scaleMax>{_written(high)}</scaleMax></partial>")
    return "".join(out)


def _osc_xml(m):
    enabled, send, receive, feedback, _, connections, triggers, path, arguments = m
    for _, condition in triggers:
        if condition not in _CONDITION_NAMES:
            raise ValueError(f"a trigger condition {condition!r} isn't known here")
    fired = "".join(f"<trigger><var>{_cdata(var)}</var><condition>{_CONDITION_NAMES[condition]}</condition></trigger>"
                    for var, condition in triggers)
    return (f"<osc><enabled>{int(enabled)}</enabled><send>{int(send)}</send><receive>{int(receive)}</receive>"
            f"<feedback>{int(feedback)}</feedback><connections>{connections.lstrip('0').zfill(_FEWEST_CONNECTIONS)}</connections>"
            f"<triggers>{fired}</triggers><path>{_partials_xml(path)}</path><arguments>{_partials_xml(arguments)}</arguments></osc>")


def _node_xml(n):
    ident, number, properties, values, messages, children = n
    type_ = _NAMES.get(number)
    if type_ is None:
        raise ValueError(f"a node of type {number!r} isn't known here")
    if any(messages[k] for k in (0, 2, 3)):
        raise ValueError("only OSC messages are written")
    usual = {key: _prop_value_default(kind, default) for kind, key, default in DEFAULTS.get(type_, ()) if default is not None}
    props = "".join(_property_xml(kind, key, v) for kind, key, v in properties if key not in usual or usual[key] != v)
    vals = "".join(f"<value><key>{_cdata(key)}</key><locked>{int(locked)}</locked><lockedDefaultCurrent>{int(current)}"
                   f"</lockedDefaultCurrent><default>{_cdata(default)}</default><defaultPull>{int(pull)}</defaultPull></value>"
                   for key, locked, current, default, _, pull in (v for v in values if list(v) != TOUCH))
    kids = f"<children>{''.join(_node_xml(c) for c in children)}</children>" if children else ""
    return (f"<node ID={quoteattr(str(ident))} type='{type_}'><properties>{props}</properties><values>{vals}</values>"
            f"<messages>{''.join(_osc_xml(m) for m in messages[1])}</messages>{kids}</node>")


def xml(root):
    """Tree `root` (`tree`'s, or one changed since) as a .tosc file's XML (text), written as
    touchosc_export writes one: `tree` reads it back as the same tree. What `tree` filled in is
    left out again (a property at the editor's default, the "touch" value every control has).
    Raises ValueError for a node type, message or condition not known here."""
    return "<?xml version='1.0' encoding='UTF-8'?><lexml version='3'>" + _node_xml(root) + "</lexml>"


def document(root):
    """The editor's whole-layout message after its "s": MessagePack of ["lx", 5, root, []]."""
    return pack(["lx", VERSION, root, []])


def node(n):
    """The editor's one-node message after its "u": MessagePack of the node, children and all."""
    return pack(n)


# ------------------------------------------------------------ what changed
def _shape(n):
    return (n[0], n[1], tuple(_shape(c) for c in n[5]))


def changed(old, new):
    """The nodes of `new` that differ from `old`'s of the same id, with nothing else changed (the
    same nodes, in the same places): a list (empty when nothing changed). None when the trees
    differ in shape (a node came, went or moved): the whole layout must go again."""
    if _shape(old) != _shape(new):
        return None
    out = []

    def walk(a, b):
        if a[2:5] != b[2:5]:
            out.append(b)
        for x, y in zip(a[5], b[5]):
            walk(x, y)
    walk(old, new)
    return out


def moved(old, new):
    """[(node id, x, y)] when `new` is `old` with nothing but nodes standing elsewhere, none of them
    one whose script reads where it stands; else None."""
    out = []

    def walk(a, b):
        if a[0] != b[0] or a[1] != b[1] or len(a[5]) != len(b[5]) or a[3] != b[3] or a[4] != b[4]:
            return False
        if a[2] != b[2]:
            if len(a[2]) != len(b[2]):
                return False
            for p, q in zip(a[2], b[2]):
                if p != q and (p[1] != "frame" or q[1] != "frame" or list(p[2][2:]) != list(q[2][2:])):
                    return False
            if ".frame" in ((_prop(b, "script") or ("", "", ""))[2] or ""):
                return False
            out.append((b[0], *_prop(b, "frame")[2][:2]))
        return all(walk(x, y) for x, y in zip(a[5], b[5]))
    return out if walk(old, new) else None


GROUP = 100             # a node's type: a group


def regrouped(old, new):
    """The ids of the innermost groups of `new` that hold all that differs from `old`, such as the
    one tab a widget was added to; None when that takes the whole layout."""
    if old[:5] != new[:5] or [c[0] for c in old[5]] != [c[0] for c in new[5]]:
        return None
    out = []
    for a, b in zip(old[5], new[5]):
        if a != b:
            if b[1] != GROUP:
                return None
            inner = regrouped(a, b)
            out += [b[0]] if inner is None else inner
    return out


# ------------------------------------------------------------ a label's text
# TouchOSC keeps a control's values by its id, over a "u" of it, a whole layout and a connection
# made again (checked with TouchOSC for Windows, 2026-12-18, #659): a label's "text" sent in a
# layout shows only on a label new to it. A script's init() runs whenever a "u" or a whole layout
# brings it, so a label whose text changed gets one that sets it (retext).
def _prop(n, key):
    return next((p for p in n[2] if p[1] == key), None)


def texts(root, scripted=False):
    """{id: text} of the tree's labels without a script of their own: those whose text only the
    layout sets. `scripted`: of those with one too."""
    out = {}

    def walk(n):
        if n[1] == TYPES["LABEL"]:
            script, text = _prop(n, "script"), next((v for v in n[3] if v[0] == "text"), None)
            if text is not None and (scripted or script is None or script[2] == ""):
                out[n[0]] = text[3]
        for c in n[5]:
            walk(c)
    walk(root)
    return out


def text_script(text):
    """A label's script that shows `text` as it starts."""
    eq = "="
    while f"]{eq}]" in text + "]":                  # the text, then its closing bracket
        eq += "="
    return f"function init()\n  self.values.text = [{eq}[{text}]{eq}]\nend\n"


def retext(root, ids):
    """`root` with each label of `ids` (texts(root)'s) given text_script of its text, in place."""
    def walk(n):
        if n[0] in ids:
            text = next(v for v in n[3] if v[0] == "text")[3]
            n[2][:] = [[kind, k, text_script(text)] if k == "script" else [kind, k, v] for kind, k, v in n[2]]
        for c in n[5]:
            walk(c)
    walk(root)
    return root
