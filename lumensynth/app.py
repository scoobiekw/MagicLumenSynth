"""MagicLumenSynth's app shell: the Host running live, with everything around it wired up.

    app = App(folder, (1920, 1080))
    app.start()                 # the frames, OSC, MIDI and the HTTP server; returns when serving
    window.run(app.url, app.stopped, app.stop, folder)
    app.join()

One thread runs the frames (run_live at File > Settings' frame rate) and owns the GL context: the Host is made
there, and the patch is reopened there (settings.Session). Around it:
  OSC in on 9010 and feedback out on 9011 (osc.py, feedback.py); OSCQuery on TCP 9109, on every
  network (oscquery.py: the parameter tree for Chataigne and other OSCQuery clients)
  the TouchOSC layout served to TouchOSC, when File > Settings > TouchOSC turns it on (TCP 6667,
  touchosc_serve.py, #583)
  the MIDI clock sources (midi.py): rtpMIDI on 5004/5005, and USB MIDI (its first port) when
  python-rtmidi is installed, both on the Host's master clock
  the previews (preview.py), read back at PREVIEW_FPS: a static thumbnail per instance (thumbs.py:
  read back for a moment after an edit; while an Output is on air only once, for an instance that
  has none yet, unless File > Settings > Thumbnails says so) and, while a full preview window is open, the Output it shows at full
  resolution (what that Output sends). Viewers (viewer_feed.py) show the pictures
  in the window itself
  the HTTP server the window's page (page.html) talks to, on 127.0.0.1, port 8775 or the next
  free one of 20 (so it never shares Magic Moire Studio's)

HTTP API (JSON in and out):
  GET  /                      the page (/index.html too)
  GET  /full?output=<id>      the full-resolution preview page of an Output (none given: the
                              patch's first)
  GET  /api/config            what the page needs once: title, canvas sizes, Stage white range,
                              beats per bar's limit, the control addresses it sends to
                              ("param" has {instance} and {param} to fill in, "preset_save",
                              "preset_recall", "swap" (a Group's), "copy_to", "swap_with",
                              "defaults" (#144) and the deprecated
                              "look" and "look_save" {instance}), the OSC
                              addresses' help, host_error (why there is no Host: no GL here),
                              what MIDI learn takes ("midi_learn": midimap.learnable), the panes
                              ("layout": their ids, the optional ones, names, a Viewer pane's
                              prefix and the default layout: layout.py), the Router's buses
                              ("router"), the Outputs window's nudge steps ("mapping") and
                              labels for choices such as quantize and follows ("choice_labels"),
                              the app's version, settings folder and log folder (Help > About),
                              the first-run note ("first_run": first_run.note, None once dismissed) and the
                              one on 0.4's OSC addresses ("address_note": address_note.note)
  GET  /api/menu?window=<id>  the menu bar of the page showing that window (menu.py): File, Edit,
                              View, Window, Help (a pane window: View and Window), built from the
                              patch's Outputs, the screens (App.screens), canvas sizes, the
                              Patches library and the layout
  GET  /api/state             instances with their parameters (manifest fields, value, norm,
                              error), whether it is idle (on_air.py: neither on air nor previewed on the last
                              frame; the page dims its thumbnail) or bypassed (its Bypass is on: the
                              node graph draws its box dashed) and the names of their module's Presets, and for an Output its send status and what it sends over
                              (sends_over: "Spout", "Syphon", "NDI" or "OMT"), for a PTZ its camera ("ptz": PtzService.report:
                              status, error, readback, unsupported), for an NDI In its PTZ ("ndi_ptz":
                              NdiPtz.report: supported, unsupported, params, error), for a source module (Texture In, NDI In, OMT In, Camera In) its
                              receive status ("source": Host.status's), what it receives over
                              (receives_over: "Spout", "Syphon", "NDI", "OMT" or "Camera"), the sources
                              found ("sources", names) and the parameter that names one
                              ("names_source"); an Audio In the same, over "Audio", its devices
                              (audio_host.device_labels) and "any_source": "settings" (the
                              Audio settings' device) in place of "any"; the clock and the show Transport (Host.status), Stage
                              white, canvas, GPU warning, (a parameter with a modulator: its
                              settings "mod" and its value as modulated now, "live"), the
                              Measurements a Follower can follow ("measures": Host.measures),
                              every Trigger a Measurement can fire ("triggers": Host.triggers),
                              OSC and MIDI status (with the MIDI mappings, what MIDI learn is
                              waiting to bind, and why the mappings can't be kept; "pads": the
                              game controllers, GamepadInput.status), the frame count,
                              the fps it runs at ("fps": FrameMeter.status, live.py: target, actual,
                              headroom, "setting" (a rate or "auto"),
                              render_ms and the status line's colour, level),
                              the patch's Outputs ("outputs": [{"id", "name"}], what Full preview offers),
                              a Countdown's target and status ("countdown": CountdownService.report)
                              and the parameters naming its font and target ("names_font",
                              "names_time"), the installed fonts ("fonts": fonts.SYSTEM.names),
                              why a TextPlus shows nothing or not in its font ("text_plus":
                              TextPlusService.report, with "names_font"),
                              the Patches library's names ("patches") and the running patch's
                              name there ("patch_name": None until it is saved or opened), or
                              the name of the file elsewhere it is kept in ("patch_file"),
                              whether it has changed since it was opened or saved ("unsaved":
                              Host.unsaved; the header marks it "Patch: Name •"),
                              a Router's inputs ("inputs"),
                              the Group library ("group_library": GroupLibrary.listing),
                              the Viewers ("viewers": App.viewer_state) and the instance the last
                              Preview is ("last_preview"), the pane layout ("layout": layout.py,
                              Host.layout), the Interface size ("interface": {"size"}, View >
                              Interface size; also while there is no Host), Mouse navigation
                              ("mouse": {"background_drag", "pan", "wheel", "selection"}, the
                              Keys page's: keys.Bindings.mouse, #455), the input
                              switches ("input_switches": {"midi", "osc", "dmx"}, View > MIDI input,
                              OSC input and DMX input, #580, #596; also while there is no Host), the box last selected ("selection"), the node graph ("graph": node_graph.describe: boxes,
                              ports by kind, wires, feedback wires, the modules a new box can be),
                              what its Undo and Redo would take ("history": Host.history), what
                              Copy settings keeps ("copied": Host.copied, #866), the
                              modules' histories' GPU memory ("history_memory": {"used", "budget"
                              (bytes), "kept_by", "text": the status line's, empty while no module
                              keeps history}; a history precision parameter carries "memory", what
                              its module's histories hold or need)
                              and each instance's "thumb_frame" (the frame its thumbnail is from),
                              and "thumbs_paused": the thumbnails don't update now (an Output is
                              on air, File > Settings > Thumbnails), "edit_lock": {"on_air": the
                              Outputs' names, "locked", "why"} (Host.edit_lock), and
                              "edit_refused": why the node graph can't be edited now even
                              unlocked, or "" (Host.edit_refused), and "gpu_apps": the note about
                              programs holding a lot of graphics memory, or "" (gpu_apps.py),
                              and for the Outputs window's wizard (#963) "projector_screens":
                              [{"n", "name", "x", "y", "width", "height", "app": the app's own
                              window is on it}] as Identify numbers them, "projector_error":
                              why there are no projector windows here, or null,
                              "projectors": the pane's list of the patch's projectors
                              (Host.projector_list, #967), "other_outputs": the Outputs that
                              send the whole picture (Host.other_outputs, #975), and
                              "patches_opened": how many patches have been opened (Host)
  GET  /api/state?since=<token>   the page's poll (page_state.py, #508): what changed in the state
                              since the poll that gave `token` (none, or another app's: everything):
                              {"since": the next token, "full", "parts": {top-level key: value},
                              "gone": [keys], "instances": {id: entry without "thumb_frame"}, "order": [ids]
                              if it changed, "thumbs": {id: thumb_frame} if any changed}
  GET  /touchosc/MagicLumenSynth.tosc   the TouchOSC layout for the starter rig, to download
  GET  /touchosc/patch.tosc     a TouchOSC layout of the running patch (touchosc_export.py)
                              (touchosc/; README's "TouchOSC layout")
  GET  /api/preview/<k>.png   an instance's thumbnail, or "full" (?output=<id>, none given: the
                              first Output): that Output at full resolution, read back for
                              FULL_PREVIEW_HOLD seconds after its page last asked; X-Frame: the
                              frame it shows (404 until there is one, and for what isn't an Output)
  POST /api/control           {"address", "args", "hand"? (the Outputs window's eye: refused for a
                              locked surface)}: Host.apply_control_message, as OSC does (so
                              feedback follows); answers {"ok", "frame"}: the change is in every
                              frame after `frame`
  POST /api/canvas            {"width", "height"}: run the patch at that canvas; {"ok", "frame"}
  GET  /api/canvas/cost       ?width=5760&height=1080: what a canvas of that size takes in graphics
                              memory (Host.canvas_cost), for the canvas dialog; {"ok", "says",
                              "warning"}
  GET  /api/canvas/wizard     ?aspect=3:1&feed=projectors&across=3&down=1&projector=1920x1080&overlap=240
                              (or feed=controller&input=3840x2160): the Canvas wizard
                              (App.canvas_wizard): the canvas to draw for that surface and feed
  POST /api/patch/save        {"name", "overwrite"?}: keep the running patch in the Patches library
                              (the settings folder's patches/<name>.json, store.Library) and make
                              it the patch's name; {"ok", "name"}, {"ok": false, "exists": <the
                              name kept>} for a name taken (the page asks, then sends overwrite)
                              or {"ok": false, "error"} (a name that can't be a file name).
                              {"again": true}: where it was opened from or last saved to (a file
                              elsewhere too); {"ok": false, "unnamed": true} if it never was
  POST /api/patch/open        {"name", "bundled"?}: open a patch from the library (or, bundled true,
                              one that ships with the app, bundled.py, unsaved), between frames;
                              {"ok", "name", "frame"} or {"ok": false, "error"}: nothing changed;
                              a bundled one adds "about": {"description", "guide"} (bundled.about)
  POST /api/patch/guide       {"name"}: open a bundled patch's guide (bundled.about's URL, never one
                              sent here) in the system's browser; {"ok"}
  POST /api/support/open      {"which"}: open one of Help > About's support links (support.url,
                              never a URL sent here) in the system's browser; {"ok"}
  POST /api/patch/new         {}: start a new, empty patch (Host.new_patch); {"ok", "frame"}
                              The running patch is still kept as last_patch.json (settings.py)
  POST /api/full_screen/check {"display"}: {"ok", "name", "ui"}: the display a Full Screen's
                              display names, and whether the app's own window is on it
  POST /api/edit              {"edits": [...], "outputs"?}: live edits to the running patch (edits.py), applied
                              together between frames (Host.apply_edits); {"ok", "frame", "added":
                              the ids of the instances it added} (the frame: in every frame after
                              it) or {"ok": false, "error"}: nothing changed. A batch that gives
                              a box a position pins the boxes without one where they are drawn
                              (node_graph.pins), so they don't move below it.
                              [{"op": "undo"}] or [{"op": "redo"}]: the node graph's Undo and Redo
                              (graph_history.py; state's "history" names their steps). "outputs":
                              true on one made in the Outputs window: a step of that window's Undo,
                              [{"op": "outputs_undo"}] and [{"op": "outputs_redo"}] (outputs_undo.py),
                              whose answer adds "stepped": {"ids": the Viewport Outs changed, "what":
                              the node graph's step taken, "passed": one that couldn't be}
  POST /api/output/add        {"picture": [instance, output], "over": "screen" or one of
                              sends.FEEDS, "screen": {"name", "x", "y", "width", "height"} for a
                              screen, {} for a window}: + Add output (new_output.py, #975): a Viewport
                              Out, wired and placed, one Undo -> {"ok", "id", "frame"}
  POST /api/output/place      {"id": a Full Screen's}: Place on canvas, a Viewport Out in its place
                              on the same display (new_output.place_edits), one Undo ->
                              {"ok", "id", "frame"}
  POST /api/map_pointer       {"id", "at": [x, y] or null}: the Outputs window's mouse over that
                              Mapping's Output view, as shares of its output, for edit mode to
                              draw on the wall (Host.map_pointer, #962); null: gone. Taken at
                              the start of the next frame: {"ok"}
  POST /api/edit_lock         {"locked"}: lock editing on air, or unlock it until the Outputs have
                              gone off air (edit_lock.py): {"ok", "edit_lock"}. While it is locked,
                              whatever would rebuild the running patch is refused: such an edit,
                              another patch, a canvas size, a Quality that changes the wires
  POST /api/scan              a camera-mapping scan (#342, scanner.py): {"action": "start", "mapping",
                              "camera", "ptz"?, "surface"?, "region"?} (Host.start_scan: lights all the
                              output, a region of it or a surface's part), {"action": "cancel"} or {"action":
                              "status"} -> {"ok", "scan": its status or null} or {"ok": false, "error"};
                              the calibration pane's (#343; "surface"?: its own scan, else the whole
                              output's): {"action": "info", "mapping"} -> {"ok",
                              "info": Host.scan_info or null}; {"action": "detect", "mapping"} ->
                              {"ok", "quad"} (the printed corner markers); {"action": "apply",
                              "mapping", "surface", "quad", "rows"?, "cols"?} -> {"ok", "frame"}
  GET  /api/scan/view.png     ?mapping=<id>&surface=<id>?: its kept scan's picture, decoded parts tinted (Host.scan_view)
  POST /api/scan              several projectors (#363): {"action": "set", "projectors": [keys: "<Mapping
                              id>" or "<Mapping id>/<surface id>"], "camera", "ptz"?, "resume"?, "together"?}
                              (Host.start_scan_set); {"action": "coverage", "projectors"} -> {"ok",
                              "coverage": Host.scan_coverage}; {"action": "apply_all", "projectors", "quad",
                              "target"?, "rows"?, "cols"?, "blend"? auto | soft | map}: one target
                              across them (Host.apply_across) -> {"ok", "frame", "surfaces", "blend",
                              "overlaps", "outside", "warnings"}; {"action": "blend", "projectors"}:
                              blend maps for their overlaps as they are (Host.blend_maps) -> {"ok",
                              "frame", "mappings"}; {"action": "clear_blend", "mappings": [ids]}
                              (Host.clear_blend) -> {"ok", "frame", "mappings"}
  GET  /api/scan/coverage.png ?projectors=<key>,<key>: their coverage (Host.coverage_view)
  GET  /api/scan/markers.png  the printed corner markers' page (scan.marker_sheet)
  GET  /api/canvas/overlap.png ?picture=<instance id>&v=<stamp>: All outputs' Overlap
                              picture of that input picture (Host.overlap; picture empty: the
                              surfaces taking nothing), grey: each pixel's value 64 × how many
                              Mappings show it (255: 4 or more); hide=<id>,<id>: Mappings left out (the
                              window's hidden ones, #465); v, the page's stamp of the regions it shades, is not read
  POST /api/mapping           a Mapping's mapping files (mapping.py, .lsmap in the settings folder's
                              mappings folder): {"action": "list"} -> {"ok", "names"}; {"action":
                              "save" | "load", "instance", "name"} -> {"ok", "name", "frame"};
                              {"action": "identify"}: each screen's number on it -> {"ok"};
                              {"action": "blend_plan", "ids", "columns", "rows", "overlap"? |
                              "overlap_px"?, "footprints"?, "align"?}: what the blend helper would do -> {"ok", "plan"}
  POST /api/graph/tidy        {}: lay out every box of the node graph (node_graph.tidy) as one
                              live edit, one undo step ("Tidy"); {"ok", "frame", "positions"}
  POST /api/graph/copy        {"ids"}: Copy (node_graph.copy_text): {"ok", "text"}, the boxes as
                              the clipboard's JSON text (looks.cut), or {"ok": false, "error"}
  POST /api/graph/paste       {"text", "at"?: [x, y], "inputs"?: bool, "group"?: a Group's id, the copies
                              joining it (pasted inside an opened Group)}: Paste that text as one live
                              edit (node_graph.paste); {"ok", "frame", "ids"} or {"ok": false,
                              "error"}: nothing changed (text that isn't boxes, say)
  POST /api/graph/duplicate   {"ids", "group"?}: Duplicate those boxes (node_graph.duplicate) as one live edit;
                              {"ok", "frame", "ids"} or {"ok": false, "error"}
  POST /api/values            Copy settings and Paste settings (instance_values.py, #866): {"action":
                              "copy", "instance"} -> {"ok"}; {"action": "paste", "instances": [ids]} ->
                              {"ok", "pasted", "skipped", "message"} (Host.paste_settings), one undo
                              step; or {"ok": false, "error"}: nothing changed. With "instance" and
                              "param", one parameter's: copy -> {"ok"}; paste -> {"ok", "note"}
                              (Host.paste_parameter)
  POST /api/groups            the Group library (group_library.py: the settings folder's Groups
                              folder; App.groups): {"action": "list" | "save" | "place" | "export"
                              | "import" | "delete", ...}: save a Group ({"group", "name",
                              "description"?, "replace"?}; one undo step), place one ({"name" or a
                              Group file's "text", "at"?, "on"?: a wire's [instance, input], "into"?:
                              an input port) as one live edit, a Group file's text to export or
                              import; {"ok", ...}, {"ok": false, "exists"} (the page asks, then sends
                              replace) or {"ok": false, "error"}: nothing changed
  POST /api/presets           File > Export presets… and Import presets… (presets.py; App.presets_file):
                              {"action": "export"} -> {"ok", "text", "file"}; {"action": "import",
                              "text"} -> {"ok", "imported", "skipped"}: a name in use comes in
                              renamed, nothing is overwritten; {"ok": false, "error"}: nothing changed
  POST /api/layout            a change to the pane layout ({"op": ...}: layout.apply), saved in the
                              patch; {"ok", "layout"} or {"ok": false, "error"}: nothing changed
  POST /api/midi              {"port"}: read that USB MIDI port
  GET  /api/dmx[?protocol=&universe=]   the DMX pane: {"settings" (settings.read_dmx), "defaults",
                              "status": {"listening": {protocol: port}, "error"}, "monitor": that
                              universe's {"channels" (512, 0..255), "senders": [{"name", "ip",
                              "rate", "quiet"}]} (dmx.DmxIn.monitor), or None}
  POST /api/dmx               {"settings"}: keep the DMX settings (settings.write_dmx) and listen as
                              they say; {"ok", "settings"} or {"ok": false, "error"}
  GET  /api/monitor[?rev=]    the OSC monitor pane (#145, messages.ControlMonitor): {"ok", "rev",
                              "entries": the latest OSC messages and mapped MIDI and controller
                              controls, newest first, each {"t" (epoch seconds), "source" ("OSC",
                              "MIDI", "Controller", "DMX"), "from", "address", "args", "ok", "why",
                              "count"}}, or {"ok", "rev", "same": true} if rev is still the latest;
                              asking keeps it recording for messages.ControlMonitor.WATCH_SECONDS
  POST /api/monitor           {"clear": true}: empty its list; {"ok"}
  GET  /api/shaders[?q=&hidden=1&last=1&broken=1]  the Shader manager pane (shader_manager.py, #472):
                              {"ok", "shaders": the entries the words of q are found in, each
                              with "hidden", "favorite" (#473; hidden ones only with hidden=1)
                              and "last_import" (#479; only those with last=1: Last import),
                              "total": how many are listed, "hidden": how many are hidden,
                              "last_import": how many the last import brought in are listed
                              with no search (0: no filter), "folders": {kind: [[folder names],
                              ...]} (shader_sort.folders: empty ones too, #478), "broken": how
                              many the Broken list has (#475), and with broken=1 "broken_items":
                              those the words of q are found in (shader_manager.broken: each
                              {"what", "kind", "name", "file", "why", "id", "by", "retry"})}
  POST /api/shader            File > Add shader… and Paste Shadertoy shader… (App.add_shader): {"path"}: a
                              shader file on this computer; {"filename", "text", "files"?: [{"name",
                              "data": base64}]}: one picked in the page, with the files it links to; or
                              {"name", "tabs": {"Image": code, ...}, "edit"?}: Shadertoy code tab by tab;
                              {"ok", "module", "missing"?: images it reads that weren't found} or {"ok":
                              false, "error"}; {"code": <instance id>} reads back what was pasted
  POST /api/import_shaders    File > Scan and Import… (App.import_shaders): {} lists the places that hold
                              shaders; {"places": [ids]} copies those in; {"add_folder"} or
                              {"remove_folder"}: a folder to look in too, or no longer; {"ok", "places",
                              "added"} (after a copy, "copied" and "imported" too) or {"ok": false, "error"}
  POST /api/ffgl              File > FFGL plugins… (App.ffgl): {"action": "list" | "rescan" | "pick" |
                              "add_folder" | "remove_folder" | "retry" | "reload", "path"?, "instance"?};
                              {"ok", "found", "folders", "added"} or {"ok": false, "error"}
  POST /api/shader_marks      {"ids", "hidden"?, "favorite"?}: Hide / Show, Favorite / Unfavorite
                              those modules (the Shaders folder's library.json, #473); {"ok"}
  POST /api/shader_sort       Sort into folders (shader_sort.py, #478): {"op": "move", "ids", "kind",
                              "to": [folder names]} or {"op": "new" | "rename" | "remove", "kind",
                              "folder": [names], "name"? (rename's)}; {"ok"} or {"ok": false, "error"}
  POST /api/shader_delete     Delete (shader_delete.py, #477): {"ids", "dry"?: true}: to the recycle
                              bin with their companions, then rescan; dry: what would go and Used
                              by of each, and "bin": whether the drive keeps a recycle bin (a network
                              share's doesn't); {"ok", "goes": [paths], "used"?, "bin"? (dry's)} or {"ok": false, "error"}
  POST /api/shader_thumbs     {"ids"}: the Shader manager's rows shown now, whose thumbnails to render
                              (shader_thumbs.py, #474): {"ok", "thumbs": {id: {"key"} | {"error"} |
                              {} (not yet) | {"none": true}}, "paused": an Output is on air, so
                              none renders}; ask again while some aren't yet (an ask lapses)
  GET  /api/shader_thumb/<key>.png   a thumbnail by its key (404: none)
  GET  /api/used_by?id=       Used by (used_by.py, #476): what uses that module, {"ok", "patches",
                              "groups", "presets" (names), "running" (the running patch has it),
                              "text": the details' line, "warning": Delete's (#477), "" if unused}
  GET  /api/narrowed_ranges   Edit > Copy narrowed ranges (narrowed_ranges.py, #907): {"ok", "text":
                              a line for each parameter whose Min/Max the running patch narrows, "" for none}
  GET  /api/audio[?devices=1] the Audio pane: {"settings" (settings.read_audio), "defaults",
                              "devices" (audio.devices: inputs, then output devices, kind
                              "output"; only with devices=1, else None), "status": {"capturing",
                              "samplerate", "error"}, "meters": {"level", "low", "mid", "high"},
                              each the peak since the last ask (audio.AudioIn.meters)}
  POST /api/audio             {"settings"}: keep the Audio settings (settings.write_audio) and
                              capture as they say; {"ok", "settings"} or {"ok": false, "error"}
  POST /api/midi/learn        {"address", "args"?, "value"?}: MIDI learn (midimap.py) for that parameter
                              or Trigger (args: what a Trigger such as a Router's look is fired
                              with), or with "value" for a button setting that value (a Router's
                              input buttons); {"address": null} stops learning, as do Esc on the
                              page and midimap.LEARN_TIMEOUT seconds unbound; {"ok"} or
                              {"ok": false, "error"}
  POST /api/midi/clear        {"address", "args"?, "value"?, "kind"?}: remove the mappings to it, or
                              with kind "midi" or "dmx" only that one (MidiMap.clear); {"ok"}
  POST /api/midi/pad          {"address", "args"?, "value"?, "deadzone"?, "invert"?, "mode"?}: change
                              the game controller axis mapped to it (MidiMap.set_pad, #275); {"ok"}
                              or {"ok": false, "error"}
  POST /api/midi/dmx          {"address", "args"?, "value"?, "protocol"?, "universe"?, "channel"?,
                              "fine"?}: change the DMX channel mapped to it, or map one, typed (the
                              DMX pane's mappings list: MidiMap.set_dmx, #596); {"ok"} or {"ok":
                              false, "error"}
  POST /api/last_preview      {"instance"}: the instance clicked (Host.choose_preview): Viewers
                              following the last Preview show it; {"ok"} or {"ok": false, "error"}
  POST /api/select            {"instance", "show"?}: a box selected in a node graph (App.select): the last
                              Preview too, and the Parameters pane's tab shows (a Mapping's:
                              the Outputs window's; a Matrix's: the Matrix pane's; "show": false,
                              as a click in that window sends: no tab changes); state's
                              "selection" ({"instance", "n"}) tells every window, whose Parameters
                              pane shows that box alone; "instance": null, none selected
  GET  /api/viewers           a WebSocket: the Viewer panes' pictures and the Outputs window's
                              (viewer_feed.py has its messages); what a page shows goes in
                              Host.watch, so it runs
  GET  /api/update            the update check (updater.Updater.status): what it found, whether
                              one has finished ("checked") and "check_on_start"
  POST /api/gpu_apps/dismiss  {}: hide state's "gpu_apps" note until the app starts again; {"ok"}
  POST /api/update/check      {}: check again now (on a thread of its own); {"ok"}
  POST /api/update/settings   {"check_on_start"}: check when the app starts, or not; {"ok"}
  POST /api/update/open       {}: open the update's release page in the browser; {"ok"}
  POST /api/update/install    {}: install the update in place (the Windows exe: Updater.install_async)
                              and restart; {"ok"} or {"ok": false, "error"} (it can't be here)
  GET  /api/settings          File > Settings: {"ports": the ports kept for the next start
                              (settings.read_ports), "running": those this run uses (the HTTP
                              server's as it found one free), "from_flags": the ones the command
                              line gave this run, "defaults", "not_serving": {"oscquery",
                              "controller"}: why each can't serve on its port (one another program
                              has: tcp_port.py), of those that can't; "frame_rate": {"rate", "headroom",
                              "viewers"} (settings.read_frame_rate), "frame_rate_defaults", "rates",
                              "auto", "headroom_range", "viewer_rate_range", "fps_pinned" (a rate this run was given); "history":
                              {"budget_gb"} (settings.read_history), "history_defaults",
                              "history_range"; "quality": {"level"} (settings.read_quality),
                              "quality_default", "quality_levels": [{"id", "name", "says"}]
                              (quality.LEVELS); "blackout": {"beats"} (settings.read_blackout),
                              "blackout_default", "blackout_range"; "pulse": {"on", "host",
                              "port", "addresses"} (settings.read_pulse: tap, ÷2, ×2 and Resync
                              to Pulse, #532), "pulse_default", "pulse_status": {"sent",
                              "error", "looking_up"} or null before frames run; "touchosc": {"palette", "serve":
                              {"on", "port"}} (settings.read_touchosc: the colours not the rig's,
                              and the layout served to TouchOSC), "touchosc_serve_default",
                              "touchosc_serving": {"running", "port", "error", "clients"}
                              (touchosc_serve.py) or null before frames run; "controller": {"on",
                              "code", "editing"} (settings.read_controller: the web controller, #684;
                              and whether its pages may edit the layout, #688, which isn't kept:
                              layout_builder.AllowEditing),
                              "controller_serving": {"running", "port", "error", "urls", "clients",
                              "qrs": an SVG of each URL's QR code} (App.controller_status) or
                              null before frames run; "now_playing": {"on", "port", "code"} (settings.read_now_playing:
                              the read-only page, #905), "now_playing_default", "now_playing_serving": {"running",
                              "port", "error", "urls", "viewers", "qrs", "timers": [{"name", "urls", "qrs"}], each Countdown's
                              stage timer} (App.now_playing_status) or null; "touchosc_rig":
                              the rig's (touchosc_palette.rig); "interface": {"size"}
                              (settings.read_interface), "interface_sizes";
                              "input_switches": {"midi", "osc", "dmx"} (settings.read_inputs);
                              "thumbnails": {"on_air"} (settings.read_thumbnails), "thumbnails_default",
                              "full_screen": {"spare"} (settings.read_full_screen), "full_screen_default";
                              "osc_names": {"use_0_3"} (settings.read_osc_names), "osc_names_default";
                              "shaders_folder": {"path", "default", "set"} (Host.shaders_folder),
                              or null without one}
  POST /api/shaders_folder    {"path", "move"}: keep shaders and plugins in that folder ("": the
                              default), moving what the old one holds there (move) or not, and
                              look for them there (Host.set_shaders_folder); {"ok", "root", "moved",
                              "left", "shaders_folder"} or {"ok": false, "error"}
  POST /api/first_run/dismiss {}: the first-run note doesn't come back (first_run.dismiss); {"ok"}
                              or {"ok": false, "error"} (the settings folder couldn't be written)
  POST /api/address_note/dismiss {}: nor does the one on 0.4's OSC addresses (address_note.dismiss), likewise
  POST /api/controller/editor {}: the layout editor's page, for its window on this computer (layout_editor):
                              {"ok", "url"}
  POST /api/controller/window {}: the same for the Controller window, which only plays (controller_window)
  POST /api/controller/code   {}: the web controller pairs with a fresh code, kept, and closes the
                              pages paired with the old one; {"ok", "controller", "controller_serving"}
  GET  /api/now_playing       the running Media and their times (now_playing.Reader.read): {"age", "lines"}
  POST /api/now_playing/code  {}: a fresh code for the Now playing page's link; {"ok", "now_playing", "now_playing_serving"}
  POST /api/settings          {"ports": {"http", "osc", "feedback", "rtpmidi", "oscquery", "controller"}, "frame_rate": {"rate",
                              "headroom", "viewers"}, "history": {"budget_gb"}, "quality": {"level"},
                              "blackout": {"beats"}, "pulse": {"on", "host", "port", "addresses"},
                              "interface": {"size"},
                              "touchosc": {"palette"?, "serve"?},
                              "input_switches": {"midi"?, "osc"?, "dmx"?}, "thumbnails": {"on_air"},
                              "full_screen": {"spare"},
                              "osc_names": {"use_0_3"},
                              "controller": {"on"?, "editing"?}, "now_playing": {"on"?, "port"?}} (any of them):
                              keep the ports for
                              the next start (settings.write_ports), run at the frame rate from the
                              next frame (settings.write_frame_rate), hold the modules' histories
                              to the budget (settings.write_history) and draw at the Quality
                              (Host.set_quality) and fade the Blackout over those beats
                              (Host.set_blackout) and send tap, ÷2, ×2 and Resync to Pulse so,
                              at once (Host.set_pulse) and show the page at the Interface size (View >
                              Interface size, #406: settings.write_interface; every window's page
                              follows state's "interface") and colour the exported TouchOSC layout so, and serve it to
                              TouchOSC or stop, at once (settings.write_touchosc, #583), and turn
                              mapped MIDI, OSC and DMX input on or off, at once (View > MIDI input,
                              OSC input and DMX input, #580, #596: settings.write_inputs; a switch
                              left out stays as it is), and update the thumbnails while an Output
                              is on air or not, from the next frame (settings.write_thumbnails), and send
                              by the OSC addresses of 0.3 or by those of now, at once (settings.write_osc_names),
                              and serve the web controller or stop, at once (settings.write_controller), and the
                              Now playing page (settings.write_now_playing);
                              {"ok", "ports", "frame_rate", "history", "quality", "blackout", "pulse",
                              "interface", "touchosc", "input_switches", "thumbnails", "full_screen", "osc_names",
                              "controller", "controller_serving", "now_playing", "now_playing_serving"} or {"ok": false, "error",
                              "field": the one refused, when it is one}, keeping nothing
  GET  /api/keys              File > Settings > Keys (#454): every Action's keys under its Scope
                              (keys.page)
  POST /api/keys              {"op": "add"|"clear"|"family"|"reset"|"reset_all", "action",
                              "binding", "old", "move"}: one edit (keys.edited; reset_all
                              Mouse navigation's too), or {"op": "mouse", "choice", "option"
                              (null: the Profile's)}: a Mouse navigation choice (#455), or {"op":
                              "profile", "profile"}: the Profile (#456), or {"op": "import",
                              "text": a keys file}: all of them replaced (#457; the answer adds
                              "fell_back", "skipped"), kept in settings (keys.json: only the
                              changes from the Profile, never the patch) and in use at once in
                              every window (App.keys_edit); {"ok", "keys", "table"}, or {"ok":
                              false, "taken": {...}, "error": "... Move it here?"}, or {"ok":
                              false, "error"}. {"op": "export"}: {"ok", "text", "file"}, a keys
                              file (#457), changing nothing
  POST /api/quit              stop the app (the window closes)
"""
import base64
import functools
import importlib.util
import io
import json
import logging
import os
import queue
import re
import socket
import socketserver
import threading
import time
import urllib.parse
import weakref
import webbrowser
import zlib
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer

from PIL import Image

from . import address_note
from . import audio_host
from . import background
from . import bundled
from . import canvas_wizard as canvas_wizard_module
from . import combine as combine_module
from . import controller_flag
from . import controller_layout
from . import cues
from . import devices
from . import first_run
from . import fonts as fonts_module
from . import groups
from . import history as history_module
from . import keys
from . import layout
from . import layout_tree
from . import logfile
from . import mapping as mapping_module
from . import menu
from . import mesh as mesh_module
from . import node_graph
from . import now_playing
from . import outputs_undo
from . import page_source
from . import page_state
from . import patch as patch_file
from . import performance_marks
from . import qr
from . import quality
from . import scan as scan_module
from . import screens
from . import settings
from . import shader_delete
from . import shader_folders
from . import shader_manager
from . import shader_sort
from . import shader_sources
from . import shader_thumbs as shader_thumbs_module
from . import short_labels
from . import stall
from . import store
from . import support
from . import touchosc_export
from . import touchosc_palette
from . import used_by
from .advertise import Advertiser
from .advertise import service_name
from .audio import AudioIn
from .audio_host import AudioInService
from .blackout import BEATS_RANGE as BLACKOUT_BEATS
from .bus_router import BUS_NAMES
from .bus_router import BUSES
from .bus_router import is_bus_router
from .clock import MAX_BEATS_PER_BAR
from .clock import SOURCE_NAMES as CLOCK_NAMES
from .collector import Collector
from .compositor import is_compositor
from .controller_feed import ControllerFeed
from .countdown import LABELS as COUNTDOWN_LABELS
from .countdown import CountdownService
from .dmx import DmxIn
from .dmx import group_name as dmx_group
from .feedback import FEEDBACK_PORT
from .feedback import OscFeedback
from .frame_log import NAME as FRAME_LOG
from .frame_log import FrameLog
from .gamepad import GamepadInput
from .gpu_apps import GpuApps
from .graph import STAGE_WHITE
from .group_library import GroupExists
from .group_library import parse as parse_group
from .host import BEATS_PER_BAR
from .host import BLACKOUT_ADDRESS
from .host import CANVAS_ADDRESS
from .host import CLOCK_PRIORITY
from .host import COPY_TO_ADDRESS
from .host import DEFAULTS_ADDRESS
from .host import FILTER_ADDRESS
from .host import FILTER_SET_ADDRESS
from .host import FULL_SCREEN_TOGGLE
from .host import LINK_ADDRESS
from .host import LOOK_ADDRESS
from .host import MAX_CANVAS
from .host import MEASURE_SEND
from .host import MEASURE_TRIGGER
from .host import PARAM_ADDRESS
from .host import PICK_ADDRESS
from .host import PRESET_ADDRESS
from .host import PTZ_ADDRESS
from .host import QUANTIZE_ADDRESS
from .host import QUANTIZE_SHORT
from .host import RESTART_ON_BAR
from .host import SALVO_ADDRESS
from .host import STAGE_WHITE_ADDRESS
from .host import STAGE_WHITE_RANGE
from .host import SWAP_ADDRESS
from .host import SWAP_WITH_ADDRESS
from .host import TAP
from .host import Host
from .host import armable
from .host import canvas_size
from .layout_builder import AllowEditing
from .layout_builder import Builder
from .layout_builder import Locked
from .link_clock import open_session as open_link_session
from .live import AUTO
from .live import FPS
from .live import RATES
from .live import AutoRate
from .live import FrameCost
from .live import FrameMeter
from .live import fps_readout
from .live import run_live
from .manifest import BYPASS
from .manifest import HISTORY_PRECISION
from .manifest import QUANTIZE_LABELS
from .matrix import CONFIRM
from .matrix import MAX_CELL
from .matrix import MAX_LABEL
from .matrix import MAX_SALVO_NAME
from .matrix import is_matrix
from .media_host import MediaService
from .midi import RTPMIDI_PORT
from .midi import RtpMidiServer
from .midi import UsbMidiInput
from .midi import rtpmidi_source
from .midi import usb_midi_source
from .midimap import learnable
from .modulators import DIVISIONS
from .modulators import FOLLOW_RANGE
from .modulators import FOLLOWER_SETTINGS
from .modulators import FREE_HZ
from .modulators import GAIN
from .modulators import LFO
from .modulators import LFO_SETTINGS
from .modulators import RESTARTS
from .modulators import SCALE
from .modulators import SHAPE_NAMES
from .modulators import SHAPES
from .modulators import START
from .modulators import WINDOW
from .modulators import WINDOW_DEFAULT
from .now_playing import Reader
from .now_playing_page import NowPlayingPage
from .now_playing_page import timer_url
from .old_names import Names
from .osc import ADDRESS_HELP
from .osc import OSC_PORT
from .osc import OscServer
from .oscquery import OSCQUERY_PORT
from .oscquery import OscQueryServer
from .params import to_norm
from .preview import Previews
from .ptz import PtzService
from .receives import SYSTEMS as RECEIVE_SYSTEMS
from .sends import SYSTEMS
from .sends import feed_labels
from .sends import video_system
from .served_layout import ServedLayout
from .services import FullScreenService
from .services import NdiService
from .services import SourceService
from .shader_thumbs import ShaderThumbs
from .text_plus import TextPlusService
from .thumbs import THUMB_SETTLE
from .thumbs import Thumbnails
from .touchosc_serve import SERVICE as TOUCHOSC_SERVICE
from .touchosc_serve import TouchOscServer
from .touchosc_serve import patch_signature
from .touchosc_serve import txt as touchosc_txt
from .updater import Updater
from .version import APP_VERSION
from .viewer_feed import GpuReadback
from .viewer_feed import ViewerFeed
from .viewer_feed import accept_key
from .viewer_feed import mapping_pictures
from .viewers import FOLLOWS_LABELS
from .viewers import is_viewer
from .web_controller import PORT as CONTROLLER_PORT
from .web_controller import WebController
from .web_controller import editor_url
from .web_controller import player_url
from .window import TITLE

HERE = os.path.dirname(os.path.abspath(__file__))
TOUCHOSC_URL = "/touchosc/MagicLumenSynth.tosc"                  # the TouchOSC layout (#79)
TOUCHOSC_LAYOUT = os.path.join(HERE, "touchosc", "MagicLumenSynth.tosc")
PATCHES = used_by.PATCHES       # the Patches library, in the settings folder
HTTP_PORT = 8775
NO_GL_ERROR = "MagicLumenSynth isn't drawing: it was started with --no-gl"   # App(draw=False)
PORT_TRIES = 20
PREVIEW_FPS = 15
COST_KEPT = 600         # seconds the Canvas wizard trusts what a frame cost at another canvas
THUMB_BOX = (240, 135)          # each instance's thumbnail fits this
THUMBS_CATCH_UP = 8             # thumbnails a preview frame at most, while an Output is on air, of
                                # instances that have none yet (a patch opened, a module added)
OVERLAP_STEP = 64               # an Overlap picture PNG's grey a Mapping (App.overlap_png; the page divides by it)
PASTE_COMPILE_WAIT = 120        # seconds Paste Shadertoy shader waits for a paste to compile (a big one, a slow driver)
FULL_PREVIEW_HOLD = 2.0         # seconds an Output's full preview is read after its page last asked
FULL_KEY = "full:"              # the previews' key of an Output's full preview: "full:<id>"
CANVAS_SIZES = [[1280, 720], [1920, 1080], [2560, 1440], [3840, 2160], [1080, 1920]]   # Edit > Canvas size; any
                                # other, up to what the card draws a side, under Custom… (App.max_canvas)
CONTROL_ADDRESSES = {           # the control addresses the page sends to (the Host's)
    "param": PARAM_ADDRESS, "tap": TAP, "beats_per_bar": BEATS_PER_BAR, "quantize": QUANTIZE_ADDRESS, "clock_priority": CLOCK_PRIORITY,
    "restart_on_bar": RESTART_ON_BAR,                                 # <1|0> (#529)
    "link": LINK_ADDRESS, "measure_send": MEASURE_SEND,               # <name> <1|0>
    "measure_trigger": MEASURE_TRIGGER,         # + add/set/remove (Host._measure_trigger)
    "fullscreen_toggle": FULL_SCREEN_TOGGLE,                          # Ctrl+Shift+D
    "blackout": BLACKOUT_ADDRESS,                                     # Ctrl+Shift+B; [<1|0>]
    "stage_white": STAGE_WHITE_ADDRESS,
    "canvas": CANVAS_ADDRESS,                                         # <width> <height>
    "preset_save": PRESET_ADDRESS.replace("{action}", "save"),        # {instance} to fill in
    "preset_recall": PRESET_ADDRESS.replace("{action}", "recall"),
    "salvo_save": SALVO_ADDRESS.replace("{action}", "save"),          # a Matrix's: {instance} to fill in
    "salvo_load": SALVO_ADDRESS.replace("{action}", "load"),
    "filter": FILTER_ADDRESS,                                         # a Matrix's: {instance}, {output}; <n> <1|0>
    "filter_set": FILTER_SET_ADDRESS,                                 # {instance}, {action}; <name>
    "ptz": PTZ_ADDRESS,                                                   # a PTZ's: {instance}, {action}
    "swap": SWAP_ADDRESS,                                                   # {instance}: a Group; <name>
    "copy_to": COPY_TO_ADDRESS, "swap_with": SWAP_WITH_ADDRESS,             # {instance}; <other> (#144)
    "defaults": DEFAULTS_ADDRESS,                                           # {instance}: Reset to defaults
    "look": LOOK_ADDRESS, "look_save": LOOK_ADDRESS + "/save",             # deprecated: <input> <name>
    "pick": PICK_ADDRESS}                                                    # <x> <y>: a Tracker's dye
log = logging.getLogger("lumensynth.app")


def _instance_ids(graph):
    """A patch's instance ids, which tell the Canvas wizard's measurements of one patch from
    another's (App.cost_at)."""
    return frozenset(graph.instances) if graph is not None else frozenset()


def needs_host(method):
    """An App method that answers {"ok": false, "error", "frame"} while there is no Host (no GL
    here), and is otherwise called with the Host."""
    @functools.wraps(method)
    def call(self, *args, **kwargs):
        host = self.host
        if host is None:
            return {"ok": False, "error": self.host_error, "frame": self.frame}
        return method(self, host, *args, **kwargs)
    return call


def learning_state(midi_map):
    """What MIDI learn is waiting to bind, as the page reads it: the target, its args or value,
    and the seconds left before it gives up (midimap.LEARN_TIMEOUT)."""
    learning = midi_map.learning
    left = max(0.0, learning.until - midi_map.clock()) if learning else None
    return {"learning": learning.target if learning else None,
            "learning_args": learning.args if learning else [],
            "learning_value": learning.value if learning else None,
            "learning_left": None if left is None else round(left, 1)}


def parameter(p, value, values=None):
    """A parameter as the page shows it: its manifest fields, its value, and its 0..1 position
    (a float's along its curve over its Range: "range", with the manifest's as "full_range");
    with the instance's Values, whether it can take a modulator and, if it has one, its settings
    and its value as modulated now ("live"; a rate's speed)."""
    out = {"id": p.id, "type": p.type, "unit": p.unit, "group": p.group, "value": value,
           "default": p.default, "rate": p.rate, "follows": p.follows, "tip": p.tip,
           "shown_by": ({"parameter": p.shown_by[0], "in": list(p.shown_by[1])} if isinstance(p.shown_by, tuple)
                        else p.shown_by),
           **({"name": p.name} if p.name else {}), **({"hidden": True} if p.hidden else {}),
           **({"multiline": True} if p.multiline else {})}
    span = values.range(p) if values is not None and p.type == "float" else p.range
    if values is not None:
        if p.follows:
            out["following"] = p.id not in values.overrides     # never set here: it is the host's
        out["modulatable"] = values.modulatable(p)
        mod = values.mods.get(p.id)
        if mod is not None:
            live = values.modulated(p)
            out.update(mod=mod.shown(), live=live)
            if p.type == "float":
                out["live_norm"] = float(to_norm(p, live, span))
    if p.type == "float":
        out.update(range=list(span), full_range=list(p.range), curve=p.curve, norm=float(to_norm(p, value, span)),
                   whole=p.whole, per_bar=p.per_bar)    # its text box's step; a rate's bars a turn (#279)
    if p.type == "choice":
        out["choices"] = list(p.choices)
        if p.retired_choices:
            out["retired_choices"] = list(p.retired_choices)     # listed only while selected
    if p.type == "trigger":
        out["quantize"] = p.quantize        # a mode, or the choice parameter that picks it
        if p.fade is not None:              # an Auto: the float it fades, the choice of its beats
            out["fade"] = {"parameter": p.fade[0], "beats": p.fade[1]}
    return out


def _history_memory(host, inst):
    """What the page shows beside a module's history precision: the GPU memory its histories hold,
    with how long a history that follows a parameter is (frames, and seconds at the frame rate
    set in Settings, unless that is auto); or, holding none (refused, or not run yet), what they
    need, and whether that is over the budget."""
    g = host.graph
    held = sum(r.bytes for r in list(inst.histories.values()))     # a copy: the frame thread changes it
    if not held:
        need = g.history_need(inst)
        over = g.history_used + need > g.history_budget
        return f"needs {history_module.readable(need)}" + (": over the budget" if over else "")
    lengths = [h.length(g.values(inst)) for h in inst.manifest.history if not isinstance(h.frames, int)]
    if len(lengths) != 1:
        return history_module.readable(held)
    rate = host.frame_rate["rate"]
    seconds = (", " + f"{lengths[0] / rate:.1f}".rstrip("0").rstrip(".") + f" s at {rate} fps"
               if isinstance(rate, int) else "")
    return f"{history_module.readable(held)}: {lengths[0]} frames{seconds}"


def _status_memory(mem):
    """The status line's history memory: {"used", "budget" (bytes), "kept_by", "text"}; the text is
    empty while no module keeps history."""
    text = (f"history {history_module.readable(mem['used'])} of {history_module.readable(mem['budget'])}"
            if mem["kept_by"] else "")
    return {"used": mem["used"], "budget": mem["budget"], "kept_by": mem["kept_by"], "text": text}


def _shape(m):
    """What of a plugin module's parameters the plugin can change as it runs (labels, visibility,
    an option's elements: ffgl_host.py), as a string: the page rebuilds the module when it changes."""
    return "|".join(f"{p.id}:{p.name}:{int(p.hidden)}:{','.join(p.choices)}" for p in m.parameters)


def _exclusive(sock):
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):          # Windows
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)


def port_free(port):
    """Whether no one has the TCP port on any interface. Windows lets 127.0.0.1:port bind while
    another app (Magic Moire Studio) holds it on 0.0.0.0, so the wildcard is what is tried."""
    with socket.socket() as s:
        _exclusive(s)
        try:
            s.bind(("0.0.0.0", port))
        except OSError:
            return False
    return True


class _Server(ThreadingHTTPServer):
    """Takes its port alone: Windows' SO_REUSEADDR (Python's default for HTTP servers) would let
    two apps bind the same port. Binding doesn't look up the computer's name, as HTTPServer's
    does (socket.getfqdn): where the name lookup gets no answer (GitHub's macOS runners) that
    held start-up past 30 s."""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        _exclusive(self.socket)
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


# Posts that change nothing a poll's slow parts are built from (page_state.py): a control message tells
# the host's listeners itself (Host.revision), and the rest only ask (some every half second).
ASKING_POSTS = frozenset({"/api/control", "/api/shader_thumbs", "/api/full_screen/check", "/api/graph/copy",
                          "/api/map_pointer"})
PAGE_JOB = "building the page's state"                  # the jobs (background.py), as the frame log names them
LAYOUT_JOB, LAYOUT_MOST = "making the controllers' layout", 1.0     # (seconds it gives way for at most: nothing
                        # else is sent to the web controllers meanwhile)
SIGNATURE_JOB = "looking whether the controllers' layout changed"
SIGNATURE_EVERY = 10.0   # seconds between looks at the whole patch for it, with nothing said to have changed
DMX_MEASURES = "dmx/"    # DMX channels' Measurements (dmx.measure_name): not in /api/state's list


def _page_mapping(state):
    """A Mapping's state (Host.mapping) as the page is sent it: its blend map's picture left out."""
    return dict(state, mapping=mapping_module.for_page(state["mapping"]))


def _keys(projectors):
    """A scan set's projector keys from JSON (a list) or a query ("a,b")."""
    if isinstance(projectors, str):
        projectors = projectors.split(",")
    return [str(k) for k in (projectors or []) if str(k)]


def _follows_label(viewer):
    """What a Viewer's pane says it follows (Host.viewers' entry): the Output's name for one
    following an Output, else its choice's label; its wire, saying so, when that Output is gone."""
    if viewer["output"] is not None:
        return viewer["output"]["name"]
    if viewer["lost"] is not None:
        return f"its wire (no Output {viewer['lost']})"
    return FOLLOWS_LABELS["its_wire" if viewer["follows"] == "output" else viewer["follows"]]


class App:
    def __init__(self, folder, size, port=HTTP_PORT, osc_port=OSC_PORT, feedback_port=FEEDBACK_PORT,
                 rtpmidi_port=RTPMIDI_PORT, fps=None, patch=None, draw=True, advertise=True,
                 port_flags=(), window=False, dmx_ports=None, projector_windows=False, oscquery_port=OSCQUERY_PORT,
                 hold_clock=False, controller_port=CONTROLLER_PORT):
        """folder: the settings folder; size: the canvas of a patch that doesn't set one;
        patch: a patch file to open instead of the last one; draw False (--no-gl): no Host at
        all, as on a computer without GL 3.3, to check the window where drawing can't be;
        advertise False (--no-advertise): don't list the OSC port and OSCQuery on the network
        (advertise.py); oscquery_port: the OSCQuery server's (oscquery.py; 0: any free one);
        controller_port: the web controller's, while File > Settings has it on (web_controller.py);
        window: the app will open its own window, so a Full Screen restored on that window's
        display starts switched off (Host.guard_full_screens);
        fps: a frame rate for this run, else File > Settings' (settings.read_frame_rate);
        dmx_ports: {"artnet", "sacn"} ports to listen for DMX on, for this run (dmx.DmxIn);
        projector_windows: the Mappings may open projector windows (projectors.py): the app has
        screens (its window, or the page in a browser), not --no-window's tests and dev;
        hold_clock (--hold-clock): the master clock stays on its first beat (MasterClock.held),
        so a test can press a quantized Take and see it wait, however slow the computer
        (scoobiekw/MagicLumenSynth#421)."""
        self.folder, self.size, self.patch_path = folder, size, patch
        first_run.settle(folder)                # before the last patch is kept: a folder from before the note
        address_note.settle(folder)             # likewise: a folder from an earlier version
        self.fps_pinned = fps                   # a frame rate for this run (tests), else the setting
        kept = settings.read_frame_rate(folder)     # File > Settings' (the Host's, once it is made)
        self.interface = settings.read_interface(folder)    # View > Interface size (#406)
        self.thumbnails = settings.read_thumbnails(folder)  # File > Settings > Thumbnails
        self.thumbs_paused = False      # no thumbnails now: an Output is on air (_preview_sizes)
        self._thumbs_new = {}           # instance id -> when first seen without a thumbnail, while paused
        self._thumbs_asked = set()      # the instances read back once while paused (a Viewer gives none)
        self.input_switches = settings.read_inputs(folder)  # View > MIDI input, OSC input (#580)
        try:
            settings.migrate_mouse(folder)      # #260's View > Background drag: Mouse navigation's now (#455)
        except OSError as e:
            log.warning("couldn't move mouse.json's background drag into keys.json: %s", e)
        kept_keys = settings.read_keys(folder)
        keys.current.set(kept_keys["changes"], kept_keys["mouse"], kept_keys["profile"])   # File > Settings > Keys (#454-#456)
        self._keys_lock = threading.Lock()
        self.auto_rate = AutoRate()             # the Automatic frame rate's choice (live.py)
        self._auto = False                      # whether Automatic chose the last frame's rate
        self.fps = fps or (FPS if kept["rate"] == AUTO else kept["rate"])     # the rate now
        self.draw = draw
        self.hold_clock = hold_clock
        self.window = window
        self.projector_windows = projector_windows
        self.advertiser = Advertiser() if advertise else None
        self.ports = {"http": port, "osc": osc_port, "feedback": feedback_port, "rtpmidi": rtpmidi_port,
                      "oscquery": oscquery_port, "controller": controller_port}
        self.port_flags = set(port_flags)       # the ports the command line gave (File > Settings' are the rest)
        self.stopped = threading.Event()        # set: the app is stopping (the window closes)
        self._ready = threading.Event()
        self.host = None
        self.host_error = None                  # why there is no Host (no GL 3.3 here)
        self._shaders = None                    # the Shader manager's list: ((the registry, its revision, folder), entries)
        self._broken = None                     # and its Broken list (#475): ((registry key, the errors kept), items)
        self._thumb_keys = None                 # and the thumbnails' keys of its entries: (registry key, {id: key})
        self._shader_folders = None             # and its folders (#478): ((the registry, its revision, folder, _sorted), folders)
        self._sorted = 0                        # counts the Shader manager's sorts (#478): its folders are listed again
        self._used_by = None                    # the Shader manager's Used by index (used_by.Index), made when first asked
        self._used_by_lock = threading.Lock()   # one made at a time, whichever page asks
        self.session = self.osc = self.feedback = self.rtpmidi = self.usb_midi = self.dmx = self.audio = None
        self.gamepad = None
        self.oscquery = None
        self.web_controller = None              # the web controller (web_controller.py, #684), once frames run
        self.now_playing = Reader(lambda: self.host)    # the running Media, read once for the pane and every viewer (#905)
        self.now_playing_page = None            # the read-only page of them (now_playing_page.py), once frames run
        self.allow_editing = AllowEditing()     # File > Settings > Web controller > Allow editing: off as the app starts (#844)
        self.touchosc_server = None             # the layout served to TouchOSC (touchosc_serve.py), while on
        self.dmx_ports = dmx_ports              # DMX in's ports for this run, else 6454 and 5568
        self.frame = 0                          # frames run
        self.watchdog = stall.Watchdog("frames")     # logs every thread's stack when frames stall (#429)
        self.meter = FrameMeter(self.fps, headroom=kept["headroom"])   # the fps it runs at (live.py)
        self.cost = None                        # live.FrameCost, once the frames run (the Canvas wizard)
        self.cost_at = {}                       # (w, h): (GPU ms there, the patch's instance ids, when) (_remember_cost)
        self._epoch = time.perf_counter()
        self._jobs = queue.Queue()              # work for the frame thread: [(fn, answer queue)]
        self._images = {}                       # preview key -> (uint8 array, frame)
        self._png = {}                          # preview key -> (frame, PNG bytes)
        self._full_until = {}                   # Output id -> until when its full preview is read
        self.thumbs = Thumbnails()              # which thumbnails to read back (they are static)
        self.shader_thumbs = ShaderThumbs(folder)   # the Shader manager's (#474), one a frame at most
        self.patches = store.Library(os.path.join(folder, PATCHES))
        self.patch_name = None                  # the running patch's name in the library, if it has one
        self.patch_file = None                  # or the file elsewhere it was opened from or saved to
        self._kept_opened = 0                   # Host.patches_opened as those were set
        self.selection = {"instance": None, "n": 0}     # the box last selected in a node graph (select)
        self.posts = 0                          # counts the pages' posts other than control messages (page_state.py)
        self._kept, self._deltas = page_state.Kept(), page_state.Deltas()   # the page's poll (poll_state)
        self._layout_shows = (None, 0.0, None)  # (what it was read under, when, what the layout shows) (served_touchosc_signature)
        self.screens = list                    # () -> [(width, height)] of the screens (window.screens)
        self.viewer_feed = ViewerFeed(self.fps, cap=kept["viewers"])     # Viewer panes' pictures (viewer_feed.py)
        self.controller_feed = ControllerFeed(self.fps)    # the web controller's Viewer pop-out (controller_feed.py)
        self.updater = Updater.for_this_app(folder)    # the update check; __main__ starts it at launch
        self.gpu_apps = GpuApps(lambda: self.host.memory.card if self.host is not None else None)    # as the updater
        self._threads = []
        self.server = None
        self.url = None

    # ------------------------------------------------------------ lifecycle
    def now(self):
        """The host's clock: seconds since the app started (what Host.set_time is given)."""
        return time.perf_counter() - self._epoch

    def start(self):
        """Start the frames (and wait for the patch to open), then serve. Raises SystemExit if
        no port is free."""
        t = threading.Thread(target=self._frames, name="frames", daemon=True)
        t.start()
        self._threads.append(t)
        self._ready.wait()
        for p in range(self.ports["http"], self.ports["http"] + PORT_TRIES):
            if not port_free(p):
                continue
            try:
                self.server = _Server(("127.0.0.1", p), _handler(self))
                break
            except OSError:
                continue
        else:
            self.stop()
            raise SystemExit(f"No free port found ({self.ports['http']}-{self.ports['http'] + PORT_TRIES - 1}).")
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        t = threading.Thread(target=self.server.serve_forever, name="http", daemon=True)
        t.start()
        self._threads.append(t)
        print(f"serving {self.url}", flush=True)

    def stop(self):
        """Stop the app (from any thread, the window's included)."""
        if self.stopped.is_set():
            return
        self.stopped.set()
        if self.server is not None:
            threading.Thread(target=self.server.shutdown, daemon=True).start()

    def wait(self):
        """Wait until stopped (Ctrl+C stops)."""
        try:
            while not self.stopped.wait(0.5):
                pass
        except KeyboardInterrupt:
            self.stop()

    def join(self, timeout=10):
        for t in self._threads:
            t.join(timeout)
        if self.server is not None:
            self.server.server_close()

    def _frames(self):
        if not self.draw:
            self.host_error = NO_GL_ERROR
            log.info(self.host_error)
            self._ready.set()
            return
        try:
            host = Host(self.size, folder=self.folder,
                        link_session=functools.partial(open_link_session, self.now))    # Link on the host's time
        except Exception as e:                  # no GL 3.3: the page still says why
            self.host_error = f"MagicLumenSynth can't draw on this computer: {e}"
            log.error(self.host_error)
            self._ready.set()
            return
        previews = readback = controller_readback = frame_log = collector = None
        try:
            host.clock.held = self.hold_clock
            self.host = host
            self.watchdog.start()               # opening the last patch counts too
            host.sends.projectors.enabled = self.projector_windows
            host.sends.screens.remember(os.path.join(self.folder, screens.NAMES_FILE))
            host.sends.screens.handover.spare = settings.read_full_screen(self.folder)["spare"]
            if self.window:                     # before the last patch opens: a Full Screen it
                host.guard_full_screens()       # restores never covers the app's own window
            print(host.renderer, flush=True)
            if host.gpu_warning:
                print(host.gpu_warning, flush=True)
            self.session = settings.Session(host, self.folder)
            self.session.start()
            self._recall_patch()
            host.listeners.append(self._forget_replaced)
            if self.session.error:
                print(self.session.error, flush=True)
            if self.patch_path:
                try:
                    host.open_patch(self.patch_path)
                    self._patch_kept(**self._kept_at(self.patch_path))
                except (OSError, ValueError) as e:      # ManifestError is a ValueError
                    self.session.error = f"can't open the patch: {e}"
                    print(self.session.error, flush=True)
            began = time.perf_counter()
            try:
                host.precompile()               # the Group library's programs: a first Swap compiles nothing (#735)
                log.info("precompiled the Group library in %.0f ms", (time.perf_counter() - began) * 1000)
            except Exception:                   # (a driver's error drawing them): the app runs without
                log.exception("couldn't precompile the Group library")
            self._start_inputs(host)
            previews = Previews(host.ctx)
            readback = GpuReadback(host.ctx)    # the Viewer feed's, on the frame thread
            controller_readback = GpuReadback(host.ctx)     # the web controller's Viewer pop-out's
            self._ready.set()

            self.cost = FrameCost(host.ctx)     # what a frame costs the CPU and the GPU (the Canvas wizard)
            cost_seen = [host.graph, tuple(host.size), _instance_ids(host.graph)]

            def preview_frame(n):               # a frame the previews are read back on
                return n % max(1, round(self.fps / PREVIEW_FPS)) == 0

            def before_frame(n):                # nothing of frame n is drawn yet (#505)
                self.cost.begin()
                if host.graph is not None:
                    host.graph.timer = self.cost    # a patch loaded since has a Graph of its own
                self.viewer_feed.collect(readback, n)
                self.controller_feed.collect(controller_readback, n)
                if preview_frame(n) and previews.pending:
                    self._images.update(previews.collect(n))    # asked for a preview frame ago, done

            def each_frame(n):
                self.frame = n
                self.watchdog.beat()
                host.mark("running the page's requests")
                self._run_jobs()
                host.mark("drawing the shaders' pictures")
                self.shader_thumbs.step(host)   # none while an Output is on air
                host.mark("sending values to the controllers")
                if self.feedback is not None:
                    self.feedback.tick()        # modulated values move every frame
                if self.oscquery is not None:
                    self.oscquery.tick()
                host.mark("reading the Viewers back")
                self._viewers(host, readback, n)
                self.controller_feed.request(controller_readback, host, n)
                if preview_frame(n):
                    host.mark("reading the previews back")
                    previews.request(host.graph, self._preview_sizes(host), n)
                self.cost.end()
                if host.graph is not cost_seen[0]:      # a patch loaded, or this one at a new canvas
                    graph, size, ids = cost_seen
                    now_ids = _instance_ids(host.graph)
                    if now_ids == ids and tuple(host.size) != size:
                        self._remember_cost(size, ids)  # the same patch: keep what it cost there
                    elif now_ids != ids:
                        self.cost_at = {}               # another patch: what the last one cost is no guide
                    if now_ids != ids or tuple(host.size) != size:
                        self.auto_rate.forget()         # nor is the frame rate it was too much for
                    cost_seen[:] = [host.graph, tuple(host.size), now_ids]
                    self.cost.reset()

            collector = Collector(on_air=lambda: bool(host.shown_outputs())     # (a Spout or Syphon one may be shown)
                                  or any(o.get("sending") for o in host.sends.status.values()))
            collector.tidy()                    # no frame has run yet, so it costs none
            frame_log = FrameLog(os.path.join(logfile.folder(self.folder), FRAME_LOG), host)
            frame_log.start(f"MagicLumenSynth {APP_VERSION}, {host.renderer}")
            run_live(host, fps=self._rate, stop=self.stopped, clock=self.now, each_frame=each_frame,
                     meter=self.meter, before_frame=before_frame, frame_log=frame_log, collector=collector)
        except Exception:
            log.exception("the frames stopped")
            raise
        finally:
            self.watchdog.stop()
            if frame_log is not None:
                frame_log.close()
            if collector is not None:
                collector.close()
            self._ready.set()
            self._stop_inputs()
            if previews is not None:
                previews.release()
            self.viewer_feed.close()
            if readback is not None:
                readback.release()
            if controller_readback is not None:
                controller_readback.release()
            if self.session is not None:
                self.session.close()
            self._fail_jobs()
            self.host = None
            host.release()
            self.stop()

    def _start_inputs(self, host):
        """OSC, its feedback and the MIDI clock sources, on the Host's master clock."""
        self.feedback = OscFeedback(host, port=self.ports["feedback"])
        self.osc = OscServer(host, self.feedback)
        self._switch_inputs(host)       # before any input opens: off from the start
        self.oscquery = OscQueryServer(host, service_name(self.ports["osc"]), self.ports["osc"])
        if not self.oscquery.start(self.ports["oscquery"]):
            print(self.oscquery.error, flush=True)
        if not self.osc.start(self.ports["osc"]):
            print(self.osc.error, flush=True)
        elif self.advertiser is not None and not self.advertiser.start(self.ports["osc"], self.oscquery.port):
            print(self.advertiser.error, flush=True)     # controllers can still be given the address
        # one layout served to both TouchOSC and the web controller: made once, the same version (#721)
        # the builder (#688): the layout arranged by the patch's Layout document, and its edit mode
        builder = Builder(host, colours=lambda: touchosc_palette.colours(settings.read_touchosc(self.folder)["palette"]),
                          offered=lambda: self.allow_editing.on, on_air=self.editing_refused,
                          edited=self.allow_editing.edited)
        layout = builder.layout = ServedLayout(self.served_touchosc_layout, self.served_touchosc_signature,
                                               arrange=builder.arrange, generated=lambda sig: sig and sig[:-1],
                                               work=lambda: background.job(host, LAYOUT_JOB, LAYOUT_MOST))
        self.touchosc_server = TouchOscServer(layout)
        self._use_osc_names()
        self.serve_touchosc(settings.read_touchosc(self.folder)["serve"])
        controller = settings.read_controller(self.folder)
        self.web_controller = WebController(host, self.osc, controller["code"], layout, title=lambda: self.patch_name,
                                            thumb=lambda iid: self._images.get(iid),     # thumbs.py's pictures (#768)
                                            feed=self.controller_feed, builder=builder)
        self.serve_controller(controller)
        self.now_playing_page = NowPlayingPage(self.now_playing.read, settings.read_now_playing(self.folder)["code"])
        self.serve_now_playing(settings.read_now_playing(self.folder))
        source = rtpmidi_source()
        host.add_clock_source(source)
        self.rtpmidi = RtpMidiServer(host, source, self.now)
        if not self.rtpmidi.start(self.ports["rtpmidi"]):
            print(self.rtpmidi.error, flush=True)
        if importlib.util.find_spec("rtmidi") is not None:     # USB MIDI needs python-rtmidi
            source = usb_midi_source()
            host.add_clock_source(source)
            self.usb_midi = UsbMidiInput(host, source, self.now)
            ports = self.usb_midi.ports()
            if ports:
                self.usb_midi.open(ports[0])
        self.gamepad = GamepadInput(host.midi_map)      # game controllers, polled on a thread of their own
        self.gamepad.start()
        host.resolume_poll.start()      # asks Resolume for its tempo, so a steady one stays fresh
        self.dmx = DmxIn(host.measurements, ports=self.dmx_ports)       # listens once a universe is watched
        self.dmx.listeners.append(host.midi_map.dmx)                    # DMX learn's mappings (#596)
        self.dmx.configure(settings.read_dmx(self.folder), also=host.midi_map.dmx_universes())
        host.midi_map.on_dmx_universes = self.dmx.watch_also            # and the universes they use
        host.dmx = self.dmx                                             # what DMX In boxes read
        if self.dmx.error:
            print(self.dmx.error, flush=True)
        self.audio = AudioIn(host.measurements)          # captures once the Audio settings pick a device
        self.audio.configure(settings.read_audio(self.folder))
        host.audio_settings = lambda: self.audio.settings     # a new Audio In's device (audio_host.py)
        if self.audio.error:
            print(self.audio.error, flush=True)

    def _stop_inputs(self):
        if self.touchosc_server is not None:
            self.touchosc_server.close()
            self.touchosc_server = None     # no frames, no layout: a save serves nothing till they run
        if self.web_controller is not None:
            self.web_controller.stop()
            self.web_controller = None
        if self.now_playing_page is not None:
            self.now_playing_page.stop()
            self.now_playing_page = None
        for part in (self.advertiser, self.osc, self.rtpmidi, self.host.resolume_poll if self.host else None):
            if part is not None:
                part.stop()
        if self.usb_midi is not None:
            self.usb_midi.close()
        if self.gamepad is not None:
            self.gamepad.close()
        if self.dmx is not None:
            if self.host is not None:
                self.host.dmx = None
                self.host.midi_map.on_dmx_universes = None
            self.dmx.close()
        if self.audio is not None:
            self.audio.close()
        if self.feedback is not None:
            self.feedback.close()
        if self.oscquery is not None:
            self.oscquery.close()

    # ------------------------------------------------------------ frame-thread work
    def _run_jobs(self):
        while True:
            try:
                fn, answer = self._jobs.get_nowait()
            except queue.Empty:
                return
            try:
                answer.put((True, fn()))
            except Exception as e:
                answer.put((False, str(e)))

    def _fail_jobs(self):
        while True:
            try:
                _, answer = self._jobs.get_nowait()
            except queue.Empty:
                return
            answer.put((False, "the app is stopping"))

    def on_frame_thread(self, fn, timeout=30):
        """Run fn() on the frame thread (GL work: loading a patch) between frames; (ok, result
        or error message)."""
        if self.host is None or self.stopped.is_set():
            return False, self.host_error or "the app is stopping"
        answer = queue.Queue()
        self._jobs.put((fn, answer))
        try:
            return answer.get(timeout=timeout)
        except queue.Empty:
            return False, "timed out"

    @staticmethod
    def outputs(host):
        """The patch's Outputs, in the patch's order: [(id, name)] (what Full preview offers)."""
        if host is None or host.graph is None:
            return []
        return [(i.id, i.name) for i in host.graph.instances.values() if i.send is not None]

    def _full_shown(self):
        now = time.monotonic()
        return [o for o, until in list(self._full_until.items()) if until > now]

    def _viewers(self, host, readback, n):
        """Every frame: what the window shows runs (Host.watch: the Viewer panes a page shows, the
        Mappings whose pane shows a picture and the Outputs in a full preview), and the Viewer feed
        asks for the pictures that are due (it sends them before the next frame is drawn:
        before_frame)."""
        shown = self.viewer_feed.shown()
        with host.lock:
            maps = mapping_pictures(shown, host.graph.instances if host.graph is not None else {})
        host.watch([k for k in shown if k not in maps] + [m["mapping"] for m in maps.values() if m["shows"]]
                   + self._full_shown() + self.controller_feed.watched())
        self.viewer_feed.request(readback, host.graph, {**host.viewers(), **maps}, n)

    def _preview_sizes(self, host):
        """{key: (instance id, box)} of the previews to read back now: the thumbnails due and the
        Outputs in a full preview. While an Output is on air no thumbnail is (unless File >
        Settings > Thumbnails says so), and which are due isn't even worked out (thumbs.due: 10 ms
        a time in a 105-module rig): each keeps its last, and catches up on its edits once none is.
        Only an instance with none yet (a patch opened, a module added) is read back, once
        (_first_thumbs), so its box isn't blank."""
        self.thumbs_paused = not self.thumbnails["on_air"] and shader_thumbs_module.on_air(host)
        if self.thumbs_paused:
            due = self._first_thumbs(host)
            host.refresh(due)                   # an idle instance runs once for its thumbnail
        else:
            due = self.thumbs.due(host)
            host.refresh([*due, *self.thumbs.waiting])  # an idle instance runs once for its thumbnail,
                                                        # and while that waits for a source's first frame
        sizes = {iid: (iid, THUMB_BOX) for iid in due}
        outputs = {o for o, _ in self.outputs(host)}
        for o in self._full_shown():
            if o in outputs:
                sizes[FULL_KEY + o] = (o, None)
        return sizes

    def _first_thumbs(self, host):
        """While the thumbnails are paused: the instances to read back now, those without a
        thumbnail THUMB_SETTLE after they were first seen so (a source's first picture may be
        later: then it stays black until they update again), THUMBS_CATCH_UP a time at most, each
        once. A Group swapped in mid-show costs a few small readbacks, not Thumbnails.due."""
        now, instances = time.monotonic(), host.graph.instances
        new = {iid: self._thumbs_new.get(iid, now) for iid in instances
               if iid not in self._images and iid not in self._thumbs_asked}
        due = [iid for iid, seen in new.items() if now - seen >= THUMB_SETTLE][:THUMBS_CATCH_UP]
        for iid in due:
            del new[iid]
        self._thumbs_new = new
        self._thumbs_asked = {iid for iid in self._thumbs_asked if iid in instances} | set(due)
        return due

    # ------------------------------------------------------------ what the page asks
    def config(self):
        return {"title": TITLE, "host_error": self.host_error, "canvas_sizes": CANVAS_SIZES,
                "max_canvas": self.max_canvas, "stage_white_range": list(STAGE_WHITE_RANGE), "stage_white_default": STAGE_WHITE, "max_beats_per_bar": MAX_BEATS_PER_BAR,
                "quantizes": QUANTIZE_SHORT,                          # the global Quantize's, {value: name}
                "control": CONTROL_ADDRESSES, "addresses": ADDRESS_HELP, "preview_fps": PREVIEW_FPS,
                "keys": keys.table(),       # the Global keys work before the menu loads (the menu keeps it fresh)
                "matrix": {"max_salvo_name": MAX_SALVO_NAME, "max_cell": MAX_CELL, "confirm": CONFIRM,
                           "max_label": MAX_LABEL},
                "short_label": {"most": short_labels.MOST},       # a short label's longest (#581)
                "modulators": {"shapes": list(SHAPES), "divisions": list(DIVISIONS), "free_hz": list(FREE_HZ),
                               "lfo": LFO, "gain": list(GAIN), "follow_range": list(FOLLOW_RANGE),
                               "lfo_settings": list(LFO_SETTINGS), "follower_settings": list(FOLLOWER_SETTINGS),
                               "window": list(WINDOW), "window_default": dict(WINDOW_DEFAULT),
                               "shape_names": dict(SHAPE_NAMES), "restarts": list(RESTARTS),
                               "scale": list(SCALE), "start": START},
                "midi_learn": learnable(),
                "cues": {"ends": dict(cues.END_NAMES), "triggers": dict(cues.TRIGGERS), "address": cues.ADDRESS, "start": cues.START, "op": cues.SET},
                "layout": {"fixed": list(layout.FIXED), "optional": list(layout.OPTIONAL),
                           "viewer_prefix": layout.VIEWER_PANE_PREFIX,
                           "names": dict(layout.PANE_NAMES), "default": layout.default(layout.panes_for([]))},
                "router": {"buses": list(BUSES), "names": dict(BUS_NAMES)},
                "bypass": BYPASS.id,            # the host's Bypass parameter, switched from a card's header (#397)
                "mapping": {"nudge": dict(mapping_module.NUDGE),       # the Outputs window's arrow keys,
                            "pointer_hold": mapping_module.POINTER_HOLD,  # how long its mouse stays on the wall,
                            "mesh_most": mesh_module.MOST,            # and its mesh's rows and columns,
                            "snap_lines": list(mapping_module.SNAP_LINES),   # where its drags snap (#960),
                            "palette": list(mapping_module.PALETTE),   # the Viewport Out colors (#461) the Output list offers,
                            "feeds": {k: v for k, v in feed_labels(video_system()).items() if k != "nothing"}},   # and what a new one sends over
                "clock_names": dict(CLOCK_NAMES),
                "choice_labels": {**QUANTIZE_LABELS, **FOLLOWS_LABELS, **history_module.LABELS, **COUNTDOWN_LABELS,
                                  **feed_labels(video_system())},
                "graph_box": dict(node_graph.BOX), "graph_tidy_tip": node_graph.TIDY_TIP,   # the node graph's boxes
                "version": APP_VERSION, "settings_folder": os.path.abspath(self.folder),
                "log_folder": logfile.folder(self.folder),      # Help > Show the log folder (#347)
                "support": {"line": support.LINE, "links": support.links()},    # Help > About's (#606)
                "first_run": first_run.note(self.folder),     # the first-run note, None once dismissed
                "address_note": address_note.note(self.folder),
                "interface": dict(self.interface),      # View > Interface size, from the first paint (#406)
                "mouse": keys.current.mouse()}          # Mouse navigation (#455)

    @property
    def frame_rate(self):
        """File > Settings' frame rate, {"rate", "headroom"}: the Host's (set from the page, OSC
        or MIDI), or the settings folder's while there is no Host."""
        host = self.host
        return dict(host.frame_rate) if host is not None else settings.read_frame_rate(self.folder)

    def setting(self):
        """The frame rate this run follows: the one it was given, else File > Settings' (a rate
        or AUTO)."""
        return self.fps_pinned or self.frame_rate["rate"]

    def _showing(self):
        """Whether the picture is on a display for an audience: a Full Screen's or a projector's window."""
        sends = self.host.sends if self.host is not None else None
        return sends is not None and any(
            s["showing"] for windows in (sends.screens, sends.projectors) for s in windows.statuses().values())

    def _rate(self):
        """The frame rate to run the next frame at (run_live asks before each frame, on the
        frame thread): this run's, File > Settings', or Automatic's choice for the render time
        measured. Also updates the Host's readout of it for controllers (/lumensynth/fps)."""
        doc, rate = self.frame_rate, self.setting()
        self.meter.headroom = doc["headroom"]
        self.viewer_feed.cap = doc["viewers"]
        if rate == AUTO:
            if not self._auto:                  # just switched to Automatic: start from the top
                self.auto_rate.reset()
            render_ms = self.meter.render_ms()
            rate = self.auto_rate.rate(self.now(), render_ms, doc["headroom"], self._showing())
            if rate != self.fps and render_ms is not None:
                log.info("Automatic: %s fps, was %s (a frame's work took %.1f ms)", rate, self.fps, render_ms)
        self._auto = self.setting() == AUTO
        if rate != self.fps:
            self.fps = self.viewer_feed.fps = self.controller_feed.fps = rate
            self.meter.retarget(rate)
        if self.host is not None:
            self.host.fps_readout = fps_readout(self.meter.status(), self._auto)
            self.host.sends.frame_rate = rate           # what NDI Out's stream declares
        return rate

    def settings_state(self):
        """File > Settings (GET /api/settings)."""
        running = dict(self.ports)
        if self.server is not None:
            running["http"] = self.server.server_address[1]
        not_serving = {key: part.error for key, part in (("oscquery", self.oscquery), ("controller", self.web_controller))
                       if part is not None and part.error}
        return {"ports": settings.read_ports(self.folder), "running": running, "not_serving": not_serving,
                "from_flags": sorted(self.port_flags), "defaults": dict(settings.DEFAULT_PORTS),
                "frame_rate": dict(self.frame_rate), "frame_rate_defaults": dict(settings.DEFAULT_FRAME_RATE),
                "rates": list(RATES), "auto": AUTO, "headroom_range": list(settings.HEADROOM_RANGE),
                "viewer_rate_range": list(settings.VIEWER_RATE_RANGE),
                "fps_pinned": self.fps_pinned,
                "history": dict(self.host.history_setting) if self.host is not None else settings.read_history(self.folder),
                "history_defaults": dict(settings.DEFAULT_HISTORY),
                "history_range": list(settings.HISTORY_BUDGET_RANGE),
                "quality": ({"level": self.host.quality} if self.host is not None
                            else settings.read_quality(self.folder)),
                "quality_default": dict(settings.DEFAULT_QUALITY),
                "quality_levels": [{"id": k, "name": q.name, "says": q.says} for k, q in quality.LEVELS.items()],
                "blackout": (dict(self.host.blackout_setting) if self.host is not None
                             else settings.read_blackout(self.folder)),
                "blackout_default": dict(settings.DEFAULT_BLACKOUT), "blackout_range": list(BLACKOUT_BEATS),
                "pulse": (dict(self.host.pulse_out.setting) if self.host is not None
                          else settings.read_pulse(self.folder)),
                "pulse_default": settings.check_pulse({}),
                "pulse_status": ({k: v for k, v in self.host.pulse_out.status().items()
                                  if k in ("sent", "error", "looking_up")}
                                 if self.host is not None else None),
                "touchosc": settings.read_touchosc(self.folder), "touchosc_rig": touchosc_palette.rig(),
                "touchosc_serving": self.touchosc_server.status() if self.touchosc_server else None,
                "touchosc_serve_default": dict(settings.DEFAULT_TOUCHOSC["serve"]),
                "controller": self._controller(settings.read_controller(self.folder)),
                "controller_serving": self.controller_status(),
                "now_playing": settings.read_now_playing(self.folder),
                "now_playing_serving": self.now_playing_status(),
                "now_playing_default": {k: v for k, v in settings.DEFAULT_NOW_PLAYING.items() if k != "code"},
                "interface": dict(self.interface), "interface_sizes": list(settings.INTERFACE_SIZES),
                "input_switches": dict(self.input_switches),
                "thumbnails": dict(self.thumbnails), "thumbnails_default": dict(settings.DEFAULT_THUMBNAILS),
                "full_screen": settings.read_full_screen(self.folder), "full_screen_default": dict(settings.DEFAULT_FULL_SCREEN),
                "osc_names": settings.read_osc_names(self.folder), "osc_names_default": dict(settings.DEFAULT_OSC_NAMES),
                "shaders_folder": self.host.shaders_folder() if self.host is not None else None}

    def save_settings(self, body):
        """Keep File > Settings (POST /api/settings): the ports for the next start, the frame rate
        from now on. Nothing is kept unless all of it will do; a refusal names the field ("ports",
        "frame_rate"...) it is about, so File > Settings opens that one's tab (#494)."""
        field = None
        try:
            checked = {}
            for field, check in (("ports", settings.check_ports), ("frame_rate", settings.check_frame_rate),
                                 ("history", settings.check_history), ("quality", settings.check_quality),
                                 ("blackout", settings.check_blackout), ("pulse", settings.check_pulse),
                                 ("interface", settings.check_interface),
                                 ("touchosc", settings.check_touchosc),
                                 ("input_switches", settings.check_inputs),
                                 ("thumbnails", settings.check_thumbnails),
                                 ("full_screen", settings.check_full_screen),
                                 ("osc_names", settings.check_osc_names),
                                 ("controller", settings.check_controller),
                                 ("now_playing", settings.check_now_playing)):
                doc = body.get(field)
                if field == "pulse" and isinstance(doc, dict):      # what it leaves out: as kept
                    kept = settings.read_pulse(self.folder)
                    doc = {**kept, **doc}
                    if isinstance(doc["addresses"], dict):
                        doc["addresses"] = {**kept["addresses"], **doc["addresses"]}
                if field == "input_switches" and isinstance(doc, dict):     # a switch it leaves out: as it is
                    doc = {**self.input_switches, **doc}
                if field == "touchosc" and isinstance(doc, dict):   # what it leaves out: as kept
                    kept = settings.read_touchosc(self.folder)
                    doc = {**kept, **doc}
                    if isinstance(doc["serve"], dict):
                        doc["serve"] = {**kept["serve"], **doc["serve"]}
                if field == "now_playing" and isinstance(doc, dict):    # what it leaves out: as kept
                    doc = {**settings.read_now_playing(self.folder), **doc}
                checked[field] = check(doc) if field in body else None
                if field == "quality" and checked[field] is not None and self.host is not None:
                    self.host.check_quality(checked[field])     # raises while editing is locked
            field = None
            ports, rate, kept, level, fade, pulse, size, tosc, inputs, thumbnails, whole, names, controller, playing = checked.values()
            out = {"ok": True}
            if ports is not None:
                out["ports"] = settings.write_ports(self.folder, ports)
            if rate is not None:
                host = self.host
                out["frame_rate"] = (host.set_frame_rate(rate) if host is not None
                                     else settings.write_frame_rate(self.folder, rate))
            if kept is not None:
                host = self.host
                out["history"] = (host.set_history(kept) if host is not None
                                  else settings.write_history(self.folder, kept))
            if level is not None:
                host = self.host
                out["quality"] = (host.set_quality(level) if host is not None
                                  else settings.write_quality(self.folder, level))
            if fade is not None:
                host = self.host
                out["blackout"] = (host.set_blackout(fade) if host is not None
                                   else settings.write_blackout(self.folder, fade))
            if pulse is not None:
                host = self.host
                out["pulse"] = (host.set_pulse(pulse) if host is not None
                                else settings.write_pulse(self.folder, pulse))
            if size is not None:
                self.interface = out["interface"] = settings.write_interface(self.folder, size)
            if inputs is not None:
                self.input_switches = out["input_switches"] = settings.write_inputs(self.folder, inputs)
                self._switch_inputs()           # at once
            if thumbnails is not None:
                self.thumbnails = out["thumbnails"] = settings.write_thumbnails(self.folder, thumbnails)
            if whole is not None:
                out["full_screen"] = settings.write_full_screen(self.folder, whole)
                if self.host is not None:
                    self.host.sends.screens.handover.spare = out["full_screen"]["spare"]    # at once
            if names is not None:
                out["osc_names"] = settings.write_osc_names(self.folder, names)
                self._use_osc_names()           # at once
            if tosc is not None:
                out["touchosc"] = settings.write_touchosc(self.folder, tosc)
                out["touchosc_serving"] = self.serve_touchosc(out["touchosc"]["serve"])    # at once
            if controller is not None:
                asked = body["controller"]          # what it leaves out: as kept
                kept = settings.read_controller(self.folder)
                if "on" in asked:
                    kept = settings.write_controller(self.folder, {**kept, "on": controller["on"]})
                if "editing" in asked:
                    self.allow_editing.switch(asked["editing"])
                out["controller_serving"] = self.serve_controller(kept)     # at once
                out["controller"] = self._controller(kept)
            if playing is not None:
                out["now_playing"] = settings.write_now_playing(self.folder, playing)
                out["now_playing_serving"] = self.serve_now_playing(out["now_playing"])     # at once
            return out
        except ValueError as e:
            return {"ok": False, "error": str(e), **({"field": field} if field else {})}
        except OSError as e:
            return {"ok": False, "error": f"couldn't keep the settings: {e}"}

    def _controller(self, kept):
        """The web controller setting as File > Settings shows it: `kept` (settings.read_controller)
        and "editing", whether Allow editing is on now, which isn't kept."""
        return {**kept, "editing": self.allow_editing.on}

    def _use_osc_names(self):
        """Put the OSC addresses setting (settings.read_osc_names) on what sends or lists addresses."""
        old = settings.read_osc_names(self.folder)["use_0_3"]
        for part in (self.feedback, self.oscquery):
            if part is not None:
                part.use_old_names(old)
        if self.touchosc_server is not None:
            self.touchosc_server.use_old_names((lambda: Names.of(self.host)) if old else (lambda: None))

    def _switch_inputs(self, host=None):
        """Put the input switches (self.input_switches) on MIDI learn's mappings (MIDI and pads, and
        DMX) and the OSC server."""
        host = host or self.host
        if host is not None:
            host.midi_map.enabled = self.input_switches["midi"]
            host.midi_map.dmx_enabled = self.input_switches["dmx"]
        if self.osc is not None:
            self.osc.enabled = self.input_switches["osc"]

    def keys_page(self):
        """File > Settings > Keys (GET /api/keys: keys.page)."""
        return keys.page()

    def keys_edit(self, body):
        """An edit on File > Settings > Keys (POST /api/keys: keys.edited), kept in settings
        (keys.json, only the changes) and in use at once: the menus, every window's page (with its
        next menu) and the Full Screen windows (keys.current). {"op": "mouse", "choice", "option"}
        sets a Mouse navigation choice (#455); reset_all drops its changes too. {"op": "profile",
        "profile"} chooses the Profile (#456), keeping the changes on top. {"op": "export"} ->
        {"ok", "text", "file"}: a keys file (#457, keys.export_text); {"op": "import", "text"}
        replaces the Profile and every change with the file's (keys.import_text), adding
        "fell_back" and "skipped" to the answer. {"ok", "keys": the
        page again, "table": keys.table(), "mouse": Mouse navigation in use}; a key another Action of the Scope has, {"ok": false, "taken":
        {"binding", "shown", "action", "label"}, "error": the question}, for the page to ask and
        send again with "move"; else {"ok": false, "error"}, changing nothing."""
        texts = {k: body.get(k) for k in ("op", "action", "binding", "old", "choice", "option", "profile", "text")}
        if not all(v is None or isinstance(v, str) for v in texts.values()):
            return {"ok": False, "error": "op, action, binding, old, choice, option, profile and text are text"}
        if texts["op"] == "export":
            text, filename = keys.export_text()
            return {"ok": True, "text": text, "file": filename}
        imported = None
        try:
            with self._keys_lock:               # two windows' edits at once: one after the other
                changes, mouse, profile = keys.current.changes, keys.current.mouse_changes, keys.current.profile
                if texts["op"] == "import":      # replaces them all (the page asked first)
                    imported = keys.import_text(texts["text"])
                    profile, changes, mouse = imported["profile"], imported["changes"], imported["mouse"]
                elif texts["op"] == "profile":
                    if texts["profile"] not in keys.PROFILES:
                        raise ValueError(f"there is no Profile {texts['profile']!r}")
                    profile = texts["profile"]      # the changes stay on top (written against it below)
                elif texts["op"] == "mouse":
                    mouse = keys.mouse_edited(mouse, texts["choice"], texts["option"], profile)
                else:
                    changes = keys.edited(changes, texts["op"], action=texts["action"], binding=texts["binding"],
                                          old=texts["old"], move=bool(body.get("move")), profile=profile)
                    if texts["op"] == "reset_all":
                        mouse = {}
                kept = settings.write_keys(self.folder, {"profile": profile, "changes": changes, "mouse": mouse})
                keys.current.set(kept["changes"], kept["mouse"], kept["profile"])
        except keys.Taken as e:
            return {"ok": False, "error": str(e), "taken": {"binding": e.binding, "shown": e.shown,
                                                            "action": e.action, "label": keys.BY_ID[e.action].label}}
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        except OSError as e:
            return {"ok": False, "error": f"couldn't keep the keys: {e}"}
        out = {"ok": True, "keys": keys.page(), "table": keys.table(), "mouse": keys.current.mouse()}
        if imported is not None:
            out.update(fell_back=imported["fell_back"], skipped=imported["skipped"])
        return out

    def menu(self, window):
        """The menu bar of the page showing `window` (menu.build)."""
        host = self.host
        names = dict(layout.PANE_NAMES)
        try:
            screens = [(int(w), int(h)) for w, h in self.screens()]
        except Exception:                       # no window, or it can't say
            screens = []
        ctx = {"outputs": self.outputs(host), "screens": screens, "canvas_sizes": CANVAS_SIZES,
               "patches": self.patches.newest(), "patch_name": self.patch_name, "bundled": bundled.categories(),
               "bundled_descriptions": bundled.descriptions(),
               "check_updates_on_start": self.updater.check_on_start,
               "interface_size": self.interface["size"],
               "input_switches": dict(self.input_switches),
               "group_library": host.group_library.names() if host is not None else [],
               "unsaved": host is not None and host.unsaved()}
        if host is not None and host.graph is not None:
            names.update({layout.VIEWER_PANE_PREFIX + v["id"]: v["name"] for v in self.viewer_state(host)})
            ctx.update(canvas=list(host.size), layout=host.layout(), history=host.history(), edit_lock=host.edit_lock())
            ctx.update(projector_outputs=[{"id": i.id, "name": i.name, "screen": i.send.projector_screen(i)}
                                 for i in list(host.graph.instances.values())
                                 if mapping_module.is_mapping(i) or combine_module.is_combine(i)],
                       projector_screens=host.sends.projectors.screen_list(),
                       projector_error=host.sends.projectors.why_not())
        ctx["pane_names"] = names
        return menu.build(str(window or layout.MAIN), ctx)

    def state(self, kept=None):
        """The state as the page shows it (GET /api/state; the module docstring). kept
        (page_state.Kept): the page's poll, which keeps the slow parts between polls and reads
        only what moves by itself every time (poll_state); without it everything is built now."""
        kept = kept or page_state.Fresh()
        host = self.host
        graph = host.graph if host is not None else None
        if graph is None:                               # no GL, or the app is stopping
            return {"host_error": self.host_error, "instances": [], "frame": self.frame,
                    "interface": dict(self.interface), "mouse": keys.current.mouse(), "input_switches": dict(self.input_switches)}
        selection = dict(self.selection)        # read before the boxes, so the one it names is among them
        kept.begin((weakref.ref(host), host.structure, weakref.ref(graph)), (self.posts, store.writes()))
        try:
            return self._state(host, kept, selection)
        except ValueError:
            if host.graph is graph:
                raise
        finally:
            kept.end()
        return self.state(kept)         # an instance was removed as it was being read: read what is there now

    def poll_state(self, since=None):
        """GET /api/state?since=<token>: what changed in the state since the poll that gave the
        page `token` (page_state.Deltas.since; everything for a token that isn't this app's, or
        none). The page's poll: an unchanged one costs a fraction of a millisecond
        (scoobiekw/MagicLumenSynth#508)."""
        with self._deltas.lock, background.job(self.host, PAGE_JOB):    # one poll at a time: the main
            self._deltas.update(self.state(self._kept))                 # window's, a pane window's
            return self._deltas.since(since)

    def _state(self, host, kept, selection):
        """state()'s work with a host. Slow parts (kept.slow, kept.listed) are what tells the
        host's listeners, or a page's post, when it changes; everything else is read now."""
        status, patch = host.status(), kept.slow("patch", host.patch)
        unsaved = kept.latched("unsaved", host.saves, host.revision,
                               lambda: host.unsaved(patch if kept.open else None))      # (kept: its values are old)
        outputs = self.outputs(host)
        instances = []
        shorts = kept.slow("short labels", host.short_labels)
        for raw in patch["instances"]:
            background.give_way()                           # to a frame that runs or is about to
            inst = host.graph.instances.get(raw["id"])      # None if a patch loaded since patch()
            m = inst.manifest if inst is not None else host.module_of(raw)
            is_output = inst is not None and inst.send is not None
            full_screen = is_output and isinstance(inst.send, FullScreenService)
            source = next((s for s in inst.services if isinstance(s, SourceService)), None) if inst else None
            player = next((s for s in inst.services if isinstance(s, MediaService)), None) if inst else None
            counts = next((s for s in inst.services if isinstance(s, CountdownService)), None) if inst else None
            writes = next((s for s in inst.services if isinstance(s, TextPlusService)), None) if inst else None
            ptz = next((s for s in inst.services if isinstance(s, PtzService)), None) if inst else None
            listens = next((s for s in inst.services if isinstance(s, AudioInService)), None) if inst else None
            system = (source.system or host.receives.texture_system) if source else None
            instances.append({"id": raw["id"], "name": raw["name"], "module": m.name, "module_id": m.id,
                              "short_label": shorts.get(raw["id"]),     # (#581)
                              "short_label_own": short_labels.own(raw) is not None,
                              **({"about": [list(a) for a in m.about]} if m.about else {}),
                              **({"plugin": {"shape": _shape(m)}} if m.plugin is not None else {}),
                              **({"pasted": True} if shader_sources.is_pasted(m) else {}),    # Edit code
                              "error": status["errors"].get(raw["id"]),
                              "idle": raw["id"] not in status["ran"],
                              "on_air": raw["id"] in status["on_air"],
                              "tally": status["tally"].get(raw["id"], "idle"),     # on_air, previewed, idle (#396)
                              **({"pending": host.pending(raw["id"])} if inst and any(armable(inst, p) for p in
                                 inst.manifest.triggers) else {}),          # its Take or Auto armed (#395, #167)
                              "bypassed": bool(inst is not None and host.graph.bypassed(inst)),
                              "output": status["outputs"].get(raw["id"]),
                              "sends_over": SYSTEMS.get(inst.send.system_over(inst, inst.values.targets))
                                            if is_output and not full_screen else None,
                              **({"names_output": "output", "outputs": [{"name": o, "label": name} for o, name in outputs]}
                                 if inst and is_viewer(inst) else {}),
                              **({"full_screen": True, "names_display": "display",
                                  "displays": host.sends.screens.display_list()} if full_screen else {}),
                              **({"source": status["sources"].get(raw["id"]),
                                  "receives_over": RECEIVE_SYSTEMS[system],
                                  "sources": host.receives.sources(system),
                                  "names_source": source.name} if source else {}),
                              **({"ndi_ptz": source.ptz.report()} if isinstance(source, NdiService) else {}),
                              **({"source": listens.report(), "receives_over": "Audio", "names_source": "device",
                                  "sources": audio_host.device_labels(), "any_source": audio_host.SETTINGS}
                                 if listens else {}),
                              **({"media": player.report(), "names_file": "file"} if player else {}),
                              **({"countdown": counts.report(), "names_font": "font", "names_time": "target"}
                                 if counts else {}),
                              **({"text_plus": writes.report(), "names_font": "font"} if writes else {}),
                              **({"ptz": ptz.report()} if ptz else {}),
                              "params": self._params(host, inst, m, raw, kept),
                              "performance": kept.slow(("marks", raw["id"]), functools.partial(
                                  performance_marks.marked, m, raw)),               # its Performance marks (#552)
                              "off_controller": kept.slow(("off", raw["id"]), functools.partial(
                                  lambda m, raw: sorted(controller_flag.off(m, raw)), m, raw)),    # (#835)
                              "presets": kept.listed(("presets", m.id), functools.partial(host.presets.names, m.id)),
                              "thumb_frame": self._images[raw["id"]][1] if raw["id"] in self._images else -1,
                              **({"inputs": host.inputs(raw["id"]), "input_labels": host.input_labels(raw["id"])}
                                 if inst and is_bus_router(inst) else {}),
                              **({"matrix": host.matrix(raw["id"])} if inst and is_matrix(inst) else {}),
                              **({"mapping": _page_mapping(host.mapping(raw["id"]))}
                                 if inst and mapping_module.is_mapping(inst) else {}),
                              **({"layers": self._layers(host, raw["id"])} if inst and is_compositor(inst) else {}),
                              **({"combine": host.combine(raw["id"])} if inst and combine_module.is_combine(inst) else {})})
        usb = self.usb_midi
        background.give_way()
        return {"host_error": None, "renderer": status["renderer"], "gpu_warning": status["gpu_warning"],
                "session_error": self.session.error if self.session else None,
                "canvas": patch["canvas"], "stage_white": patch["stage_white"], "clock": status["clock"],
                "link": status["link"], "blackout": status["blackout"], "transport": status["transport"],
                "instances": instances, "triggers": kept.slow("triggers", host.triggers),
                "measures": [m for m in host.measures() if not m["name"].startswith(DMX_MEASURES)],
                "dmx": self.dmx_state(),
                "outputs": [{"id": o, "name": name} for o, name in outputs],
                "frame": self.frame, "fps": dict(self.meter.status(), setting=self.setting()),
                "group_library": kept.listed("group_library", host.group_library.listing),
                "mappings": kept.listed("mappings", host.mapping_names),
                "patches": kept.listed("patches", self.patches.names), "patch_name": self.patch_name,
                "patch_file": os.path.basename(self.patch_file) if self.patch_file else None,
                "fonts": kept.listed("fonts", fonts_module.SYSTEM.names),
                "unsaved": unsaved,
                "viewers": self.viewer_state(host), "last_preview": host.last_preview_instance(),
                "layout": kept.slow("layout", host.layout), "interface": dict(self.interface),
                "mouse": keys.current.mouse(), "input_switches": dict(self.input_switches), "selection": selection,
                "thumbs_paused": self.thumbs_paused,
                "edit_lock": host.edit_lock(), "edit_refused": host.edit_refused(), "gpu_apps": self.gpu_apps.text,
                "projector_screens": [dict(s, app=s["name"] in host.sends.projectors.app_screens)
                                      for s in host.sends.projectors.screen_list()],
                "projectors": host.projector_list(),
                "other_outputs": host.other_outputs(),
                "projector_error": host.sends.projectors.why_not(), "patches_opened": host.patches_opened,
                "graph": kept.slow("graph", lambda: node_graph.describe(host, kept)),
                "history": host.history(), "copied": host.copied(), "perform": kept.slow("perform", host.perform),
                "cues": host.cues(),
                "history_memory": _status_memory(status["history_memory"]),
                "osc": {**self.osc.status(), "advertised": self.advertiser.status() if self.advertiser else None,
                        "oscquery": self.oscquery.status() if self.oscquery else None,
                        "touchosc": self.touchosc_server.status() if self.touchosc_server else None}
                if self.osc else None, "resolume": status["resolume"],
                "midi": {"rtpmidi": self.rtpmidi.status() if self.rtpmidi else None,
                         "usb_midi": dict(usb.status(), ports=kept.listed("usb midi ports", usb.ports)) if usb else None,
                         "pads": self.gamepad.status() if self.gamepad else None,
                         "mappings": host.midi_map.mappings(), **learning_state(host.midi_map),
                         "error": host.midi_map.error}}

    @staticmethod
    def _params(host, inst, m, raw, kept):
        """An instance's parameters as the page shows them (parameter), rows grown (one following
        the host: the host's). Their values are read now, not from the patch `raw` is from: an
        Auto, a PTZ camera or a plugin moves them with no word to the host's listeners. The
        rows of a module with no modulator are kept under those values."""
        if inst is None:                                # a patch loaded since patch()
            return [parameter(p, raw["params"].get(p.id, p.default)) for p in m.parameters]
        manifest, v, now, values, memory = inst.manifest, inst.values, None, [], False
        for p in manifest.parameters:
            memory = memory or p is HISTORY_PRECISION
            if p.id in v.targets and p.type != "trigger" and (not p.follows or p.id in v.overrides):
                values.append(v.targets[p.id])              # what Host.patch gives, as it is now
            elif p.id in raw["params"] and not p.follows:   # (`raw` may be from before it followed the host again)
                values.append(raw["params"][p.id])
            elif p.id in v.targets and p.type == "trigger":
                values.append(v.targets[p.id])              # what Values.now gives a Trigger
            else:                                           # one following the host
                now = host.graph.values(inst) if now is None else now
                values.append(now.get(p.id, p.default))

        def rows():
            return [{**parameter(p, value, v), **({"memory": _history_memory(host, inst)} if p is HISTORY_PRECISION else {})}
                    for p, value in zip(manifest.parameters, values)]
        if v.mods or manifest.plugin is not None or memory:
            return rows()           # a modulated value moves every frame; a plugin renames its own; memory in use
        return kept.memo(("params", inst.id), (manifest, values, dict(v.ranges), set(v.overrides)), rows)

    def viewer_state(self, host):
        """The patch's Viewers as the page shows them: [{"id", "name", "follows", "follows_label"
        (what its pane says it follows: "its wire", "Selected", the name of the Output it
        follows, or that the Output it followed is gone, #401), "refresh_cap"
        (fps, capped at the Output rate), "shows" (an instance id or None), "picks" ("hue" when it
        shows a Tracker's picture, "color" a Key's, else False: a click on its pane picks the
        dye's hue or the key colour, /lumensynth/<instance>/pick),
        "offered", "sent", "dropped" (viewer_feed.py)}]."""
        stats, names, pickers = self.viewer_feed.status(), {}, {}
        if host.graph is not None:
            names = {i.id: i.name for i in host.graph.instances.values()}
            for i in host.graph.instances.values():
                if "tracker" in i.manifest.services or "key" in i.manifest.services:
                    pickers[i.id] = "hue" if "tracker" in i.manifest.services else "color"
        out = []
        for vid, v in host.viewers().items():
            out.append({"id": vid, "name": names.get(vid, vid), "follows": v["follows"],
                        "follows_label": _follows_label(v),
                        "refresh_cap": self.viewer_feed.rate(v["refresh_cap"]),
                        "shows": v["shows"][0] if v["shows"] else None,
                        "picks": pickers.get(v["shows"][0], False) if v["shows"] and v["shows"][1] == "picture" else False,
                        **stats.get(vid, {"offered": 0, "sent": 0, "dropped": 0})})
        return out

    @needs_host
    def add_shader(self, host, body):
        """File > Add shader (POST /api/shader): keep a shader and offer it as a module (Host.add_shader):
        {"path"} for a shader file on this computer, with the files it links to beside it
        (shader_sources.from_path); {"filename": "<name>.fs", "<name>.json" or "<name>.milk", "text",
        "files": [{"name", "data": base64}, ...]} for a file picked in the page (files: an ISF
        shader's .vs and IMPORTED images, or the images a preset's shaders read, picked with it); or {"name",
        "tabs": {"Image": code, "Buffer A": code, ..., "Common": code}} for Shadertoy code pasted
        tab by tab (_add_pasted). {"ok", "module", "missing": [images a preset reads that weren't
        found: they read black]} or {"ok": false, "error"}. {"code": instance id}: the code its pasted
        shader was pasted with, for Edit code: {"ok", "module", "name", "tabs"} or {"ok": false, "error"}."""
        missing = []
        if body.get("code") is not None:
            return self._pasted_code(host, str(body["code"]))
        if isinstance(body.get("tabs"), dict) and not body.get("path"):
            return self._add_pasted(host, body)
        try:
            if body.get("path"):
                filename, text, extra = shader_sources.from_path(str(body["path"]))
                module = host.add_shader(filename, text, extra, missing)
            else:
                extra = {str(f.get("name", "")): base64.b64decode(str(f.get("data", "")))
                         for f in body.get("files") or () if isinstance(f, dict)}
                module = host.add_shader(str(body.get("filename", "")), str(body.get("text", "")), extra, missing)
        except ValueError as e:                             # ManifestError is a ValueError
            return {"ok": False, "error": str(e)}
        except OSError as e:
            return {"ok": False, "error": f"couldn't keep the shader: {e}"}
        return {"ok": True, "module": module, "missing": missing}

    def _add_pasted(self, host, body):
        """add_shader's {"name", "tabs", "edit"?}: Shadertoy code pasted tab by tab, compiled first
        (on the frame thread) and kept only if every pass compiles, under the name typed (the
        add menu's, the box's and the dialog's: "pasted" if none). "edit": the module id of the
        pasted shader whose code this is (Edit code): kept under the same name it replaces it, and
        its boxes run it. {"ok", "module", "name", "missing": []}, or {"ok": false, "error",
        "errors": [{"tab", "line", "text"}]} (shader_sources.pasted_errors) when it doesn't
        compile: nothing is kept. "warning": kept, but its boxes couldn't move to it (Edit code)."""
        name = " ".join(str(body.get("name") or "").split()) or "pasted"
        stem = re.sub(r"[\\/]+", "_", name)               # a name, not a path
        tabs = {str(k): str(v) for k, v in body["tabs"].items() if str(v).strip()}
        text = shader_sources.pasted(tabs, name)
        editing = str(body.get("edit") or "")

        def check():
            try:
                m = shader_sources.load_shadertoy(text, stem)
                if editing and m.id != editing:
                    return {"ok": False, "error": f"Edit code keeps the shader's name: {m.id} isn't {editing}"}
                failed = host.shader_errors(m)
                if failed:
                    errors = shader_sources.pasted_errors(tabs, failed)
                    return {"ok": False, "errors": errors, "error": f"{name} doesn't compile: " + "; ".join(
                        f"{e['tab']}" + (f" line {e['line']}" if e["line"] else "") + f": {e['text']}" for e in errors)}
                module = host.add_shader(stem + ".json", text, replace=bool(editing))
            except ValueError as e:                         # ManifestError is a ValueError
                return {"ok": False, "error": str(e)}
            except OSError as e:
                return {"ok": False, "error": f"couldn't keep the shader: {e}"}
            out = {"ok": True, "module": module, "name": m.name, "missing": []}
            try:
                if editing:                                 # kept: now its boxes run it
                    host.repin(module, f"Edit the code of {name}")
            except Exception as e:                          # kept, but the boxes run what they ran
                out["warning"] = f"{name} is saved, but its boxes couldn't move to it: {e}"
            return out
        ok, result = self.on_frame_thread(check, timeout=PASTE_COMPILE_WAIT)
        return result if ok else {"ok": False, "error": result}

    @staticmethod
    def _pasted_code(host, iid):
        """add_shader's {"code": instance id}: the code the box's pasted shader (the version it
        runs) was pasted with."""
        graph = host.graph
        inst = graph.instances.get(iid) if graph is not None else None
        pasted = shader_sources.pasted_tabs(inst.manifest) if inst is not None else None
        if pasted is None:
            return {"ok": False, "error": f"{iid} isn't a box of a pasted Shadertoy shader"}
        return {"ok": True, "module": inst.manifest.id, "name": pasted[0], "tabs": pasted[1]}

    def _shader_entries(self, host):
        """shader_manager.entries, built again only after a rescan or an add (Registry.revision)."""
        key = host.registry_key()
        if self._shaders is None or self._shaders[0] != key:
            where = shader_folders.folders(host.folder) if host.folder is not None else None
            self._shaders = (key, host.read(lambda: shader_manager.entries(host.registry, where)))
        return self._shaders[1]

    @needs_host
    def monitor(self, host, rev=None):
        """The OSC monitor's list (GET /api/monitor, #145): host.monitor.read's, with "ok"."""
        try:
            rev = int(rev) if rev not in (None, "") else None
        except ValueError:
            rev = None
        return {"ok": True, **host.monitor.read(rev)}

    @needs_host
    def monitor_set(self, host, body):
        """POST /api/monitor: {"clear": true} empties the OSC monitor's list."""
        if (body or {}).get("clear"):
            host.monitor.clear()
        return {"ok": True}

    def _broken_list(self, host):
        """shader_manager.broken, built again only after a rescan or an add, or once the thumbnails
        have kept another error (#475). The thumbnails' keys of the entries are worked out once a
        scan (a pass over every file), outside the host's lock, and only once any error is kept:
        a shader edited since the last scan shows its compile error from then (Rescan)."""
        kept = self.shader_thumbs.cache.errors()
        reg = host.registry_key()
        if self._broken is None or self._broken[0] != (reg, kept):
            found = self._shader_entries(host)
            if kept and (self._thumb_keys is None or self._thumb_keys[0] != reg):
                self._thumb_keys = (reg, self.shader_thumbs.keys(found))
            errors = self.shader_thumbs.errors(self._thumb_keys[1], kept) if kept else {}
            items = host.read(lambda: shader_manager.broken(host.registry, host.plugins_found(), errors, found))
            self._broken = ((reg, kept), items)
        return self._broken[1]

    @needs_host
    def shaders(self, host, text="", hidden=False, last=False, broken=False):
        """The Shader manager's list (GET /api/shaders): {"ok", "shaders": shader_manager.search's
        for `text`, each marked (shader_manager.marked: hidden ones only if `hidden`, only the last
        import's if `last`), "total": the count of those listed with no search, "hidden": how many
        are hidden, "last_import": how many of those the last import brought in are listed with no
        search (#479: hidden ones only if `hidden`), "broken": how many the Broken list has (#475),
        and with `broken` "broken_items": those of them (shader_manager.broken) `text` is found in}."""
        found = self._shader_entries(host)
        folders = self._sorted_folders(host)
        marks = shader_folders.marks(shader_folders.root(host.folder)) if host.folder is not None else shader_folders.NO_MARKS
        listed = shader_manager.marked(found, marks, hidden, last)
        bad = self._broken_list(host)
        return {"ok": True, "shaders": shader_manager.search(listed, text), "total": len(listed),
                "hidden": sum(e["id"] in marks["hidden"] for e in found),
                "last_import": sum(e["id"] in marks["last_import"] and (hidden or e["id"] not in marks["hidden"]) for e in found),
                "folders": folders, "broken": len(bad), **({"broken_items": shader_manager.search_broken(bad, text)} if broken else {})}

    @needs_host
    def shader_thumbnails(self, host, body):
        """The Shader manager's thumbnails (POST /api/shader_thumbs, #474): {"ids": the module ids
        of the rows it shows} -> {"ok", "thumbs": ShaderThumbs.ask's, "paused": whether an Output
        is on air, so none renders now}. The frame thread renders those not yet, one a frame."""
        ids = (body if isinstance(body, dict) else {}).get("ids")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            return {"ok": False, "error": "ids: a list of module ids"}
        by_id = {e["id"]: e for e in self._shader_entries(host)}
        thumbs = self.shader_thumbs.ask([by_id[i] for i in dict.fromkeys(ids) if i in by_id])
        return {"ok": True, "thumbs": thumbs, "paused": shader_thumbs_module.on_air(host)}

    def _sorted_folders(self, host):
        """shader_sort.folders (#478), walked again only after a rescan, an add or a sort, and not
        under the host's lock (a walk of the disk)."""
        if host.folder is None:
            return {}
        key = (id(host.registry), host.registry.revision, host.folder, self._sorted)
        cached = self._shader_folders
        if cached is None or cached[0] != key:
            cached = self._shader_folders = (key, shader_sort.folders(host.folder))
        return cached[1]

    @needs_host
    def shader_sort(self, host, body):
        """The Shader manager's sorting (POST /api/shader_sort, #478): {"op": "move", "ids", "kind",
        "to": [folder names]} moves those modules' files (Host.move_shaders); {"op": "new" |
        "rename" | "remove", "kind", "folder": [names], "name"?} makes, renames or removes (an
        empty) folder (Host.shader_folder). {"ok"} or {"ok": false, "error"}."""
        body = body if isinstance(body, dict) else {}
        op, kind = body.get("op"), body.get("kind")
        names = body.get("to") if op == "move" else body.get("folder")
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            return {"ok": False, "error": ("to" if op == "move" else "folder") + ": a list of folder names"}
        try:
            if op == "move":
                ids = body.get("ids")
                if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids) or not ids:
                    return {"ok": False, "error": "ids: a list of module ids"}
                host.move_shaders(ids, kind, names)
            else:
                host.shader_folder(op, kind, names, body.get("name"))
        except ValueError as e:                             # SortError
            return {"ok": False, "error": str(e)}
        except OSError as e:
            return {"ok": False, "error": f"Couldn't: {e}"}
        finally:
            self._sorted += 1                               # the folders are listed again
        return {"ok": True}

    @needs_host
    def narrowed_ranges(self, host):
        """The Ranges the running patch narrows, as text (GET /api/narrowed_ranges, #907)."""
        return {"ok": True, "text": host.narrowed_ranges(self.patch_name)}

    @needs_host
    def used_by(self, host, module_id):
        """What uses a module (GET /api/used_by, #476): the libraries' index, built again for each
        ask (used_by.Index.build reads only the files saved since), and the running patch, as it
        is now, saved or not: {"ok", "patches", "groups", "presets", "running", "text", "warning"}."""
        return {"ok": True, **self._used(host, [str(module_id or "")])[0]}

    def _used(self, host, ids):
        """Used by for each of the modules `ids`: [{"patches", "groups", "presets", "running",
        "text", "warning"}], the libraries' index built again once for them all."""
        folder = None if host.folder is None else str(host.folder)
        with self._used_by_lock:
            if self._used_by is None or self._used_by.folder != folder:
                self._used_by = used_by.Index(folder)   # built as it is made
            else:
                self._used_by.build()
            index = self._used_by
        running, out = host.running_modules(), []
        for module_id in ids:
            used = index.of(module_id, running)
            out.append({**used, "text": used_by.text(used), "warning": used_by.warning(used, host.module_kind(module_id))})
        return out

    @needs_host
    def shader_delete(self, host, body):
        """The Shader manager's Delete (POST /api/shader_delete, #477): {"ids", "dry": true} says
        what would go, for the confirmation: {"ok", "goes": [paths], "used": [{"id", "text",
        "warning"}: Used by of each]}; {"ids"} sends them to the recycle bin with their companions
        (Host.delete_shaders) and rescans: {"ok", "goes"}. {"ok": false, "error": why it was
        refused (nothing went)} otherwise."""
        body = body if isinstance(body, dict) else {}
        ids = body.get("ids")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids) or not ids:
            return {"ok": False, "error": "ids: a list of module ids"}
        dry = bool(body.get("dry"))
        try:
            goes = host.delete_shaders(ids, dry=dry)
        except ValueError as e:                             # DeleteError
            return {"ok": False, "error": str(e)}
        except OSError as e:
            return {"ok": False, "error": f"Couldn't delete: {e}"}
        finally:
            if not dry:
                self._sorted += 1                           # the folders are listed again
        if not dry:
            return {"ok": True, "goes": goes}
        used = [{"id": i, "text": u["text"], "warning": u["warning"]} for i, u in zip(ids, self._used(host, ids))]
        return {"ok": True, "goes": goes, "used": used,
                "bin": shader_delete.has_bin(goes[0]) if goes else True}

    @needs_host
    def shader_marks(self, host, body):
        """The Shader manager's Hide / Show and Favourite / Unfavourite (POST /api/shader_marks, #473):
        {"ids": [module ids], "hidden"?: bool, "favorite"?: bool} kept in the Shaders folder's
        library.json (shader_folders.set_marks); the add menu follows at the next state."""
        body = body if isinstance(body, dict) else {}
        ids, hidden, favorite = body.get("ids"), body.get("hidden"), body.get("favorite", body.get("favourite"))
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            return {"ok": False, "error": "ids: a list of module ids"}
        if hidden is None and favorite is None or any(v is not None and not isinstance(v, bool) for v in (hidden, favorite)):
            return {"ok": False, "error": "say hidden or favorite: true or false"}
        if host.folder is None:
            return {"ok": False, "error": "no Shaders folder to keep marks in"}
        try:
            shader_folders.set_marks(shader_folders.root(host.folder), ids, hidden=hidden, favorite=favorite)
        except (OSError, ValueError) as e:
            return {"ok": False, "error": f"Couldn't keep the marks: {e}"}
        return {"ok": True}

    @needs_host
    def import_shaders(self, host, body=None):
        """File > Scan and Import (POST /api/import_shaders): {} lists what the usual other places
        hold ({"ok", "places": shader_import.scan's, "added": the folders added to look in});
        {"places": [ids]} copies those in and offers them ({"ok", "copied", "imported": the module
        ids brought in, kept as the last import (#479), "warning"? if they couldn't be, "skipped"?
        why some files couldn't be read and were left out, "places", "added"});
        {"add_folder": path} or {"remove_folder": path} looks in a folder too, or no longer
        (scoobiekw/MagicLumenSynth#263). {"ok": false, "error", "added"} otherwise."""
        body = body or {}
        try:
            out = {}
            try:
                if body.get("add_folder") is not None:
                    host.import_folder(str(body["add_folder"]))
                if body.get("remove_folder") is not None:
                    host.import_folder(str(body["remove_folder"]), add=False)
            except (ValueError, OSError) as e:                 # not a folder: say so, with the places as they were
                out = {"error": str(e)}
            if body.get("places") is not None:
                out = host.import_shaders([str(i) for i in body["places"]])
            return {"ok": True, **out, "places": host.import_shaders(), "added": host.import_folders()}
        except (ValueError, TypeError) as e:                 # ManifestError is a ValueError
            return {"ok": False, "error": str(e), "added": host.import_folders()}
        except OSError as e:
            return {"ok": False, "error": f"couldn't copy them in: {e}", "added": host.import_folders()}

    @needs_host
    def shaders_folder(self, host, body=None):
        """File > Settings' Shaders folder (POST /api/shaders_folder: Host.set_shaders_folder)."""
        body = body or {}
        try:
            out = host.set_shaders_folder(str(body.get("path") or ""), bool(body.get("move", True)))
        except ValueError as e:                             # ManifestError is a ValueError
            return {"ok": False, "error": str(e)}
        except OSError as e:
            return {"ok": False, "error": f"couldn't use that folder: {e}"}
        return {"ok": True, **out, "shaders_folder": host.shaders_folder()}

    @needs_host
    def ffgl(self, host, body=None):
        """FFGL plugins (POST /api/ffgl): {"action": "list"} (the default), "rescan", "pick" with a
        "path" (a plugin file anywhere, copied into the plugins folder), "add_folder" or
        "remove_folder" with a "path" (scan a folder where it is too, or no longer: kept in settings,
        scoobiekw/MagicLumenSynth#263), "retry" with a "path" (one marked bad or that
        failed: load it again), or "reload" with an "instance" (a fresh instance of its plugin).
        {"ok", "found": [{"path", "name", "module", "error", "bad"}], "folders", "added", "module"?}
        ("folders": all those scanned; "added": those added by hand) or {"ok": false, "error", "found", "added"}."""
        body = body or {}
        action, out = body.get("action", "list"), {}
        try:
            if action == "rescan":
                host.rescan_plugins()
            elif action == "pick":
                out["module"] = host.pick_plugin(str(body.get("path", "")).strip().strip('"'))
            elif action in ("add_folder", "remove_folder"):
                host.plugin_folder(str(body.get("path", "")), add=action == "add_folder")
            elif action == "retry":
                host.retry_plugin(str(body.get("path", "")))
            elif action == "reload":
                host.reload_plugin(str(body.get("instance", "")))
            elif action != "list":
                return {"ok": False, "error": f"unknown action {action!r}"}
        except (ValueError, RuntimeError, OSError) as e:      # ManifestError, ffgl.PluginError
            return {"ok": False, "error": str(e), "found": host.plugins_found(), "added": host.plugins.added()}
        return {"ok": True, "found": host.plugins_found(), "folders": [str(d) for d in host.plugins.dirs],
                "added": host.plugins.added(), **out}

    @needs_host
    def choose_preview(self, host, instance_id):
        try:
            host.choose_preview(str(instance_id))
        except KeyError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True}

    @needs_host
    def check_full_screen(self, host, display):
        """Which display a Full Screen's `display` names, and whether the app's own window is on
        it (the page asks before covering it): {"ok", "name", "ui"}."""
        return {"ok": True, **host.sends.screens.check(str(display or ""))}

    @needs_host
    def select(self, host, instance_id, show=True):
        """A box selected in a node graph: it becomes the last Preview, the Parameters pane's tab
        (a Mapping's: the Outputs window's, which edits it; a Matrix's: the Matrix pane's) shows if it is in a tab group (a hidden
        pane stays hidden; show False, a Mapping picked in the Outputs window, whose
        tab group (#463): every tab stays as it is), and every window's page sees
        the selection ("selection" in state: n counts them) and scrolls its Parameters pane to it.
        A Group's box (groups.py): its first output's instance becomes the last Preview, and the
        Parameters pane scrolls to the Group's Controls. None: no box is selected any more (a click on
        the node graph's background); the last Preview stays."""
        if instance_id is None:
            self.selection = {"instance": None, "n": self.selection["n"] + 1}
            return {"ok": True}
        group = groups.find(host.fields, str(instance_id))
        if group is not None:
            outputs = [p["port"][0] for p in group.get("ports", []) if p["dir"] == groups.OUT]
            answer = self.choose_preview((outputs or group["members"])[0])
            if answer["ok"]:
                if show and "parameters" not in layout.hidden(host.layout()):
                    host.edit_layout({"op": "activate", "pane": "parameters"})
                self.selection = {"instance": group["id"], "n": self.selection["n"] + 1}
            return answer
        answer = self.choose_preview(instance_id)
        if not answer["ok"]:
            return answer
        panes = ("parameters",)
        try:
            host.mapping(str(instance_id))
            panes = ("parameters", "mapping")            # a Mapping's pane last: it wins in one group
        except (KeyError, ValueError):
            pass
        try:
            host.matrix(str(instance_id))
            panes = ("parameters", "matrix")             # a Matrix's grid: the same
        except (KeyError, ValueError):
            pass
        for pane in panes if show else ():
            if pane not in layout.hidden(host.layout()):
                host.edit_layout({"op": "activate", "pane": pane})
        self.selection = {"instance": str(instance_id), "n": self.selection["n"] + 1}
        return answer

    @needs_host
    def control(self, host, address, args, hand=False):
        ok = host.apply_control_message(str(address), list(args), hand=hand)
        return {"ok": ok, "frame": self.frame}  # read after: the change is in every frame after this one

    @property
    def max_canvas(self):
        """The most px a side a canvas may be: what the host's card draws (MAX_CANVAS: no host)."""
        return MAX_CANVAS if self.host is None else self.host.max_canvas

    @needs_host
    def canvas_cost(self, host, width, height):
        """GET /api/canvas/cost, for the canvas dialog as a size is typed: {"ok", "says",
        "warning"} (Host.canvas_cost), or {"ok": false, "error"} for what isn't a canvas."""
        try:
            size = canvas_size(width, height, host.max_canvas)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, **host.canvas_cost(size)}

    def set_canvas(self, width, height):
        try:
            w, h = canvas_size(width, height, self.max_canvas)
        except ValueError as e:
            return {"ok": False, "error": str(e)}

        def resize():
            self.host.check_unlocked()
            patch = self.host.patch()
            patch["canvas"] = [w, h]
            self.host.load_patch(patch, opened=False)     # a new size is an unsaved change
            return self.frame
        ok, result = self.on_frame_thread(resize)
        return {"ok": True, "frame": result} if ok else {"ok": False, "error": result}

    def _remember_cost(self, size, ids):
        """Keep the GPU's time measured at canvas `size` with the patch whose instances are
        `ids` (cost_at), for the Canvas wizard's prediction. Frame thread, as the canvas changes."""
        gpu = self.cost.status()["gpu_ms"] if self.cost is not None else None
        if gpu is not None:
            self.cost_at = {**self.cost_at, tuple(size): (gpu, ids, time.monotonic())}

    @needs_host
    def canvas_wizard(self, host, asked):
        """The Canvas wizard (GET /api/canvas/wizard, canvas_wizard.py, #591): for a surface of
        shape asked["aspect"] ("3:1", "16:9", "5760x1920"; "": the canvas's) fed by asked["feed"]:
        "projectors" (asked["across"] × asked["down"] of asked["projector"] "WxH", sharing
        asked["overlap"] px), "controller" (one input, asked["input"] "WxH") or "" (none named),
        what a frame costs now, the largest canvas of that shape the frame rate holds, the
        surface's own size in the feed's px, the canvas to set, and how each Output scales it.

        {"ok", "plan" (canvas_wizard.plan, with "canvas", "gpu_error"), "feed": {"kind", "size",
        "native", "bars" (a controller's, canvas_wizard.input_fit)} or None, "recommend"
        (canvas_wizard.recommend), "outputs": [{"id", "name", "kind", "size", "region", "scale" now
        and "scale_set" at the canvas recommended: [across, down], or None but for a Mapping}],
        "rate_setting", "warning": why the patch's pictures may not fit the card's free memory at the
        canvas its Set button sets (Host.canvas_cost), or None} or {"ok": false, "error"}. The frame
        rate is File > Settings' (Automatic: the fastest it offers), its headroom Settings' too."""
        wiz = canvas_wizard_module

        def px(text, what):
            parts = str(text or "").lower().replace("×", "x").split("x")
            if len(parts) != 2:
                raise ValueError(f"{what} is W x H in px, such as 1920x1080, not {text!r}")
            return canvas_size(*parts, most=max(MAX_CANVAS, host.max_canvas))     # (an input isn't a canvas)
        if host.graph is None:
            return {"ok": False, "error": "no patch is open"}
        try:
            shape = wiz.aspect_of(asked.get("aspect")) if asked.get("aspect") else None
        except (TypeError, ValueError) as e:
            return {"ok": False, "error": str(e), "field": "aspect"}
        try:
            kind, feed = asked.get("feed") or "", None
            if kind == "projectors":
                count = []
                for key in ("across", "down"):
                    try:
                        count.append(int(asked.get(key) or 1))
                    except ValueError:
                        raise ValueError(f"projectors {key} are a whole number, not {asked.get(key)!r}") from None
                try:
                    overlap = float(asked.get("overlap") or 0)
                except ValueError:
                    raise ValueError(f"an overlap is px, not {asked.get('overlap')!r}") from None
                feed = wiz.projector_wall(*count, px(asked.get("projector"), "a projector"), overlap)
            elif kind == "controller":
                feed = px(asked.get("input"), "a wall controller's input")
            elif kind:
                raise ValueError(f"a feed is projectors or controller, not {kind!r}")
        except (TypeError, ValueError) as e:
            return {"ok": False, "error": str(e)}
        cost = self.cost.status() if self.cost is not None else {"gpu_ms": None, "cpu_ms": None, "gpu_error": None}
        canvas = tuple(host.size)
        doc, rate = self.frame_rate, self.setting()
        target = max(RATES) if rate == AUTO else rate       # Automatic aims at the fastest
        ids = host.instance_ids()
        now = time.monotonic()
        earlier = [(size, ms) for size, (ms, at_ids, when) in self.cost_at.items()
                   if at_ids == ids and size != canvas and now - when < COST_KEPT]
        plan = wiz.plan(cost["gpu_ms"], cost["cpu_ms"], canvas, target, doc["headroom"], RATES, shape, host.max_canvas,
                        earlier)
        plan.update(canvas=list(canvas), gpu_error=cost["gpu_error"])
        surface = None
        if feed is not None:
            surface = wiz.native(plan["aspect"], feed, host.max_canvas)
            feed = {"kind": kind, "size": list(feed), "native": surface,
                    "bars": wiz.input_fit(surface, feed)["bars"] if kind == "controller" else None}
        rec = wiz.recommend(plan, surface)
        outputs = []
        for o in host.output_sizes():
            o = dict(o, scale=None, scale_set=None)     # a Combine's Mappings scale; a canvas Output sends as it is
            if o["kind"] == "mapping" and o["region"] is not None:
                o["scale"] = list(wiz.mapping_scale(o["size"], o["region"], canvas))
                if rec["size"]:
                    o["scale_set"] = list(wiz.mapping_scale(o["size"], o["region"], rec["size"]))
            outputs.append(o)
        # what Set sets: the canvas recommended, or with no GPU time to go by the surface's own px
        to_set = rec["size"] or (surface if not plan["measured"] and plan["gpu_error"] else None)
        warning = host.canvas_cost(tuple(to_set))["warning"] if to_set else None
        return {"ok": True, "plan": plan, "feed": feed, "recommend": rec, "outputs": outputs, "rate_setting": self.setting(),
                "warning": warning}

    @needs_host
    def mapping(self, host, body):
        """A Mapping's mapping files (POST /api/mapping): {"action": "list"} -> {"ok", "names"};
        "save" or "load" with "instance" and "name" (Host.save_mapping, load_mapping) -> {"ok",
        "name", "frame"} or {"ok": false, "error"}; "identify": each screen's number on it, with
        the names of the outputs there (Host.identify_screens) -> {"ok"}; "blend_plan" with the blend
        helper's "ids", "columns", "rows", "overlap" or "overlap_px", and "footprints" and "align"
        (Host.blend_plan) ->
        {"ok", "plan"}."""
        action = body.get("action", "list")
        try:
            if action == "blend_plan":
                return {"ok": True, "plan": host.blend_plan(body.get("ids"), body.get("columns"), body.get("rows"),
                                                            body.get("overlap"), body.get("overlap_px"),
                                                            body.get("footprints"), body.get("align"))}
            if action == "list":
                return {"ok": True, "names": host.mapping_names()}
            if action == "identify":
                host.identify_screens()
                return {"ok": True}
            if action not in ("save", "load"):
                return {"ok": False, "error": f"not a mapping file action: {action!r}"}
            iid, name = str(body.get("instance", "")), body.get("name")
            if action == "save":
                name = host.save_mapping(iid, name)
            else:
                host.load_mapping(iid, name)        # in place: from any thread
        except (OSError, ValueError) as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "name": name, "frame": self.frame}

    @needs_host
    def scan(self, host, body):
        """A camera-mapping scan (POST /api/scan; see the docstring)."""
        action = body.get("action", "status")
        try:
            if action == "info":
                return {"ok": True, "info": host.scan_info(str(body.get("mapping", "")), body.get("surface") or None)}
            if action == "detect":
                return {"ok": True, "quad": host.detect_corners(str(body.get("mapping", "")), body.get("surface") or None)}
            if action == "apply":
                host.apply_scan(str(body.get("mapping", "")), str(body.get("surface", "")), body.get("quad"),
                                body.get("rows", scan_module.MESH_SIZE), body.get("cols", scan_module.MESH_SIZE))
                return {"ok": True, "frame": self.frame}
            if action == "apply_all":
                return {"ok": True, "frame": self.frame,
                        **host.apply_across(_keys(body.get("projectors")), body.get("quad"), body.get("target") or "Target",
                                            body.get("rows", scan_module.MESH_SIZE), body.get("cols", scan_module.MESH_SIZE),
                                            body.get("blend") or "auto")}
            if action == "blend":
                return {"ok": True, "frame": self.frame, **host.blend_maps(_keys(body.get("projectors")))}
            if action == "clear_blend":
                return {"ok": True, "frame": self.frame, **host.clear_blend(_keys(body.get("mappings")))}
            if action == "coverage":
                return {"ok": True, "coverage": host.scan_coverage(_keys(body.get("projectors")))}
            if action == "set":
                host.start_scan_set(_keys(body.get("projectors")), str(body.get("camera", "")), body.get("ptz") or None,
                                    bool(body.get("resume")), bool(body.get("together")))
            elif action == "start":
                host.start_scan(str(body.get("mapping", "")), str(body.get("camera", "")), body.get("ptz") or None,
                                body.get("surface") or None, body.get("region"))
            elif action == "cancel":
                host.cancel_scan()
            elif action != "status":
                return {"ok": False, "error": f"not a scan action: {action!r}"}
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "scan": host.scan_status()}

    def scan_view_png(self, mapping, surface=None):
        """The PNG of a Mapping's kept scan's picture (GET /api/scan/view.png), or None."""
        host = self.host
        if host is None:
            return None
        try:
            rgb = host.scan_view(mapping, surface or None)
        except ValueError:
            return None
        buf = io.BytesIO()
        Image.fromarray(rgb, "RGB").save(buf, "PNG", compress_level=1)
        return buf.getvalue()

    def coverage_png(self, projectors):
        """The PNG of several projectors' coverage (GET /api/scan/coverage.png), or None."""
        host = self.host
        if host is None:
            return None
        try:
            rgb = host.coverage_view(_keys(projectors))
        except ValueError:
            return None
        buf = io.BytesIO()
        Image.fromarray(rgb, "RGB").save(buf, "PNG", compress_level=1)
        return buf.getvalue()

    def overlap_png(self, picture, hide=""):
        """The PNG of an input picture's Overlap picture (GET /api/canvas/overlap.png), or None (no
        such picture), leaving out the Mappings in `hide` ("a,b": the Outputs window's hidden ones): grey, a pixel's value OVERLAP_STEP × how many Mappings show it
        (Host.overlap), at most 255 (4 or more), so a web view's colour conversion of the image,
        which can move a value by a step or two, can't turn one count into another."""
        host = self.host
        if host is None:
            return None
        try:
            count = host.overlap(picture or None, [m for m in str(hide).split(",") if m])["count"]
        except ValueError:
            return None
        grey = (count.astype("uint16") * OVERLAP_STEP).clip(0, 255).astype("uint8")
        buf = io.BytesIO()
        Image.fromarray(grey, "L").save(buf, "PNG", compress_level=1)
        return buf.getvalue()

    def markers_png(self):
        """The printed corner markers' page (GET /api/scan/markers.png)."""
        buf = io.BytesIO()
        Image.fromarray(scan_module.marker_sheet(), "L").save(buf, "PNG")
        return buf.getvalue()

    # ------------------------------------------------------------ patches

    def _patch_kept(self, name=None, file=None):
        """The running patch is the library's `name`, or the `file`, or (neither) no saved one yet."""
        self.patch_name, self.patch_file = name, file
        self._kept_opened = self.host.patches_opened
        if self.session is not None:
            self.session.keep({"name": name} if name else {"file": file} if file else None)

    def _forget_replaced(self):
        """The host's listener: another patch opened that the app didn't name (an OSC message's)
        isn't the one that was: Save mustn't write it over that."""
        if self.host.patches_opened != self._kept_opened:
            self._patch_kept()

    def _recall_patch(self):
        """As the app starts: where the patch it reopened was kept, so Save writes there and what
        is unsaved is what has changed since it was. None if that is gone."""
        kept = self.session.kept or {}
        try:
            if "name" in kept:
                name = self.patches.find(kept["name"])
                doc, where = self.patches.read(kept["name"]), {"name": name}
            elif "file" in kept:
                doc, where = patch_file.read(kept["file"]), {"file": kept["file"]}
            else:
                return
        except (KeyError, OSError, ValueError):
            return self._patch_kept()
        self._patch_kept(**where)
        self.host.saved(doc)

    def save_again(self):
        """File > Save: write the running patch where it was opened from or last saved to;
        {"ok": False, "unnamed": True} if it never was."""
        if self.patch_name:
            return self.save_patch(self.patch_name, overwrite=True)
        if self.patch_file:
            return self.save_patch_file(self.patch_file)
        return {"ok": False, "unnamed": True, "error": "this patch hasn't been saved yet"}

    def save_where(self):
        """(folder, file name) the system's save dialog starts at: the running patch's, or a new
        one in the Patches library."""
        folder = self.patches.folder
        if self.patch_file:
            return os.path.split(self.patch_file)
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            pass                                # the dialog opens where it last was
        return str(folder), (self.patch_name or "patch") + store.EXT

    def _kept_at(self, path):
        """What _patch_kept takes for a patch file at `path`: its name in the Patches library, or
        the file where it is elsewhere."""
        def real(folder):
            return os.path.normcase(os.path.realpath(folder))
        path = os.path.abspath(path)
        stem, ext = os.path.splitext(os.path.basename(path))
        inside = real(os.path.dirname(path)) == real(self.patches.folder)
        return {"name": stem} if inside and ext.lower() == store.EXT else {"file": path}

    @needs_host
    def save_patch(self, host, name, overwrite=False):
        """Keep the running patch in the Patches library as `name` (see the docstring)."""
        try:
            name = store.check_name(name)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        taken = self.patches.find(name)
        if taken is not None and not overwrite:
            return {"ok": False, "exists": taken, "error": f'there is a patch called "{taken}" already'}
        try:
            name = host.keep_patch(lambda patch: self.patches.write(name, patch))
        except OSError as e:
            return {"ok": False, "error": f"can't save the patch: {e}"}
        self._patch_kept(name=name)
        return {"ok": True, "name": name}

    def open_patch(self, name, from_bundled=False):
        """Open a patch from the library, between frames; from_bundled: one that ships with the
        app (bundled.py), opened unsaved."""
        if from_bundled:
            try:
                doc = bundled.read(name)
            except KeyError:
                return {"ok": False, "error": f"there is no bundled patch called {name!r}"}
            except (OSError, ValueError) as e:
                return {"ok": False, "error": f"can't read the patch: {e}"}
            local = devices.local_build()       # this computer's cameras put back (devices.py)
            result = self._load(lambda: self.host.load_patch(devices.restore(self.folder, doc) if local else doc), None)
            if result["ok"]:
                result["about"] = bundled.about(name)
            return result
        try:
            found = self.patches.find(name)
            doc = self.patches.read(name)
        except KeyError:
            return {"ok": False, "error": f"there is no patch called {name!r}"}
        except (OSError, ValueError) as e:
            return {"ok": False, "error": f"can't read the patch: {e}"}
        return self._load(lambda: self.host.load_patch(doc), found)

    def new_patch(self):
        """Start a new, empty patch, between frames."""
        return self._load(lambda: self.host.new_patch(), None)

    def open_patch_file(self, path):
        """Open a patch file chosen in the window's file dialog (WindowApi.open_patch_file)."""
        kept = self._kept_at(path)
        return self._load(lambda: self.host.open_patch(path), kept.get("name"), kept.get("file"))

    @needs_host
    def save_patch_file(self, host, path):
        """Write the running patch to a file chosen in the window's file dialog, which has asked
        about replacing one: in the Patches library's folder, as the patch of that name."""
        if not path.lower().endswith(store.EXT):
            path += store.EXT
            if os.path.exists(path):        # not the file the dialog asked about
                return {"ok": False, "error": f"there is a {os.path.basename(path)} there already: "
                                              "pick it in the dialog to replace it"}
        kept = self._kept_at(path)
        if "name" in kept:
            return self.save_patch(kept["name"], overwrite=True)
        path = kept["file"]
        try:
            host.save_patch(path)
        except OSError as e:
            return {"ok": False, "error": f"can't save the patch: {e}"}
        self._patch_kept(file=path)         # the library's copy of the name it had doesn't hold these changes
        return {"ok": True}

    def touchosc_layout(self):
        """A TouchOSC layout of the running patch (touchosc_export.for_patch: its Perform view on a
        strip, its Groups' Controls and its Routers' and Matrices' basics on pages), in File >
        Settings > TouchOSC's colours, arranged by the patch's Layout document as the served
        layout is (layout_tree.exported, #838): (bytes,
        {"laid_out", "left_out", "pages", "controls", "notes"}, file name),
        or None without a Host or a patch."""
        host = self.host
        if host is None:
            return None
        palette = touchosc_palette.colours(settings.read_touchosc(self.folder)["palette"])     # off the lock: a file
        title = self.patch_name or "MagicLumenSynth"
        taken = touchosc_export.snapshot(host)
        if taken is None:
            return None
        patch, instances, saved = taken
        xml, info = touchosc_export.xml_for_patch(patch, instances, title, palette, saved)     # off the lock, as the served layout's
        data, info = layout_tree.exported(xml, info, controller_layout.of(patch), palette, Locked(host))
        if settings.read_osc_names(self.folder)["use_0_3"]:
            data = touchosc_export.packed(Names.of(host).xml(zlib.decompress(data).decode("utf-8")))
        return data, info, f"{title}.tosc"

    def served_touchosc_layout(self):
        """The layout served to TouchOSC (touchosc_serve.py): touchosc_layout's, as its XML; None
        without a patch. Made off the Host's lock, so frames run meanwhile (#894)."""
        host = self.host
        if host is None or host.graph is None:
            return None
        palette = touchosc_palette.colours(settings.read_touchosc(self.folder)["palette"])     # off the lock: a file
        title = self.patch_name or "MagicLumenSynth"
        taken = touchosc_export.snapshot(host)
        if taken is None:                   # closed since
            return None
        patch, instances, saved = taken
        return touchosc_export.xml_for_patch(patch, instances, title, palette, saved, thumbs=True)[0]   # TouchOSC gets no THUMB

    def editing_refused(self):
        """Why a web controller page can't edit the layout now (the builder, ADR 0016), or "":
        never while an Output is on air. Here that is one the app can tell is watched: a Full
        Screen or a Mapping's projector showing on a display, or an NDI or OMT Output with a
        receiver. An Output over Spout or Syphon sends whether or not anything receives it, so
        it doesn't count (a Full Screen with no display still sends so): the setting is its guard,
        off as the app starts and by itself after so long with no edit (AllowEditing)."""
        host = self.host
        if host is None or host.graph is None:
            return "No patch is running"

        live = host.shown_outputs()
        if not live:
            return ""
        def named():
            instances = host.graph.instances if host.graph is not None else {}     # a patch may have closed since
            return [instances[i].name if i in instances else i for i in live]
        names = host.read(named)
        return f"{', '.join(names)} {'is' if len(names) == 1 else 'are'} on air: the layout is edited while no Output is shown or received"

    def served_touchosc_signature(self):
        """What the served layout shows, cheaply (touchosc_serve.patch_signature): it is made
        again when this changes. Its last part is the patch's Layout document, which arranges the
        layout but isn't what it is generated from. None without a patch.
        Asked twice a second by each server with a controller connected, so the patch is copied and read
        only when it may show something else: the host told of more than values (Host.structure), the
        graph is another, a document (the palette's) was written, or SIGNATURE_EVERY passed, in case one
        changed with none of those."""
        host = self.host
        graph = host.graph if host is not None else None
        if graph is None:
            return None
        under, now = (weakref.ref(graph), host.structure, store.writes()), time.monotonic()     # before the patch is read
        was, at, shows = self._layout_shows
        if was != under or now - at >= SIGNATURE_EVERY:
            with background.job(host, SIGNATURE_JOB):
                try:
                    patch = host.patch()
                except RuntimeError:            # the patch went (closed) since
                    return None
                background.give_way()
                section = patch.pop(controller_layout.FIELD, None)      # host.patch()'s own copy
                shows = (patch_signature(patch), json.dumps(settings.read_touchosc(self.folder)["palette"], sort_keys=True),
                         json.dumps(section, sort_keys=True, default=str))
            self._layout_shows = under, now, shows
        patch, palette, section = shows
        # a module read again (a plugin rescanned) has a manifest of its own, the patch the same
        manifests = tuple((i.id, id(i.manifest)) for i in list(graph.instances.values()))
        return patch, manifests, self.patch_name, palette, section

    def serve_touchosc(self, setting):
        """Serve the layout to TouchOSC, or stop, as `setting` ({"on", "port"}: settings.
        read_touchosc's "serve") says; advertised beside OSC while it serves. Returns its status."""
        server = self.touchosc_server
        if server is None:                  # no frames running yet: _start_inputs serves it
            return None
        running = server.status()
        if setting["on"] and not (running["running"] and running["port"] == setting["port"]):
            if not server.start(setting["port"]):
                print(server.error, flush=True)
        elif not setting["on"]:
            server.stop()                   # also clears an error a failed start left
        if self.advertiser is not None:
            serving = server.status()
            self.advertiser.also(TOUCHOSC_SERVICE, serving["port"] if serving["running"] else None, touchosc_txt())
        return server.status()

    def serve_controller(self, setting):
        """Serve the web controller, or stop, as `setting` ({"on", "code"}: settings.
        read_controller) says, on this run's controller port, and tell its open pages whether
        they may edit the layout now (Allow editing, #841). Returns controller_status()."""
        wc = self.web_controller
        if wc is None:                      # no frames running yet: _start_inputs serves it
            return None
        if setting["code"] != wc.code:
            wc.set_code(setting["code"])
        if setting["on"] and (wc.server is None or wc.alone):
            if wc.start(self.ports["controller"]):
                print(f"Web controller: on TCP port {wc.port} (File > Settings > Web controller has its QR code)",
                      flush=True)                # never the link: it carries the pairing code, and logs get shared
            else:
                print(wc.error, flush=True)
        elif not setting["on"] and not wc.alone:
            if wc.window_open():            # the layout editor and the Controller window stay, on this computer alone
                wc.start_alone(self.ports["controller"])
            else:
                wc.stop()
        wc.tell_editing()
        return self.controller_status()

    def layout_editor(self):
        """Window > Layout editor (POST /api/controller/editor): {"ok", "url"}, the page the window
        shows, which edits the controller layout on this computer (#688). With the web controller
        off it is served to this computer alone."""
        return self._controller_page(editor_url)

    def controller_window(self):
        """Window > Controller (POST /api/controller/window): {"ok", "url"}, the web controller's page
        for a window on this computer that only plays (#906), served as layout_editor's is."""
        return self._controller_page(player_url)

    def _controller_page(self, url_of):
        """{"ok", "url"}: a page of the web controller's for a window on this computer (`url_of`:
        editor_url or player_url), served to this computer alone while the web controller is off."""
        wc = self.web_controller
        if wc is None:
            return {"ok": False, "error": "the app is still starting"}
        if wc.server is None and not wc.start_alone(self.ports["controller"]):
            return {"ok": False, "error": wc.error}
        return {"ok": True, "url": url_of(wc.port, wc.code)}

    def controller_status(self):
        """File > Settings > Web controller: the server's status (WebController.status) with "qrs",
        an SVG of each link's QR code (qr.py), or None before frames run."""
        wc = self.web_controller
        if wc is None:
            return None
        out = wc.status()
        out["qrs"] = [qr.svg(url) for url in out["urls"]]
        return out

    def new_controller_code(self):
        """File > Settings > Web controller > New code (POST /api/controller/code): pair with a
        fresh code, kept; the pages paired with the old one are closed and must scan again."""
        try:
            kept = settings.write_controller(self.folder, {**settings.read_controller(self.folder),
                                                           "code": settings.new_controller_code()})
        except OSError as e:
            return {"ok": False, "error": f"couldn't keep the settings: {e}"}
        return {"ok": True, "controller": self._controller(kept), "controller_serving": self.serve_controller(kept)}

    def serve_now_playing(self, setting):
        """Serve the Now playing page, or stop, as `setting` (settings.read_now_playing) says.
        Returns now_playing_status()."""
        page = self.now_playing_page
        if page is None:                    # no frames running yet: _start_inputs serves it
            return None
        page.set_code(setting["code"])
        if not setting["on"]:
            page.stop()
        elif page.port != setting["port"]:
            ok = page.start(setting["port"])
            print(f"Now playing page: on TCP port {page.port} (File > Settings > Now playing page has its QR code)"
                  if ok else page.error, flush=True)        # never the link: logs get shared
        return self.now_playing_status()

    def now_playing_status(self):
        """File > Settings > Now playing page: NowPlayingPage.status with "qrs", an SVG of each
        link's QR code, and "timers", the same for each Countdown's stage timer: [{"name", "urls",
        "qrs"}], none while it isn't serving. None before frames run."""
        page = self.now_playing_page
        if page is None:
            return None
        out = page.status()
        out["qrs"], out["timers"] = [qr.svg(url) for url in out["urls"]], []
        for t in now_playing.timers(self.host.graph if self.host is not None else None) if out["urls"] else ():
            urls = [timer_url(url, t["id"]) for url in out["urls"]]
            try:
                out["timers"].append({"name": t["name"], "urls": urls, "qrs": [qr.svg(url) for url in urls]})
            except ValueError:              # an id too long for a QR code: the page's own link still opens it
                log.info("no QR code for the stage timer of %s: its link is too long", t["name"])
        return out

    def new_now_playing_code(self):
        """File > Settings > Now playing page > New code (POST /api/now_playing/code): the link given
        out so far opens nothing from now on."""
        try:
            kept = settings.write_now_playing(self.folder, {**settings.read_now_playing(self.folder),
                                                            "code": settings.new_view_code()})
        except OSError as e:
            return {"ok": False, "error": f"couldn't keep the settings: {e}"}
        return {"ok": True, "now_playing": kept, "now_playing_serving": self.serve_now_playing(kept)}

    def save_touchosc_file(self, path):
        """Write the running patch's TouchOSC layout to a file chosen in the window's dialog:
        {"ok", "path", "laid_out", "left_out", "pages", "controls", "notes"} or {"ok": False, "error"}."""
        made = self.touchosc_layout()
        if made is None:
            return {"ok": False, "error": self.host_error}
        data, info, _ = made
        try:
            with open(path, "wb") as f:
                f.write(data)
        except OSError as e:
            return {"ok": False, "error": f"can't save the layout: {e}"}
        return {"ok": True, "path": path, **info}

    def _load(self, load, name, file=None):
        def run():
            self.host.check_unlocked()          # another patch in place of the one on air
            if devices.local_build() and self.host.graph is not None:
                try:                        # the running patch's cameras, for the next time it opens
                    devices.remember(self.folder, self.host.patch(),
                                     lambda module, pid: self.host.registry.get(module).parameter(pid).default)
                except Exception:           # never in the way of opening a patch
                    log.warning("couldn't keep the patch's camera settings", exc_info=True)
            load()
            return self.frame
        ok, result = self.on_frame_thread(run)
        if not ok:
            return {"ok": False, "error": result}
        self._patch_kept(name, file)
        return {"ok": True, "name": name, "frame": result}

    @staticmethod
    def _layers(host, instance_id):
        """A Compositor's layers for the state (Host.compositor), or [] if a patch loaded since."""
        try:
            return host.compositor(instance_id)
        except KeyError:
            return []

    def edit(self, edits, outputs=False):
        if not isinstance(edits, list):
            return {"ok": False, "error": "edits are a list"}

        def ids():
            return list(self.host.graph.instances) if self.host.graph is not None else []

        def apply():
            before = set(ids())
            if node_graph.positions(edits):     # a box given a position: the boxes without one stay put (#436)
                self.host.edit(lambda patch: node_graph.pins(self.host) + edits, outputs=outputs)
            else:
                self.host.apply_edits(edits, outputs=outputs)
            stepped = self.host.outputs_stepped if outputs_undo.op_of(edits) is not None else None
            return self.frame, [i for i in ids() if i not in before], stepped
        ok, result = self.on_frame_thread(apply)
        if not ok:
            return {"ok": False, "error": result}
        frame, added, stepped = result          # added: the page selects a new box (#436)
        return {"ok": True, "frame": frame, "added": added, **({} if stepped is None else {"stepped": stepped})}

    @needs_host
    def add_output(self, host, body):
        """POST /api/output/add (#975)."""
        ok, result = self.on_frame_thread(lambda: (host.add_output(body.get("picture"), body.get("over"), body.get("screen")), self.frame))
        return {"ok": True, "id": result[0], "frame": result[1]} if ok else {"ok": False, "error": result}

    @needs_host
    def place_full_screen(self, host, instance_id):
        """POST /api/output/place."""
        ok, result = self.on_frame_thread(lambda: (host.place_full_screen(instance_id), self.frame))
        return {"ok": True, "id": result[0], "frame": result[1]} if ok else {"ok": False, "error": result}

    @needs_host
    def map_pointer(self, host, instance_id, at):
        """POST /api/map_pointer (#962). Taken between frames, so it never fights a frame for the
        host's lock, and a page that sends one at a time sends no more than one a frame."""
        try:
            host.at_next_frame(lambda: host.map_pointer(str(instance_id), at))
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True}

    @needs_host
    def lock_edits(self, host, locked):
        """Lock editing on air, or unlock it by hand (POST /api/edit_lock; Host.lock_edits): {"ok",
        "edit_lock"}."""
        host.lock_edits(locked)
        return {"ok": True, "edit_lock": host.edit_lock()}

    def tidy(self):
        """Tidy the node graph (node_graph.tidy, one undo step): {"ok", "frame", "positions": {box
        id: [x, y]}} or {"ok": false, "error"}."""
        def run():
            return self.frame, node_graph.tidy(self.host)
        ok, result = self.on_frame_thread(run)
        if not ok:
            return {"ok": False, "error": result}
        frame, positions = result
        return {"ok": True, "frame": frame, "positions": positions}

    def graph_copy(self, ids):
        """Copy (node_graph.copy_text): {"ok", "text"} or {"ok": false, "error"}."""
        ok, result = self.on_frame_thread(lambda: node_graph.copy_text(self.host, ids))
        return {"ok": True, "text": result} if ok else {"ok": False, "error": result}

    def graph_paste(self, text, at=None, inputs=False, group=None):
        """Paste (node_graph.paste): {"ok", "frame", "ids"} or {"ok": false, "error"}."""
        return self._pasted(lambda: node_graph.paste(self.host, text, at, bool(inputs), group))

    def graph_duplicate(self, ids, group=None):
        """Duplicate (node_graph.duplicate): {"ok", "frame", "ids"} or {"ok": false, "error"}."""
        return self._pasted(lambda: node_graph.duplicate(self.host, ids, group))

    @needs_host
    def values(self, host, body):
        """Copy settings and Paste settings (POST /api/values; Host.copy_settings, paste_settings), and
        with "param" one parameter's (Host.copy_parameter, paste_parameter)."""
        action = body.get("action")
        try:
            if "param" in body and action in ("copy", "paste"):
                on = body.get("instance"), body["param"]
                return {"ok": True, **((host.copy_parameter if action == "copy" else host.paste_parameter)(*on) or {})}
            if action == "copy":
                host.copy_settings(body.get("instance"))
                return {"ok": True}
            if action == "paste":
                ids = body.get("instances")
                return {"ok": True, **host.paste_settings(ids if isinstance(ids, list) else [])}
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": False, "error": f"unknown action {action!r}"}

    @needs_host
    def groups(self, host, body):
        """The Group library (POST /api/groups, group_library.py): {"action": "list"} -> {"ok",
        "groups"}; "save" {"group", "name", "description"?, "replace"?} -> {"ok", "name", "revision"}
        or {"ok": false, "exists"} (the page asks, then sends replace); "place" {"name" | "text",
        "at"?, "on"?, "into"?} -> {"ok", "frame", "ids"}; "export" {"name"} -> {"ok", "text",
        "file"}; "import" {"text", "name"?, "replace"?} -> as save; "delete" {"name"} -> {"ok"}.
        Anything else, or one that can't: {"ok": false, "error"}, and nothing changes."""
        action = body.get("action", "list")
        library = host.group_library
        try:
            if action == "list":
                return {"ok": True, "groups": library.listing()}
            if action == "export":
                text, filename = library.export(body.get("name"))
                return {"ok": True, "text": text, "file": filename}
            if action == "import":
                return {"ok": True, **library.import_text(body.get("text"), body.get("name") or None,
                                                          bool(body.get("replace")))}
            if action == "delete":
                if not library.delete(body.get("name")):
                    return {"ok": False, "error": f'there is no Group of yours called "{body.get("name")}"'}
                return {"ok": True}
        except GroupExists as e:
            return {"ok": False, "exists": e.name}
        except (ValueError, OSError) as e:
            return {"ok": False, "error": str(e)}
        if action == "place":
            def place():
                group = body.get("name")
                if group is None:
                    group = parse_group(body.get("text"))
                return node_graph.place_group(host, group, at=body.get("at"), on=body.get("on"), into=body.get("into"))
            return self._pasted(place)
        if action == "save":
            def save():
                try:
                    return node_graph.save_group(host, body.get("group"), body.get("name"),
                                                 body.get("description") or "", bool(body.get("replace")))
                except GroupExists as e:
                    return {"exists": e.name}
            ok, result = self.on_frame_thread(save)
            if not ok:
                return {"ok": False, "error": result}
            return {"ok": False, **result} if "exists" in result else {"ok": True, **result}
        return {"ok": False, "error": f"not a Group library action: {action!r}"}

    @needs_host
    def presets_file(self, host, body):
        """File > Export presets… and Import presets… (POST /api/presets, presets.py): {"action":
        "export"} -> {"ok", "text", "file"}; "import" {"text"} -> {"ok", "imported": [{"module",
        "name", "as"}], "skipped": [{"module", "presets"}]}. Anything else, or a file that isn't
        a presets file: {"ok": false, "error"}, and nothing changes."""
        action = body.get("action")
        try:
            if action == "export":
                text, filename = host.export_presets()
                return {"ok": True, "text": text, "file": filename}
            if action == "import":
                return {"ok": True, **host.import_presets(body.get("text"))}
        except (ValueError, OSError) as e:
            return {"ok": False, "error": str(e)}
        return {"ok": False, "error": f"not a presets file action: {action!r}"}

    def _pasted(self, paste):
        ok, result = self.on_frame_thread(lambda: (paste(), self.frame))
        if not ok:
            return {"ok": False, "error": result}
        ids, frame = result
        return {"ok": True, "frame": frame, "ids": ids}

    @needs_host
    def edit_layout(self, host, op):
        """A change to the pane layout (Host.edit_layout); {"ok", "layout"} or {"ok": false, "error"}."""
        try:
            return {"ok": True, "layout": host.edit_layout(op)}
        except ValueError as e:                     # LayoutError
            return {"ok": False, "error": str(e)}

    def dmx_state(self):
        """The watched universes, for the Follower's Source list: [{"protocol", "universe",
        "group"}]; their channels are left out of "measures" (1023 a universe, 10 times a second)."""
        if self.dmx is None:
            return {"universes": []}
        return {"universes": [{"protocol": p, "universe": u, "group": dmx_group(p, u)}
                              for p in self.dmx.protocols() for u in self.dmx.settings["universes"]]}

    def dmx_get(self, protocol=None, universe=None):
        """The DMX pane: its settings, whether it listens, and the monitor of one universe."""
        if self.dmx is None:
            return {"settings": settings.read_dmx(self.folder), "status": {"listening": {}, "error": self.host_error},
                    "monitor": None, "defaults": dict(settings.DEFAULT_DMX)}
        try:
            seen = self.dmx.monitor(protocol, int(universe)) if protocol and universe is not None else None
        except ValueError:
            seen = None
        return {"settings": dict(self.dmx.settings), "status": self.dmx.status(), "monitor": seen,
                "defaults": dict(settings.DEFAULT_DMX)}

    def dmx_set(self, doc):
        """Keep the DMX settings and listen as they say; {"ok", "settings"} or {"ok": False, "error"}."""
        if self.dmx is None:
            return {"ok": False, "error": self.host_error or "starting"}
        try:
            kept = settings.write_dmx(self.folder, doc)
        except (OSError, ValueError) as e:
            return {"ok": False, "error": str(e)}
        self.dmx.configure(kept)
        return {"ok": not self.dmx.error, "settings": kept, **({"error": self.dmx.error} if self.dmx.error else {})}

    def audio_get(self, list_devices=False):
        """The Audio pane: its settings, whether it captures and the meters; the devices too when
        asked (PortAudio lists them all, each host API's, so not ten times a second)."""
        defaults = settings.DEFAULT_AUDIO
        if self.audio is None:
            return {"settings": settings.read_audio(self.folder), "defaults": defaults,
                    "devices": [] if list_devices else None,
                    "status": {"capturing": None, "samplerate": None, "error": self.host_error},
                    "meters": None}
        return {"settings": dict(self.audio.settings), "defaults": defaults,
                "devices": self.audio.devices() if list_devices else None,
                "status": self.audio.status(), "meters": self.audio.meters()}

    def audio_set(self, doc):
        """Keep the Audio settings and capture as they say; {"ok", "settings"} or {"ok": False, "error"}."""
        if self.audio is None:
            return {"ok": False, "error": self.host_error or "starting"}
        try:
            kept = settings.write_audio(self.folder, doc)
        except (OSError, ValueError) as e:
            return {"ok": False, "error": str(e)}
        self.audio.configure(kept)
        error = self.audio.error
        return {"ok": not error, "settings": kept, **({"error": error} if error else {})}

    def set_midi_port(self, name):
        if self.usb_midi is None:
            return {"ok": False, "error": "USB MIDI needs python-rtmidi (pip install python-rtmidi)"}
        ok = self.usb_midi.open(str(name))
        return {"ok": ok, "error": self.usb_midi.error}

    @needs_host
    def midi_learn(self, host, address, args=None, value=None):
        if address is None:
            host.midi_map.cancel()
            return {"ok": True}
        try:
            host.midi_map.learn(str(address), args if isinstance(args, list) else None, value)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True}

    @needs_host
    def midi_clear(self, host, address, args=None, value=None, kind=None):
        return {"ok": host.midi_map.clear(str(address), args if isinstance(args, list) else None, value,
                                          kind if kind in ("midi", "dmx") else None)}

    @needs_host
    def midi_dmx(self, host, body):
        try:
            host.midi_map.set_dmx(str(body.get("address", "")), body.get("args") if isinstance(body.get("args"), list) else None,
                                  body.get("value"), body.get("protocol"), body.get("universe"), body.get("channel"),
                                  body.get("fine"))
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True}

    @needs_host
    def midi_pad(self, host, body):
        try:
            host.midi_map.set_pad(str(body.get("address", "")), body.get("args") if isinstance(body.get("args"), list) else None,
                                  body.get("value"), body.get("deadzone"), body.get("invert"), body.get("mode"))
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True}

    def preview_png(self, key, output=None):
        """(PNG bytes, frame) of a preview, or None: an instance's thumbnail, or for key "full"
        an Output (output: its id; None: the first) at full resolution."""
        if key == "full":
            outputs = [o for o, _ in self.outputs(self.host)]
            output = output if output is not None else (outputs[0] if outputs else None)
            if output not in outputs:
                return None
            self._full_until[output] = time.monotonic() + FULL_PREVIEW_HOLD
            key = FULL_KEY + output
        elif key.startswith(FULL_KEY):
            return None
        image = self._images.get(key)
        if image is None:
            return None
        pixels, frame = image
        cached = self._png.get(key)
        if cached is None or cached[0] != frame:
            buf = io.BytesIO()
            Image.fromarray(pixels, "RGB").save(buf, "PNG", compress_level=1)
            cached = self._png[key] = (frame, buf.getvalue())
        return cached[1], frame


FULL_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Magic LumenSynth - full preview</title>
<style>html,body{margin:0;height:100%;background:#000}img{width:100%;height:100%;object-fit:contain;display:block}</style>
</head><body><img id="v" alt=""><script>
const v = document.getElementById("v"), output = new URLSearchParams(location.search).get("output");
const query = output ? "output=" + encodeURIComponent(output) + "&" : "";
function next() { const i = new Image(); i.onload = () => { v.src = i.src; setTimeout(next, 30); };
  i.onerror = () => setTimeout(next, 500); i.src = "/api/preview/full.png?" + query + "t=" + Date.now(); }
next();
</script></body></html>"""


def _handler(app):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body, ctype, headers=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            if "Cache-Control" not in (headers or {}):
                self.send_header("Cache-Control", "no-store")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj).encode(), "application/json")

        def _viewer_socket(self):
            """GET /api/viewers with Upgrade: websocket: the Viewer feed (viewer_feed.py)."""
            key = self.headers.get("Sec-WebSocket-Key")
            if not key or "websocket" not in (self.headers.get("Upgrade") or "").lower():
                return self._json({"error": "a WebSocket"}, 400)
            self.protocol_version = "HTTP/1.1"         # a WebSocket upgrade is HTTP/1.1
            self.send_response(101, "Switching Protocols")
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", accept_key(key))
            self.end_headers()
            self.wfile.flush()
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.close_connection = True
            app.viewer_feed.attach(self.connection).serve()     # until the page closes it

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if path == "/api/viewers":
                return self._viewer_socket()
            if path in ("/", "/index.html"):
                return self._send(200, page_source.page_text().encode(), "text/html; charset=utf-8")
            if path == menu.TOUCHOSC_PATCH_URL:        # the running patch's layout (#398)
                made = app.touchosc_layout()
                if made is None:
                    return self._send(503, b"no host", "text/plain")
                data, info, name = made
                safe = "".join(c if c.isalnum() or c in " -_." else "_" for c in name)
                return self._send(200, data, "application/octet-stream",
                                  {"Content-Disposition": f'attachment; filename="{safe}"',
                                   "X-Left-Out": str(len(info["left_out"]))})
            if path == TOUCHOSC_URL:
                with open(TOUCHOSC_LAYOUT, "rb") as f:
                    return self._send(200, f.read(), "application/octet-stream",
                                      {"Content-Disposition": 'attachment; filename="MagicLumenSynth.tosc"'})
            if path == "/full":
                return self._send(200, FULL_PAGE.encode(), "text/html; charset=utf-8")
            if path == "/api/config":
                return self._json(app.config())
            if path == "/api/state":
                since = urllib.parse.parse_qs(query, keep_blank_values=True).get("since")
                return self._json(app.state() if since is None else app.poll_state(since[0]))
            if path == "/api/menu":
                return self._json(app.menu(urllib.parse.parse_qs(query).get("window", [None])[0]))
            if path == "/api/update":
                return self._json(app.updater.status())
            if path == "/api/settings":
                return self._json(app.settings_state())
            if path == "/api/keys":
                return self._json(app.keys_page())
            if path == "/api/dmx":
                q = urllib.parse.parse_qs(query)
                return self._json(app.dmx_get(q.get("protocol", [None])[0], q.get("universe", [None])[0]))
            if path == "/api/now_playing":
                return self._json(app.now_playing.read())
            if path == "/api/monitor":
                return self._json(app.monitor(urllib.parse.parse_qs(query).get("rev", [None])[0]))
            if path == "/api/shaders":
                q = urllib.parse.parse_qs(query)
                return self._json(app.shaders(q.get("q", [""])[0], q.get("hidden", [""])[0] == "1",
                                              q.get("last", [""])[0] == "1", q.get("broken", [""])[0] == "1"))
            if path == "/api/canvas/cost":
                q = urllib.parse.parse_qs(query)
                return self._json(app.canvas_cost(q.get("width", [""])[0], q.get("height", [""])[0]))
            if path == "/api/canvas/wizard":
                q = urllib.parse.parse_qs(query)
                return self._json(app.canvas_wizard({k: v[0] for k, v in q.items()}))
            if path == "/api/narrowed_ranges":
                return self._json(app.narrowed_ranges())
            if path == "/api/used_by":
                return self._json(app.used_by(urllib.parse.parse_qs(query).get("id", [""])[0]))
            if path == "/api/audio":
                return self._json(app.audio_get(urllib.parse.parse_qs(query).get("devices", [""])[0] == "1"))
            if path == "/api/scan/view.png":
                q = urllib.parse.parse_qs(query)
                found = app.scan_view_png(q.get("mapping", [""])[0], q.get("surface", [None])[0])
                if found is None:
                    return self._json({"error": "no scan yet"}, 404)
                return self._send(200, found, "image/png")
            if path == "/api/scan/coverage.png":
                found = app.coverage_png(urllib.parse.parse_qs(query).get("projectors", [""])[0])
                if found is None:
                    return self._json({"error": "no scans of these projectors yet"}, 404)
                return self._send(200, found, "image/png")
            if path == "/api/canvas/overlap.png":
                asked = urllib.parse.parse_qs(query)
                found = app.overlap_png(asked.get("picture", [""])[0], asked.get("hide", [""])[0])
                if found is None:
                    return self._json({"error": "no such picture"}, 404)
                return self._send(200, found, "image/png")
            if path == "/api/scan/markers.png":
                return self._send(200, app.markers_png(), "image/png",
                                  {"Content-Disposition": 'inline; filename="corner-markers.png"'})
            if path.startswith("/api/shader_thumb/") and path.endswith(".png"):
                key = path[len("/api/shader_thumb/"):-4]
                found = app.shader_thumbs.cache.png(key) if re.fullmatch(r"[0-9a-f]{1,64}", key) else None
                if found is None:
                    return self._json({"error": "no thumbnail"}, 404)
                return self._send(200, found, "image/png", {"Cache-Control": "max-age=31536000, immutable"})
            if path.startswith("/api/preview/") and path.endswith(".png"):
                output = urllib.parse.parse_qs(query).get("output", [None])[0]
                found = app.preview_png(urllib.parse.unquote(path[len("/api/preview/"):-4]), output)
                if found is None:
                    return self._json({"error": "no preview yet"}, 404)
                return self._send(200, found[0], "image/png", {"X-Frame": str(found[1])})
            self._json({"error": "not found"}, 404)

        def do_POST(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self._json({"ok": False, "error": "send a JSON object"}, 400)
            path = self.path.split("?")[0]
            try:
                return self._post(path, body)
            finally:                            # once it is done: a poll that began meanwhile saw half of it
                if path not in ASKING_POSTS and not (path == "/api/scan" and body.get("action", "status") == "status"):
                    app.posts += 1              # the next poll builds the state's slow parts again

        def _post(self, path, body):
            if path == "/api/control":
                args = body.get("args", [])
                return self._json(app.control(body.get("address", ""), args if isinstance(args, list) else [args],
                                              body.get("hand") is True))
            if path == "/api/canvas":
                return self._json(app.set_canvas(body.get("width"), body.get("height")))
            if path == "/api/last_preview":
                return self._json(app.choose_preview(body.get("instance", "")))
            if path == "/api/select":
                return self._json(app.select(body.get("instance", ""), body.get("show", True) is not False))
            if path == "/api/full_screen/check":
                return self._json(app.check_full_screen(body.get("display", "")))
            if path == "/api/patch/save":
                return self._json(app.save_again() if body.get("again") is True
                                  else app.save_patch(body.get("name"), bool(body.get("overwrite"))))
            if path == "/api/patch/open":
                return self._json(app.open_patch(body.get("name"), bool(body.get("bundled"))))
            if path == "/api/patch/new":
                return self._json(app.new_patch())
            if path == "/api/edit":
                return self._json(app.edit(body.get("edits"), outputs=body.get("outputs") is True))
            if path == "/api/output/add":
                return self._json(app.add_output(body))
            if path == "/api/output/place":
                return self._json(app.place_full_screen(body.get("id", "")))
            if path == "/api/map_pointer":
                return self._json(app.map_pointer(body.get("id", ""), body.get("at")))
            if path == "/api/edit_lock":
                return self._json(app.lock_edits(body.get("locked") is not False))
            if path == "/api/shader":
                return self._json(app.add_shader(body))
            if path == "/api/import_shaders":
                return self._json(app.import_shaders(body))
            if path == "/api/shader_thumbs":
                return self._json(app.shader_thumbnails(body))
            if path == "/api/shader_marks":
                return self._json(app.shader_marks(body))
            if path == "/api/shader_sort":
                return self._json(app.shader_sort(body))
            if path == "/api/shader_delete":
                return self._json(app.shader_delete(body))
            if path == "/api/shaders_folder":
                return self._json(app.shaders_folder(body))
            if path == "/api/controller/editor":
                return self._json(app.layout_editor())
            if path == "/api/controller/window":
                return self._json(app.controller_window())
            if path == "/api/controller/code":
                return self._json(app.new_controller_code())
            if path == "/api/now_playing/code":
                return self._json(app.new_now_playing_code())
            if path == "/api/ffgl":
                return self._json(app.ffgl(body))
            if path == "/api/graph/tidy":
                return self._json(app.tidy())
            if path == "/api/graph/copy":
                return self._json(app.graph_copy(body.get("ids")))
            if path == "/api/graph/paste":
                return self._json(app.graph_paste(body.get("text"), body.get("at"), body.get("inputs"), body.get("group")))
            if path == "/api/graph/duplicate":
                return self._json(app.graph_duplicate(body.get("ids"), body.get("group")))
            if path == "/api/values":
                return self._json(app.values(body))
            if path == "/api/groups":
                return self._json(app.groups(body))
            if path == "/api/presets":
                return self._json(app.presets_file(body))
            if path == "/api/layout":
                return self._json(app.edit_layout(body))
            if path == "/api/mapping":
                return self._json(app.mapping(body))
            if path == "/api/scan":
                return self._json(app.scan(body))
            if path == "/api/midi":
                return self._json(app.set_midi_port(body.get("port", "")))
            if path == "/api/dmx":
                return self._json(app.dmx_set(body.get("settings")))
            if path == "/api/monitor":
                return self._json(app.monitor_set(body))
            if path == "/api/audio":
                return self._json(app.audio_set(body.get("settings")))
            if path == "/api/midi/learn":
                return self._json(app.midi_learn(body.get("address"), body.get("args"), body.get("value")))
            if path == "/api/midi/clear":
                return self._json(app.midi_clear(body.get("address", ""), body.get("args"), body.get("value"),
                                                 body.get("kind")))
            if path == "/api/midi/pad":
                return self._json(app.midi_pad(body))
            if path == "/api/midi/dmx":
                return self._json(app.midi_dmx(body))
            if path == "/api/gpu_apps/dismiss":
                app.gpu_apps.dismiss()
                return self._json({"ok": True})
            if path == "/api/update/check":
                app.updater.check_async()
                return self._json({"ok": True})
            if path == "/api/update/settings":
                app.updater.set_check_on_start(bool(body.get("check_on_start")))
                return self._json({"ok": True})
            if path == "/api/settings":
                return self._json(app.save_settings(body))
            if path == "/api/keys":
                return self._json(app.keys_edit(body))
            if path in ("/api/first_run/dismiss", "/api/address_note/dismiss"):
                try:
                    (first_run if "first_run" in path else address_note).dismiss(app.folder)
                except OSError as e:
                    return self._json({"ok": False, "error": f"Couldn't keep that: {e}"})
                return self._json({"ok": True})
            if path == "/api/update/install":
                try:
                    app.updater.install_async(app.stop)     # stops once the new exe is in place
                except RuntimeError as e:
                    return self._json({"ok": False, "error": str(e)})
                return self._json({"ok": True})
            if path == "/api/patch/guide":
                try:
                    guide = bundled.about(str(body.get("name")))["guide"]
                except KeyError:
                    guide = None
                if guide:
                    webbrowser.open(guide)
                return self._json({"ok": bool(guide)})
            if path == "/api/support/open":
                link = support.url(body.get("which"))     # only a link About shows, never one sent here
                if link:
                    webbrowser.open(link)
                return self._json({"ok": bool(link)})
            if path == "/api/update/open":
                page = app.updater.page()           # only the page GitHub named, never one sent here
                if page:
                    webbrowser.open(page)
                return self._json({"ok": bool(page)})
            if path == "/api/quit":
                self._json({"ok": True})
                return app.stop()
            self._json({"error": "not found"}, 404)

    return Handler
