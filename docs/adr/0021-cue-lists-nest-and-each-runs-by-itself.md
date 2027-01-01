# 0021. Cue lists nest, and each one runs by itself

Status: accepted (2027-01-01), not built yet. Context: #980, #982. Settles what 0020 left open.

## Context

0020 gave the patch a cue list and said lists are to nest. Its first version plays one flat list, one
cue at a time. At the show on 2026-12-31 that was too little: two pairs of clips, an intro and its
loop each, sat behind one Bus router, and each pair was to be launched from its own button while the
rest of the show went on. The maintainer: "if we think of cues as nestable then we have cueLists that
can be individually called, and a cue list can hold cues. This allows a master cue list, but gives
more control."

## Decision

**What there is**
- A patch has any number of cue lists. The first is the **master**, which the main Go and Back drive;
  only a Make master command changes which it is.
- A cue plays a Media or another list, and nothing else yet. Triggers, values (#978) and fades (#982)
  can come later as further kinds of cue.
- A cue names the list it plays, and doesn't hold a copy: a list played in two places is edited once.
  A list can't contain itself, however far down: the edit is refused.
- A cue of a Media plays on one Bus router. It is found by itself when the Media reaches only one, and
  picked when there are several. The cue cuts that router and nothing else: layers, the crossfader and
  Matrix routers stay the operator's.

**Go and Back**
- **Go is the next cue in playing order, however deep.** It steps through a nested list before moving
  on in the list above. Back is Go in reverse, so it enters the list before at its last cue.
- A list's own Go and Back never leave that list.
- A cue that plays a list has the same three ends as one that plays a clip: next cue, loop (the whole
  list), hold. A list ends when its last cue ends with "next cue". One launched by itself then holds.

**Lists side by side**
- Each list has its own place, and lists run at the same time. Where two need the same Bus router or the
  same Media, **the one started last takes over**. The other stops and keeps its place, and doesn't
  come back by itself.
- Launching another list doesn't move the master's place: its next Go carries on from where it was.
- **Only a press takes a router from another list.** A cue reached by itself ("next cue") that needs a
  router another list is playing on waits on its last frame for Go. This is 0020's rule that a list
  never takes Program back from the operator, held between lists.
- A Bus router's button launches the cue on that input: of the list already running on that router,
  else of the other lists in their order, else of the master. One that is running already is left alone,
  but for a Take to its own input with the router's Restart Same on, which starts it again.

**Saved form and addresses**
- `cue_lists` stays a list of lists, the master first. A cue has `media` or `list` (a list's id), and a
  Media's may name its `router`. A flat patch is then a patch with only a master, and opens as it was;
  the `cues` field of the test builds of 2026-12-31 is still read too.
- Lists and cues are addressed by ids that renaming and moving don't change. `/go`, `/back`, `/reset`
  and `/goto` mean the master, and `/start` takes any cue's id. Each list has addresses of its own, and
  feedback.

## Consequences

- The host keeps a place for every list instead of one for the patch, and has to know which list holds
  which router and Media.
- Lining up the next clip (off air, at its first frame) must leave alone a Media another list is playing.
- The master's Go can't skip the rest of a nested list: that is done by starting the master's next cue.
- Removing a list takes the cues that play it, as removing a Media does, in one step of Undo.
- The Cues pane shows a nested list as one row of the list that plays it, and its cues in a section of
  their own. Controllers get a panel for each list, and Launch, Go and Back, on no page until added.

## Considered

- **Go starts a nested list, and the next Go moves past it**, as some cue programs do: a list of several
  cues would then need a hand on its own Go in the middle of the show. A choice on each cue would do
  both, but the same button would do different things from one cue to the next.
- **Go drives the list launched last**: one button, but what it does depends on what was touched last.
- **One list at a time**: what 0020's first version does. Launching a logo would stop the show's order.
- **A cue cuts every router on the way to the Output**, so that what starts is always seen: it would take
  over a mix the operator is holding, and real patches go through Matrix routers and layers, where
  there is no one way to do it.
- **A launch moves the master's place** to the cue that plays the same list: an insert would then lose
  the show's place, and a list played twice has two.
