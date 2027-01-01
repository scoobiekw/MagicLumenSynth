# 0020. The app has a cue list of its own, outside the modules

Status: accepted (2026-12-31). Context: #980, #982, and a show on 2026-12-31. Amends 0009, which left
every cue list to a show controller.

## Context

0009 deferred anything like a Show in the app until a real show found something a show controller
can't do. One did: an intro that plays once and runs straight into a loop, with no frame missed or
held between them. A controller's cue lands within about a frame, not on it, and doesn't know when a
clip is over. The ways to do it inside the app were a Bus router and Triggers wired by hand, or a
setting in Media.

A setting in Media that named the clip to play next was built first, and the maintainer turned it
down: "there should be a cuelist controlling these calls, not the modules themselves".

## Decision

- **The patch holds cue lists, and the host runs them** (`cues.py`, `cue_deck.py`). A cue works the
  modules as a hand would, through the parameters and Triggers they already have. No module knows of
  it, and none gets a setting for what comes after it.
- **Cue lists are to nest** (the maintainer): a cue plays a Media or another cue list, and each list can be
  started by itself. A master list is then a list of lists. This version plays one list, of Media.
- **The saved form is ready for that now.** `cue_lists` is a list of lists, cue ids are unique over the
  whole patch, and what a version doesn't know it keeps. So an earlier version can open and save a
  later one's patch without spoiling it.
- **A show controller still runs timelines, automation and timecode.** 0009 stands for those, and the
  `show` name stays reserved. Cues answer OSC and MIDI, so a controller can fire them.

## Consequences

- There are two places to keep a show's order: the patch's cue list and a controller's project. The
  guide says which is for what.
- OSC addresses name a cue by its id (`/lumensynth/cues/start <id>`), so they hold when lists nest.
  `/go`, `/back` and `/goto` mean the first list.

## Open

- While a cue plays another list, does **Go** step through that list first, or go on to the next cue of
  the list above it? Not decided.

## Considered

- **A setting in each module** for what follows it: the order of a show spread over its boxes, and only
  the modules that have the setting can take part.
- **Leave it to Chataigne**: see Context. It also takes a second program for two clips in a row.
