"""The app's page as it is served: page.html with its script files joined into one script.

page.html holds the HTML and CSS; its script is kept in `page/`, one file per pane or part
(scoobiekw/MagicLumenSynth#725), named in page.html by a run of `<script src="page/....js">`
tags. The app serves the run as one `<script>` of those files in that order, so the page has one
scope as it always had: a function declared in any file is there before any code runs, and an
answer from the app can't arrive between two files (boot() starts polling half-way through).
The tests read the page through page_text() too, so they see what the browser does.
"""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "page.html")
SCRIPT_DIR = os.path.join(HERE, "page")
_TAG = re.compile(r'<script src="(page/[\w-]+\.js)"></script>\n')
_RUN = re.compile(f"(?:{_TAG.pattern})+")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def scripts(html=None):
    """The script files page.html names, in order, as paths under lumensynth/."""
    return _TAG.findall(_read(PAGE) if html is None else html)


def page_text():
    """page.html with its run of script tags replaced by one script holding the files."""
    def joined(run):
        return "<script>\n" + "".join(_read(os.path.join(HERE, p)) for p in _TAG.findall(run.group(0))) + "</script>\n"
    return _RUN.sub(joined, _read(PAGE), count=1)
