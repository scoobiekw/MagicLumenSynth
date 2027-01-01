"""The app's pages as they are served: an HTML file with its script files joined into one script.

page.html holds the app page's HTML and CSS; its script is kept in `page/`, one file per pane or
part (scoobiekw/MagicLumenSynth#725), named in page.html by a run of `<script src="page/....js">`
tags. The app serves the run as one `<script>` of those files in that order, so the page has one
scope as it always had: a function declared in any file is there before any code runs, and an
answer from the app can't arrive between two files (boot() starts polling half-way through).
The tests read the page through page_text() too, so they see what the browser does.

The web controller's page is kept the same way (#688): web_controller.html, and its scripts in
`controller_page/`, one file per part. It has two runs of tags, the controller and the Viewer
pop-out, each served as one strict script inside a block of its own, so the two never meet
(both name a `$` and a `CODE`): controller_text().

The Now playing page others open (page/now_playing.html, scoobiekw/MagicLumenSynth#905) names the
one script and the one style sheet it shares with the app's pane: now_playing_text(). A style sheet
in `page/` is named by a `<link>` tag, and served in its place as a <style>. The stage timer
(page/timer.html) is one file: timer_text().
"""
import hashlib
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "page.html")
SCRIPT_DIR = os.path.join(HERE, "page")
NOW_PLAYING = os.path.join(SCRIPT_DIR, "now_playing.html")
TIMER = os.path.join(SCRIPT_DIR, "timer.html")
CONTROLLER = os.path.join(HERE, "web_controller.html")
CONTROLLER_DIR = os.path.join(HERE, "controller_page")


def _tag(folder):
    return re.compile(rf'<script src="({folder}/[\w-]+\.js)"></script>\n')


_TAG = _tag("page")
_CONTROLLER_TAG = _tag("controller_page")


_STYLE = re.compile(r'<link rel="stylesheet" href="(page/[\w-]+\.css)">\n')


def _styled(html):
    """`html` with each `<link>` of a style sheet in `page/` replaced by the sheet."""
    return _STYLE.sub(lambda m: "<style>\n" + _read(os.path.join(HERE, m.group(1))) + "</style>\n", html)


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _joined(html, tag, block=False, count=0):
    """`html` with each run of `tag`s (`count` of them; 0: every run) replaced by one script
    holding the files; `block`: strict, and inside a block of its own."""
    def one(run):
        body = "".join(_read(os.path.join(HERE, p)) for p in tag.findall(run.group(0)))
        return "<script>\n" + ('"use strict";\n{\n' + body + "}\n" if block else body) + "</script>\n"
    return re.sub(f"(?:{tag.pattern})+", one, html, count=count)


def scripts(html=None):
    """The script files page.html names, in order, as paths under lumensynth/."""
    return _TAG.findall(_read(PAGE) if html is None else html)


def page_text():
    """page.html with its run of script tags replaced by one script holding the files."""
    return _joined(_styled(_read(PAGE)), _TAG, count=1)


def now_playing_text():
    """now_playing.html with its style sheet and its script in their tags' place."""
    return _joined(_styled(_read(NOW_PLAYING)), _TAG)


def timer_text():
    """timer.html, as it is: it names no other file."""
    return _read(TIMER)


def controller_scripts():
    """The script files web_controller.html names, in order, as paths under lumensynth/."""
    return _CONTROLLER_TAG.findall(_read(CONTROLLER))


def controller_build(text=None):
    """Which web controller page this is: the same for the same page, another after an update that changed it."""
    return hashlib.sha256((controller_text() if text is None else text).encode("utf-8")).hexdigest()[:12]


def controller_text():
    """web_controller.html with each run of its script tags replaced by one script of the files."""
    return _joined(_read(CONTROLLER), _CONTROLLER_TAG, block=True)
