"""The TouchOSC layout as served (#721): one module owns it for both of the app's controllers, TouchOSC
itself (touchosc_serve.py) and the web controller (web_controller.py), so both get the same layout
at the same version and it is made once, not once for each.

It watches the layout's signature (App.served_touchosc_signature: something cheap that changes when
the layout would) and makes the layout again only when that changes (making one and reading it is
most of a second of Python on a big patch: off the host's lock, from copies, #894). The signature is
read before the patch is copied, so it is never newer than the layout: an edit that lands while one
is made changes it, and the next look makes the layout again. It keeps the layout's tree
(touchosc_wire.tree), a version that counts the layouts and updates made, an epoch of this run's (a
version from another run is no use), and what changed since the last whole layout. A layout that
fails to make is tried again once its signature changes, or after RETRY s.

TouchOSC keeps a control's values by its id over an update and a whole layout, and a label's text is
a value: a label whose text changed while served gets a script that sets it (touchosc_wire.retext),
kept from then on. The web controller's page does as TouchOSC does.

A control may carry a THUMB property (#768, touchosc_export.thumb_word: "<input>=<instance id> ...",
one such block per tab with "|" between them): the instances whose static thumbnails (thumbs.py)
the web controller draws on it, a Source panel button's or a Bus router's row of inputs. An input fed by a
Matrix output is "<input>=@<Matrix id>:<output port>" (#788), and the block names that Matrix's
inputs' pictures as "@<Matrix id>:<its input>=..." too: the page follows the output's crosspoint
(feedback the web controller sends it, whether or not a control listens) to the input it routes. TouchOSC can't
show pictures, so it is never sent one (for_touchosc), and a .tosc never has it: the layout stays
one, served to both.

The seam: `since(have)` gives a client a whole layout, or the nodes that changed since the version
it has. The servers are adapters that only encode and send it (MessagePack over ZeroMQ;
JSON over a WebSocket).
"""
import contextlib
import logging
import os
import threading
import time

from . import touchosc_wire
from .background import give_way

log = logging.getLogger(__name__)

THUMB = "thumb"         # a button's pictures, the web controller's alone (touchosc_export.THUMB)
RETRY = 15.0            # s before a layout that failed is made again, its signature the same
MAX_NOTED = 64          # versions whose moves and changed groups are remembered
MAX_UPDATES = 64        # more controls changed than this: the whole layout instead
_NONE = object()        # no signature: a layout that failed, or none made


def for_touchosc(n):
    """Node `n` (touchosc_wire.tree's) as TouchOSC is sent it: a copy without THUMB properties, its
    children's too; `n` itself when it has none (most layouts: nothing copied)."""
    if not _has_thumb(n):
        return n
    return [n[0], n[1], [p for p in n[2] if p[1] != THUMB], n[3], n[4], [for_touchosc(c) for c in n[5]]]


def _has_thumb(n):
    return any(p[1] == THUMB for p in n[2]) or any(_has_thumb(c) for c in n[5])


def thumbs_of(n):
    """{node id: [{key: picture} for each tab's block]} of the THUMB properties in `n` and under it:
    a key an input number, or "@<Matrix id>:<its input number>"; a picture an instance id, or
    "@<Matrix id>:<output port>" (see above)."""
    out = {}

    def key(k):
        return int(k) if k.isdigit() else k if k.startswith("@") else None

    def walk(n):
        for p in n[2]:
            if p[1] == THUMB and isinstance(p[2], str):
                out[n[0]] = [{key(k): v for k, v in (w.split("=", 1) for w in block.split() if "=" in w)
                              if key(k) is not None and v} for block in p[2].split("|")]
        for c in n[5]:
            walk(c)
    walk(n)
    return out


def pictured(thumbs):
    """The instances whose thumbnails `thumbs` (thumbs_of's) show."""
    return {v for blocks in thumbs.values() for block in blocks for v in block.values() if not v.startswith("@")}


def routes(thumbs):
    """The Matrix outputs `thumbs` (thumbs_of's) follow: {(Matrix id, output port)}."""
    return {tuple(v[1:].split(":", 1)) for blocks in thumbs.values() for block in blocks for v in block.values()
            if v.startswith("@") and ":" in v}


def _noted(noted, since, version, what):
    """(`noted`, [(version, what)], with `version`'s `what`; the version they are all since). `what`
    None: a version that can't be told so, and they start again after it."""
    if what is None:
        return [], version
    noted = [*noted, (version, what)]
    return (noted[1:], noted[0][0]) if len(noted) > MAX_NOTED else (noted, since)


class Whole:
    """A client is due the whole layout: `root` (touchosc_wire.tree's) at `version`."""

    def __init__(self, version, root):
        self.version, self.root = version, root


def _outermost(n, ids):
    """The nodes under `n` with one of `ids`, none inside another."""
    for c in n[5]:
        if c[0] in ids:
            yield c
        else:
            yield from _outermost(c, ids)


class Updates:
    """A client is due the nodes that changed since its version: `changes`, [(version, [node, ...])]
    in order, the last at `version`."""

    def __init__(self, version, changes):
        self.version, self.changes = version, changes


class Moves:
    """A client that asked for them (`since`) is due only `nodes`, [(node id, x, y)], standing elsewhere."""

    def __init__(self, version, nodes):
        self.version, self.nodes = version, nodes


class Parts:
    """A client that asked for them (`since`) is due only `nodes`: groups that hold all that changed,
    each as it is now, its children too."""

    def __init__(self, version, nodes):
        self.version, self.nodes = version, nodes


class ServedLayout:
    """The layout as served. `make_layout()` returns its XML (touchosc_export.xml_for_patch's), or None
    while there is none; `signature()` something cheap that changes when the layout would.
    `arrange(root)`, when given, changes the layout's tree before it is served and returns notes
    ([text]) of what it couldn't show, and may set `whole` to have that version served as a whole
    layout, never as updates: the patch's Layout document (layout_tree.arrange, #688),
    so both controllers show its edits. One that fails leaves the layout as it was generated.
    `generated(signature)`, when given, is the part of a signature that make_layout()'s XML depends
    on: while that stays the same the tree made of it is kept, and an edit of the Layout document
    only arranges a copy (making and reading it is most of a second on the Performance instrument).
    `work()`, when given, is the context a layout is made in: the app's, a job that gives way to the
    frames (background.py).
    `listeners` are called with the new version, off the lock, when a layout or an update is made."""

    def __init__(self, make_layout, signature=lambda: None, clock=time.monotonic, arrange=None, generated=None,
                 work=contextlib.nullcontext):
        self.make_layout, self.signature, self.clock, self.arrange = make_layout, signature, clock, arrange
        self.generated, self.work = generated, work
        self._kept = (_NONE, None)              # (generated(signature), the tree made of it, as it was before arrange())
        self.generation = 0                     # counts the trees made: the same one arranged again has the same
        self.notes = []                         # what arrange() couldn't show of the layout as served
        self.whole = False                      # arrange() may set it: the version being made is a whole layout
        self.lock = threading.Lock()            # the state below, read by every client's thread
        self.build_lock = threading.Lock()      # one making at a time
        self.root = None                        # the layout as served (touchosc_wire.tree)
        self.version = 0                        # counts the layouts and updates made
        self.epoch = os.urandom(6).hex()        # this run's
        self.base = None                        # the version of the last whole layout
        self.changes = []                       # [(version, [node, ...])] since it
        self.moves = []                         # [(version, [(node id, x, y)])], the versions since moved_from:
        self.moved_from = 0                     # each only moved nodes, whether served as a whole layout or an update
        self.parts = []                         # [(version, [group id])], the versions since parted_from:
        self.parted_from = 0                    # the groups that held all each changed
        self.error = ""                         # why the last making failed, until one works
        self.listeners = []
        self._texts = None                      # every label's text (touchosc_wire.texts), as made
        self.retexted = set()                   # labels whose text changed while served
        self._signature = _NONE                 # signature() when the layout was made
        self._failed = (_NONE, 0.0)             # (signature(), clock()) when making it last failed

    def refresh(self, force=False):
        """Make the layout again if signature() changed (or `force`, which keeps nothing of the last,
        or there is none yet): an update
        of the nodes that changed when only those did, else a whole layout. True if a version was
        made. Never raises."""
        with self.build_lock:
            sig = _NONE
            try:
                sig = self.signature()
                if not force and self.root is not None and sig == self._signature:
                    return False
                failed_sig, failed_at = self._failed
                if sig == failed_sig and self.clock() - failed_at < RETRY:
                    return False            # it failed as it is: again once that changes, or later
                with self.work():
                    version = self._make(sig, force)
            except Exception as e:
                # remembered, or every poll (and every client's request) makes the layout again, and
                # fails: enough to slow the frames (a Feedback crosspoint's ring, 0.3.05-rc.1)
                self._failed = (sig, self.clock())
                log.exception("the TouchOSC layout to serve")
                self.error = f"Can't make the TouchOSC layout: {e}"
                return False
        if version is None:
            return False
        for listener in list(self.listeners):
            try:
                listener(version)
            except Exception:
                log.exception("a served layout's listener")
        return True

    def _make(self, sig, force):
        """refresh's work, at signature `sig`: the version made, or None when the layout is the same
        (or there is none)."""
        if force:
            self._kept = (_NONE, None)
        fresh = self._fresh(sig)
        if fresh is None:
            return None
        root, notes = self._arranged(fresh)
        self._failed = (_NONE, 0.0)
        self.notes = notes
        texts = touchosc_wire.texts(root)
        if self._texts is not None:
            self.retexted |= {i for i, t in texts.items() if self._texts.get(i, t) != t}
        self._texts = touchosc_wire.texts(root, scripted=True)      # one may have no script in the next patch
        give_way()
        touchosc_wire.retext(root, self.retexted & texts.keys())
        moved = None if self.root is None else touchosc_wire.moved(self.root, root)
        parts = None if self.root is None else touchosc_wire.regrouped(self.root, root)
        give_way()
        with self.lock:
            self.error = ""
            self._signature = sig
            changed = None if self.root is None else touchosc_wire.changed(self.root, root)
            self.root = root
            whole, self.whole = self.whole, False
            if changed == []:
                return None
            self.version += 1
            # a node came or went, or a group changed (an update of a group neither adds nor
            # removes its children in TouchOSC), or arrange() says so (a control moved by the
            # patch's Layout document: its script starts again, and only a whole layout has
            # the tab rows tell every control its target again): all again
            if whole or changed is None or len(changed) > MAX_UPDATES or any(n[5] for n in changed):
                self.base, self.changes = self.version, []
            else:
                self.changes.append((self.version, changed))
            self.moves, self.moved_from = _noted(self.moves, self.moved_from, self.version, moved)
            self.parts, self.parted_from = _noted(self.parts, self.parted_from, self.version, parts)
            return self.version

    def _fresh(self, sig):
        """What gives the generated layout's tree, a new one each call, at signature `sig`; None
        while there is no layout. The tree made last is kept while what it depends on is the same."""
        of = _NONE if self.generated is None else self.generated(sig)
        if of is _NONE or of != self._kept[0]:
            xml = self.make_layout()
            if xml is None:
                return None
            self._kept = of, touchosc_wire.tree(xml)
            self.generation += 1
        kept = self._kept[1]
        return lambda: touchosc_wire.copied(kept)

    def _arranged(self, fresh):
        """(the generated tree `fresh()`, arranged; arrange's notes): as it was generated, with a
        note of why, when it can't be arranged."""
        root = fresh()
        if self.arrange is None:
            return root, []
        try:
            return root, list(self.arrange(root) or [])
        except Exception as e:
            log.exception("arranging the served layout")
            return fresh(), [f"The patch's controller layout can't be shown: {e}"]

    def since(self, have, epoch=None, parts=False):
        """What a client that has version `have` (None: none) is due: a Whole, Updates, or None when it
        is up to date or there is no layout yet. With `epoch`, a version from another run counts as
        none. With `parts` (the web controller: TouchOSC has no such messages), Moves when nothing but
        that has happened since, and Parts rather than a Whole when they hold all that has."""
        with self.lock:
            if self.base is None:
                return None
            if (epoch is not None and epoch != self.epoch) or not isinstance(have, int) or isinstance(have, bool):
                have = None
            if have == self.version:
                return None
            if parts and have is not None and self.moved_from <= have < self.version:
                stand = {i: (x, y) for v, nodes in self.moves if v > have for i, x, y in nodes}
                return Moves(self.version, [(i, x, y) for i, (x, y) in stand.items()])
            if have is not None and self.base <= have < self.version:
                return Updates(self.version, [(v, nodes) for v, nodes in self.changes if v > have])
            if parts and have is not None and self.parted_from <= have < self.version:
                ids = {i for v, groups in self.parts if v > have for i in groups}
                return Parts(self.version, list(_outermost(self.root, ids)))
            return Whole(self.version, self.root)

    def retry_now(self):
        """Forget a failure: the next refresh makes the layout again (a server started again)."""
        self._failed = (_NONE, 0.0)
