# 0010. Key bindings are kept in settings, as a profile plus the performer's changes

Status: accepted (2026-12-15). Context: the keybinding editor (scoobiekw/MagicLumenSynth#204),
the node graph's background drag (#260) and its research into other node editors.

## Context

Until now every key was written into its own handler in the page, and `menu.py`'s lists only
described them, so they drifted. Performers come from tools that disagree on keys and on the mouse
(a background drag boxes in most node editors and pans in TouchDesigner and ComfyUI), and want the
host to work like the one they know. The window layout belongs to the patch (ADR 0008), so it
would be natural to assume key bindings do too.

## Decision

- **One table of Actions** (`lumensynth/keys.py`) holds every Action's Scope and its default
  Key bindings in each Profile. The page has one key dispatcher that runs Actions by id; menu
  labels, the Cheat sheet and the Full Screen windows' keys all come from the same table.
- **Bindings live in settings, never in the patch.** A performer's hands don't change with the
  show; a patch opened on someone else's machine keeps that machine's keys.
- **Settings keep a Profile's name and only the performer's changes**, never a full copy of the
  bindings. A release that fixes or adds a Profile's default reaches everyone who didn't change
  that Action; switching Profile keeps the changes on top.
- **The mouse is a few fixed choices (Mouse navigation), not free bindings**, as in ComfyUI and
  Unity: background drag, pan, wheel and selection modifiers, each from a short list.
- A conflict can't be made in the editor (it offers to move the key); one inherited from a Profile
  switch, an import or a release shows on both rows, and the performer's change wins.

## Considered options

- *Bindings in the patch*, like the layout: rejected, as above.
- *Settings keep the full merged table*: simpler to read, but every release's new or fixed default
  would be hidden behind a stale copy, and switching Profile would lose the performer's changes.
- *Every gesture freely bindable*: far more to build and to explain, for choices the research found
  fall into a handful of patterns.

## Consequences

- An Action added in a release arrives with its Profile's default, which may clash with a
  performer's change: that is the inherited-conflict case, shown rather than resolved silently.
- Export writes the Profile's name and the changes, so a file from a newer release that names an
  unknown Profile falls back to LumenSynth with the changes on top.
- MIDI and OSC mappings stay with Learn; they are not Key bindings.
