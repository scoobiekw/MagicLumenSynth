"""The HTML docs (tools/build_docs.py): they build with no broken link, the reference lists what the
code answers, and the upload (tools/publish_docs.py) goes only where it should."""
import os
import re
import stat
from types import SimpleNamespace

import pytest

pytest.importorskip("markdown")

from lumensynth.__main__ import parser
from lumensynth.manifest import Registry
from tools import build_docs
from tools import docs_reference
from tools import publish_docs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def docs(tmp_path_factory):
    """The built site's folder."""
    out = tmp_path_factory.mktemp("docs")
    build_docs.build(str(out), ref="some-tag")
    return out


def read(docs, page):
    return (docs / page).read_text(encoding="utf-8")


def test_every_link_and_picture_in_the_built_site_is_there(docs):
    pages = sorted(docs.rglob("*.html"))
    assert len(pages) == len(build_docs.pages())
    ids = {p: set(re.findall(r' id="([^"]+)"', p.read_text(encoding="utf-8"))) for p in pages}
    broken = []
    for page in pages:
        for href in re.findall(r'(?:href|src)="([^"]+)"', page.read_text(encoding="utf-8")):
            if re.match(r"[a-z]+:", href):
                continue
            path, _, anchor = href.partition("#")
            target = (page.parent / path).resolve() if path else page
            if not target.is_file() or (anchor and anchor not in ids[target]):
                broken.append(f"{page.name}: {href}")
    assert not broken


def test_a_link_to_a_file_outside_the_docs_goes_to_github_at_the_ref(docs):
    assert f'href="{build_docs.GITHUB}/blob/some-tag/GLOSSARY.md"' in read(docs, "user-guide.html")


@pytest.mark.parametrize("href, says", [("nowhere.md", "nowhere.md"), ("settings.md#no-such-heading", "heading")])
def test_a_broken_link_stops_the_build(monkeypatch, href, says):
    real = build_docs.to_html
    monkeypatch.setattr(build_docs, "to_html", lambda text: real(
        text + f"\n\n[x]({href})\n" if text.startswith("# QuickStart") else text))
    with pytest.raises(build_docs.DocsError, match=re.escape(says)):
        build_docs.Site().render()


def test_every_list_follows_a_blank_line():
    """GitHub starts a list straight after a paragraph's line; Python-Markdown runs it into the paragraph."""
    run_in = []
    for source, _, _ in build_docs.pages():
        with open(os.path.join(ROOT, source), encoding="utf-8") as f:
            text = build_docs.to_html(f.read())
        text = re.sub(r"<pre>.*?</pre>", "", text, flags=re.S)
        run_in += [f"{source}: {line.strip()}" for line in re.findall(r"^\s*(?:[-*]|\d+\.) .*$", text, re.M)]
    assert not run_in


def test_every_bundled_patch_guide_is_a_page():
    folder = os.path.join(ROOT, "docs", "patches")
    assert {f"docs/patches/{n}" for n in os.listdir(folder) if n.endswith(".md")} <= {s for s, _, _ in build_docs.pages()}


# ---------------------------------------------------------------- the reference against the code

def test_the_http_reference_lists_the_routes_the_app_answers():
    """app.py's docstring, both ways: a prefix such as /api/preview/ is documented as /api/preview/<k>.png."""
    documented = {(method, re.sub(r"/<.*", "/", route)) for method, route, _, _ in docs_reference.http_entries()}
    answered = docs_reference.code_routes() - {("GET", "/index.html")}     # said beside /
    assert documented == answered


def test_the_osc_reference_lists_the_hosts_addresses():
    assert docs_reference.host_addresses() - docs_reference.osc_addresses() == set()


def test_every_osc_address_has_a_section_and_says_what_it_does():
    assert [a for a, words in docs_reference.osc_entries() if not words] == []
    assert [a for a, _ in docs_reference.osc_entries() if docs_reference.osc_section(a) not in docs_reference.OSC_ORDER] == []


def test_the_reference_has_every_module_option_and_port(docs):
    modules, registry = read(docs, "api-modules.html"), Registry()
    for module in map(registry.get, registry.ids()):
        assert f"Module <code>{module.id}</code>, version {module.version}." in modules
    options = read(docs, "api-command-line.html")
    assert all(name in options for action in parser()._actions for name in action.option_strings)
    ports = read(docs, "settings.html")
    assert all(f"<td>{n}</td>" in ports for n in docs_reference.settings.DEFAULT_PORTS.values())


# ---------------------------------------------------------------- the upload

GOOD = {"PUBLISH_HOST": "host", "PUBLISH_USER": "user", "PUBLISH_TOKEN": "token",
        "PUBLISH_REMOTE": "/web/htdocs/unclemagic/lumensynth/"}


def test_the_upload_goes_only_into_the_docs_folder():
    assert publish_docs.settings(GOOD)[2] == "/web/htdocs/unclemagic/lumensynth"
    for remote in ("/web/htdocs", "/web/htdocs/unclemagic/docs", "/web/unclemagic/lumensynth/.."):
        with pytest.raises(SystemExit, match="must end in"):
            publish_docs.settings({**GOOD, "PUBLISH_REMOTE": remote})
    with pytest.raises(SystemExit, match="PUBLISH_TOKEN"):
        publish_docs.settings({**GOOD, "PUBLISH_TOKEN": ""})


class Server:
    """An SFTP server's part that upload() uses."""

    def __init__(self):
        self.folders, self.files = {"/web"}, []

    def stat(self, path):
        if path in self.folders:
            return SimpleNamespace(st_mode=stat.S_IFDIR)
        if path in self.files:
            return SimpleNamespace(st_mode=stat.S_IFREG)
        raise FileNotFoundError(path)

    def mkdir(self, path):
        assert os.path.dirname(path) in self.folders
        self.folders.add(path)

    def put(self, _local, path):
        assert os.path.dirname(path) in self.folders
        self.files.append(path)


def test_pages_go_up_after_what_they_use_and_a_dry_run_sends_nothing(docs):
    files, server = publish_docs.local_files(str(docs)), Server()
    publish_docs.upload(server, files, "/web/unclemagic/lumensynth", dry_run=True)
    assert server.files == [] and server.folders == {"/web"}
    publish_docs.upload(server, files, "/web/unclemagic/lumensynth")
    kinds = [name.endswith(".html") for name in server.files]
    assert kinds == sorted(kinds) and len(kinds) == len(files)
    assert "/web/unclemagic/lumensynth/.htaccess" in server.files
