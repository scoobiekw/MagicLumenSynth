"""MagicLumenSynth's settings folder and the patch it reopens at start.

The folder is MagicLumenSynth's own, beside Magic Moire Studio's (`MoireStudio`) and never it:
%APPDATA%/MagicLumenSynth on Windows, ~/Library/Application Support/MagicLumenSynth on macOS,
$XDG_CONFIG_HOME (or ~/.config)/MagicLumenSynth elsewhere. LUMENSYNTH_CONFIG_DIR moves it (tests
and dev); Magic Moire Studio's MOIRE_CONFIG_DIR doesn't, so each app can have its own.

It holds last_patch.json: the running patch, written a moment after every change, so the
host reopens where the performer left off; presets/<module>/<name>.json, the Presets
(presets.py); ports.json, the ports set in File > Settings (read_ports, write_ports); and
frame_rate.json, its frame rate and headroom (read_frame_rate, write_frame_rate); history.json,
the GPU memory the modules' histories may take (read_history, write_history); quality.json, the
Quality level (read_quality, write_quality: quality.py); blackout.json, the beats the master
Blackout fades over (read_blackout, write_blackout: blackout.py); lag_compensation.json, the Master
clock's Lag compensation and the sources not compensated (read_lag, write_lag: clock.py, #943);
pulse.json, whether tap, ×2,
÷2 and Resync go to Pulse's OSC input, and where (read_pulse, write_pulse: pulse_out.py, #532); touchosc.json, the exported
TouchOSC layout's colours and whether the layout is served to TouchOSC, on which port, File >
Settings > TouchOSC (read_touchosc, write_touchosc: touchosc_palette.py, touchosc_serve.py); dmx.json and
audio.json, DMX in's and audio in's settings (read_dmx, read_audio); folders.json, the folders
added by hand: "ffgl", those File > FFGL plugins scans beside the Shaders folder's FFGL, and
"import", those File > Scan and Import looks in beside the usual places (read_folders,
write_folders), and "shaders", the Shaders folder when one is set in File > Settings
(read_shaders_folder, write_shaders_folder: shader_folders.root); interface.json, View > Interface
size (read_interface, write_interface: #406); keys.json, the performer's changes to the Profile's
Key bindings and Mouse navigation, only the changes (read_keys, write_keys: File > Settings > Keys,
#454, #455, docs/adr/0010; #260's mouse.json, View > Background drag, moves into it at start:
migrate_mouse); inputs.json, View >
MIDI input, OSC input and DMX input, the global switches for mapped input (read_inputs,
write_inputs: #580, #596); thumbnails.json, File > Settings > Thumbnails: whether instances'
thumbnails still update while an Output is on air (read_thumbnails, write_thumbnails).
store.py reads and writes what else is kept here.
"""
import copy
import math
import os
import secrets
import sys
import threading
import time

from . import blackout
from . import keys
from . import live
from . import patch as patch_file
from . import pulse_out
from . import quality
from . import touchosc_palette
from .clock import LAG_RANGE
from .dmx import UNIVERSES
from .store import read_json
from .store import write_json

ENV = "LUMENSYNTH_CONFIG_DIR"
FOLDER = "MagicLumenSynth"
LAST_PATCH = "last_patch.json"
KEPT_AS = "kept_as"                          # in LAST_PATCH: where that patch was opened from or saved to
KEPT_WITHIN = 10.0                           # seconds between that entry's time and the file's own
UNOPENED = "last_patch.unopened.json"        # a last patch that wouldn't open, kept for later
PORTS = "ports.json"
# The ports, as they come: the page's HTTP server (app.HTTP_PORT: the next free of 20 if it's
# taken), OSC in (osc.OSC_PORT), OSC feedback out (feedback.FEEDBACK_PORT), rtpMIDI's control
# port (midi.RTPMIDI_PORT; its data port is the one after it) and the OSCQuery server's TCP port
# (oscquery.OSCQUERY_PORT), and the web controller's TCP port (web_controller.PORT, on every network
# while File > Settings > Web controller is on).
DEFAULT_PORTS = {"http": 8775, "osc": 9010, "feedback": 9011, "rtpmidi": 5004, "oscquery": 9109, "controller": 9110}
# The two TCP defaults until 0.3.22. ASUS's Armoury Crate holds 9012, 9013 and 9014 on 127.0.0.1 on
# every computer that runs it, where the app now refuses them (tcp_port.py). Save keeps every port,
# chosen or not, so a ports.json naming one of these for its own server never chose it: it is read
# as the default (read_ports).
FORMER_PORTS = {"oscquery": 9012, "controller": 9013}
HTTP_TRIES = 20                             # the page's server takes the next free of this many (app.PORT_TRIES)
PORT_RANGE = (1024, 65535)
FRAME_RATE = "frame_rate.json"
DMX = "dmx.json"
AUDIO = "audio.json"
# The frame rate: one of live.RATES, or live.AUTO (the fastest whose frame the work fits in within
# the headroom); headroom: the share of a frame the work may take (the status line's amber).
DEFAULT_FRAME_RATE = {"rate": live.FPS, "headroom": live.HEADROOM, "viewers": live.FPS}
VIEWER_RATE_RANGE = (1, 60)                 # fps: the most often any Viewer pane is sent a frame
DEFAULT_DMX = {"protocol": "both", "interface": "", "universes": [], "answer_artpoll": False}
DMX_PROTOCOLS = ("artnet", "sacn", "both")
DMX_UNIVERSES = UNIVERSES                                       # Art-Net's Port-Address; E1.31's
HEADROOM_RANGE = (0.5, 1.0)
HISTORY = "history.json"
# The GPU memory, in GB, the modules' histories (history.py) may take between them.
DEFAULT_HISTORY = {"budget_gb": 2.0}
HISTORY_BUDGET_RANGE = (0.25, 64.0)
QUALITY = "quality.json"
DEFAULT_QUALITY = {"level": quality.DEFAULT}        # one of quality.LEVELS
BLACKOUT = "blackout.json"
DEFAULT_BLACKOUT = {"beats": blackout.DEFAULT_BEATS}  # beats of the master clock; 0: a cut
LAG = "lag_compensation.json"
# The Master clock's Lag compensation (#943): how late the picture is seen, ms, and the ids of the
# clock sources whose Compensate is off. The venue's, not the patch's.
DEFAULT_LAG = {"ms": 0.0, "off": []}
PULSE = "pulse.json"
DEFAULT_PULSE = pulse_out.DEFAULT      # tap, ×2, ÷2 and Resync to Pulse's OSC input: off by default
TOUCHOSC = "touchosc.json"
# The exported layout's colours (only those not the rig's), and the layout served to TouchOSC
# (touchosc_serve.py): off by default, on its TCP port.
DEFAULT_TOUCHOSC = {"palette": {}, "serve": {"on": False, "port": 6667}}
CONTROLLER = "controller.json"
# File > Settings > Web controller (web_controller.py, scoobiekw/MagicLumenSynth#684): served on every
# network or not (off by default), and the pairing code its link carries: a page without it is
# refused. The code is kept, so a tablet's Home Screen link still works after a restart; New code
# makes another (read_controller makes the first). Allow editing, beside them on the page, isn't kept:
# it is off whenever the app starts (layout_builder.AllowEditing, scoobiekw/MagicLumenSynth#844).
DEFAULT_CONTROLLER = {"on": False, "code": ""}
CONTROLLER_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"     # no 0/O, 1/I: it may be typed
CONTROLLER_CODE_LENGTH = 6
NOW_PLAYING = "now_playing.json"
# File > Settings > Now playing page (now_playing_page.py, scoobiekw/MagicLumenSynth#905): the
# read-only page's own port, whether it is served on every network (off by default), and its own
# code, kept as the web controller's is. Its length is another than CONTROLLER_CODE_LENGTH, so
# neither code can ever be the other. The port is here, not in ports.json, as the layout server's
# is: a ports.json with a port an older version doesn't know is read there as no ports at all.
DEFAULT_NOW_PLAYING = {"on": False, "port": 9111, "code": ""}
VIEW_CODE_LENGTH = 8
# Audio in (audio.py's AudioIn): the device by name and PortAudio host API ("" device: none,
# nothing captures) and its kind, an input or an output device (what it plays: audio.KINDS), the
# input trim in dB, and the four band edges in Hz (low, mid and high lie between them).
DEFAULT_AUDIO = {"device": "", "api": "", "kind": "input", "trim": 0.0, "edges": [20.0, 250.0, 4000.0, 16000.0]}
AUDIO_KINDS = ("input", "output")
INTERFACE = "interface.json"
# View > Interface size (#406): the page's text and controls at this percentage, in every window.
INTERFACE_SIZES = (100, 125, 150)
DEFAULT_INTERFACE = {"size": 100}
MOUSE = "mouse.json"
# #260's View > Background drag, {"background_drag": "select"|"pan"}: gone with #455, which keeps it
# as Mouse navigation's first choice in keys.json; a folder that still has it moves it there
# (migrate_mouse)
THUMBNAILS = "thumbnails.json"
# File > Settings > Thumbnails: whether the instances' thumbnails (thumbs.py) still update while an
# Output is on air. Off, as the Shader manager's are (shader_thumbs.py): working out which are due
# and reading them back costs the frame thread milliseconds in a large patch, mid-show.
DEFAULT_THUMBNAILS = {"on_air": False}
OSC_NAMES = "osc_names.json"
# File > Settings > OSC addresses: whether what goes out over OSC, OSCQuery and to TouchOSC has the
# names of 0.3 and earlier (old_names.py: colour, centre) in place of 0.4's. What comes in is taken by either.
DEFAULT_OSC_NAMES = {"use_0_3": False}
INPUTS = "inputs.json"
# View > MIDI input and OSC input (#580, as Resolume has): off, mapped MIDI (and game controller)
# controls and OSC control messages move nothing, for safety and while editing. Feedback still
# goes out and MIDI learn still binds while off (midimap.py, osc.py). DMX input (#596): off, DMX
# mappings and DMX learn do nothing; Followers and DMX In boxes still read DMX.
DEFAULT_INPUTS = {"midi": True, "osc": True, "dmx": True}
KEYS = "keys.json"
# File > Settings > Keys (#454): the Profile the keys start from and the performer's changes to it,
# {action: [binding, ...]}, only those (docs/adr/0010), and Mouse navigation's (#455), {choice:
# option}, only those too; never in the patch
DEFAULT_KEYS = {"profile": keys.PROFILE, "changes": {}, "mouse": {}}
AUDIO_TRIM = (-24.0, 24.0)
AUDIO_EDGES = (10.0, 24000.0)
FOLDERS = "folders.json"
FOLDER_KINDS = ("ffgl", "import")          # the lists of folders added by hand (read_folders)
SHADERS_FOLDER = "shaders"                  # folders.json's Shaders folder, when set (read_shaders_folder)


def config_dir(env=None, platform=None, create=True):
    """The settings folder (made if `create`). env and platform default to os.environ and
    sys.platform."""
    env = os.environ if env is None else env
    platform = platform or sys.platform
    if env.get(ENV):
        path = env[ENV]
    else:
        if platform == "win32":
            base = env.get("APPDATA") or os.path.expanduser("~")
        elif platform == "darwin":
            base = os.path.expanduser("~/Library/Application Support")
        else:
            base = env.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        path = os.path.join(base, FOLDER)
    if create:
        os.makedirs(path, exist_ok=True)
    return path


def check_ports(ports):
    """The ports as they will be kept: DEFAULT_PORTS' keys, each a whole number in PORT_RANGE, the
    UDP ones (OSC in, feedback, rtpMIDI's two) all different, OSCQuery's and the web controller's
    TCP ports outside the page's HTTP_TRIES, different, and neither its own former default
    (FORMER_PORTS, which read_ports reads as the default). Raises ValueError saying what's wrong."""
    if not isinstance(ports, dict) or set(ports) != set(DEFAULT_PORTS):
        raise ValueError(f"ports must be {sorted(DEFAULT_PORTS)}")
    out = {}
    for key in DEFAULT_PORTS:
        v = ports[key]
        if isinstance(v, bool) or not isinstance(v, (int, float, str)):
            raise ValueError(f"the {key} port must be a whole number")
        try:
            n = int(str(v).strip())
        except ValueError:
            raise ValueError(f"the {key} port must be a whole number, not {v!r}") from None
        top = PORT_RANGE[1] - (1 if key == "rtpmidi" else 0)        # rtpMIDI's data port is the next
        if not PORT_RANGE[0] <= n <= top:
            raise ValueError(f"the {key} port must be from {PORT_RANGE[0]} to {top}, not {n}")
        out[key] = n
    udp = [out["osc"], out["feedback"], out["rtpmidi"], out["rtpmidi"] + 1]
    if len(set(udp)) != len(udp):
        raise ValueError("OSC in, OSC feedback and rtpMIDI (its port and the one after it) need different ports")
    if out["http"] <= out["oscquery"] < out["http"] + HTTP_TRIES:
        raise ValueError(f"OSCQuery needs a port outside the page's ({out['http']} and the {HTTP_TRIES - 1} after it)")
    if out["http"] <= out["controller"] < out["http"] + HTTP_TRIES:
        raise ValueError(f"The web controller needs a port outside the page's ({out['http']} and the {HTTP_TRIES - 1} after it)")
    if out["controller"] == out["oscquery"]:
        raise ValueError("OSCQuery and the web controller need different ports")
    for key, name in (("oscquery", "OSCQuery"), ("controller", "the web controller")):
        if out[key] == FORMER_PORTS[key]:       # read_ports reads it as the default: say so, not keep it unused
            raise ValueError(f"{out[key]} was {name}'s port as it came until 0.3.22, and a file that names it is read as "
                             f"{DEFAULT_PORTS[key]} now: choose another port (--{key}-port {out[key]} still uses it for one run)")
    return out


def read_ports(folder):
    """The ports kept in the settings folder (ports.json), else DEFAULT_PORTS (also for a file
    that is damaged or holds ports that won't do). OSCQuery's and the web controller's are the
    defaults where the file doesn't name them (kept before there was one) or names the former
    default (FORMER_PORTS: kept, never chosen); a default that would clash with a port the file
    did choose steps past it, so it voids nothing."""
    try:
        kept = read_json(os.path.join(folder, PORTS), {})
        if isinstance(kept, dict):
            kept = {k: v for k, v in kept.items() if FORMER_PORTS.get(k) != v}
        ports = {**DEFAULT_PORTS, **kept}
        try:
            http = int(ports["http"])
            for key, other in (("oscquery", "controller"), ("controller", "oscquery")):
                if key not in kept:
                    ports[key] = next(p for p in range(ports[key], PORT_RANGE[1])
                                      if not http <= p < http + HTTP_TRIES and p != ports[other])
        except (TypeError, ValueError, StopIteration):
            pass
        return check_ports(ports)
    except (OSError, ValueError):
        return dict(DEFAULT_PORTS)


def write_ports(folder, ports):
    """Keep the ports (check_ports'; raises ValueError for ports that won't do) for the next start."""
    ports = check_ports(ports)
    write_json(os.path.join(folder, PORTS), ports)
    return ports


def check_frame_rate(doc):
    """The frame rate setting as it will be kept: {"rate": one of live.RATES or live.AUTO,
    "headroom": a share of a frame in HEADROOM_RANGE, "viewers": the most fps any Viewer pane is
    sent, a whole number in VIEWER_RATE_RANGE (each Viewer's own refresh cap and the frame rate
    cap it too)}; a key left out keeps its default. Raises ValueError saying what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_FRAME_RATE):
        raise ValueError(f"the frame rate setting must have {sorted(DEFAULT_FRAME_RATE)}")
    doc = {**DEFAULT_FRAME_RATE, **doc}
    rate = doc["rate"]
    if rate != live.AUTO:
        try:
            rate = int(str(rate).strip())
        except ValueError:
            rate = None
        if rate not in live.RATES:
            raise ValueError(f"the frame rate must be one of {', '.join(map(str, live.RATES))} or {live.AUTO!r}, "
                             f"not {doc['rate']!r}")
    headroom = doc["headroom"]
    if isinstance(headroom, bool) or not isinstance(headroom, (int, float, str)):
        raise ValueError("the headroom must be a number")
    try:
        headroom = float(str(headroom).strip())
    except ValueError:
        raise ValueError(f"the headroom must be a number, not {doc['headroom']!r}") from None
    low, high = HEADROOM_RANGE
    if not low <= headroom <= high:
        raise ValueError(f"the headroom must be from {low:.0%} to {high:.0%} of a frame, not {headroom:.0%}")
    viewers, (low, high) = doc["viewers"], VIEWER_RATE_RANGE
    try:
        if isinstance(viewers, bool):
            raise ValueError
        viewers = float(str(viewers).strip())
        if not math.isfinite(viewers):
            raise ValueError
    except ValueError:
        raise ValueError(f"the Viewers' fps must be a number, not {doc['viewers']!r}") from None
    if viewers != int(viewers) or not low <= viewers <= high:
        raise ValueError(f"the Viewers' fps must be a whole number from {low} to {high}, not {doc['viewers']!r}")
    return {"rate": rate, "headroom": headroom, "viewers": int(viewers)}


def check_dmx(doc):
    """The DMX settings as they will be kept (dmx.py's DmxIn): {"protocol": "artnet", "sacn" or
    "both"; "interface": the IPv4 address of the network to listen on, "" for any; "universes":
    the universes to watch (each in range for the protocols, duplicates dropped); "answer_artpoll":
    reply to consoles looking for nodes}. A key left out keeps its default. Raises ValueError
    saying what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_DMX):
        raise ValueError(f"the DMX settings must have {sorted(DEFAULT_DMX)}")
    doc = {**DEFAULT_DMX, **doc}
    protocol = doc["protocol"]
    if protocol not in DMX_PROTOCOLS:
        raise ValueError(f"the DMX protocol must be one of {', '.join(DMX_PROTOCOLS)}, not {protocol!r}")
    interface = str(doc["interface"]).strip()
    if interface:
        parts = interface.split(".")
        if len(parts) != 4 or not all(p.isdigit() and int(p) <= 255 for p in parts):
            raise ValueError(f"the network interface must be an IPv4 address such as 192.168.1.20, not {interface!r}")
    if not isinstance(doc["universes"], list):
        raise ValueError("the universes must be a list of numbers")
    low = max(DMX_UNIVERSES[p][0] for p in DMX_UNIVERSES if protocol in (p, "both"))
    high = min(DMX_UNIVERSES[p][1] for p in DMX_UNIVERSES if protocol in (p, "both"))
    universes = []
    for u in doc["universes"]:
        try:
            n = int(str(u).strip())
        except ValueError:
            raise ValueError(f"a universe must be a whole number, not {u!r}") from None
        if isinstance(u, bool) or not low <= n <= high:
            raise ValueError(f"a universe must be from {low} to {high} for {protocol}, not {u!r}")
        if n not in universes:
            universes.append(n)
    if not isinstance(doc["answer_artpoll"], bool):
        raise ValueError("Answer ArtPoll must be true or false")
    return {"protocol": protocol, "interface": interface, "universes": universes,
            "answer_artpoll": doc["answer_artpoll"]}


def read_dmx(folder):
    """The DMX settings kept in the settings folder (dmx.json), else DEFAULT_DMX (also for a file
    that is damaged or holds settings that won't do)."""
    try:
        return check_dmx(read_json(os.path.join(folder, DMX), {}))
    except (OSError, ValueError):
        return copy.deepcopy(DEFAULT_DMX)


def write_dmx(folder, doc):
    """Keep the DMX settings (check_dmx's; raises ValueError for settings that won't do)."""
    doc = check_dmx(doc)
    write_json(os.path.join(folder, DMX), doc)
    return doc


def _number(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise ValueError(f"{what} must be a number")
    try:
        n = float(str(v).strip())
    except ValueError:
        raise ValueError(f"{what} must be a number, not {v!r}") from None
    if n != n or n in (float("inf"), float("-inf")):
        raise ValueError(f"{what} must be a number, not {v!r}")
    return n


def check_audio(doc):
    """The Audio settings as they will be kept (audio.py's AudioIn): {"device": the device's name,
    "" for none; "api": its PortAudio host API, "" for any; "kind": "input", or "output" for what an
    output device plays (an input when there is no device); "trim": dB added to every reading, in
    AUDIO_TRIM; "edges": four frequencies in Hz, rising, in AUDIO_EDGES}. A key left out keeps its
    default. Raises ValueError saying what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_AUDIO):
        raise ValueError(f"the Audio settings must have {sorted(DEFAULT_AUDIO)}")
    doc = {**DEFAULT_AUDIO, **doc}
    for key in ("device", "api"):
        if not isinstance(doc[key], str):
            raise ValueError(f"the audio {key} must be a name")
    if doc["kind"] not in AUDIO_KINDS:
        raise ValueError(f"the audio device's kind must be one of {list(AUDIO_KINDS)}")
    trim = _number(doc["trim"], "the input trim")
    if not AUDIO_TRIM[0] <= trim <= AUDIO_TRIM[1]:
        raise ValueError(f"the input trim must be from {AUDIO_TRIM[0]:g} to {AUDIO_TRIM[1]:+g} dB, not {trim:g}")
    if not isinstance(doc["edges"], list) or len(doc["edges"]) != 4:
        raise ValueError("the band edges must be four frequencies")
    edges = [_number(e, "a band edge") for e in doc["edges"]]
    low, high = AUDIO_EDGES
    if not all(low <= e <= high for e in edges):
        raise ValueError(f"a band edge must be from {low:g} to {high:g} Hz")
    if not all(a < b for a, b in zip(edges, edges[1:])):
        raise ValueError("the band edges must rise: low's bottom, low to mid, mid to high, high's top")
    device = doc["device"].strip()
    return {"device": device, "api": doc["api"].strip() if device else "", "kind": doc["kind"] if device else "input",
            "trim": trim, "edges": edges}


def read_audio(folder):
    """The Audio settings kept in the settings folder (audio.json), else DEFAULT_AUDIO (also for a
    file that is damaged or holds settings that won't do)."""
    try:
        return check_audio(read_json(os.path.join(folder, AUDIO), {}))
    except (OSError, ValueError):
        return copy.deepcopy(DEFAULT_AUDIO)


def write_audio(folder, doc):
    """Keep the Audio settings (check_audio's; raises ValueError for settings that won't do)."""
    doc = check_audio(doc)
    write_json(os.path.join(folder, AUDIO), doc)
    return doc


def check_history(doc):
    """The history setting as it will be kept: {"budget_gb": GB in HISTORY_BUDGET_RANGE}; left out,
    the default. Raises ValueError saying what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_HISTORY):
        raise ValueError(f"the history setting must have {sorted(DEFAULT_HISTORY)}")
    budget = {**DEFAULT_HISTORY, **doc}["budget_gb"]
    if isinstance(budget, bool) or not isinstance(budget, (int, float, str)):
        raise ValueError("the history budget must be a number of GB")
    try:
        budget = float(str(budget).strip())
    except ValueError:
        raise ValueError(f"the history budget must be a number of GB, not {doc['budget_gb']!r}") from None
    low, high = HISTORY_BUDGET_RANGE
    if not low <= budget <= high:
        raise ValueError(f"the history budget must be from {low:g} to {high:g} GB, not {budget:g}")
    return {"budget_gb": budget}


def read_history(folder):
    """The history setting kept in the settings folder (history.json), else DEFAULT_HISTORY (also
    for a file that is damaged or holds a setting that won't do)."""
    try:
        return check_history(read_json(os.path.join(folder, HISTORY), {}))
    except (OSError, ValueError):
        return dict(DEFAULT_HISTORY)


def write_history(folder, doc):
    """Keep the history setting (check_history's; raises ValueError for one that won't do)."""
    doc = check_history(doc)
    write_json(os.path.join(folder, HISTORY), doc)
    return doc


def check_quality(doc):
    """The Quality setting as it will be kept: {"level": one of quality.LEVELS}; left out, the
    default. Raises ValueError saying what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_QUALITY):
        raise ValueError(f"the quality setting must have {sorted(DEFAULT_QUALITY)}")
    level = {**DEFAULT_QUALITY, **doc}["level"]
    if not isinstance(level, str) or level.strip().lower() not in quality.LEVELS:
        raise ValueError(f"the quality must be one of {', '.join(quality.LEVELS)}, not {level!r}")
    return {"level": level.strip().lower()}


def read_quality(folder):
    """The Quality setting kept in the settings folder (quality.json), else DEFAULT_QUALITY (also
    for a file that is damaged or holds a setting that won't do)."""
    try:
        return check_quality(read_json(os.path.join(folder, QUALITY), {}))
    except (OSError, ValueError):
        return dict(DEFAULT_QUALITY)


def write_quality(folder, doc):
    """Keep the Quality setting (check_quality's; raises ValueError for one that won't do)."""
    doc = check_quality(doc)
    write_json(os.path.join(folder, QUALITY), doc)
    return doc


def check_osc_names(doc):
    """The OSC addresses setting as it will be kept: {"use_0_3": bool}; left out, the default. Raises
    ValueError saying what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_OSC_NAMES):
        raise ValueError(f"the OSC addresses setting must have {sorted(DEFAULT_OSC_NAMES)}")
    old = {**DEFAULT_OSC_NAMES, **doc}["use_0_3"]
    if not isinstance(old, bool):
        raise ValueError(f"whether the OSC addresses of 0.3 and earlier are used is true or false, not {old!r}")
    return {"use_0_3": old}


def read_osc_names(folder):
    """The OSC addresses setting kept in the settings folder (osc_names.json), else
    DEFAULT_OSC_NAMES (also for a file that is damaged or holds a setting that won't do)."""
    try:
        return check_osc_names(read_json(os.path.join(folder, OSC_NAMES), {}))
    except (OSError, ValueError):
        return dict(DEFAULT_OSC_NAMES)


def write_osc_names(folder, doc):
    """Keep the OSC addresses setting (check_osc_names's; raises ValueError for one that won't do)."""
    doc = check_osc_names(doc)
    write_json(os.path.join(folder, OSC_NAMES), doc)
    return doc


def check_thumbnails(doc):
    """The thumbnails setting as it will be kept: {"on_air": bool}; left out, the default. Raises
    ValueError saying what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_THUMBNAILS):
        raise ValueError(f"the thumbnails setting must have {sorted(DEFAULT_THUMBNAILS)}")
    on_air = {**DEFAULT_THUMBNAILS, **doc}["on_air"]
    if not isinstance(on_air, bool):
        raise ValueError(f"whether thumbnails update while on air is true or false, not {on_air!r}")
    return {"on_air": on_air}


def read_thumbnails(folder):
    """The thumbnails setting kept in the settings folder (thumbnails.json), else
    DEFAULT_THUMBNAILS (also for a file that is damaged or holds a setting that won't do)."""
    try:
        return check_thumbnails(read_json(os.path.join(folder, THUMBNAILS), {}))
    except (OSError, ValueError):
        return dict(DEFAULT_THUMBNAILS)


def write_thumbnails(folder, doc):
    """Keep the thumbnails setting (check_thumbnails's; raises ValueError for one that won't do)."""
    doc = check_thumbnails(doc)
    write_json(os.path.join(folder, THUMBNAILS), doc)
    return doc


def check_blackout(doc):
    """The Blackout setting as it will be kept: {"beats": how many beats of the master clock it
    fades over, blackout.BEATS_RANGE, 0 a cut}; left out, the default. Raises ValueError saying
    what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_BLACKOUT):
        raise ValueError(f"the blackout setting must have {sorted(DEFAULT_BLACKOUT)}")
    beats = {**DEFAULT_BLACKOUT, **doc}["beats"]
    if isinstance(beats, bool) or not isinstance(beats, (int, float, str)):
        raise ValueError("the blackout's fade must be a number of beats")
    try:
        beats = float(str(beats).strip())
    except ValueError:
        raise ValueError(f"the blackout's fade must be a number of beats, not {doc['beats']!r}") from None
    low, high = blackout.BEATS_RANGE
    if not low <= beats <= high:            # NaN fails it too
        raise ValueError(f"the blackout's fade must be from {low:g} to {high:g} beats, not {beats:g}")
    return {"beats": beats}


def read_blackout(folder):
    """The Blackout setting kept in the settings folder (blackout.json), else DEFAULT_BLACKOUT
    (also for a file that is damaged or holds a setting that won't do)."""
    try:
        return check_blackout(read_json(os.path.join(folder, BLACKOUT), {}))
    except (OSError, ValueError):
        return dict(DEFAULT_BLACKOUT)


def write_blackout(folder, doc):
    """Keep the Blackout setting (check_blackout's; raises ValueError for one that won't do)."""
    doc = check_blackout(doc)
    write_json(os.path.join(folder, BLACKOUT), doc)
    return doc


def check_lag(doc):
    """The Lag compensation as it will be kept: {"ms": how late the picture is seen (clock.LAG_RANGE),
    "off": the ids of the clock sources whose Compensate is off}; left out, the defaults. Raises
    ValueError saying what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_LAG):
        raise ValueError(f"the lag compensation setting must have {sorted(DEFAULT_LAG)}")
    doc = {**DEFAULT_LAG, **doc}
    ms, off = doc["ms"], doc["off"]
    low, high = LAG_RANGE
    if isinstance(ms, bool) or not isinstance(ms, (int, float)) or not low <= ms <= high:    # NaN fails it too
        raise ValueError(f"the lag compensation is from {low:g} to {high:g} ms, not {ms!r}")
    if not isinstance(off, list) or not all(isinstance(i, str) for i in off):
        raise ValueError("the sources not compensated are a list of their ids")
    return {"ms": float(ms), "off": sorted(set(off))}


def read_lag(folder):
    """The Lag compensation kept in the settings folder (lag_compensation.json), else DEFAULT_LAG
    (also for a file that is damaged or holds a setting that won't do)."""
    try:
        return check_lag(read_json(os.path.join(folder, LAG), {}))
    except (OSError, ValueError):
        return copy.deepcopy(DEFAULT_LAG)


def write_lag(folder, doc):
    """Keep the Lag compensation (check_lag's; raises ValueError for one that won't do)."""
    doc = check_lag(doc)
    write_json(os.path.join(folder, LAG), doc)
    return doc


def check_pulse(doc):
    """The Pulse setting as it will be kept: {"on": whether tap, ×2, ÷2 and Resync go to Pulse,
    "host": its host name or IP, "port": its OSC input port (1-65535), "addresses": {action:
    its OSC address} for pulse_out.ACTIONS}; left out, the defaults. Raises ValueError saying
    what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_PULSE):
        raise ValueError(f"the Pulse setting must have {sorted(DEFAULT_PULSE)}")
    doc = {**DEFAULT_PULSE, **doc}
    if not isinstance(doc["on"], bool):
        raise ValueError("sending to Pulse is on (true) or off (false)")
    host = doc["host"]
    if not isinstance(host, str) or not host.strip() or any(c.isspace() for c in host.strip()):
        raise ValueError(f"Pulse's host must be a host name or IP address, not {host!r}")
    v = doc["port"]
    try:
        port = int(str(v).strip()) if not isinstance(v, bool) and isinstance(v, (int, float, str)) else None
    except ValueError:
        port = None
    if port is None or not 1 <= port <= 65535:
        raise ValueError(f"Pulse's port must be a whole number from 1 to 65535, not {v!r}")
    addresses = doc["addresses"]
    if not isinstance(addresses, dict) or not set(addresses) <= set(pulse_out.ACTIONS):
        raise ValueError(f"Pulse's addresses are for {', '.join(pulse_out.ACTIONS)}")
    addresses = {**DEFAULT_PULSE["addresses"], **addresses}
    for action, a in addresses.items():
        if not isinstance(a, str) or not a.strip().startswith("/") or any(c.isspace() for c in a.strip()):
            raise ValueError(f"Pulse's {action} address must start with / and have no spaces, not {a!r}")
    return {"on": doc["on"], "host": host.strip(), "port": port,
            "addresses": {k: addresses[k].strip() for k in pulse_out.ACTIONS}}


def read_pulse(folder):
    """The Pulse setting kept in the settings folder (pulse.json), else DEFAULT_PULSE (also for a
    file that is damaged or holds a setting that won't do)."""
    try:
        return check_pulse(read_json(os.path.join(folder, PULSE), {}))
    except (OSError, ValueError):
        return copy.deepcopy(DEFAULT_PULSE)


def write_pulse(folder, doc):
    """Keep the Pulse setting (check_pulse's; raises ValueError for one that won't do)."""
    doc = check_pulse(doc)
    write_json(os.path.join(folder, PULSE), doc)
    return doc


def check_touchosc(doc):
    """The TouchOSC setting as it will be kept: {"palette": the exported layout's colours that
    differ from the rig's (touchosc_palette.check), "serve": {"on": whether the layout is served
    to TouchOSC, "port": its TCP port}}; left out, the defaults. Raises ValueError saying what's
    wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_TOUCHOSC):
        raise ValueError(f"the TouchOSC setting must have {sorted(DEFAULT_TOUCHOSC)}")
    doc = {**DEFAULT_TOUCHOSC, **doc}
    serve = doc["serve"]
    if not isinstance(serve, dict) or not set(serve) <= set(DEFAULT_TOUCHOSC["serve"]):
        raise ValueError(f"serving the TouchOSC layout must have {sorted(DEFAULT_TOUCHOSC['serve'])}")
    serve = {**DEFAULT_TOUCHOSC["serve"], **serve}
    if not isinstance(serve["on"], bool):
        raise ValueError("serving the TouchOSC layout is on (true) or off (false)")
    v = serve["port"]
    try:
        port = int(str(v).strip()) if not isinstance(v, bool) and isinstance(v, (int, float, str)) else None
    except ValueError:
        port = None
    if port is None or not PORT_RANGE[0] <= port <= PORT_RANGE[1]:
        raise ValueError(f"the TouchOSC layout's port must be a whole number from {PORT_RANGE[0]} to {PORT_RANGE[1]}, not {v!r}")
    return {"palette": touchosc_palette.check(doc["palette"]), "serve": {"on": serve["on"], "port": port}}


def read_touchosc(folder):
    """The TouchOSC setting kept in the settings folder (touchosc.json), else DEFAULT_TOUCHOSC
    (also for a file that is damaged or holds a setting that won't do)."""
    try:
        return check_touchosc(read_json(os.path.join(folder, TOUCHOSC), {}))
    except (OSError, ValueError):
        return copy.deepcopy(DEFAULT_TOUCHOSC)


def write_touchosc(folder, doc):
    """Keep the TouchOSC setting (check_touchosc's; raises ValueError for one that won't do)."""
    doc = check_touchosc(doc)
    write_json(os.path.join(folder, TOUCHOSC), doc)
    return doc


def new_controller_code():
    """A fresh pairing code for the web controller: CONTROLLER_CODE_LENGTH characters of
    CONTROLLER_CODE_ALPHABET, from the secrets module."""
    return "".join(secrets.choice(CONTROLLER_CODE_ALPHABET) for _ in range(CONTROLLER_CODE_LENGTH))


def check_controller(doc):
    """The web controller setting as it will be kept: {"on": whether it is served, "code": its
    pairing code, CONTROLLER_CODE_LENGTH characters of CONTROLLER_CODE_ALPHABET, or "" for none
    yet}; a key left out keeps its default. "editing" (Allow editing) may be there, true or false,
    and is left out: the page sends it with these, and a file from up to 0.3.23 has it. Raises
    ValueError saying what's wrong."""
    keys = {*DEFAULT_CONTROLLER, "editing"}
    if not isinstance(doc, dict) or not set(doc) <= keys:
        raise ValueError(f"the web controller setting must have {sorted(keys)}")
    doc = {**DEFAULT_CONTROLLER, **doc}
    if not isinstance(doc["on"], bool):
        raise ValueError("the web controller is on (true) or off (false)")
    if not isinstance(doc.get("editing", False), bool):
        raise ValueError("the web controller allows editing (true) or doesn't (false)")
    code = doc["code"]
    if not isinstance(code, str) or (code and (len(code) != CONTROLLER_CODE_LENGTH
                                               or set(code) - set(CONTROLLER_CODE_ALPHABET))):
        raise ValueError(f"the web controller's pairing code is {CONTROLLER_CODE_LENGTH} of {CONTROLLER_CODE_ALPHABET}, "
                         f"not {code!r}")
    return {"on": doc["on"], "code": code}


def read_controller(folder):
    """The web controller setting kept in the settings folder (controller.json), else
    DEFAULT_CONTROLLER (also for a damaged file), always with a pairing code: one is made and kept
    the first time (if the folder can't be written, this run's code is still a fresh one)."""
    try:
        doc = check_controller(read_json(os.path.join(folder, CONTROLLER), {}))
    except (OSError, ValueError):
        doc = dict(DEFAULT_CONTROLLER)
    if not doc["code"]:
        doc["code"] = new_controller_code()
        try:
            write_json(os.path.join(folder, CONTROLLER), doc)
        except OSError:
            pass
    return doc


def write_controller(folder, doc):
    """Keep the web controller setting (check_controller's; raises ValueError for one that won't
    do). A doc without a code keeps the code kept."""
    doc = check_controller(doc)
    if not doc["code"]:
        doc["code"] = read_controller(folder)["code"]
    write_json(os.path.join(folder, CONTROLLER), doc)
    return doc


def new_view_code():
    """A fresh code for the Now playing page's link."""
    return "".join(secrets.choice(CONTROLLER_CODE_ALPHABET) for _ in range(VIEW_CODE_LENGTH))


def check_now_playing(doc):
    """The Now playing page's setting as it will be kept (DEFAULT_NOW_PLAYING; a key left out keeps
    its default, a "" code is none yet). Raises ValueError saying what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_NOW_PLAYING):
        raise ValueError(f"the Now playing page's setting must have {sorted(DEFAULT_NOW_PLAYING)}")
    doc = {**DEFAULT_NOW_PLAYING, **doc}
    if not isinstance(doc["on"], bool):
        raise ValueError("the Now playing page is on (true) or off (false)")
    try:
        port = None if isinstance(doc["port"], bool) else int(str(doc["port"]).strip())
    except ValueError:
        port = None
    if port is None or not PORT_RANGE[0] <= port <= PORT_RANGE[1]:
        raise ValueError(f"the Now playing page's port must be a whole number from {PORT_RANGE[0]} to {PORT_RANGE[1]}, "
                         f"not {doc['port']!r}")
    code = doc["code"]
    if not isinstance(code, str) or (code and (len(code) != VIEW_CODE_LENGTH or set(code) - set(CONTROLLER_CODE_ALPHABET))):
        raise ValueError(f"the Now playing page's code is {VIEW_CODE_LENGTH} of {CONTROLLER_CODE_ALPHABET}, not {code!r}")
    return {"on": doc["on"], "port": port, "code": code}


def read_now_playing(folder):
    """The Now playing page's setting (now_playing.json), else DEFAULT_NOW_PLAYING, always with a
    code: made and kept the first time, as read_controller's is."""
    try:
        doc = check_now_playing(read_json(os.path.join(folder, NOW_PLAYING), {}))
    except (OSError, ValueError):
        doc = dict(DEFAULT_NOW_PLAYING)
    if not doc["code"]:
        doc["code"] = new_view_code()
        try:
            write_json(os.path.join(folder, NOW_PLAYING), doc)
        except OSError:
            pass
    return doc


def write_now_playing(folder, doc):
    """Keep the Now playing page's setting (check_now_playing's; raises ValueError for one that won't do)."""
    doc = check_now_playing(doc)
    if not doc["code"]:
        doc["code"] = read_now_playing(folder)["code"]
    write_json(os.path.join(folder, NOW_PLAYING), doc)
    return doc


def check_interface(doc):
    """The Interface size as it will be kept: {"size": one of INTERFACE_SIZES, a percentage}; left
    out, the default. Raises ValueError saying what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_INTERFACE):
        raise ValueError(f"the interface setting must have {sorted(DEFAULT_INTERFACE)}")
    size = {**DEFAULT_INTERFACE, **doc}["size"]
    try:
        n = None if isinstance(size, bool) else int(str(size).strip().rstrip("%"))
    except ValueError:
        n = None
    if n not in INTERFACE_SIZES:
        raise ValueError(f"the interface size must be one of {', '.join(f'{s} %' for s in INTERFACE_SIZES)}, not {size!r}")
    return {"size": n}


def read_interface(folder):
    """The Interface size kept in the settings folder (interface.json), else DEFAULT_INTERFACE
    (also for a file that is damaged or holds a size that won't do)."""
    try:
        return check_interface(read_json(os.path.join(folder, INTERFACE), {}))
    except (OSError, ValueError):
        return dict(DEFAULT_INTERFACE)


def write_interface(folder, doc):
    """Keep the Interface size (check_interface's; raises ValueError for one that won't do)."""
    doc = check_interface(doc)
    write_json(os.path.join(folder, INTERFACE), doc)
    return doc


def check_inputs(doc):
    """The input switches as they will be kept: {"midi": bool, "osc": bool, "dmx": bool}; one left out, on.
    Raises ValueError saying what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_INPUTS):
        raise ValueError(f"the input switches must be {sorted(DEFAULT_INPUTS)}")
    doc = {**DEFAULT_INPUTS, **doc}
    if not all(isinstance(v, bool) for v in doc.values()):
        raise ValueError("each input switch is true (on) or false (off)")
    return doc


def read_inputs(folder):
    """The input switches kept in the settings folder (inputs.json), else DEFAULT_INPUTS (also for
    a file that is damaged or holds a switch that won't do)."""
    try:
        return check_inputs(read_json(os.path.join(folder, INPUTS), {}))
    except (OSError, ValueError):
        return dict(DEFAULT_INPUTS)


def write_inputs(folder, doc):
    """Keep the input switches (check_inputs's; raises ValueError for ones that won't do)."""
    doc = check_inputs(doc)
    write_json(os.path.join(folder, INPUTS), doc)
    return doc


def check_keys(doc):
    """The Key bindings as they will be kept: {"profile", "changes"}, the changes only those that
    differ from the Profile's (keys.clean_changes). A Profile this release doesn't have falls back
    to LumenSynth, the changes on top. Raises ValueError saying what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(DEFAULT_KEYS):
        raise ValueError(f"the keys setting must have {sorted(DEFAULT_KEYS)}")
    profile = keys.profile_name(doc.get("profile"))
    return {"profile": profile, "changes": keys.clean_changes(doc.get("changes", {}), profile=profile),
            "mouse": keys.clean_mouse(doc.get("mouse", {}), profile=profile)}


def read_keys(folder):
    """The Key bindings kept in the settings folder (keys.json), else DEFAULT_KEYS's (also for a
    damaged file). An Action this release hasn't, or a key it can't read, is left out; the rest
    still hold."""
    try:
        doc = read_json(os.path.join(folder, KEYS), {})
        if not isinstance(doc, dict):
            raise ValueError("not a keys setting")
        mouse, profile = doc.get("mouse", {}), keys.profile_name(doc.get("profile"))
        return {"profile": profile, "changes": keys.clean_changes(doc.get("changes", {}), strict=False, profile=profile),
                "mouse": keys.clean_mouse(mouse if isinstance(mouse, dict) else {}, strict=False, profile=profile)}
    except (OSError, ValueError):
        return copy.deepcopy(DEFAULT_KEYS)


def write_keys(folder, doc):
    """Keep the Key bindings (check_keys'; raises ValueError for ones that won't do)."""
    doc = check_keys(doc)
    write_json(os.path.join(folder, KEYS), doc)
    return doc


def migrate_mouse(folder):
    """Move #260's View > Background drag (mouse.json) into keys.json as Mouse navigation's first
    choice (#455), unless keys.json already has one, and drop mouse.json, so nobody's choice is
    lost. A damaged mouse.json, or one with a drag that won't do, is dropped: it was read as the
    Profile's Select. Run at start, before read_keys; nothing to do without mouse.json."""
    path = os.path.join(folder, MOUSE)
    if not os.path.exists(path):
        return
    try:
        old = read_json(path, {})
        drag = old.get("background_drag") if isinstance(old, dict) else None
    except (OSError, ValueError):
        drag = None
    kept = read_keys(folder)
    if drag in ("select", "pan") and "background_drag" not in kept["mouse"]:
        kept["mouse"] = keys.clean_mouse({**kept["mouse"], "background_drag": drag}, profile=kept["profile"])
        write_keys(folder, kept)
    os.remove(path)


def read_frame_rate(folder):
    """The frame rate setting kept in the settings folder (frame_rate.json), else
    DEFAULT_FRAME_RATE (also for a file that is damaged or holds a setting that won't do)."""
    try:
        return check_frame_rate(read_json(os.path.join(folder, FRAME_RATE), {}))
    except (OSError, ValueError):
        return dict(DEFAULT_FRAME_RATE)


def write_frame_rate(folder, doc):
    """Keep the frame rate setting (check_frame_rate's; raises ValueError for one that won't do)."""
    doc = check_frame_rate(doc)
    write_json(os.path.join(folder, FRAME_RATE), doc)
    return doc


def read_folders(folder, kind):
    """The folders of `kind` (one of FOLDER_KINDS) added by hand, kept in folders.json: [str], as
    added (a damaged file, or no settings folder: none)."""
    if folder is None:
        return []
    try:
        got = read_json(os.path.join(folder, FOLDERS), {}).get(kind)
    except (OSError, ValueError):
        return []
    return [str(f) for f in got if isinstance(f, str) and f.strip()] if isinstance(got, list) else []


def write_folders(folder, kind, folders):
    """Keep the folders of `kind` (FOLDER_KINDS) added by hand: each once (ignoring case and its
    trailing separator), in order. Raises ValueError for an unknown kind."""
    if kind not in FOLDER_KINDS:
        raise ValueError(f"no list of folders {kind!r}")
    path = os.path.join(folder, FOLDERS)
    try:
        doc = read_json(path, {})
    except (OSError, ValueError):
        doc = {}
    out, seen = [], set()
    for f in folders:
        key = os.path.normcase(os.path.abspath(str(f)))
        if key not in seen:
            seen.add(key)
            out.append(str(f))
    write_json(path, {**doc, kind: out})
    return out


def add_folder(folder, kind, path):
    """Add a folder of `kind` (write_folders): the list kept. Raises ValueError for a path that
    isn't a folder."""
    path = str(path).strip().strip('"')
    if not path or not os.path.isdir(path):
        raise ValueError(f"{path or 'that'} isn't a folder")
    return write_folders(folder, kind, read_folders(folder, kind) + [os.path.abspath(path)])


def remove_folder(folder, kind, path):
    """Take a folder of `kind` off its list (matched ignoring case): the list kept."""
    key = os.path.normcase(os.path.abspath(str(path).strip().strip('"')))
    return write_folders(folder, kind, [f for f in read_folders(folder, kind)
                                        if os.path.normcase(os.path.abspath(f)) != key])


def read_shaders_folder(folder):
    """The Shaders folder set in File > Settings (folders.json's "shaders"): str, or None for the
    default, the settings folder's Shaders (shader_folders.root; a damaged file, or no settings
    folder: the default too)."""
    if folder is None:
        return None
    try:
        got = read_json(os.path.join(folder, FOLDERS), {}).get(SHADERS_FOLDER)
    except (OSError, ValueError, AttributeError):
        return None
    return got if isinstance(got, str) and got.strip() else None


def write_shaders_folder(folder, path):
    """Keep the Shaders folder (read_shaders_folder): an absolute path, or None for the default."""
    file = os.path.join(folder, FOLDERS)
    try:
        doc = read_json(file, {})
    except (OSError, ValueError):
        doc = {}
    doc = dict(doc) if isinstance(doc, dict) else {}
    doc.pop(SHADERS_FOLDER, None)
    if path:
        doc[SHADERS_FOLDER] = os.path.abspath(str(path))
    write_json(file, doc)
    return doc.get(SHADERS_FOLDER)


class Session:
    """Keeps a Host's patch in the settings folder: start() reopens the last patch (or starts
    the starter patch), and every change is written `delay` seconds after the last one (so
    dragging a control doesn't write on every step). close() writes what's pending.
    kept: where the running patch was opened from or saved to, {"name": its name in the Patches
    library} or {"file": path}, or None; keep() sets it. It is written with the patch, under
    KEPT_AS, and read back by start(). An older version of the app keeps that entry whatever patch
    it goes on to write, and Save would then write over the wrong patch: so it carries the time it
    was written, and doesn't count in a file written later."""

    def __init__(self, host, folder, delay=1.0):
        self.host = host
        self.path = os.path.join(folder, LAST_PATCH)
        self.delay = delay
        self.error = None            # why the last patch didn't reopen, for the UI
        self.kept = None
        self._lock = threading.Lock()
        self._writing = threading.Lock()  # one save at a time, so an older one never lands last
        self._timer = None
        self._dirty = False

    def start(self):
        if os.path.exists(self.path):
            try:
                doc = patch_file.read(self.path)
                kept = doc.pop(KEPT_AS, None)
                self.host.load_patch(doc)
                self.kept = self._still_kept(kept)
            except (OSError, ValueError) as e:          # ManifestError is a ValueError
                self.error = f"couldn't reopen the last patch: {e}"
                try:
                    os.replace(self.path, os.path.join(os.path.dirname(self.path), UNOPENED))
                except OSError:
                    pass
        if self.host.graph is None:                     # the first start: the starter rig
            self.host.open_starter_rig()
        self.host.listeners.append(self._changed)
        self._changed()

    def _still_kept(self, kept):
        """What `kept`, the file's KEPT_AS entry, says, or None if it isn't of this writing of it."""
        try:
            if abs(os.path.getmtime(self.path) - float(kept["at"])) > KEPT_WITHIN:
                return None
        except (OSError, KeyError, TypeError, ValueError):
            return None
        return next(({k: kept[k]} for k in ("name", "file") if isinstance(kept.get(k), str)), None)

    def keep(self, kept):
        """The running patch was opened from, or saved to, `kept` (see the class)."""
        self.kept = kept
        self._changed()

    def _changed(self):
        with self._lock:
            self._dirty = True
            if self._timer is not None:
                return
            self._timer = threading.Timer(self.delay, self.flush)
            self._timer.daemon = True
            self._timer.start()

    def flush(self):
        # Held across the write: close()'s flush waits for a timed save that is still writing,
        # then writes any change made meanwhile, so nothing is lost when the app quits (#100).
        with self._writing:
            with self._lock:
                dirty, self._dirty, self._timer = self._dirty, False, None
            if not dirty:
                return
            try:
                doc = self.host.patch()
                doc.pop(KEPT_AS, None)
                if self.kept is not None:
                    doc[KEPT_AS] = {**self.kept, "at": time.time()}
                patch_file.write(self.path, doc)
            except (OSError, RuntimeError, TypeError, ValueError):
                pass                 # a full or read-only disk mustn't stop the show

    def close(self):
        if self._changed in self.host.listeners:
            self.host.listeners.remove(self._changed)
        with self._lock:
            timer = self._timer
        if timer is not None:
            timer.cancel()
            timer.join()
        self.flush()
