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

The list is built from the registry's own scan (manifest.Registry: what the add menu offers), not
from a second walk of the folder, and kept until the registry changes (Registry.revision: the
App's cache); a search only filters it. Placing one is the page's: an add_instance edit, as the
add menu makes (page.html, shaderManagerPanel).
"""
import os

from . import shader_folders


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
