"""The Shader manager pane (scoobiekw/MagicLumenSynth#472, design: #267, docs/adr/0012): what the
host offers from the Shaders folder (shader_folders.py), and from the FFGL folders added by hand
(#263), listed by kind and folder, searched by name, credit and category.

    entries(registry, where) -> [entry, ...]   in the pane's order: kind (shader_folders.KINDS),
                                               then folder, then name
    entry: {"id", "name", "version", "kind", "folder": [submenus], "file": its path or None (a
            shader a patch carries, not on disk), "added": whether it is read from a folder
            added by hand rather than the Shaders folder, "credit", "categories",
            "description" ("" where it says none)}
    marked(entries, marks, hidden=False, last=False) -> copies with "hidden", "favourite" (#473:
                             the Shaders folder's marks, shader_folders.marks) and
                             "last_import" (#479), hidden ones left out unless `hidden` (Show
                             hidden), and with `last` only the last import's (Last import)
    search(entries, text) -> the entries every word of `text` is found in (name, credit or
                             categories, ignoring case); all of them for no words
    broken(registry, plugins, errors, entries) -> the Broken list (#475), in BROKEN's order, then
                             by file: [{"what": one of BROKEN, "kind", "name", "file", "why",
                             "id": its module id or None, "by": the file offered instead (a
                             shadowed one's) or None, "retry": the plugin file Try again loads
                             again (Plugins.retry) or None}]
    search_broken(items, text) -> those every word of `text` is found in (name, file or why)

The list is built from the registry's own scan (manifest.Registry: what the add menu offers), not
from a second walk of the folder, and kept until the registry changes (Registry.revision: the
App's cache); a search only filters it. Placing one is the page's: an add_instance edit, as the
add menu makes (page.html, shaderManagerPanel).
"""
import os
from pathlib import Path

from . import shader_folders

# the Broken list's four (#475), in its order: files that aren't a module (the scan passes them
# over: Registry.passed_over), shaders that don't compile or run (shader_thumbs' errors), plugins
# that failed to load or are marked bad (ffgl_sources.Plugins.found), Shadowed files
BROKEN = ("unread", "compile", "plugin", "shadowed")


def _about(m, what):
    return next((str(text) for w, text in m.about if w == what), "")


def _key(path):
    return os.path.normcase(os.path.abspath(path))


def _inside(key, roots):
    return any(key == r or key.startswith(r.rstrip(os.sep) + os.sep) for r in roots)


def entries(registry, where=None):
    """Every shader, plugin and MilkDrop preset module the registry offers (its newest of each id),
    in the pane's order. where: {kind: its folder in the Shaders folder} (shader_folders.folders),
    to say which are read from elsewhere (added: not under any kind's folder); None: none is."""
    out, roots = [], [_key(f) for f in (where or {}).values()]
    for mid in registry.ids():
        m = registry.get(mid)
        kind = shader_folders.kind(m)
        if kind is None:
            continue
        file = registry.file(mid)
        out.append({"id": m.id, "name": m.name, "version": m.version, "kind": kind,
                    "folder": list(registry.folder(mid)), "file": file,
                    "added": bool(file and roots and not _inside(_key(file), roots)),
                    "credit": _about(m, "credit"), "categories": _about(m, "categories"),
                    "description": _about(m, "description")})
    order = {k: n for n, k in enumerate(shader_folders.KINDS)}
    return sorted(out, key=lambda e: (order[e["kind"]], [f.lower() for f in e["folder"]], e["name"].lower(), e["id"]))


def search(found, text):
    """The entries of `found` that every word of `text` is in: their name, credit or categories,
    ignoring case."""
    words = str(text or "").lower().split()
    if not words:
        return list(found)
    return [e for e in found if all(w in f"{e['name']}\n{e['credit']}\n{e['categories']}".lower() for w in words)]


def marked(found, marks, hidden=False, last=False):
    """Copies of the entries `found`, each with "hidden", "favourite" and "last_import" from `marks`
    (shader_folders.marks); those hidden left out unless `hidden`, and with `last` those not in
    the last import."""
    out, imported = [], marks.get("last_import", frozenset())
    for e in found:
        h, new = e["id"] in marks["hidden"], e["id"] in imported
        if h and not hidden or last and not new:
            continue
        out.append({**e, "hidden": h, "favourite": e["id"] in marks["favourites"], "last_import": new})
    return out


def _kind_of(file):
    """The kind a file in the Shaders folder is by its extension (shader_folders.EXTENSIONS), or ""."""
    ext = Path(file).suffix.lower()
    return next((k for k, exts in shader_folders.EXTENSIONS.items() if ext in exts), "")


def _item(what, file, why, kind=None, name=None, mid=None, by=None, retry=None):
    return {"what": what, "kind": kind or _kind_of(file), "name": name or Path(file).stem, "file": file,
            "why": why, "id": mid, "by": by, "retry": retry}


def broken(registry, plugins, errors, found):
    """The Broken list (#475): what the registry's last scan passed over and shadowed
    (Registry.passed_over, .shadowed), the plugin files that failed or are marked bad (`plugins`:
    ffgl_sources.Plugins.found's, each {"path", "name", "error", "bad", "by"?}), and the entries of `found`
    (entries') that don't compile or run (`errors`: {id: why}, ShaderThumbs.errors)."""
    out = [_item("unread", p["file"], p["why"]) for p in registry.passed_over]
    out += [_item("compile", e["file"], errors[e["id"]], e["kind"], e["name"], e["id"])
            for e in found if e["id"] in errors and e["file"]]
    for f in plugins:
        if f.get("by"):                     # another file of its id and version is the one loaded
            out.append(_item("shadowed", f["path"], f"{os.path.basename(f['by'])} has its module id and version "
                             f"and was found first, so it is the one offered", "FFGL", f.get("name"), by=f["by"]))
        elif f.get("error"):
            why = f"marked bad: {f['error']}" if f.get("bad") else f"it didn't load: {f['error']}"
            out.append(_item("plugin", f["path"], why, "FFGL", f.get("name"), f.get("module"), retry=f["path"]))
    for s in registry.shadowed:
        try:
            kind = shader_folders.kind(registry.get(s["id"]))
        except ValueError:                  # ManifestError: gone since
            kind = None
        out.append(_item("shadowed", s["file"], f"{os.path.basename(s['by'])} has its module id ({s['id']}) "
                         f"and was found first, so it is the one offered", kind, mid=s["id"], by=s["by"]))
    order = {w: n for n, w in enumerate(BROKEN)}
    return sorted(out, key=lambda i: (order[i["what"]], i["file"].lower()))


def search_broken(items, text):
    """The Broken list's items that every word of `text` is in: their name, file or why, ignoring case."""
    words = str(text or "").lower().split()
    return [i for i in items if all(w in f"{i['name']}\n{i['file']}\n{i['why']}".lower() for w in words)]
