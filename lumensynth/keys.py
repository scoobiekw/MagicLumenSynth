"""Every Action the keyboard can run, with its Scope and its Key bindings: the one table the page's
key dispatcher, the menus' shortcut labels, Help > Keyboard shortcuts and the Full Screen windows
take their keys from (scoobiekw/MagicLumenSynth#204, docs/adr/0010; terms in GLOSSARY.md, "Keys
and mouse").

    table() -> [{"id", "label", "scope", "keys": [binding, ...], "repeats", "family", "changed"}]
                                                 (what the page's dispatcher gets: the keys in use)
    keys_of(action) -> [binding, ...]            (in use: the Profile's, or the performer's change)
    edited(changes, op, ...) -> changes          (File > Settings > Keys' edits; Taken, ValueError)
    page() -> the Keys page's rows               (GET /api/keys)
    display(binding) -> "Ctrl+Shift+S"           (as this platform names it)
    glfw_binding(binding, glfw) -> (key, mods)   (for a GLFW window's key callback)

A binding is text: modifiers, then the key, joined by "+", such as "Mod+Shift+S". The modifiers are
Mod (Ctrl on Windows and Linux, Cmd on a Mac), Ctrl, Alt, Shift and Meta, in that order; a key
matches only with exactly those held. The key is a letter (by the character printed on it, so
Ctrl+Z is Z on AZERTY too), a digit (by the physical key: the top row or the number pad, so Shift+1
is still 1), or a named key by its physical key, as KeyboardEvent.code names it (F11, Space,
Delete, Backspace, Tab, Escape, Enter, ArrowUp...). A family (Preview input n, Program input n) is
bound by its modifiers alone, its key written 1-9: "Shift+1-9" is Shift with any digit 1 to 9, and
the digit is the n its handler gets.

An Action's keys are its Profile's defaults with the performer's changes from File > Settings > Keys
(#454) on top: `current`, a Bindings, which the app sets from settings.read_keys at start and after
every edit, so the menus, every window's page
(the menu brings it) and the Full Screen windows' keys (glfw_matches) follow at once. A change is
an Action's whole list of keys ([] turns it off); settings keep only the changes (docs/adr/0010).
The page dispatches every Scope's Actions: Global, Performing, Node graph, Mapping and Canvas.

Profiles (#456, PROFILES) are read-only bases, chosen at the top of the Keys page: LumenSynth (the
default) and Drag to pan. Each is data, its differences from LumenSynth's keys and Mouse
navigation, so another is a table entry. Switching Profile keeps the performer's changes on top
(one that is the new Profile's own default is no longer a change); Reset brings back the chosen
Profile's. Where a change and another Action's default share a key in one Scope (a Profile switch,
a release's new default), the change wins and the other Action has no key there until the
performer fixes it: an inherited conflict, red on both rows of the Keys page, with a badge there
and on the Cheat sheet (page(), table()'s "lost").

FIXED and mouse_help() are what Help > Keyboard shortcuts lists beside the Actions: the Fixed keys,
which are not Key bindings, and the node graph's Mouse navigation (#455), four choices each from a
short list (MOUSE_CHOICES), kept as Key bindings are: the Profile's, with the performer's changes
on top (Bindings.mouse).
"""
import json
import sys
import threading
from dataclasses import dataclass

GLOBAL, PERFORMING, NODE_GRAPH, MAPPING = "global", "performing", "node_graph", "mapping"
SCOPES = (GLOBAL, PERFORMING, NODE_GRAPH, MAPPING)
SCOPE_NAMES = {GLOBAL: "Global", PERFORMING: "Performing", NODE_GRAPH: "Node graph", MAPPING: "Outputs"}
PANES = (NODE_GRAPH, MAPPING)                       # a pane's keys win over Global and Performing ones while it has the focus
# the Scopes whose keys can't share one: Global and Performing both act page-wide (Global first), so
# a key both had would never reach the Performing one; a pane's own keys shadow those (a note, not this)
RIVALS = {GLOBAL: (GLOBAL, PERFORMING), PERFORMING: (GLOBAL, PERFORMING), NODE_GRAPH: (NODE_GRAPH,), MAPPING: (MAPPING,)}
PROFILE = "LumenSynth"                      # the default Profile (PROFILES)
MODIFIERS = ("Mod", "Ctrl", "Alt", "Shift", "Meta")
NAMED = {"F" + str(n) for n in range(1, 13)} | {
    "Space", "Delete", "Backspace", "Tab", "Escape", "Enter", "Insert", "Home", "End", "PageUp", "PageDown",
    "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Minus", "Equal", "Comma", "Period", "Slash",
    "Semicolon", "Quote", "BracketLeft", "BracketRight", "Backslash", "Backquote"}
FAMILY_KEY = "1-9"
# what a family (Preview input n) may be bound with: its modifiers, the digit after them
FAMILY_MODIFIERS = ("", "Shift", "Alt", "Mod", "Alt+Shift", "Mod+Shift", "Mod+Alt")
SHOWN = {FAMILY_KEY: "1 – 9", "Delete": "Del", "Escape": "Esc", "ArrowUp": "Up", "ArrowDown": "Down", "ArrowLeft": "Left",
         "ArrowRight": "Right", "PageUp": "PgUp", "PageDown": "PgDn", "Equal": "=", "Minus": "-"}


@dataclass(frozen=True)
class Action:
    id: str                 # a menu's action where it has one (menu.ACTIONS), so its item shows the key
    label: str              # what Help > Keyboard shortcuts says it does
    scope: str
    keys: tuple             # the LumenSynth Profile's bindings; empty: none (turned off)
    repeats: bool = False   # runs again while the key is held (the arrows' nudges); else once a press
    family: bool = False    # bound by modifiers alone, any digit 1-9 after them (Preview input n)


ACTIONS = (
    Action("patch_new", "New patch", GLOBAL, ("Mod+N",)),
    Action("save", "Save", GLOBAL, ("Mod+S",)),
    Action("save_as", "Save as", GLOBAL, ("Mod+Shift+S",)),
    Action("fullscreen", "Fullscreen", GLOBAL, ("F11",)),
    # Ctrl, not Mod, on a Mac too: the way back from a Full Screen over the app's own display, as
    # every message about it says (screens.py, the page's coverOk)
    Action("outputs_toggle", "Every projector off, and on again (also on a projector or Full Screen window)", GLOBAL,
           ("Ctrl+Shift+D",)),
    Action("blackout", "Blackout: every Output fades to black over File > Settings' beats, and back "
                       "(whatever has the focus; also on a projector or Full Screen window)", GLOBAL, ("Ctrl+Shift+B",)),
    # Performing (#399): the Bus router they act on is the node graph's selected one, else the last
    # one used, else the patch's only one (page.html performRouter)
    Action("take", "Take on the selected Bus router (or the last one used)", PERFORMING, ("Space",)),
    Action("preview_input", "Put that input on the Bus router's Preview", PERFORMING, ("1-9",), family=True),
    Action("program_input", "Cut that input to the Bus router's Program", PERFORMING, ("Shift+1-9",), family=True),
    Action("tap_tempo", "Tap tempo (not while the Outputs window has the focus)", PERFORMING, ("T",)),
    # Node graph: while the focus is inside its pane
    Action("graph_open", "Open the selected Group; else the add menu at the pointer: typing searches it, "
                         "Enter adds the best match", NODE_GRAPH, ("Tab",)),
    Action("graph_leave", "Go back out of the Group open in the node graph", NODE_GRAPH, ("Escape",)),
    Action("graph_fit", "Fit the node graph to every box", NODE_GRAPH, ("F",)),
    Action("graph_find", "Find a box in the node graph by its name, inside Groups too", NODE_GRAPH, ("Mod+F",)),
    Action("graph_undo", "Undo a node graph edit", NODE_GRAPH, ("Mod+Z",), repeats=True),
    Action("graph_redo", "Redo a node graph edit", NODE_GRAPH, ("Mod+Y", "Mod+Shift+Z"), repeats=True),
    Action("graph_copy", "Copy the node graph's selected boxes", NODE_GRAPH, ("Mod+C",)),
    Action("graph_paste", "Paste boxes into the node graph, at the pointer", NODE_GRAPH, ("Mod+V",)),
    Action("graph_paste_inputs", "Paste boxes with the wires into them from outside", NODE_GRAPH, ("Mod+Shift+V",)),
    Action("graph_duplicate", "Duplicate the node graph's selected boxes", NODE_GRAPH, ("Mod+D",), repeats=True),
    Action("graph_select_all", "Select every box in the node graph", NODE_GRAPH, ("Mod+A",)),
    Action("graph_group", "Group the node graph's selected boxes into one box", NODE_GRAPH, ("Mod+G",)),
    Action("graph_ungroup", "Ungroup the selected Group", NODE_GRAPH, ("Mod+Shift+G",)),
    Action("delete_selected", "Delete the selected boxes or wire", NODE_GRAPH, ("Delete", "Backspace"), repeats=True),
    Action("graph_bypass", "Bypass the node graph's selected boxes, or bring them back", NODE_GRAPH, ("B",)),
    # the Outputs window's, while the focus is inside its stage (its view), and Duplicate, Undo and Redo
    # anywhere in it; in the Camera view none of the stage's but Undo and Redo, and none while
    # drawing a mask (its Enter, Esc and Backspace are Fixed keys). In All outputs (#974) those that work on
    # a surface's points or a mask do nothing
    Action("map_undo", "Undo in the Outputs window: the last change to the open Viewport Out, or in All outputs to the one "
                       "changed last (while the window has the focus)", MAPPING, ("Mod+Z",), True),
    Action("map_redo", "Redo in the Outputs window", MAPPING, ("Mod+Y", "Mod+Shift+Z"), True),
    *(Action(f"map_nudge_{way}{size}", f"Nudge the Outputs window's selected points (or the picked keystone corner), or "
                                       f"in All outputs the picked viewport, {way}{says}", MAPPING, (mod + key,), True)
      for size, mod, says in (("", "", ""), ("_more", "Shift+", ", further"), ("_less", "Alt+", ", less far"))
      for way, key in (("left", "ArrowLeft"), ("right", "ArrowRight"), ("up", "ArrowUp"), ("down", "ArrowDown"))),
    Action("map_next_point", "The Outputs window's next point", MAPPING, ("Tab",), True),
    Action("map_previous_point", "The Outputs window's point before", MAPPING, ("Shift+Tab",), True),
    *(Action(f"map_beside_{way.lower()}", f"Pick the Outputs window's point beside the one picked: {says}", MAPPING,
             (f"Mod+Arrow{way}",), True)
      for way, says in (("Left", "to its left"), ("Right", "to its right"), ("Up", "above it"), ("Down", "below it"))),
    Action("map_row", "Select the row of the Outputs window's mesh point (or corner) last picked", MAPPING, ("R",)),
    Action("map_column", "Select the column of the Outputs window's mesh point (or corner) last picked", MAPPING, ("C",)),
    Action("map_remove", "Remove the Outputs window's current surface or mask, or the mesh row or column picked whole "
                         "(Ctrl+Z brings it back)", MAPPING,
           ("Delete", "Backspace")),
    Action("map_duplicate", "Duplicate the Outputs window's current surface", MAPPING, ("Mod+D",)),
    Action("map_edit", "The Outputs window's Viewport Out: outlines and handles on its output, on or off (edit)", MAPPING, ("E",)),
    Action("map_test_card", "The Outputs window's Viewport Out: its test card, on or off (test_card; over Tap tempo there)",
           MAPPING, ("T",)),
    # its view's (#955), in every view and while drawing a mask too
    Action("map_fit", "Fit the Outputs window's view to the picture and every handle", MAPPING, ("F", "Mod+0")),
    Action("map_zoom_in", "Zoom the Outputs window's view in", MAPPING, ("Mod+Equal", "Mod+Shift+Equal"), True),
    Action("map_zoom_out", "Zoom the Outputs window's view out", MAPPING, ("Mod+Minus",), True),
)
BY_ID = {a.id: a for a in ACTIONS}


def check(binding, family=False):
    """`binding` if it is one (see the module docstring; a family's when `family`), else ValueError."""
    if not isinstance(binding, str) or not binding:
        raise ValueError(f"not a key binding: {binding!r}")
    *mods, key = binding.split("+")
    if any(m not in MODIFIERS for m in mods) or mods != sorted(set(mods), key=MODIFIERS.index):
        raise ValueError(f"{binding!r}: the modifiers are {', '.join(MODIFIERS)}, once each, in that order")
    if family or key == FAMILY_KEY:
        if not (family and key == FAMILY_KEY):
            raise ValueError(f"{binding!r}: only a family (Preview input n) is bound as modifiers+{FAMILY_KEY}")
        return binding
    if not (key in NAMED or (len(key) == 1 and (key.isdigit() or "A" <= key <= "Z"))):
        raise ValueError(f"{binding!r}: the key is a capital letter, a digit or a named key such as F11")
    return binding


# Not Key bindings, so not the table's: they can't be changed (GLOSSARY.md, "Fixed key")
FIXED = [("Alt, F10", "Open the menu bar (arrows move, Enter chooses, Esc closes)"),
         ("Esc", "Cancel a MIDI Learn (and still does what it does where the focus is)"),
         ("Enter / Esc", "OK / Cancel in a dialog; keep / drop a rename"),
         ("Enter, Esc, Backspace", "Drawing a mask in the Outputs window: finish it, drop it, take back its last point"),
         ("Up, Down, Enter, Ctrl+A", "In the Shader manager's list: the shader before or after, add the chosen one "
                                     "if it is marked, mark every one"),
         ("Esc", "In the Outputs window: from one output back to All outputs, then out of Fill window"),
         ("Esc", "Leave Fullscreen, every window of the app's together, when nothing else here wants it"),
         ("Esc", "Close an output's window on its screen")]
# Mouse navigation (#455; GLOSSARY.md): four choices for how the node graph answers the mouse, each
# from a short list, its LumenSynth Profile's option first. The Outputs window's stage pans, zooms and
# box selects by them too, and its Shift-click follows the Selection modifiers. "{mod}" in a label is
# Ctrl, or Cmd on a Mac.
@dataclass(frozen=True)
class MouseChoice:
    id: str
    label: str
    options: tuple          # ((value, label), ...): the Profile's first


MOUSE_CHOICES = (
    MouseChoice("background_drag", "Background drag", (("select", "Select (box)"), ("pan", "Pan"))),
    MouseChoice("pan", "Pan", (("middle_alt", "Middle-drag + Alt+drag"),
                               ("middle_right", "Middle-drag + Right-drag (a right click still opens the add menu)"))),
    MouseChoice("wheel", "Wheel", (("zoom", "Zoom"), ("pan", "Pan, with {mod}+wheel or a pinch to zoom"))),
    MouseChoice("selection", "Selection modifiers", (("shift_adds", "Shift adds, {mod} removes"),
                                                     ("mod_adds", "{mod} adds, Shift removes"))),
)
MOUSE_BY_ID = {c.id: c for c in MOUSE_CHOICES}

# Profiles (#456): each a read-only base, written as its differences from LumenSynth's: "keys",
# {action: (binding, ...)} (an Action's whole list), and "mouse", {choice: option}. "about" is what
# the Keys page says it is.
PROFILES = {
    PROFILE: {"about": "LumenSynth's own keys and mouse", "keys": {}, "mouse": {}},
    "Drag to pan": {"about": "As LumenSynth, but dragging the node graph's background pans it, as in TouchDesigner "
                             "and ComfyUI", "keys": {}, "mouse": {"background_drag": "pan"}},
}


def profile_name(name):
    """`name` if it is a Profile this release has, else LumenSynth (a newer release's, or none)."""
    return name if isinstance(name, str) and name in PROFILES else PROFILE


def defaults(action, profile=PROFILE):
    """An Action's keys in `profile`, before any change of the performer's: a tuple."""
    a = BY_ID[action] if isinstance(action, str) else action
    return tuple(PROFILES[profile_name(profile)]["keys"].get(a.id, a.keys))


def mouse_default(choice, profile=PROFILE):
    """A Mouse navigation choice's option in `profile`."""
    c = MOUSE_BY_ID[choice] if isinstance(choice, str) else choice
    return PROFILES[profile_name(profile)]["mouse"].get(c.id, c.options[0][0])


def _mod_name(mac):
    return "Cmd" if mac else "Ctrl"


def mouse_label(text, mac=None):
    """A Mouse navigation label as this platform names {mod}."""
    return text.replace("{mod}", _mod_name(on_mac() if mac is None else mac))


def clean_mouse(changes, strict=True, profile=PROFILE):
    """{choice: option} as kept: only the choices that differ from `profile`'s. strict:
    ValueError for an unknown choice or option; else those are left out (a newer release's file)."""
    if not isinstance(changes, dict):
        raise ValueError("the Mouse navigation changes must be {choice: option}")
    out = {}
    for cid, option in changes.items():
        c = MOUSE_BY_ID.get(cid)
        if c is None or option not in [v for v, _ in c.options]:
            if strict:
                raise ValueError(f"there is no Mouse navigation choice {cid!r} with the option {option!r}"
                                 if c is None else f"{c.label} is {' or '.join(v for v, _ in c.options)}, not {option!r}")
            continue
        if option != mouse_default(c, profile):
            out[cid] = option
    return out


def mouse_in_use(changes, profile=PROFILE):
    """Every choice's option in use: `profile`'s, or the performer's change."""
    return {c.id: changes.get(c.id, mouse_default(c, profile)) for c in MOUSE_CHOICES}


def mouse_edited(changes, choice, option, profile=PROFILE):
    """`changes` (Mouse navigation's) with `choice` set to `option` (None: `profile`'s again)."""
    changes = clean_mouse(changes, profile=profile)
    c = MOUSE_BY_ID.get(choice)
    if c is None:
        raise ValueError(f"there is no Mouse navigation choice {choice!r}")
    return clean_mouse({**changes, choice: mouse_default(c, profile) if option is None else option}, profile=profile)


def mouse_help(choices=None, mac=None):
    """Help > Keyboard shortcuts' Mouse rows, [gesture, what it does], as the choices in use say."""
    mac = on_mac() if mac is None else mac
    m = current.mouse() if choices is None else mouse_in_use(clean_mouse(choices, strict=False))
    mod = _mod_name(mac)
    adds, removes = ("Shift", mod) if m["selection"] == "shift_adds" else (mod, "Shift")
    pans = "Middle-drag / Right-drag" if m["pan"] == "middle_right" else "Middle-drag / Alt+drag"
    views = "the node graph or the Outputs window's stage"          # which pans and zooms as the graph does (#955)
    rows = [("Drag the background", f"Pan {views}; a click there selects none" if m["background_drag"] == "pan"
             else "Draw a box in the node graph or on the Outputs window's stage: what it touches is selected; a click there "
                  "selects none"),
            (f"{adds}+drag / {removes}+drag", "Add the boxes it touches to the node graph's selection / take them out"),
            (f"{adds}+click / {removes}+click", "Add a box to the node graph's selection, or take it out / take it out; "
                                               "a point or surface on the Outputs window's stage too"),
            ("Drag a selected box", "Move every selected box with it (one undo step)"),
            (pans, f"Pan {views}" + ("; a right click in the node graph still opens the add menu"
                                     if m["pan"] == "middle_right" else "")),
            (f"Shift / {mod} during a drag", "On the Outputs window's stage, pressed once the drag is under way: keep it to one "
                                             "axis (a viewport's corner: let its shape go) / stop it snapping")]
    if m["wheel"] == "pan":
        rows += [("Wheel / Shift+wheel", f"Pan {views} up and down / sideways"),
                 (f"{mod}+wheel, pinch", f"Zoom {views} at the pointer")]
    else:
        rows += [("Wheel", f"Zoom {views} at the pointer")]
    rows += [("Double-click", "Open the node graph's Group (Tab too), or in the Outputs window's All outputs the output "
                              "whose viewport it is")]
    return rows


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
    """The menu item's shortcut label: its first key in use, or None when it has none."""
    found = keys_of(action) if action in BY_ID else []
    return display(found[0]) if found else None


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


# --- The keys in use: the Profile's, with the performer's changes on top (File > Settings > Keys)

TEXT_EDITING = {"Mod+A", "Mod+C", "Mod+V", "Mod+X", "Mod+Z", "Mod+Y", "Mod+Shift+Z"}


def _chord(binding, mac):
    """(the modifiers as keys held, the key): Mod is Ctrl off a Mac, Cmd (Meta) on one, so Mod+D
    and Ctrl+D are one key on Windows."""
    *mods, key = binding.split("+")
    real = {"Mod": "Meta" if mac else "Ctrl"}
    return frozenset(real.get(m, m) for m in mods), key


def overlap(a, b, mac=None):
    """Whether one press can be both bindings: the same key, or a digit a family (1-9) holds."""
    mac = on_mac() if mac is None else mac
    (ma, ka), (mb, kb) = _chord(a, mac), _chord(b, mac)
    if ma != mb:
        return False
    digits = set("123456789")
    return ka == kb or (ka == FAMILY_KEY and kb in digits) or (kb == FAMILY_KEY and ka in digits)


def fixed(scope, binding, mac=None):
    """Why `binding` can't be bound in `scope`, a Fixed key's there (GLOSSARY.md), or None."""
    mac = on_mac() if mac is None else mac
    mods, key = _chord(binding, mac)
    shown = display(binding, mac)
    if key == "F10" and not mods:
        return "F10 opens the menu bar (a Fixed key)"
    if scope == GLOBAL:
        if not mods & {"Ctrl", "Alt", "Meta"}:
            if key.startswith("F") and key[1:].isdigit():
                return None
            return (f"{shown}: a Global key works while typing too, so it needs Ctrl, Alt or {'Cmd' if mac else 'Win'}, "
                    "or is an F key (typing's keys are Fixed keys)")
        if any(_chord(t, mac) == (mods, key) for t in TEXT_EDITING):
            return f"{shown} is text editing's (a Fixed key)"
    if scope == MAPPING and not mods and key in ("Enter", "Escape"):
        return f"{shown} finishes or drops a mask being drawn in the Outputs window (a Fixed key)"
    return None


class Taken(ValueError):
    """The key is another Action's in the same Scope: move it here? (edited with move=True)."""

    def __init__(self, binding, action, mac=None):
        self.binding, self.action, self.shown = binding, action, display(binding, mac)
        super().__init__(f"{self.shown} already does \u201c{BY_ID[action].label}\u201d. Move it here?")


def renamed(changes, profile=PROFILE):
    """Saved key changes with the Canvas view's, whose Scope is gone, as the Outputs window's for the
    same thing (MagicLumenSynth#974): one it has no change of its own for, on keys nothing else there has.
    The rest of them are left out."""
    def of(aid):
        return isinstance(aid, str) and aid.startswith("canvas_") and BY_ID.get("map_" + aid[len("canvas_"):])

    if not isinstance(changes, dict) or not any(of(aid) for aid in changes):
        return changes
    out = {aid: bound for aid, bound in changes.items() if not of(aid)}
    for old, bound in changes.items():
        a = of(old)
        if not a or a.id in changes or not isinstance(bound, (list, tuple)):
            continue
        others = [b for o in ACTIONS if o.scope == MAPPING and o.id != a.id for b in out.get(o.id, defaults(o, profile))]
        try:
            for b in bound:
                check(b)
            if not any(overlap(b, o, mac) for b in bound for o in others for mac in (False, True)):
                out[a.id] = list(bound)
        except (TypeError, ValueError, AttributeError):
            continue            # not keys
    return out


def clean_changes(changes, strict=True, profile=PROFILE):
    """{action: [binding, ...]} as kept: only the Actions whose keys differ from `profile`'s.
    strict: ValueError for an unknown Action or a binding that isn't one; else those are left out
    (a file from a newer release, or edited by hand)."""
    if not isinstance(changes, dict):
        raise ValueError("the key changes must be {action: [keys]}")
    out = {}
    for aid, found in changes.items():
        try:
            a = BY_ID.get(aid)
            if a is None:
                raise ValueError(f"there is no Action {aid!r}")
            if not isinstance(found, (list, tuple)):
                raise ValueError(f"{aid}'s keys must be a list")
            bound = []
            for b in found:
                check(b, family=a.family)
                if b not in bound:
                    bound.append(b)
        except ValueError:
            if strict:
                raise
            continue
        if tuple(bound) != defaults(a, profile):
            out[aid] = bound
    return out


class Bindings:
    """The Key bindings in use: the Profile's defaults, with the performer's changes on top. Where
    a change and another Action's default share a key (a release's new default, a file edited by
    hand), the change wins and the other's key is lost (shown on the Keys page)."""

    def __init__(self, changes=None, mouse=None, profile=PROFILE):
        self._lock = threading.Lock()
        self.set(changes or {}, mouse, profile)

    def set(self, changes, mouse=None, profile=PROFILE):
        """The Profile, and the key changes and Mouse navigation's ({choice: option}; None: the
        Profile's) on top of it."""
        profile = profile_name(profile)
        changes, mouse = clean_changes(changes, profile=profile), clean_mouse(mouse or {}, profile=profile)
        in_use = self._in_use(changes, profile=profile)     # this platform's, worked out once: the menus ask every second
        with self._lock:
            self.profile, self.changes, self._here, self.mouse_changes = profile, changes, in_use, mouse

    def mouse(self):
        """Mouse navigation in use: {choice: option} for every choice."""
        with self._lock:
            return mouse_in_use(self.mouse_changes, self.profile)

    def snapshot(self):
        """(the changes, every Action's keys in use on this platform), as one."""
        with self._lock:
            return self.changes, self._here

    def keys_of(self, action, mac=None):
        return list(self.in_use(mac)[action])

    def in_use(self, mac=None):
        """{action: [binding, ...]} in use (on a Mac, or not, when `mac` says)."""
        changes, here = self.snapshot()
        return here if mac is None or mac == on_mac() else self._in_use(changes, mac, self.profile)

    @staticmethod
    def _in_use(changes, mac=None, profile=PROFILE):
        out = {}
        for a in ACTIONS:
            if a.id in changes:
                out[a.id] = list(changes[a.id])
                continue
            claimed = [b for c in ACTIONS if c.id in changes and c.scope in RIVALS[a.scope] for b in changes[c.id]]
            out[a.id] = [k for k in defaults(a, profile) if not any(overlap(k, b, mac) for b in claimed)]
        return out


def lost(action, changes, in_use, profile=PROFILE):
    """The keys `action`'s Profile gives it that a change of another Action's took (an inherited
    conflict: the change wins), [] when none or when its own keys are a change."""
    return [] if action in changes else [k for k in defaults(action, profile) if k not in in_use[action]]


current = Bindings()


def keys_of(action):
    """The keys `action` has now: its Profile's, or the performer's change."""
    return current.keys_of(action)


def table():
    """What the page's key dispatcher and Help > Keyboard shortcuts get (menu.build's "keys"): every
    Action with the keys it has now."""
    changes, in_use = current.snapshot()
    profile = current.profile
    return [{"id": a.id, "label": a.label, "scope": a.scope, "keys": list(in_use[a.id]), "repeats": a.repeats,
             "family": a.family, "changed": a.id in changes, "lost": lost(a.id, changes, in_use, profile)}
            for a in ACTIONS]


# Export and Import (#457): a keys file is a format version, the Profile's name and only the
# performer's changes (keys and Mouse navigation), as settings keep them (docs/adr/0010).
FILE_KIND = "magiclumensynth-keys"          # a keys file's "kind" (Export… on the Keys page)
FILE_FORMAT = 1
FILE_NAME = "MagicLumenSynth keys.json"


def export_doc(bindings=None):
    """The Key bindings in use (`current`'s), as a keys file: {"kind", "format", "profile",
    "changes", "mouse"}, only the changes from the Profile."""
    b = current if bindings is None else bindings
    with b._lock:                           # one edit's state, not halves of two
        profile, changes, mouse = b.profile, dict(b.changes), dict(b.mouse_changes)
    return {"kind": FILE_KIND, "format": FILE_FORMAT, "profile": profile,
            "changes": {a: list(v) for a, v in changes.items()}, "mouse": mouse}


def export_text(bindings=None):
    """(a keys file's text, a file name for it)."""
    return json.dumps(export_doc(bindings), indent=1), FILE_NAME


def import_doc(doc):
    """A keys file read for Import… on the Keys page: {"profile", "changes", "mouse" (as settings
    keep them), "fell_back" (the file's Profile when this release hasn't it: LumenSynth instead,
    the changes on top; else None), "skipped": [{"what", "why"}] (a change naming an Action or
    Mouse navigation choice this release hasn't, or a key it can't read: left out)}. Raises
    ValueError for a file that isn't a keys file this release reads; nothing is changed here."""
    if not isinstance(doc, dict) or doc.get("kind") != FILE_KIND:
        raise ValueError("this isn't a keys file (File > Settings > Keys > Export…)")
    fmt = doc.get("format")
    if not isinstance(fmt, int) or isinstance(fmt, bool) or fmt < 1:
        raise ValueError("this keys file has no format version")
    if fmt > FILE_FORMAT:
        raise ValueError("this keys file comes from a newer MagicLumenSynth: update to import it")
    changes, mouse = doc.get("changes", {}), doc.get("mouse", {})
    if not isinstance(changes, dict) or not isinstance(mouse, dict):
        raise ValueError("this keys file is damaged: its changes must be {action: [key, ...]} and "
                         "its Mouse navigation {choice: option}")
    named = doc.get("profile")
    profile = profile_name(named)
    kept_keys, kept_mouse, skipped = {}, {}, []
    for aid, bound in renamed(changes, profile).items():
        if aid not in BY_ID:
            skipped.append({"what": str(aid), "why": "this release has no such Action"})
            continue
        try:
            kept_keys.update(clean_changes({aid: bound}, profile=profile))
        except ValueError as e:
            skipped.append({"what": BY_ID[aid].label, "why": str(e)})
    for cid, option in mouse.items():
        try:
            kept_mouse.update(clean_mouse({cid: option}, profile=profile))
        except ValueError as e:
            skipped.append({"what": MOUSE_BY_ID[cid].label if cid in MOUSE_BY_ID else str(cid), "why": str(e)})
    return {"profile": profile, "changes": clean_changes(kept_keys, profile=profile),
            "mouse": clean_mouse(kept_mouse, profile=profile),
            "fell_back": None if named is None or named == profile else str(named),
            "skipped": skipped}


def import_text(text):
    """import_doc of a keys file's text."""
    try:
        doc = json.loads(text)
    except (TypeError, ValueError):
        raise ValueError("this isn't a keys file: it isn't JSON") from None
    return import_doc(doc)


OPS = ("add", "clear", "family", "reset", "reset_all")


def edited(changes, op, action=None, binding=None, old=None, move=False, mac=None, profile=PROFILE):
    """`changes` after one edit on the Keys page (clean_changes', on top of `profile`):
    add: bind `binding` to `action` too, or in `old`'s place (pressed over that chip);
    clear: take `binding` from it; family: bind a family to its modifiers+1-9 (None: off);
    reset: `profile`'s keys again; reset_all: every Action's.
    A key another Action of the Scope has (Global and Performing count as one: RIVALS) raises Taken, unless `move`, which takes it from that one
    (a family's single digit can't be: ValueError); a Fixed key, or what isn't a key, ValueError."""
    mac = on_mac() if mac is None else mac
    if op not in OPS:
        raise ValueError(f"no such edit: {op!r}")
    changes = clean_changes(changes, profile=profile)
    if op == "reset_all":
        return {}
    a = BY_ID.get(action)
    if a is None:
        raise ValueError(f"there is no Action {action!r}")
    in_use = Bindings._in_use(changes, mac, profile)
    mine = list(in_use[a.id])
    if op == "clear":
        if binding not in mine:
            raise ValueError(f"{action} hasn't {binding!r}")
        mine.remove(binding)
        return clean_changes({**changes, a.id: mine}, profile=profile)
    if op == "reset":
        wanted, mine = list(defaults(a, profile)), []
    elif op == "family":
        if not a.family:
            raise ValueError(f"{a.label} isn't a family: bind its keys one by one")
        if binding is None:
            return clean_changes({**changes, a.id: []}, profile=profile)
        wanted, mine = [check(binding, family=True)], []
    else:
        if a.family:
            raise ValueError(f"{a.label} is a family: choose only its modifier")
        check(binding)
        if any(overlap(binding, k, mac) for k in mine if k != old):
            raise ValueError(f"{display(binding, mac)} is already one of its keys")
        if old is not None and old not in mine:
            raise ValueError(f"{action} hasn't {old!r}")
        wanted = [binding]
    for b in wanted:
        why = fixed(a.scope, b, mac)
        if why:
            raise ValueError(why)
    out = dict(changes)
    for b in wanted:
        for other in ACTIONS:
            if other.id == a.id or other.scope not in RIVALS[a.scope]:
                continue
            hit = [k for k in in_use[other.id] if overlap(k, b, mac)]
            if not hit:
                continue
            if other.family and FAMILY_KEY not in b:
                raise ValueError(f"{display(b, mac)} is one of \u201c{other.label}\u201d's ({display(hit[0], mac)}): "
                                 "change that family's modifier first")
            if not move:
                raise Taken(b, other.id, mac)
            in_use[other.id] = [k for k in in_use[other.id] if k not in hit]
            out[other.id] = in_use[other.id]
    if op == "add" and old is not None:
        mine[mine.index(old)] = binding
    else:
        mine += [b for b in wanted if b not in mine]
    out[a.id] = mine
    return clean_changes(out, profile=profile)


def page(bindings=None, mac=None):
    """File > Settings > Keys (GET /api/keys): {"profile", "profiles": [{"name", "about"}],
    "inherited" (how many Actions lost a key to an inherited conflict: the badge), "groups":
    [{"scope", "name", "actions": [{"id", "label", "family", "keys": [{"binding", "shown"}],
    "modifier" (a family's), "changed", "notes" (grey: a pane's key over a Global or Performing
    one), "conflicts" (red: another Action of the Scope has it too), "lost" (red: a default
    another's change took), "takes" (red: the same inherited conflict, on the change's row)}]}],
    "family_modifiers": [{"value", "shown"}], "fixed": FIXED's rows, "mouse": [{"id", "label",
    "options": [{"value", "shown"}], "value", "changed"}] (Mouse navigation's choices)}."""
    b = current if bindings is None else bindings
    mac = on_mac() if mac is None else mac
    changes = b.snapshot()[0]
    in_use = b.in_use(mac)
    profile = b.profile
    losses = {a.id: lost(a.id, changes, in_use, profile) for a in ACTIONS}
    groups = []
    for scope in SCOPES:
        rows = []
        for a in (x for x in ACTIONS if x.scope == scope):
            mine = in_use[a.id]
            notes, conflicts = [], []
            for k in mine:
                for other in ACTIONS:
                    if other.id == a.id or not any(overlap(k, o, mac) for o in in_use[other.id]):
                        continue
                    if other.scope in RIVALS[scope]:
                        conflicts.append(f"{display(k, mac)} also does \u201c{other.label}\u201d")
                    elif scope in PANES and other.scope in (GLOBAL, PERFORMING):
                        notes.append(f"{display(k, mac)}: over {SCOPE_NAMES[other.scope]}'s {other.label} "
                                     "while this pane has the focus")
                    elif other.scope in PANES and scope in (GLOBAL, PERFORMING):
                        notes.append(f"In {SCOPE_NAMES[other.scope]}, {display(k, mac)} is {other.label}")
            takes = [f"{display(k, mac)} is also \u201c{other.label}\u201d's in the {profile} Profile: "
                     "your change wins, so that has no key there" for k in mine for other in ACTIONS
                     if other.id != a.id and other.scope in RIVALS[scope]
                     and any(overlap(k, o, mac) for o in losses[other.id])] if a.id in changes else []
            row = {"id": a.id, "label": a.label, "family": a.family, "changed": a.id in changes,
                   "keys": [{"binding": k, "shown": display(k, mac)} for k in mine],
                   "notes": notes, "conflicts": conflicts,
                   "lost": [display(k, mac) for k in losses[a.id]], "takes": takes}
            if a.family:
                row["modifier"] = mine[0][:-len(FAMILY_KEY)].rstrip("+") if mine else None
            rows.append(row)
        groups.append({"scope": scope, "name": SCOPE_NAMES[scope], "actions": rows})
    return {"profile": profile, "profiles": [{"name": n, "about": p["about"]} for n, p in PROFILES.items()],
            "inherited": sum(1 for v in losses.values() if v), "groups": groups,
            "family_modifiers": [{"value": m, "shown": display((m + "+" if m else "") + FAMILY_KEY, mac)}
                                 for m in FAMILY_MODIFIERS],
            "fixed": [list(f) for f in FIXED],
            "mouse": [{"id": c.id, "label": c.label, "value": b.mouse()[c.id], "changed": c.id in b.mouse_changes,
                       "options": [{"value": v, "shown": mouse_label(t, mac)} for v, t in c.options]}
                      for c in MOUSE_CHOICES]}
