"""Build the HTML docs: the guides in docs/guide, the tutorial, the bundled patches' guides and the
API reference, as a folder of plain files.

    python tools/build_docs.py                      into build/docs
    python tools/build_docs.py --out DIR --ref REF  links to files that aren't in the docs go to GitHub at REF (main)

Each page is Markdown, readable on GitHub too. PAGES says which files are pages, under what address
and in what order. A link to another page becomes a link to its HTML; one to any other file in the
repo goes to GitHub. A link to a file or a heading that isn't there stops the build, naming it.
A marker, <!-- generated: NAME -->, is replaced by a part made from the code (tools/docs_reference.py).

The site is kennedy-williams.net/unclemagic/lumensynth: .github/workflows/publish-docs.yml builds it
from each release and tools/publish_docs.py uploads it. Needs Markdown (requirements/docs.txt).
"""
import argparse
import html
import os
import posixpath
import re
import shutil
import sys

import markdown

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import docs_reference

ROOT = os.path.dirname(HERE)
GITHUB = "https://github.com/scoobiekw/MagicLumenSynth"
SITE = os.path.join(ROOT, "docs", "site")           # the frame every page has, its stylesheet, the server's settings
MARKER = re.compile(r"<!-- generated: (\w+) -->")
PATCH_GUIDES = "docs/patches"


class DocsError(Exception):
    """Something in the docs is wrong: a broken link, an unknown marker."""


def patch_pages():
    """The bundled patches' guides, in their README's suggested order."""
    with open(os.path.join(ROOT, PATCH_GUIDES, "README.md"), encoding="utf-8") as f:
        listed = re.findall(r"^\| \d+ \| \[([^\]]+)\]\((\w+)\.md\)", f.read(), re.M)
    return [(f"{PATCH_GUIDES}/{stem}.md", f"patches/{stem}", name.split(":")[0] if name.count(":") and
             not name.startswith(("Camera", "Mapping")) else name) for name, stem in listed]


# (heading in the menu, [(the Markdown file, its address without .html, its name in the menu)])
PAGES = [
    ("Start here", [("docs/guide/index.md", "index", "Overview"),
                    ("docs/guide/quickstart.md", "quickstart", "QuickStart"),
                    ("docs/install-mac.md", "install-mac", "Installing on a Mac"),
                    ("docs/install-linux.md", "install-linux", "Running on Linux")]),
    ("User Guide", [("docs/guide/user-guide.md", "user-guide", "The app and its patches"),
                    ("docs/guide/performing.md", "performing", "Performing"),
                    ("docs/guide/inputs-and-outputs.md", "inputs-and-outputs", "Inputs, outputs and mapping"),
                    ("docs/guide/controllers.md", "controllers", "MIDI, OSC, DMX and TouchOSC"),
                    ("docs/guide/web-controller.md", "web-controller", "Web controller"),
                    ("docs/guide/shaders.md", "shaders", "Shaders and plugins"),
                    ("docs/guide/settings.md", "settings", "Settings and troubleshooting"),
                    ("docs/canvas-wizard.md", "canvas-wizard", "The Canvas wizard"),
                    ("docs/chataigne.md", "chataigne", "Shows from Chataigne")]),
    ("API reference", [("docs/guide/api.md", "api", "Overview"),
                       ("docs/guide/api-osc.md", "api-osc", "OSC"),
                       ("docs/guide/api-oscquery.md", "api-oscquery", "OSCQuery"),
                       ("docs/guide/api-http.md", "api-http", "HTTP"),
                       ("docs/guide/api-command-line.md", "api-command-line", "Command line"),
                       ("docs/guide/api-modules.md", "api-modules", "Modules")]),
    ("Programmer's Guide", [("docs/guide/programmers-guide.md", "programmers-guide", "How it works"),
                            ("docs/writing-a-module.md", "writing-a-module", "Writing a module")]),
    ("Bundled patches", [(f"{PATCH_GUIDES}/README.md", "patches/index", "All the guides"), *patch_pages()]),
]


def pages():
    return [page for _, group in PAGES for page in group]


def version():
    with open(os.path.join(ROOT, "lumensynth", "version.py"), encoding="utf-8") as f:
        return re.search(r'APP_VERSION = "([^"]+)"', f.read()).group(1)


def slugger():
    """GitHub's anchors for one page: a heading's words, -1, -2... on repeats."""
    seen = {}

    def slugify(text, _separator):
        base = docs_reference.slug(html.unescape(text))
        n = seen.get(base, 0)
        seen[base] = n + 1
        return f"{base}-{n}" if n else base
    return slugify


def to_html(text):
    """Markdown as GitHub reads it, near enough: tables, fenced code, headings with anchors."""
    out = markdown.markdown(text, tab_length=2, extensions=["tables", "fenced_code", "sane_lists", "toc"],
                            extension_configs={"toc": {"slugify": slugger()}})

    def generated(m):
        if m.group(1) not in docs_reference.GENERATED:
            raise DocsError(f"no generated part called {m.group(1)}")
        return docs_reference.GENERATED[m.group(1)]()
    out = MARKER.sub(generated, out)
    out = out.replace("<table>", '<div class="table"><table>').replace("</table>", "</table></div>")
    # a heading links to itself, so its address can be copied
    return re.sub(r'<h([23]) id="([^"]+)">(.*?)</h\1>', r'<h\1 id="\2"><a href="#\2">\3</a></h\1>', out, flags=re.S)


class Site:
    def __init__(self, ref="main"):
        self.ref = ref
        self.address = {source: address for source, address, _ in pages()}
        self.body, self.files = {}, set()

    def link(self, source, address, href):
        """Where a link in `source` goes on the site. Notes the repo's pictures it needs."""
        if re.match(r"[a-z][a-z+.-]*:", href) or href.startswith("#"):
            return href
        path, _, anchor = href.partition("#")
        target = posixpath.normpath(posixpath.join(posixpath.dirname(source), path))
        here = posixpath.dirname(address)
        if target in self.address:
            return posixpath.relpath(self.address[target] + ".html", here or ".") + (f"#{anchor}" if anchor else "")
        full = os.path.join(ROOT, *target.split("/"))
        if target.startswith("..") or not os.path.exists(full):
            raise DocsError(f"{source}: links to {href}, which isn't there")
        if target.startswith("docs/guide/images/"):
            self.files.add(target)
            return posixpath.relpath("images/" + posixpath.basename(target), here or ".")
        return f"{GITHUB}/{'tree' if os.path.isdir(full) else 'blob'}/{self.ref}/{target}" + (f"#{anchor}" if anchor else "")

    def render(self):
        for source, address, _ in pages():
            with open(os.path.join(ROOT, *source.split("/")), encoding="utf-8") as f:
                body = to_html(f.read())
            self.body[address] = re.sub(
                r'(<(?:a|img)\b[^>]*? (?:href|src)=")([^"]*)"|(<a href=")([^"]*)"',
                lambda m: (m.group(1) or m.group(3)) + html.escape(self.link(
                    source, address, html.unescape(m.group(2) if m.group(1) else m.group(4)))) + '"', body)
        self.check_anchors()

    def check_anchors(self):
        ids = {address: set(re.findall(r' id="([^"]+)"', body)) for address, body in self.body.items()}
        for address, body in self.body.items():
            for href in re.findall(r'<a [^>]*?href="([^"]+)"', body):
                if re.match(r"[a-z][a-z+.-]*:", href) or "#" not in href:
                    continue
                path, _, anchor = html.unescape(href).partition("#")
                at = posixpath.normpath(posixpath.join(posixpath.dirname(address), path))[:-5] if path else address
                if anchor not in ids[at]:
                    raise DocsError(f"{address}: links to {href}, a heading that isn't there")

    def menu(self, here):
        out = []
        for name, group in PAGES:
            items = []
            for _, address, label in group:
                current = ' aria-current="page"' if address == here else ""
                href = posixpath.relpath(address + ".html", posixpath.dirname(here) or ".")
                inside = ""
                if address == here:
                    heads = re.findall(r'<h2 id="([^"]+)"><a [^>]*>(.*?)</a></h2>', self.body[address], re.S)
                    inside = "<ul>" + "".join(f'<li><a href="#{i}">{re.sub(r"<[^>]+>", "", t)}</a></li>'
                                              for i, t in heads) + "</ul>" if heads else ""
                items.append(f'<li><a href="{href}"{current}>{html.escape(label, quote=False)}</a>{inside}</li>')
            opened = " open" if name != "Bundled patches" or here.startswith("patches/") else ""
            out.append(f"<details{opened}><summary>{html.escape(name, quote=False)}</summary><ul>{''.join(items)}</ul></details>")
        return "\n".join(out)

    def write(self, out):
        with open(os.path.join(SITE, "page.html"), encoding="utf-8") as f:
            frame = f.read()
        order = pages()
        os.makedirs(out, exist_ok=True)
        for n, (source, address, label) in enumerate(order):
            title = html.unescape(re.sub(r"<[^>]+>", "", re.search(r"<h1[^>]*>(.*?)</h1>", self.body[address], re.S).group(1)))
            around = []
            for step, word in ((n - 1, "Previous"), (n + 1, "Next")):
                if 0 <= step < len(order):
                    href = posixpath.relpath(order[step][1] + ".html", posixpath.dirname(address) or ".")
                    around.append(f'<a class="{word.lower()}" href="{href}"><span>{word}</span>'
                                  f"{html.escape(order[step][2], quote=False)}</a>")
            values = {"title": html.escape(title), "menu": self.menu(address), "body": self.body[address],
                      "around": "".join(around), "version": html.escape(version()),
                      "root": posixpath.relpath(".", posixpath.dirname(address) or "."),
                      "source": f"{GITHUB}/blob/{self.ref}/{source}"}
            path = os.path.join(out, *(address + ".html").split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], frame))
        for name in ("style.css", ".htaccess"):
            shutil.copyfile(os.path.join(SITE, name), os.path.join(out, name))
        for target in sorted(self.files):
            to = os.path.join(out, "images", posixpath.basename(target))
            os.makedirs(os.path.dirname(to), exist_ok=True)
            shutil.copyfile(os.path.join(ROOT, *target.split("/")), to)


def build(out, ref="main"):
    site = Site(ref)
    site.render()
    site.write(out)
    return site


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=os.path.join(ROOT, "build", "docs"), help="the folder to write (default build/docs)")
    ap.add_argument("--ref", default="main", help="the branch or tag links to GitHub name (default main)")
    args = ap.parse_args(argv)
    try:
        site = build(args.out, args.ref)
    except DocsError as e:
        sys.exit(f"The docs don't build: {e}")
    print(f"{len(site.body)} pages in {args.out}")


if __name__ == "__main__":
    main()
