"""What MagicLumenSynth keeps in its settings folder (settings.config_dir) beside the last patch:
JSON documents, written atomically so a crash mid-save never leaves half a file.

    write_json(path, doc) / read_json(path, default)   one document (MIDI mappings, say)
    Library(folder)                                    named documents, one file per name
                                                       (Presets per module, Mappings)

A Library's names are what the performer typed: kept as typed, matched ignoring case (so
"Big hit" and "big hit" are one document on every system), 1-64 characters that can be a
file name on Windows and macOS alike.
"""
import json
import os
import re

MAX_NAME = 64
_BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$", re.IGNORECASE)    # Windows' device names
EXT = ".json"
_writes = [0]


def writes():
    """How many documents this process has written or removed here: a list of names kept from
    before the last one may be out of date (page_state.py)."""
    return _writes[0]


def write_json(path, doc):
    """Write a JSON document atomically (via path.tmp), making its folder if need be."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
    os.replace(tmp, path)
    _writes[0] += 1


def read_json(path, default=None):
    """The JSON object in a file, or `default` if there is no file. Raises ValueError (bad
    JSON, or not an object) or OSError."""
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except FileNotFoundError:
        return default
    if not isinstance(doc, dict):
        raise ValueError(f"{path} isn't a JSON object")
    return doc


def check_name(name):
    """A document's name as it will be kept (spaces trimmed); raises ValueError for one that
    can't be a file name."""
    if not isinstance(name, str):
        raise ValueError(f"a name is text, not {name!r}")
    name = name.strip()
    if not name or len(name) > MAX_NAME:
        raise ValueError(f"a name is 1 to {MAX_NAME} characters")
    if _BAD_NAME.search(name) or name.startswith(".") or name.endswith(".") or _RESERVED.match(name):
        raise ValueError(f'"{name}" can\'t be a file name (no \\ / : * ? " < > |, and no leading or trailing dot)')
    return name


class Library:
    """Named JSON documents in a folder (made on the first write), one <name>.json each (or
    <name><ext>: a Mapping's .lsmap files)."""

    def __init__(self, folder, ext=EXT):
        self.folder = folder
        self.ext = ext

    def names(self):
        """The documents' names, sorted ignoring case."""
        try:
            files = os.listdir(self.folder)
        except OSError:
            return []
        return sorted((f[:-len(self.ext)] for f in files if f.lower().endswith(self.ext)), key=str.lower)

    def newest(self):
        """The documents' names, the last written first (those written at once: by name)."""
        def written(name):
            try:
                return os.path.getmtime(self._path(name))
            except OSError:                         # gone since it was listed
                return 0.0
        return sorted(self.names(), key=written, reverse=True)

    def find(self, name):
        """The stored name matching `name` ignoring case (and spaces around it), or None."""
        if not isinstance(name, str):
            return None
        key = name.strip().lower()
        return next((n for n in self.names() if n.lower() == key), None)

    def _path(self, name):
        return os.path.join(self.folder, name + self.ext)

    def read(self, name):
        """The document called `name`. Raises KeyError if there is none, ValueError if it
        isn't a JSON object, OSError."""
        found = self.find(name)
        if found is None:
            raise KeyError(name)
        return read_json(self._path(found))

    def write(self, name, doc):
        """Keep `doc` as `name`, replacing a document of that name (ignoring case); returns the
        name as kept. Raises ValueError for a name that can't be a file name, OSError."""
        name = check_name(name)
        old = self.find(name)
        if old is not None and old != name:
            os.remove(self._path(old))      # "big hit" saved over "Big hit": kept as now typed
        write_json(self._path(name), doc)
        return name

    def delete(self, name):
        """Remove the document called `name`; False if there was none."""
        found = self.find(name)
        if found is None:
            return False
        os.remove(self._path(found))
        _writes[0] += 1
        return True
