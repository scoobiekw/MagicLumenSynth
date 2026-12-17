"""Support links (scoobiekw/MagicLumenSynth#606): Help > About shows Buy Me a Coffee, and GitHub
Sponsors only once support.GITHUB_SPONSORS_LIVE is on; the app opens only those URLs in the system's
browser; .github/FUNDING.yml and README.md's Support section say the same as the flag.

Each test runs with the flag off and on (the `live` fixture), so turning Sponsors on needs no test
changed; the files' test checks the flag as it is in the module."""
import http.server
import json
import os
import re
import sys
import threading
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from key_dispatch import node  # noqa: E402
from key_dispatch import page  # noqa: E402
from lumensynth import app as app_module  # noqa: E402
from lumensynth import support  # noqa: E402

COFFEE = "https://buymeacoffee.com/unclemagic"
SPONSORS = "https://github.com/sponsors/scoobiekw"


@pytest.fixture(params=[False, True], ids=["sponsors-off", "sponsors-on"])
def live(request, monkeypatch):
    monkeypatch.setattr(support, "GITHUB_SPONSORS_LIVE", request.param)
    return request.param


def expected(live):
    return [("coffee", "Buy Me a Coffee", COFFEE)] + ([("sponsors", "GitHub Sponsors", SPONSORS)] if live else [])


def test_the_urls():
    assert (support.BUY_ME_A_COFFEE, support.GITHUB_SPONSORS) == (COFFEE, SPONSORS)


def test_about_shows_buy_me_a_coffee_and_sponsors_only_once_it_is_live(live):
    assert [(k["which"], k["label"], k["url"]) for k in support.links()] == expected(live)
    assert support.url("coffee") == COFFEE
    assert support.url("sponsors") == (SPONSORS if live else None)
    for other in (None, "", COFFEE, "https://example.com", ["coffee"]):
        assert support.url(other) is None


@pytest.fixture
def served(tmp_path, monkeypatch):
    """An App without a host behind a real HTTP server, the system's browser stood in for."""
    opened = []
    monkeypatch.setattr(app_module.webbrowser, "open", opened.append)
    a = app_module.App(str(tmp_path), None, draw=False, advertise=False)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), app_module._handler(a))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def post(body):
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/api/support/open",
                                     data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())
    try:
        yield a, post, opened
    finally:
        server.shutdown()
        server.server_close()


def test_the_page_is_given_the_links_and_the_app_opens_only_those(live, served):
    a, post, opened = served
    cfg = a.config()["support"]
    assert cfg["line"] == "MagicLumenSynth is free. If it's part of your show, you can support it."
    assert [(k["which"], k["label"], k["url"]) for k in cfg["links"]] == expected(live)
    assert post({"which": "coffee"}) == {"ok": True}
    assert post({"which": "sponsors"}) == {"ok": live}
    assert post({"which": "https://example.com"}) == {"ok": False}      # never a URL sent here
    assert post({"url": "https://example.com"}) == {"ok": False}
    assert opened == [COFFEE] + ([SPONSORS] if live else [])


DOM = """
class El {
  constructor(tag) { this.tagName = tag.toUpperCase(); this.children = []; this.dataset = {}; this.textContent = ""; }
  append(...kids) { for (const k of kids) this.children.push(typeof k === "string" ? {text: k} : k); }
}
const document = {createElement: t => new El(t)};
let shown = null; const posted = [];
const dialog = (title, body, actions) => { shown = {title, body, actions}; };
const api = async (url, body) => { posted.push([url, body]); return {ok: true}; };
const STATE = null;
const $ = () => ({querySelector: () => ({focus() {}})});
"""


def test_about_shows_the_line_and_its_links_which_the_app_opens(live, served):
    a, _, _ = served
    text = page()
    start = text.index("    about: () => {")
    code = text[start:text.index("\n    },\n", start) + len("\n    },")]
    script = (DOM + f"const CFG = {json.dumps(a.config())};\nconst items = {{\n{code}\n}};\n" + """
items.about();
const p = shown.body.children.find(c => c.className === "about support");
const links = p.children.filter(c => c.tagName === "A");
const prevented = [];
for (const l of links) l.onclick({preventDefault: () => prevented.push(l.dataset.support)});
console.log(JSON.stringify({title: shown.title, actions: shown.actions || null,
  text: p.children.map(c => c.text !== undefined ? c.text : c.tagName === "BR" ? "\\n" : c.textContent).join(""),
  links: links.map(l => [l.dataset.support, l.textContent, l.href]), prevented, posted}));""")
    r = node(script)
    assert r["title"] == "About MagicLumenSynth" and r["actions"] is None       # Close, as before
    labels = [label for _, label, _ in expected(live)]
    assert r["text"] == support.LINE + "\n" + " · ".join(labels)
    assert r["links"] == [[w, label, url] for w, label, url in expected(live)]
    assert r["prevented"] == [w for w, _, _ in expected(live)]                   # never followed in the window
    assert r["posted"] == [["/api/support/open", {"which": w}] for w, _, _ in expected(live)]


def test_funding_yml_and_the_readme_follow_the_flag():
    """Turning Sponsors on is the flag and these two lines (support.py says so): a flag turned on
    without them, or the other way round, fails here."""
    with open(os.path.join(ROOT, ".github", "FUNDING.yml"), encoding="utf-8") as f:
        funding = f.read()
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        readme = f.read()
    assert re.search(r"^buy_me_a_coffee: unclemagic$", funding, re.M)
    assert bool(re.search(r"^github: scoobiekw$", funding, re.M)) == support.GITHUB_SPONSORS_LIVE
    assert bool(re.search(r"^# github: scoobiekw$", funding, re.M)) != support.GITHUB_SPONSORS_LIVE

    section = readme[readme.index("## Support\n"):]
    section = section[:section.index("\n## ")]
    assert support.LINE.removesuffix(".") in section
    assert f"- [Buy Me a Coffee]({COFFEE})" in section
    sponsors_line = f"- [GitHub Sponsors]({SPONSORS})"
    assert sponsors_line in section
    shown = re.sub(r"<!--.*?-->", "", section, flags=re.S)       # what GitHub shows
    assert (sponsors_line in shown) == support.GITHUB_SPONSORS_LIVE
