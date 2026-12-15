"""Every Action the keyboard can run, with its Scope and its Key bindings: the one table the page's
key dispatcher, the menus' shortcut labels, Help > Keyboard shortcuts and the Full Screen windows
take their keys from (scoobiekw/MagicLumenSynth#204, docs/adr/0010; terms in GLOSSARY.md, "Keys
and mouse").

    table() -> [{"id", "label", "scope", "keys": [binding, ...], "repeats"}]  (what the page gets)
    keys_of(action) -> [binding, ...]
    display(binding) -> "Ctrl+Shift+S"           (as this platform names it)
    glfw_binding(binding, glfw) -> (key, mods)   (for a GLFW window's key callback)

A binding is text: modifiers, then the key, joined by "+", such as "Mod+Shift+S". The modifiers are
Mod (Ctrl on Windows and Linux, Cmd on a Mac), Ctrl, Alt, Shift and Meta, in that order; a key
matches only with exactly those held. The key is a letter (by the character printed on it, so
Ctrl+Z is Z on AZERTY too), a digit (by the physical key: the top row or the number pad, so Shift+1
is still 1), or a named key by its physical key, as KeyboardEvent.code names it (F11, Space,
Delete, Backspace, Tab, Escape, Enter, ArrowUp...).

So far every Action's keys are the LumenSynth Profile's defaults; the performer's changes come with
the Keys page (#454), other Profiles with #456. The page dispatches the Global scope's Actions and
the Mapping pane's (#453); the Node graph's still handle their own keys until #452 moves them, and
are here for their labels.
"""
import sys
from dataclasses import dataclass

GLOBAL, PERFORMING, NODE_GRAPH, MAPPING = "global", "performing", "node_graph", "mapping"
SCOPES = (GLOBAL, PERFORMING, NODE_GRAPH, MAPPING)
MODIFIERS = ("Mod", "Ctrl", "Alt", "Shift", "Meta")
NAMED = {"F" + str(n) for n in range(1, 13)} | {
    "Space", "Delete", "Backspace", "Tab", "Escape", "Enter", "Insert", "Home", "End", "PageUp", "PageDown",
    "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Minus", "Equal", "Comma", "Period", "Slash",
    "Semicolon", "Quote", "BracketLeft", "BracketRight", "Backslash", "Backquote"}
SHOWN = {"Delete": "Del", "Escape": "Esc", "ArrowUp": "Up", "ArrowDown": "Down", "ArrowLeft": "Left",
         "ArrowRight": "Right", "PageUp": "PgUp", "PageDown": "PgDn"}


@dataclass(frozen=True)
class Action:
    id: str                 # a menu's action where it has one (menu.ACTIONS), so its item shows the key
    label: str              # what Help > Keyboard shortcuts says it does
    scope: str
    keys: tuple             # the LumenSynth Profile's bindings; empty: none (turned off)
    repeats: bool = False   # runs again while the key is held (the arrows' nudges); else once a press


ACTIONS = (
    Action("patch_new", "New patch", GLOBAL, ("Mod+N",)),
    Action("save", "Save", GLOBAL, ("Mod+S",)),
    Action("save_as", "Save as", GLOBAL, ("Mod+Shift+S",)),
    Action("fullscreen", "Fullscreen", GLOBAL, ("F11",)),
    # Ctrl, not Mod, on a Mac too: the way back from a Full Screen over the app's own display, as
    # every message about it says (screens.py, the page's coverOk)
    Action("outputs_toggle", "Full Screen outputs off, and on again (also on a Full Screen window)", GLOBAL,
           ("Ctrl+Shift+D",)),
    Action("blackout", "Blackout: every Output fades to black over File > Settings' beats, and back "
                       "(whatever has the focus; also on a Full Screen window)", GLOBAL, ("Ctrl+Shift+B",)),
    Action("delete_selected", "Delete the selected boxes or wire", NODE_GRAPH, ("Delete", "Backspace")),
    Action("graph_copy", "Copy the node graph's selected boxes (while it has the focus)", NODE_GRAPH, ("Mod+C",)),
    Action("graph_paste", "Paste boxes into the node graph, at the pointer", NODE_GRAPH, ("Mod+V",)),
    Action("graph_paste_inputs", "Paste boxes with the wires into them from outside", NODE_GRAPH, ("Mod+Shift+V",)),
    Action("graph_duplicate", "Duplicate the node graph's selected boxes", NODE_GRAPH, ("Mod+D",)),
    Action("graph_group", "Group the node graph's selected boxes into one box", NODE_GRAPH, ("Mod+G",)),
    Action("graph_ungroup", "Ungroup the selected Group", NODE_GRAPH, ("Mod+Shift+G",)),
    Action("graph_fit", "Fit the node graph (while it has the focus)", NODE_GRAPH, ("F",)),
    Action("graph_undo", "Undo a node graph edit (while it has the focus)", NODE_GRAPH, ("Mod+Z",)),
    Action("graph_redo", "Redo a node graph edit", NODE_GRAPH, ("Mod+Y", "Mod+Shift+Z")),
    # the Mapping pane's, while the focus is inside its stage (its view); in the Camera view only
    # undo and redo, and none while drawing a mask (its Enter, Esc and Backspace are Fixed keys)
    Action("map_undo", "Undo the Mapping pane's Mapping (while its view has the focus)", MAPPING, ("Mod+Z",), True),
    Action("map_redo", "Redo the Mapping pane's Mapping", MAPPING, ("Mod+Y", "Mod+Shift+Z"), True),
    *(Action(f"map_nudge_{way}{size}", f"Nudge the Mapping pane's selected points (or the picked keystone corner) "
                                       f"{way}{says}", MAPPING, (mod + key,), True)
      for size, mod, says in (("", "", ""), ("_more", "Shift+", ", further"), ("_less", "Alt+", ", less far"))
      for way, key in (("left", "ArrowLeft"), ("right", "ArrowRight"), ("up", "ArrowUp"), ("down", "ArrowDown"))),
    Action("map_next_point", "The Mapping pane's next point", MAPPING, ("Tab",), True),
    Action("map_previous_point", "The Mapping pane's point before", MAPPING, ("Shift+Tab",), True),
    Action("map_row", "Select the row of the Mapping pane's mesh point (or corner) last picked", MAPPING, ("R",)),
    Action("map_column", "Select the column of the Mapping pane's mesh point (or corner) last picked", MAPPING, ("C",)),
    Action("map_remove", "Remove the Mapping pane's current surface or mask (Ctrl+Z brings it back)", MAPPING,
           ("Delete", "Backspace")),
    Action("map_edit", "The Mapping pane's Mapping: outlines and handles on its output, on or off (edit)", MAPPING, ("E",)),
    Action("map_test_card", "The Mapping pane's Mapping: its test card, on or off (test_card; over Tap tempo there)",
           MAPPING, ("T",)),
)
BY_ID = {a.id: a for a in ACTIONS}


def check(binding):
    """`binding` if it is one (see the module docstring), else ValueError."""
    if not isinstance(binding, str) or not binding:
        raise ValueError(f"not a key binding: {binding!r}")
    *mods, key = binding.split("+")
    if any(m not in MODIFIERS for m in mods) or mods != sorted(set(mods), key=MODIFIERS.index):
        raise ValueError(f"{binding!r}: the modifiers are {', '.join(MODIFIERS)}, once each, in that order")
    if not (key in NAMED or (len(key) == 1 and (key.isdigit() or "A" <= key <= "Z"))):
        raise ValueError(f"{binding!r}: the key is a capital letter, a digit or a named key such as F11")
    return binding


def keys_of(action):
    return list(BY_ID[action].keys)


def table():
    """What the page's key dispatcher and Help > Keyboard shortcuts get (menu.build's "keys")."""
    return [{"id": a.id, "label": a.label, "scope": a.scope, "keys": list(a.keys), "repeats": a.repeats}
            for a in ACTIONS]


def on_mac():
    return sys.platform == "darwin"


def display(binding, mac=None):
    """A binding as this platform's menus name it: Mod+Shift+S is Ctrl+Shift+S, or Cmd+Shift+S on a
    Mac; Delete is Del."""
    mac = on_mac() if mac is None else mac
    *mods, key = binding.split("+")
    names = {"Mod": "Cmd" if mac else "Ctrl", "Meta": "Cmd" if mac else "Win"}
    return "+".join([names.get(m, m) for m in mods] + [SHOWN.get(key, key)])


def shortcut(action):
    """The menu item's shortcut label: its first key, or None when it has none."""
    a = BY_ID.get(action)
    return display(a.keys[0]) if a and a.keys else None


GLFW_NAMES = {"ArrowUp": "UP", "ArrowDown": "DOWN", "ArrowLeft": "LEFT", "ArrowRight": "RIGHT", "PageUp": "PAGE_UP",
              "PageDown": "PAGE_DOWN", "Quote": "APOSTROPHE", "Backquote": "GRAVE_ACCENT", "BracketLeft": "LEFT_BRACKET",
              "BracketRight": "RIGHT_BRACKET"}


def glfw_binding(binding, glfw, mac=None):
    """(key, mods) as a GLFW key callback gets them. GLFW names a key by its place on a US keyboard,
    so on a Full Screen window a letter goes by where it is, not what is printed on it; a digit is
    the top row's."""
    mac = on_mac() if mac is None else mac
    *mods, key = binding.split("+")
    bits = {"Mod": glfw.MOD_SUPER if mac else glfw.MOD_CONTROL, "Ctrl": glfw.MOD_CONTROL,
            "Alt": glfw.MOD_ALT, "Shift": glfw.MOD_SHIFT, "Meta": glfw.MOD_SUPER}
    code = getattr(glfw, "KEY_" + GLFW_NAMES.get(key, key.upper()))
    out = 0
    for m in mods:
        out |= bits[m]
    return code, out


def glfw_matches(action, glfw, key, mods):
    """Whether a GLFW key press (key, mods) is one of `action`'s bindings. Caps Lock and Num Lock
    don't count."""
    held = mods & (glfw.MOD_CONTROL | glfw.MOD_ALT | glfw.MOD_SHIFT | glfw.MOD_SUPER)
    for binding in keys_of(action):
        try:
            if glfw_binding(binding, glfw) == (key, held):
                return True
        except AttributeError:          # a key GLFW has no name for here
            continue
    return False
