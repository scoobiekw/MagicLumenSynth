"""Whether the controllers play as they did: this checkout against a base (main), with nothing edited.

    python tools/compare_controllers.py                      against origin/main
    python tools/compare_controllers.py --base <commit>
    python tools/compare_controllers.py --out <folder>       keeps the pictures and what was sent

It checks the base out into a temporary worktree, has each of the two do the same, and compares:

  - the served layout of every patch in the base's patches/ (old files, as a user has them): its
    controls, places, properties, scripts, values and messages;
  - the Performance instrument on the web controller, in headless Edge or Chrome: a picture of every
    page and tab, and the messages every control shown sends when it is played.

About a minute. The page runs on a clock of the script's own, and each step waits until the host has
answered and nothing more is sent or drawn, but it still wants an otherwise quiet PC: loaded, main has
differed from itself. Exit status 1 when anything differs: a difference may be meant (a script that
does more), so read it. The host answers nothing that is played, so both start each control alike.
"""
import argparse
import base64
import collections
import difflib
import glob
import json
import os
import subprocess
import sys
import tempfile
import time

INSTRUMENT = "performance_instrument.json"
CODE = "QNDRVR"
SIZE = (1024, 768)
PLAYED = [("touch", "true"), ("x", "c.type === 'RADIO' ? 1 : 0.3"), ("y", "0.7"), ("x", "c.type === 'RADIO' ? 0 : 0.8"),
          ("touch", "false"), ("x", "0")]
ROWS = r"/(^|_)tabs$/"          # a tab row's name, in the page
HELD = 120                      # ms each value of PLAYED is held, by the page's own clock (CLOCK): a preset held 600 stores
PICTURES = 8                    # seconds a page has to be drawn the same twice in a row
CLOCK = """(() => { let at = performance.now(); performance.now = () => at; window.pass = ms => { at += ms; };
    const frame = () => new Promise(done => requestAnimationFrame(done)), rest = ms => new Promise(done => setTimeout(done, ms));
    window.settled = async () => {       // all a frame sends is sent, and the host has answered all the page asked it for
        for (let k = 0, was = -1, left = 200; k < 2 && left; left--) {
            await frame(); await frame();
            k = was === sent.length && !__lumen.sent().length && !unanswered ? k + 1 : 0;
            was = sent.length; await rest(20);
        }
        return __lumen.sent().length + unanswered; }; return 0; })()"""      # the page's time passes only as it is told, so a press lasts as long on a busy computer
QUIET = "#conn,#vbtn,#ebtn,#note{visibility:hidden!important}*{transition:none!important;animation:none!important}"


# ------------------------------------------------------------ in each checkout (run with its folder as the current one)
def _served(host):
    """A ServedLayout of `host`'s patch as the app makes it, and what its WebController is given besides."""
    from lumensynth import web_controller
    from lumensynth.served_layout import ServedLayout

    def make():
        return web_controller.patch_layout(host, "compare")
    try:
        from lumensynth.layout_builder import Builder
    except ImportError:         # a base from before the builder (#688)
        return ServedLayout(make, lambda: 1), {}
    builder = Builder(host)
    builder.layout = ServedLayout(make, lambda: 1, arrange=builder.arrange, generated=lambda sig: sig)
    return builder.layout, {"builder": builder}


def _host(patch):
    import moderngl

    import test_lumensynth_performance_instrument as rig
    host = rig.host(moderngl.create_standalone_context(require=330), (64, 36))
    host.load_patch(patch)
    host.set_time(0.1)
    host.run_frame()
    return host


def dump_layouts(patches, out):
    found = {}
    for path in sorted(glob.glob(os.path.join(patches, "*.json"))):
        with open(path, encoding="utf-8") as f:
            patch = json.load(f)
        with _host(patch) as host:
            layout, _ = _served(host)
            layout.refresh()
            found[os.path.basename(path)] = {"root": layout.root, "error": layout.error}
    with open(os.path.join(out, "layouts.json"), "w", encoding="utf-8") as f:
        json.dump(found, f)


def dump_play(patches, out):
    import page_probe
    from lumensynth import web_controller
    from lumensynth.osc import OscServer
    with open(os.path.join(patches, INSTRUMENT), encoding="utf-8") as f:
        patch = json.load(f)
    with _host(patch) as host:
        layout, more = _served(host)
        layout.refresh()
        osc = OscServer(host)
        osc.handle_many = lambda messages: None
        controller = web_controller.WebController(host, osc, CODE, layout, **more)
        if not controller.start(0, bind="127.0.0.1"):
            raise SystemExit(controller.error)
        try:
            with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=SIZE, gpu=False) as page:
                sent = _play(page, out)
        finally:
            controller.stop()
    with open(os.path.join(out, "sent.json"), "w", encoding="utf-8") as f:
        json.dump(sent, f)


def _play(page, out):
    """A picture of every page and tab in `out`, and {its name: [controls played, [message]]}."""
    end = time.monotonic() + 30
    while not page.evaluate("!!(window.__lumen && window.__lumen.root) && document.body.className === 'on'"):
        if time.monotonic() > end:
            raise SystemExit("the web controller's page never drew the layout")
        time.sleep(0.1)
    time.sleep(1.5)                                             # its first values, and thumbnails
    page.evaluate("""(() => { window.sent = []; window.unanswered = 0; const send = WebSocket.prototype.send, heard = new Set();
        WebSocket.prototype.send = function (d) {
            const m = JSON.parse(d);
            if (m.osc) sent.push(...m.osc);
            if (m.sync !== undefined) {                 // the host answers each with one "full"
                unanswered++;
                if (!heard.has(this)) { heard.add(this); this.addEventListener("message", e => { if (JSON.parse(e.data).full) unanswered--; }); }
            }
            return send.call(this, d); };
        const style = document.createElement('style'); style.textContent = %s; document.head.append(style);
        window.all = []; const each = n => { all.push(n); n.children.forEach(each); }; each(__lumen.root); return all.length; })()""" % json.dumps(QUIET))

    page.evaluate(CLOCK)
    unsettled = []

    def settled(ms):
        """`ms` of the page's time gone by, and what came of it sent and answered."""
        if page.evaluate(f"pass({ms}), settled()"):
            raise SystemExit("the host never answered the page")

    def picture(name):
        """The page as `name`.png, once it is drawn the same twice in a row."""
        end, was = time.monotonic() + PICTURES, None
        while True:
            now = base64.b64decode(page.call("Page.captureScreenshot", format="png")["data"])
            if now == was or time.monotonic() > end:
                break
            was = now
            time.sleep(0.15)
        if now != was:
            unsettled.append(name)
        with open(os.path.join(out, name + ".png"), "wb") as f:
            f.write(now)

    def pick(row, step):
        page.evaluate(f"(() => {{ all.find(n => n.name === {json.dumps(row)}).set('x', {step}, 'script'); return 0; }})()")
        settled(1000)
    played = {}
    for step in range(page.evaluate("all.find(n => n.name === 'master').steps")):
        pick("master", step)
        rows = json.loads(page.evaluate(f"JSON.stringify(all.filter(n => n.type === 'RADIO' && {ROWS}.test(n.name)"
                                        " && n.el.getBoundingClientRect().width > 0).map(n => [n.name, n.steps]))"))
        for row, tabs in rows or [[None, 1]]:
            for tab in range(tabs):
                if row:
                    pick(row, tab)
                name = f"page{step + 1}" + (f"_{row}{tab + 1}" if row else "")
                picture(name)
                page.evaluate("sent.length = 0")
                count = page.evaluate("""(() => { window.shown = all.filter(c => c.interactive && c.el.getBoundingClientRect().width
                    && !/^bar|tabs$|^master$|^menu_/.test(c.name)); return shown.length; })()""")
                for key, value in PLAYED:                       # each sent before the next: of two values in one frame, the page sends the last
                    page.evaluate(f"(() => {{ for (const c of shown) if ({json.dumps(key)} in c.vals) c.set({json.dumps(key)}, {value}, 'touch'); return 0; }})()")
                    settled(HELD)
                played[name] = [count, json.loads(page.evaluate("JSON.stringify(sent)"))]
    if unsettled:
        print(f"never drawn the same twice in {PICTURES} s, so their pictures may differ: {', '.join(unsettled)}")
    return played


# ------------------------------------------------------------ the two compared
def _flat(node, up="", out=None):
    """{path of names: (type, {property: value}, values, messages, children's ids)} of a layout's nodes."""
    out = {} if out is None else out
    props = {p[1]: p[2] for p in node[2]}
    path = base = f"{up}/{props.get('name', '?')}"
    k = 2
    while path in out:
        path, k = f"{base}#{k}", k + 1
    out[path] = (node[1], props, node[3], node[4], [c[0] for c in node[5]])
    for c in node[5]:
        _flat(c, path, out)
    return out


def compare_layouts(was, now):
    """[text] of what differs between two {patch: {"root", "error"}}."""
    said, scripts = [], collections.Counter()
    for patch in was:
        a, b = was[patch], now[patch]
        if a["error"] != b["error"] or not a["root"] or not b["root"]:
            said.append(f"{patch}: {a['error'] or 'no error'} -> {b['error'] or 'no error'}, a layout: {bool(a['root'])} -> {bool(b['root'])}")
            continue
        a, b = _flat(a["root"]), _flat(b["root"])
        said += [f"{patch}: gone {p}" for p in a.keys() - b.keys()] + [f"{patch}: new {p}" for p in b.keys() - a.keys()]
        for path in a.keys() & b.keys():
            for what, x, y in zip(("type", None, "values", "messages", "children"), a[path], b[path]):
                if what and x != y:
                    said.append(f"{patch}: {path}: {what} {str(x)[:80]} -> {str(y)[:80]}")
            old, new = a[path][1], b[path][1]
            for key in old.keys() | new.keys():
                if old.get(key) == new.get(key):
                    continue
                if key == "script":
                    lines = difflib.unified_diff((old.get(key) or "").split("\n"), (new.get(key) or "").split("\n"), lineterm="", n=0)
                    scripts["\n".join(line for line in lines if not line.startswith(("---", "+++", "@@")))] += 1
                else:
                    said.append(f"{patch}: {path}: {key} {str(old.get(key))[:80]} -> {str(new.get(key))[:80]}")
    return sorted(said) + [f"a script changed, on {n} controls:\n{text}" for text, n in scripts.most_common()]


def compare_play(was, now):
    """[text] of what differs between two folders dump_play filled."""
    import numpy as np
    from PIL import Image
    said = []
    names = [{os.path.basename(p) for p in glob.glob(os.path.join(d, "*.png"))} for d in (was, now)]
    said += [f"only {where}: {n}" for where, only in (("the base", names[0] - names[1]), ("here", names[1] - names[0])) for n in sorted(only)]
    for name in sorted(names[0] & names[1]):
        a, b = (np.asarray(Image.open(os.path.join(d, name)).convert("RGB")).astype(int) for d in (was, now))
        ys, xs = np.nonzero(abs(a - b).max(2))
        if len(xs):
            said.append(f"{name}: {len(xs)} pixels differ, in {xs.min()},{ys.min()} to {xs.max()},{ys.max()}")
    sent = []
    for d in (was, now):
        with open(os.path.join(d, "sent.json"), encoding="utf-8") as f:
            sent.append(json.load(f))
    for name in sent[0].keys() & sent[1].keys():
        (n, a), (m, b) = sent[0][name], sent[1][name]
        a, b = (collections.Counter(json.dumps(x) for x in s) for s in (a, b))
        if n != m or a != b:
            said.append(f"{name}: {n} controls played -> {m}; no longer sent {list((a - b).elements())[:5]}, new {list((b - a).elements())[:5]}")
    print(f"{len(names[0])} pages and tabs, {sum(v[0] for v in sent[0].values())} controls played, {sum(len(v[1]) for v in sent[0].values())} messages")
    return said


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base", default="origin/main")
    p.add_argument("--out", help="keep the pictures and messages here, a new or empty folder")
    p.add_argument("--dump", nargs=3, metavar=("WHAT", "PATCHES", "OUT"), help=argparse.SUPPRESS)      # itself, in a checkout
    args = p.parse_args()
    if args.dump:
        sys.path[:0] = [os.getcwd(), os.path.join(os.getcwd(), "tests"), os.path.join(os.getcwd(), "tools")]
        {"layouts": dump_layouts, "play": dump_play}[args.dump[0]](*args.dump[1:])
        return 0
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if args.out and os.path.isdir(args.out) and os.listdir(args.out):
        p.error(f"{args.out} isn't empty: pictures of an earlier run would be compared too")
    with tempfile.TemporaryDirectory(prefix="compare-controllers-", ignore_cleanup_errors=True) as temp:
        base, out = os.path.join(temp, "base"), os.path.abspath(args.out or os.path.join(temp, "out"))
        subprocess.run(["git", "-C", here, "worktree", "add", "-q", "--detach", base, args.base], check=True)
        try:
            runs = []
            for name, folder in (("base", base), ("here", here)):
                os.makedirs(os.path.join(out, name), exist_ok=True)
                runs += [subprocess.Popen([sys.executable, os.path.abspath(__file__), "--dump", what, os.path.join(base, "patches"),
                                           os.path.join(out, name)], cwd=folder) for what in ("layouts", "play")]
            if any([run.wait() for run in runs]):
                print("a run failed: see above")
                return 1
        finally:
            subprocess.run(["git", "-C", here, "worktree", "remove", "--force", base], check=False)
        both = []
        for name in ("base", "here"):
            with open(os.path.join(out, name, "layouts.json"), encoding="utf-8") as f:
                both.append(json.load(f))
        said = compare_layouts(*both)
        print(f"{len(both[0])} patches' layouts")
        said += compare_play(os.path.join(out, "base"), os.path.join(out, "here"))
    print("\n".join(said) if said else "No difference.")
    return 1 if said else 0


if __name__ == "__main__":
    sys.exit(main())
