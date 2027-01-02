"""The page's menu bar: File | Edit | View | Window | Help, built here from what the host knows
(its Outputs, the screens, canvas sizes, the Patches library, the panes and windows of the layout,
the version) and drawn by the page (page.html: GET /api/menu?window=<id>), so the page keeps no
copy of them. A pane window (?window=<id> other than "main") has only View and Window.

    build(window, context) -> {"menus": [{"id", "label", "items": [item, ...]}, ...],
                               "keys": keys.table() (the page's key dispatcher runs these),
                               "shortcuts": [[keys, what they do] or [heading], ...] (Help's)}

An item is {"separator": true} or
    {"label", "action"?, "args"?, "items"? (a submenu), "shortcut"? (keys.py's), "enabled"? (default true),
     "title"? (a tooltip: why it is disabled), "checked"?, "confirm"? (the page asks this first),
     "app_window"? (only in the app window: pywebview's file dialogs, its windows, Quit)}
The page carries out the actions (see ACTIONS); the menu only names them.

context: {"outputs": [(id, name)], "screens": [(width, height)], "canvas_sizes": [[w, h]],
          "projector_outputs": [{"id", "name", "screen"}] (the Outputs with a projector window: the
          Mappings, with their mapping.screen),
          "projector_screens": [{"n", "name", "x", "y", "width", "height"}] (projectors.py),
          "projector_error": why there are no projector windows, or None,
          "canvas": [w, h], "patches": [names, the last saved first], "patch_name": str | None,
          "bundled": [(category, [names])] (bundled.categories(): under the saved patches, one
          submenu per category),
          "bundled_descriptions": {name: what it teaches} (their tooltips),
          "group_library": [names] (the Group library's, for Export Group),
          "layout": layout.py's layout, "pane_names": {pane id: name},
          "check_updates_on_start": bool,
          "interface_size": View > Interface size's percentage (settings.INTERFACE_SIZES),
          "input_switches": {"midi", "osc", "dmx"}, View > MIDI input's, OSC input's and DMX input's
          (settings.read_inputs),
          "unsaved": bool, the running patch has changed since it was opened or saved (Host.unsaved):
          opening another asks first (OPEN_PATCH_CONFIRM),
          "history": {"undo", "redo"}: the labels of the node graph's next Undo and Redo steps, or
          None (Host.history)}
"""
from . import keys
from . import layout as layout_module
from .node_graph import TIDY_TIP
from .projectors import Monitor
from .projectors import place
from .projectors import wanted
from .settings import DEFAULT_INPUTS
from .settings import INTERFACE_SIZES

TOP = (("file", "File"), ("edit", "Edit"), ("view", "View"), ("window", "Window"), ("help", "Help"))
CANVAS_WIZARD_LABEL = "Canvas wizard…"     # in File and in Edit > Canvas size (#591)
CANVAS_WIZARD_TIP = ("Set up for a projection surface: its shape and what feeds it, then the largest canvas "
                     "this computer draws at the frame rate, and how much it is scaled to the projectors")
PANE_WINDOW_MENUS = ("view", "window")      # what a pane window's menu bar has
ACTIONS = ("patch_new", "patch_open", "open_file", "save", "save_as", "download", "touchosc_patch", "quit",
           "graph_undo", "graph_redo", "edit_lock", "delete_selected", "rename_selected", "copy_narrowed_ranges", "graph_copy", "graph_paste", "graph_paste_inputs", "graph_duplicate", "graph_group", "graph_ungroup", "canvas", "canvas_wizard", "canvas_custom", "stage_white", "graph_fit", "graph_find", "graph_tidy", "midi_learn", "midi_input", "osc_input", "dmx_input",
           "controller", "layout_editor", "full_preview", "full_preview_close", "fullscreen", "mapping_full", "projector", "projector_identify",
           "pane_to_window", "layout_reset", "interface_size",
           "close_window", "focus_window", "show_pane", "show_window", "hide_window",
           "osc_help", "shortcuts", "settings", "import_shaders", "group_import", "group_export", "presets_import", "presets_export", "check_updates", "check_updates_on_start", "log_folder", "about")
SCOPE_NAMES = keys.SCOPE_NAMES
NEW_PATCH_CONFIRM = "Start a new, empty patch? It replaces the patch running now."
OPEN_PATCH_CONFIRM = "The patch running now has changes that aren't saved. Open another in its place, losing them?"
SEPARATOR = {"separator": True}
TOUCHOSC_URL = "/touchosc/MagicLumenSynth.tosc"
TOUCHOSC_PATCH_URL = "/touchosc/patch.tosc"
TOUCHOSC_STARTER_LABEL = "Download TouchOSC layout (starter rig)"     # File's; the first-run note names it


def _item(label, action=None, args=None, **more):
    out = {"label": label}
    if action is not None:
        out["action"] = action
        if keys.shortcut(action):
            out["shortcut"] = keys.shortcut(action)
    if args is not None:
        out["args"] = args
    out.update(more)
    return out


def window_name(wid):
    return "Main window" if wid == layout_module.MAIN else wid.replace("window", "Window ")


def full_preview_items(outputs, screens):
    """Full preview's submenu: per Output, its full preview in a window or fullscreen (on each
    screen, where there is more than one), then closing it. Disabled with a tooltip where the
    patch has no Outputs."""
    if not outputs:
        return [_item("No Outputs in this patch", enabled=False,
                      title="Add an Output (such as Video Out) to preview what it sends")]
    items = []
    for oid, name in outputs:
        sub = [_item("In a window", "full_preview", {"output": oid, "mode": "window"})]
        if len(screens) > 1:
            sub += [_item(f"Fullscreen on screen {n} ({w} × {h})", "full_preview",
                          {"output": oid, "mode": "fullscreen", "screen": n - 1}, app_window=True)
                    for n, (w, h) in enumerate(screens, 1)]
        else:
            sub.append(_item("Fullscreen", "full_preview", {"output": oid, "mode": "fullscreen"}, app_window=True))
        items.append(_item(name, items=sub))
    items += [SEPARATOR, _item("Close full preview", "full_preview_close", app_window=True)]
    return items


def projector_items(outputs, screens):
    """Output on a screen's submenu: per Output that has one (a Mapping or a Combine), each screen (checked: the one its window is on),
    an ordinary window, and Close; then Identify, which numbers the screens as listed here."""
    monitors = [Monitor(s["name"], s["x"], s["y"], s["width"], s["height"]) for s in screens]
    items = []
    placed = place(monitors, {m["id"]: m.get("screen") for m in outputs if wanted(m.get("screen"))})   # as the windows are (#350)
    for m in outputs:
        on = wanted(m.get("screen"))
        at = placed[m["id"]][0] if on else None
        sub = [_item(f"{s['n']}: {s['name']} ({s['width']} × {s['height']})", "projector",
                     {"id": m["id"], "screen": {k: s[k] for k in ("name", "x", "y", "width", "height")}},
                     checked=at is not None and at == monitors[i])
               for i, s in enumerate(screens)]
        sub += [_item("In a window", "projector", {"id": m["id"], "screen": {}}, checked=on and at is None,
                      title="An ordinary window, on no screen of its own"),
                SEPARATOR,
                _item("Close", "projector", {"id": m["id"], "screen": None}, enabled=on,
                      title="Esc on the window closes it too")]
        items.append(_item(m["name"], items=sub))
    items += [SEPARATOR, _item("Identify screens", "projector_identify",
                               title="Each screen's number on it, for a few seconds")]
    return items


def _file(ctx):
    patches = ctx.get("patches") or []
    asks = {"confirm": OPEN_PATCH_CONFIRM} if ctx.get("unsaved") else {}    # MagicLumenSynth#400
    opens = ([_item(n, "patch_open", {"name": n}, checked=n == ctx.get("patch_name"), **asks) for n in patches]
             or [_item("No saved patches", enabled=False, title="Save a patch to find it here")])
    bundled = ctx.get("bundled") or []
    if bundled:
        opens += [SEPARATOR, _item("Bundled with MagicLumenSynth", enabled=False,
                                   title="They open unsaved: Save as keeps a copy in your patches")]
        about = ctx.get("bundled_descriptions") or {}
        opens += [_item(category, items=[_item(n, "patch_open", {"name": n, "bundled": True}, **asks,
                                               **({"title": about[n]} if about.get(n) else {}))
                                         for n in names])
                  for category, names in bundled]
    return [_item("New patch", "patch_new", confirm=NEW_PATCH_CONFIRM),
            _item("Open patch", items=opens),
            _item("Open file…", "open_file", app_window=True, **asks),
            _item("Save", "save", {"name": ctx.get("patch_name")}),
            _item("Save as…", "save_as"),
            SEPARATOR,
            _item("Export TouchOSC layout for this patch", "touchosc_patch", {"url": TOUCHOSC_PATCH_URL},
                  title="Its Routers' and Matrices' basics, its Perform view and its Groups' Controls, one row each"),
            _item(TOUCHOSC_STARTER_LABEL, "download", {"url": TOUCHOSC_URL}),
            SEPARATOR,
            _item("Import Group…", "group_import", title="A Group file (Export Group's) into the Group library"),
            _item("Export Group", items=[_item(n, "group_export", {"name": n}) for n in ctx.get("group_library") or []]
                  or [_item("No saved Groups", enabled=False)],
                  title="A Group of the Group library, as a file to take to another computer"),
            _item("Import presets…", "presets_import",
                  title="A presets file (Export presets…'s): its Presets are added, a name in use renamed, none overwritten"),
            _item("Export presets…", "presets_export", title="Every Preset you have saved, as one file to take to another computer"),
            SEPARATOR,
            _item("Add shader…", "add_shader",
                  title="An ISF, Shadertoy or MilkDrop shader file, picked or by its path, with the files it links to, as a module"),
            _item("Paste Shadertoy shader…", "paste_shader", title="Shadertoy code pasted tab by tab, as a module"),
            _item("FFGL plugins…", "ffgl_plugins", title="The FFGL plugins found, a plugin file from anywhere, and folders of plugins to scan too"),
            _item("Scan and Import…", "import_shaders",
                  title="Bring shaders and plugins in from the usual places (ISF, Resolume, Downloads) and folders you add"),
            _item("Shader manager…", "show_pane", {"pane": "shaders", "show": True},
                  title="Browse what the Shaders folder holds, search it, and add one to the node graph"),
            SEPARATOR,
            _item("Settings…", "settings"),
            _item(CANVAS_WIZARD_LABEL, "canvas_wizard", title=CANVAS_WIZARD_TIP),
            SEPARATOR,
            _item("Quit", "quit", app_window=True)]


def _edit(ctx):
    canvas = list(ctx.get("canvas") or [])
    presets = [list(s) for s in ctx.get("canvas_sizes") or []]
    current = [canvas] if canvas and canvas not in presets else []      # a custom size, while it runs
    sizes = [_item(f"{w} × {h}", "canvas", {"width": w, "height": h}, checked=[w, h] == canvas)
             for w, h in presets + current]
    sizes.append(SEPARATOR)
    sizes.append(_item(CANVAS_WIZARD_LABEL, "canvas_wizard", title=CANVAS_WIZARD_TIP))
    sizes.append(_item("Custom…", "canvas_custom", dict(zip(("width", "height"), canvas)),
                       title="Type a width and height: a projection rig's canvas, the shape of its screen"))
    history = ctx.get("history") or {}
    undo, redo = history.get("undo"), history.get("redo")
    lock = ctx.get("edit_lock") or {}
    live = ", ".join(lock.get("on_air") or [])
    return [_item(f"Undo {undo}" if undo else "Undo", "graph_undo", enabled=bool(undo),
                  **({} if undo else {"title": "Nothing to undo in the node graph"})),
            _item(f"Redo {redo}" if redo else "Redo", "graph_redo", enabled=bool(redo),
                  **({} if redo else {"title": "Nothing to redo in the node graph"})),
            SEPARATOR,
            _item("Unlock editing" if lock.get("locked") else "Lock editing", "edit_lock",
                  {"locked": not lock.get("locked")}, enabled=bool(live),
                  title=f"On air: {live}. Editing locks by itself each time an Output goes on air" if live
                  else "Editing locks by itself while an Output is on air"),
            SEPARATOR,
            _item("Copy", "graph_copy", title="The boxes selected in the node graph, as text on the clipboard"),
            _item("Paste", "graph_paste", title="Boxes copied in the node graph (of this patch or another)"),
            _item("Paste with inputs", "graph_paste_inputs",
                  title="Boxes copied in the node graph, with the wires into them from outside"),
            _item("Duplicate", "graph_duplicate", title="The boxes selected in the node graph, beside them"),
            _item("Delete selected", "delete_selected", title="The boxes or wire selected in the node graph"),
            _item("Group", "graph_group", title="The boxes selected in the node graph, collapsed into one box"),
            _item("Ungroup", "graph_ungroup", title="The selected Group's boxes, shown again one by one"),
            _item("Rename selected…", "rename_selected",
                  title="The selected box's name (or double-click its title); its id stays its OSC address"),
            _item("Find in node graph…", "graph_find",
                  title="A box by its name or its module's, inside Groups too: its Group opened and the box brought into view"),
            SEPARATOR,
            _item("Copy narrowed ranges", "copy_narrowed_ranges",
                  title="Every parameter whose Min/Max this patch narrows, as text on the clipboard: its module's range, and what each instance has"),
            SEPARATOR,
            _item("Canvas size", items=sizes),
            _item("Stage white…", "stage_white")]


def _panes(ctx):
    """(pane id, its window) of every pane, in the layout's order."""
    found = layout_module.windows(ctx["layout"]) if ctx.get("layout") else {}
    return [(p, wid) for wid, panes in found.items() for p in panes]


def _view(window, ctx):
    names = ctx.get("pane_names") or {}
    mappings = ctx.get("projector_outputs") or []
    wids = [w["id"] for w in (ctx.get("layout") or {}).get("windows", [])]
    panes = []
    for pane, at in _panes(ctx):
        to = [_item(window_name(w), "pane_to_window", {"pane": pane, "window": w}, checked=w == at) for w in wids]
        to.append(_item("New window", "pane_to_window", {"pane": pane, "window": None}))
        panes.append(_item(names.get(pane, pane), items=to))
    return [_item("Full preview", items=full_preview_items(ctx.get("outputs") or [], ctx.get("screens") or []),
                  enabled=bool(ctx.get("outputs")),
                  title=None if ctx.get("outputs") else "The patch has no Outputs"),
            _item("Output on a screen", items=projector_items(mappings, ctx.get("projector_screens") or []),
                  enabled=bool(mappings) and not ctx.get("projector_error"),
                  title=(ctx.get("projector_error") or None) if mappings
                  else "The patch has no Viewport Out: add one (under Outputs) to put it on a screen"),
            # checked: the page's own (each window fills itself), with or without a Mapping (#964)
            _item("Outputs", "mapping_full", checked=False,
                  title="The Outputs window fills the whole window; again, or Esc: back to the panes"),
            _item("Fullscreen", "fullscreen", app_window=True),
            SEPARATOR,
            _item("Fit node graph", "graph_fit", title="Every box in view"),
            _item("Tidy node graph", "graph_tidy", title=TIDY_TIP),     # no key: T is kept for the Mapping's test card (#68)
            SEPARATOR,
            *input_items(ctx.get("input_switches") or DEFAULT_INPUTS),
            # checked: the page's own setting (each window's page sets the check as it shows the menu)
            _item("MIDI Learn buttons", "midi_learn", checked=True,
                  title="Show the MIDI Learn buttons beside parameters, the clock and the Routers"),
            SEPARATOR,
            _item("Panes", items=panes),
            _item("Now playing", "show_pane", {"pane": "now_playing", "show": True},
                  title="The clips that are running, with their run time and the time remaining. "
                        "File > Settings > Now playing page shows it to others, on their own phones"),
            _item("Cues", "show_pane", {"pane": "cues", "show": True},
                  title="The cue lists: clips played one after another, by themselves or with Go"),
            _item("OSC monitor", "show_pane", {"pane": "monitor", "show": True},
                  title="The latest OSC messages and mapped MIDI and controller controls, and whether each was applied"),
            _item("Reset layout", "layout_reset"),
            SEPARATOR,
            _item("Interface size", items=interface_items(ctx.get("interface_size", INTERFACE_SIZES[0])),
                  title="The text and controls of every window, bigger for a dark stage at arm's length")]


MIDI_INPUT_TIP = ("Mapped MIDI controls and game controllers move parameters. Off: they move nothing, for safety "
                  "and while editing; MIDI learn still binds, and feedback still lights the controller")
OSC_INPUT_TIP = ("OSC messages (TouchOSC, Chataigne...) move parameters. Off: they move nothing, for safety and "
                 "while editing; feedback, Pulse's and Resolume's tempo and the TouchOSC layout go on")
DMX_INPUT_TIP = ("DMX channels mapped by Learn (a lighting console over Art-Net or sACN) move parameters. Off: "
                 "they move nothing and DMX learn binds nothing; Followers and DMX In boxes still read DMX")


def input_items(switches):
    """View's global input switches (#580, as Resolume has; #596): MIDI input, OSC input and DMX
    input, checked while on; choosing one turns it the other way."""
    switches = {**DEFAULT_INPUTS, **switches}
    return [_item("MIDI input", "midi_input", {"on": not switches["midi"]}, checked=switches["midi"],
                  title=MIDI_INPUT_TIP),
            _item("OSC input", "osc_input", {"on": not switches["osc"]}, checked=switches["osc"],
                  title=OSC_INPUT_TIP),
            _item("DMX input", "dmx_input", {"on": not switches["dmx"]}, checked=switches["dmx"],
                  title=DMX_INPUT_TIP)]


def interface_items(size):
    """View > Interface size's submenu (#406): each percentage, the one in use checked."""
    return [_item(f"{n} %", "interface_size", {"size": n}, checked=n == size) for n in INTERFACE_SIZES]


CONTROLLER_TIP = ("Play the controller, the one the web controller shows, in a window here on this computer. It works whether or "
                  "not the web controller is on, and can't change the layout")
LAYOUT_EDITOR_TIP = ("Rearrange the controller layout, the one TouchOSC and the web controller show, here on this computer "
                     "with the mouse. It is saved with the patch")


def _window(window, ctx):
    names = ctx.get("pane_names") or {}
    new = [_item(names.get(p, p), "pane_to_window", {"pane": p, "window": None}) for p, _ in _panes(ctx)]
    items = [_item("New window", items=new)]
    if window == layout_module.MAIN:
        items.append(_item("Controller", "controller", title=CONTROLLER_TIP))
        items.append(_item("Layout editor", "layout_editor", title=LAYOUT_EDITOR_TIP))
    lay = ctx.get("layout") or {"windows": []}
    others = [w["id"] for w in lay["windows"] if w["id"] != layout_module.MAIN]
    hidden_windows = layout_module.hidden_windows(lay)
    if others or hidden_windows:
        items.append(SEPARATOR)
        items += [_item(window_name(w), "focus_window", {"window": w}, checked=w == window, app_window=True)
                  for w in others]
        items += [_item(window_name(w) + " (hidden)", "show_window", {"window": w}, checked=False,
                        title="Show it again, with its panes") for w in hidden_windows]
    # every pane, checked while it shows: choosing one hides it or shows it where it was
    items.append(SEPARATOR)
    items += [_item(names.get(p, p), "show_pane", {"pane": p, "show": False}, checked=True) for p, _ in _panes(ctx)]
    items += [_item(names.get(p, p), "show_pane", {"pane": p, "show": True}, checked=False)
              for p in layout_module.hidden(lay)]
    if window != layout_module.MAIN:
        items += [SEPARATOR, _item("Hide this window", "hide_window", {"window": window},
                                   title="Its panes hide with it; Window shows them again"),
                  _item("Close this window", "close_window", {"window": window})]
    return items


def _help(ctx):
    on = ctx.get("check_updates_on_start", True)
    return [_item("OSC addresses", "osc_help"), _item("Keyboard shortcuts", "shortcuts"),
            SEPARATOR, _item("Check for updates…", "check_updates"),
            _item("Check for updates at start", "check_updates_on_start", {"on": not on}, checked=on),
            SEPARATOR, _item("Show the log folder", "log_folder", title="Attach its files when you report a problem"),
            _item("About MagicLumenSynth", "about")]


CONFLICTS = "\u26a0 "        # starts a Cheat sheet row about an inherited conflict (the page shows it red)


def shortcuts():
    """Help > Keyboard shortcuts' rows, [keys, what they do] or [heading]: the table of Actions
    (keys.py) under their Scopes, with the keys in use (File > Settings > Keys' changes too), the
    node graph's Mouse navigation as chosen (keys.mouse_help) and the Fixed keys. An inherited
    conflict (#456: a change of the performer's took another Action's default key) puts a badge
    first, [CONFLICTS + text], and says so on the Action that lost its key."""
    rows, table = [], keys.table()
    lost = [a for a in table if a["lost"]]
    if lost:
        rows.append([CONFLICTS + f"{len(lost)} key conflict{'s' if len(lost) > 1 else ''} from the Profile: a change "
                     "of yours took another Action's key. Change… to fix it."])
    for scope in keys.SCOPES:
        rows.append([SCOPE_NAMES[scope]])
        for a in table:
            if a["scope"] != scope:
                continue
            if a["keys"]:
                rows.append([", ".join(keys.display(b) for b in a["keys"]), a["label"]])
            if a["lost"]:
                rows.append([CONFLICTS + "none", f"{a['label']} (its {', '.join(keys.display(b) for b in a['lost'])}"
                             " was taken by a change of yours)"])
    return (rows + [["Mouse (node graph)"]] + [list(k) for k in keys.mouse_help()]
            + [["Fixed keys"]] + [list(k) for k in keys.FIXED])


def build(window, ctx):
    """The menu bar of the page showing `window` (see the module docstring)."""
    makers = {"file": _file, "edit": _edit, "view": lambda c: _view(window, c),
              "window": lambda c: _window(window, c), "help": _help}
    tops = TOP if window == layout_module.MAIN else [t for t in TOP if t[0] in PANE_WINDOW_MENUS]
    return {"menus": [{"id": mid, "label": label, "items": makers[mid](ctx)} for mid, label in tops],
            "keys": keys.table(), "shortcuts": shortcuts()}
