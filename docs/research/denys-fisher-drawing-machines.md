# Denys Fisher's drawing machines, and what exists in software

Research, 2026-12-27/28, for after the shows. Nothing was built and nothing in the app changed.
The pictures and checks are CPU-only Python from throwaway scripts that are not kept; nothing was
tried in GLSL or on a GPU. The film and web pages were read in a browser; no video or frame is in
the repo.

The question: *did anyone implement Denys Fisher's designs in software*, above all the machine in a
short 1977 BBC film, with "an outer ring with a spiral groove like a record" and a plastic insert
inside that "could cam gear on the inside".

## What is weak

- **"Spiro 2000" is my match.** The film never names the machine. The match rests on a patent's
  drawings, a box photo and one viewer's comment, and the film shows a prototype.
- **The spiral rests on one seam.** The footage cannot be followed turn by turn. The evidence is
  one step in the innermost groove, about one groove wide, seen in two frames. In motion the
  milling shots also read as a spiral.
- **My pictures of it are fitted, not proof.** The groove outline is measured from one angled
  frame, and the pen's position and arm length are solved so that the drawing matches. The number
  of petals and the creases between them were not fitted: they follow from the outline.
- **Nothing found about what came of the computer** the film ends on.
- **The search for software has holes.** Shadertoy could not be searched (a bot check), YouTube's
  search did not load, and I did not search app stores.
- **The shader methods below are tested in Python only,** in double precision, not on a GPU.

## Short answer

- **The machine is Spiro 2000** (Denys Fisher Toys, about 1976), patented as
  [US 4,117,598](https://patents.google.com/patent/US4117598A). The film is BBC *Tomorrow's World*,
  12 May 1977.
- **I found no software that simulates it**, or Cyclex, his later machine.
- **Spirograph is done many times over.** The closest to the real mechanism are
  [Cogwheel](https://github.com/stoatworks-labs/cogwheel) (MIT) and
  [Inspirograph](https://nathanfriend.com/inspirograph/) (non-commercial license).

## The machine in the film

The [BBC Archive upload](https://www.youtube.com/watch?v=vBvUahtCwqY) (2 July 2023, 3:54) shows,
by its title and description, the Spirograph inventor at work on a new creation in rural Scotland.
Times are in that upload; the narration is from YouTube's automatic captions, so its wording is
approximate.

| Time | On screen |
| --- | --- |
| 0:04 to 1:41 | his story: the banknote, Spirograph, then years of prototypes that fell short, until he saw that banknote patterns come from far more elaborate machines than gears |
| 1:42 to 1:59 | a record player: the idea of storing a pattern in a groove |
| 2:02 to 2:14 | a red square plate turned under a milling cutter; the mill's digital readout |
| 2:17 to 2:21 | the milled plate: a band of grooves outlined like a square with bulging sides and four sharp corners, round a circle |
| 2:22 to 2:37 | the finished disc: red, round, teeth round its outer edge, a clear ring in the middle. He takes a clear arm round it with a green stylus set in a notch of the arm's wing |
| 2:40 to 2:58 | the drawing: a blank four-petaled middle, lines rounder towards the rim, creases between the petals; a blue pen, then a red one |
| 3:01 to 3:33 | a computer, then a pen plotter |

**Why Spiro 2000:**

- A viewer's comment under the video says Fisher was working on what became Spiro 2000.
- The patent's drawings show the same parts: a toothed, grooved disc and a clear arm with a row of
  pen holders, on a ring with a round groove.
- A [box on an ended eBay listing](https://www.ebay.co.uk/itm/236690071320) reads "Spiro 2000",
  "from the makers of Spirograph", and shows the ring, the arm and the four-petal sample.
- A [seller's description](https://www.worthpoint.com/worthopedia/spiro-2000-spirograph-denys-fisher-249961972)
  dates it 1976 and lists a base plate, memory discs, a pen guide and a pointer, for one to three
  pens.
- The V&A holds Denys Fisher engineering drawings for it, dated 1976
  ([tray](https://collections.vam.ac.uk/item/O34188/spirograph-2000-vac-form-tray-design-drawing-denys-fisher-group),
  [cavity detail](https://collections.vam.ac.uk/item/O33941/)).

**The description against the parts:**

| As described | In the patent's main drawing | In the film's prototype |
| --- | --- | --- |
| an outer ring with a spiral groove like a record | the guide plate (sold as a "memory disc"), with "endless" grooves | a red disc with, as I read it, one spiral groove |
| a plastic insert inside it | an inner ring with a round groove | a clear ring in the disc's middle; I take the arm's peg to run in it |
| "cam gear on the inside" | two bosses on the ring lock into teeth on the plate's inner edge; the ring's groove is the cam | the teeth are on the disc's outer edge; I saw none inside |

The patent also describes the outside-toothed form: the plate sits in a frame, with the peg's groove
in the plate itself.

**How it moves.** A hand-held stylus goes through the arm into a disc groove and is followed round.
A peg under the arm can only run round the ring's circle and the stylus only along the groove, so
the two together fix where the whole arm is. Every pen in the arm then draws its own distorted copy
of the groove. No gear turns anything: the teeth hold the plate, or step it round between passes.

### Spiral or closed rings

- **Spiral, for the prototype.** The grooves' inner edge is a circle with one step in it (upper left
  at 2:19). Corrected for the camera angle, the step is about 2.6% of the circle's radius, and so is
  the gap between grooves. Separate rings would leave a smooth circle. There are about 18 turns.
- **The patent says closed grooves** and its text never says spiral, so the sold toy may differ from
  the prototype.
- A slip where one ring failed to meet itself would look much the same.

## The computer, and "suggest them to him"

- **3:01 to 3:12:** a desktop computer with a one-line red display, a tape slot to its left and a
  paper printer to its right. It matches a photo of the
  [Hewlett-Packard 9825A](https://oldcalculatormuseum.com/hp9825a.html) (my comparison). Its messages
  greet him by name, give its own as Triggy, and call it obedient and glad to help.
- **3:13 to 3:33:** a flatbed plotter draws a creased, four-petaled nest in blue, like the disc's
  drawing, over nested diamonds in red. The last, wider shot has a band of curved squares round it,
  shaped like the milled grooves. It seems to plot both a pattern and its grooves (my reading).
- **At about 3:16** the narrator says Fisher could make a disc for almost any shape he designs, is
  running short of shapes, and "hopes that his computer will suggest them to him". **The shapes are
  the drawn patterns**, not outlines of the ring or of a gear. The captions mis-hear "shapes" as
  "ships".
- **What came of it: nothing found.** The patent mentions no computer, nor does
  [an interview with his son](https://www.mojo-nation.com/spirograph-at-60-meet-duncan-fisher-son-of-denys-fisher-the-inventor-of-spirograph-cyclex-and-stickle-bricks/).
  [*The Times*' obituary](http://cuttingsarchive.org/images/a/ae/2002-10-26_Times.jpg)
  ([also here](https://spirographicart.com/2026/01/19/denys-fisher-spirograph-inventor-obituary/))
  has only a 1967 count of Spirograph patterns on an IBM.

## My pictures against the film

![How the film's machine moves, what it draws with a spiral groove and with closed rings, other pens and plate steps, and the same drawn per pixel](denys-fisher-spiro2000.png)

- **Alike:** four even petals round a blank middle; lines rounder towards a circle at the rim;
  creases running out between the petals, which come from the grooves' corners.
- **Unlike:** my petals reach about 0.30 of the clear ring's inner radius and the film's about 0.36;
  by eye my creases curve more; the film's lines are drawn by hand, with a second pen over the
  first, which I did not reproduce; and I could not count the film's lines exactly.

## What else Fisher designed

Named as inventor on the patent, so his design:

| Design | Patent (priority) | What it is | Software found |
| --- | --- | --- | --- |
| Spirograph | [US 3,230,624](https://patents.google.com/patent/US3230624) (1963) | toothed rings and wheels; on sale 1965 | many, below |
| Rings in a window | [US 3,465,445](https://patents.google.com/patent/US3465445) (1967) | rings pushed round a frame by the pen; no teeth, so (my reading) no fixed curve | none; product name unknown, so not really searched |
| Flanged gears | [GB 1,195,334](https://patents.google.com/patent/GB1195334A) (1968) | a ring and disc that either roll or mesh, by which side is up | none; not really searched |
| Spiro 2000 | [US 4,117,598](https://patents.google.com/patent/US4117598A) (1974) | the film's machine | none |
| Cyclex | [US 4,391,045](https://patents.google.com/patent/US4391045) (1980) | trace a shaped hole and the stencil steps itself on by one place each time round | none; still sold as [Spirograph Cyclex](https://www.playmonster.com/product/spirograph-cyclex-design-set/) |

Also his, but not drawing machines: a [resist pen with an ink wash](https://patents.google.com/patent/US3600827)
(with E. M. Goacher), a [design patent for a drawing toy](https://patents.google.com/patent/USD214509S)
(looks only), a [sliding mosaic puzzle](https://patents.google.com/patent/US4550040A), and Stickle
Bricks ([Wikipedia](https://en.wikipedia.org/wiki/Denys_Fisher)).

**Sold under the name, designer not established:** Spirotot, Magnetic Spirograph and Spiroman.
Wikipedia says [Kenner introduced them](https://en.wikipedia.org/wiki/Spirograph); a
[collectors' page](https://www.retrowow.co.uk/retro_collectibles/60s/spirograph.php) says Spirotot
came from Fisher's own company and that he may have designed the gadget. Super Spirograph (1971)
came after he sold the company in 1970, when he stayed on as a consultant. Sources disagree on the
buyer:
[General Mills](https://www.retrowow.co.uk/retro_collectibles/60s/spirograph.php) (which owned
Palitoy), or [Palitoy](https://toytales.ca/duncan-fisher/), as his son puts it.

His inspiration was the rose engine, which cuts banknote printing plates
([his son's site](https://denysfisher.com/denys/)).

## What exists in software

**Spiro 2000 and Cyclex: nothing found.** Searched GitHub repositories and code, and the web, for
both names with "simulator", "app" and the like.

**Spirograph.** "Run" means I loaded it in a browser; the rest are listed from their own pages or
search results and were not tried.

| What | By | Mechanism or curve | License | Run |
| --- | --- | --- | --- | --- |
| [Cogwheel](https://github.com/stoatworks-labs/cogwheel): two FFGL plugins and an OpenFX build | Stoatworks Labs, says it is AI-assisted | mechanism: whole teeth, mesh slip, pen ink | MIT | [browser demo](https://cogwheel-demo.stoatworks-labs.com/) only |
| [Inspirograph](https://nathanfriend.com/inspirograph/) ([source](https://github.com/nfriend/inspiral-web)) | Nathan Friend | mechanism: you drag the wheel | CC BY-NC 4.0 | yes |
| [Inspiral app](https://inspiral.nathanfriend.com/) ([source](https://gitlab.com/nfriend/inspiral)) | Nathan Friend | mechanism | proprietary, source readable | no |
| [Spirograph Simulator](https://www.geogebra.org/m/ukXWe56e) | Michael Ortiz, GeoGebra | curve, from the kit's tooth counts | not stated | yes |
| [spirography.com](https://spirography.com/), [banana-soft](https://banana-soft.com/en/spirograph), [atrinh](https://atrinh.com/spiro/) | various | not checked | not stated | no |
| [Spiro2SVG](https://github.com/alvinpenner/Spiro2SVG), [inkscapeSpirograph](https://github.com/fsmMLK/inkscapeSpirograph) (plotter output), [sokolov-teach](https://github.com/sokolov-teach/spirograph) | various | not checked | GPL-3.0 | no |
| [SpirographN](https://github.com/seedcode/SpirographN), [circles](https://github.com/anvaka/circles) | seedcode, anvaka | not checked | MIT | no |
| [spiro](https://github.com/wjschne/spiro) (R) | wjschne | curve | CC0 | no |
| [spirogator](https://github.com/nataliefreed/spirogator): laser-cuttable gears | Natalie Freed | simulates gears, its page says | none | no |

**Shaders** other than Cogwheel's own. None of those I read simulates gears.
[DM-Spirograph](https://github.com/riskcapital/ghost-arcade/blob/main/public/ISF/DM-Spirograph.fs)
(ISF, AGPL-3.0) measures up to 2,000 points of the curve at every pixel.
[Moire Spirograph](https://github.com/ossia/score-user-library/blob/master/Presets/GLSL_shaders/gitizenme/MoireSpirograph.fs)
(ISF, header says CC BY-NC-SA 3.0) draws a rose-like loop, not a gear curve. Shadertoy's
[Spirograph Distance](https://www.shadertoy.com/view/XstXz7) by Flyguy builds the line up in a buffer
over frames (read from a copy; Shadertoy's default license is CC BY-NC-SA 3.0).

**Related families, not Fisher's:** [CDMS](https://github.com/jbum/CDMS), a simulation of Joe
Freedman's Cycloid Drawing Machine (MIT); banknote-style guilloché tools such as
[guilloche](https://github.com/binarymax/guilloche) and
[rose-engine](https://github.com/BirdTho/rose-engine) (neither states a license).

Two leads from the earlier quick search did not hold: the `mat.geogebra.org` address gives 404 (the
one above works), and `github.com/pjkarlik/Spirograph` does not exist now.

## The math

### Spirograph

![Six curves from their formula, then three worked out per pixel](denys-fisher-spirograph.png)

Ring of `R` teeth, wheel of `r` teeth rolling inside, pen `d` from the wheel's center (`d < r` on
the toy), `t` the angle of the wheel's center:

```
x = (R - r) cos t + d cos((R - r) t / r)
y = (R - r) sin t - d sin((R - r) t / r)
```

- With `g = gcd(R, r)`, it **closes after `r / g` turns** and has `R / g` lobes.
- **Outside** the circle: `x = (R + r) cos t - d cos((R + r) t / r)`, and the same for `y` with sines.
- It never closes only if `R / r` is irrational, which whole teeth rule out. A real toy that slips,
  or smooth rings, drifts instead.
- The kit's rings have 96 and 105 inside teeth, and wheels of 24, 30, 32, 36, 40, 42, 45, 48, 50,
  52, 56, 60, 63, 64, 72, 75, 80 and 84
  ([as listed here](https://www.geogebra.org/m/ukXWe56e); I did not check a box).
- **Non-circular pieces** (racks, Super Spirograph shapes): walk the track by length `s`. The wheel's
  center sits `r` in from the track along its normal, and the wheel's angle is the track's direction
  minus `s / r`. It closes after `r / gcd(P, r)` laps, `P` the teeth round the track. The wheel must
  be tighter than the track's tightest bend, and lengths along an ellipse need a numeric table.
  Standard rolling geometry; not tested here.

**Distance to the curve without searching it.** How far a point of the curve is from the center
depends only on the wheel's phase `tau = R t / r`:

```
|p|^2 = (R - r)^2 + d^2 + 2 (R - r) d cos(tau)
```

So a pixel's radius gives `tau` (two values, `+` and `-`), its angle then picks the nearest of the
curve's lines of each kind by rounding one number, and two Newton steps finish. The cost does not
grow with the turns. Against brute force on five gear pairs of 1 to 31 turns, no test point near
the line was more than half a pixel out with two steps (figure radius 500 px), except with the pen
at 0.95 of the wheel, which needed three. Only the inside case was tested; the outside one has the
same form.

### The grooved disc

The peg's circle has radius `R`. On the arm, the peg-to-stylus distance is `L`, and the pen is a
fixed complex multiple `c` of the peg-to-stylus arm. The stylus is at `b = rho e^(i theta)`, `rho`
being the groove's radius at that angle.

```
gamma = acos((R^2 + rho^2 - L^2) / (2 R rho))    angle at the center between peg and stylus
a     = R e^(i (theta + gamma))                  the peg
p     = (1 - c) a + c b                          the pen
```

- The stylus must stay in reach: `|R - L| <= rho <= R + L`.
- A **closed groove** closes after one turn. Turning the plate turns the drawing by the same angle,
  because the only other guide is a circle.
- A **spiral of `N` turns** drifts from a circle to a shape: `s = theta / (2 pi N)`,
  `rho = rho_in + s (shape(theta) - rho_in)`. It never closes: one open line with a seam at its ends.
- **Lines never cross** if the pen's distance from the center only shrinks, or only grows, as `rho`
  grows, since that distance depends on `rho` alone.
- **It runs backwards exactly, with no search.** A pixel's radius gives the angle at the peg by the
  cosine rule, that gives `rho`, then `theta`, and so which groove (`s`) passes through the pixel.
  The lines are where `(count - 1) s` (closed rings) or `N s - theta / 2 pi` (spiral) is a whole
  number: it is a **Phase**, the same thing the app's Pattern makes. A pen that folds (its distance
  goes down and back up) needs both solutions.

**The outline**, for `n` corners (the film's has 4), over the innermost circle: `k` the distance to
a corner, `m` to the middle of a side, `k cos(pi/n) < m < k`, each side an arc:

```
d = (k^2 - m^2) / (2 (m - k cos(pi/n)))
f = theta folded into -pi/n .. pi/n
shape(theta) = rho_in (-d cos f + sqrt((m + d)^2 - (d sin f)^2))
```

**The pictures use**, with `R = 1`: `rho_in = 1.17`, `L = 1.14`, `c = -0.44 - 0.76i` (fitted),
`m = 1.445`, `k = 1.56` (measured), 18 turns; the two other pen holes are 0.7 and 0.45 of `c`
(chosen). For that pen the per-pixel formula gives back the
groove to 3e-8 of the band on closed rings, and a whole number to 5e-7 of a turn on the spiral.

Cyclex's curve was not worked out: the stencil moves while you trace it.

## Would any of it make a module?

Close to it already: **Pattern** (shape families with a Phase output, spirals among them),
**Interference** (takes two phases), **Edges** (draws lines from a phase), **Feedback**'s copies
(stamps a shape round in steps, which covers most of the Cyclex look with no new module) and FFGL
plugins. The repo and the shader survey have no gear-curve or guilloché module.

In the order I would try them:

### 1. Fishered: the film's machine

The name was chosen on 2026-12-28.

- **Turns:** corners, roundness and depth of the groove; number of turns; spiral or rings; the pen's
  reach and angle (the two numbers of `c`, which change the whole look); plate angle; one to three
  pens.
- **Beat:** swells, not jumps: a Modulator swells the pen's reach and angle over a beat or a bar;
  the plate and the pens turn smoothly; lines march by adding to the phase, so it loops exactly.
- **Drawing:** the formula above, a few inverse trig calls per pen per pixel, no buffer. With a Phase
  output, two of them into Interference should give the moiré of two mechanical drawings (not
  tried).
- **Weak:** every look has the groove's symmetry, so it may be narrower than it sounds; only grooves
  with one radius per angle; a folding pen costs twice; lines bunch at the petal tips and will alias
  unless faded out there; seen moving only in a throwaway browser mock-up (below), never in the app.

### 2. Trochoid: the gears

- **Turns:** ring teeth, wheel teeth, pen hole, inside or outside, line width, how much is drawn,
  turned copies.
- **Beat:** it draws itself over a bar (the formula knows when each point is drawn); a Modulator on
  the hole morphs it smoothly; one wheel fades into the next over a bar.
- **Drawing:** the distance method above, the same cost at 1 turn or 31. Partly drawn, it has to try
  the neighboring lines too (three times the work), or the line breaks where lines bunch (seen in my
  picture; the partly drawn case was not tested against brute force).
- **Weak:** everyone knows the look; whole teeth cannot morph, only jump. **Try Cogwheel first:** the
  app loads FFGL plugins, so this may cost nothing. Not tried.

### 3. Shape sheet: the app suggests, you pick

Fisher's hope, as a part of either of the above.

- **What it offers:** random settings, kept only if they pass rules a computer can check. Grooved
  disc: the stylus can reach, the lines never cross, the pen stays inside the ring, the figure is
  big enough, lines do not clog into solid patches. Gears: it closes in few turns (`r / g`) with a
  countable number of lobes (`R / g`); a non-circular ring has no bend tighter than the wheel, so
  no sharp corners, and a whole number of teeth round it.
- **Telling them apart:** each picture's ink is measured round the circle in a way that ignores
  which way up it is, and each next pick is the one least like those already picked.
- **Turns:** a sheet of small pictures; pick one; "more like this" nudges its numbers.
- **Beat:** morph between two picks over a bar (a grooved disc's numbers can glide; tooth counts
  cannot, so gears would fade).
- **Drawing:** the formulas of 1 and 2.
- **Weak:** a computer can list and filter but cannot tell which are beautiful, and "least alike"
  favors oddities: my first sheet was mostly solid blobs until I added the clogging rule. Module
  controls are sliders, choices, toggles, triggers, text and color; none shows pictures, so the
  sheet is new work in the controllers, or the module draws it on a preview that is not on air.

![Sixteen grooved-disc shapes picked by rule](denys-fisher-shape-sheet.png)

These 16 are from 900 that passed, out of 53,165 random settings. Grooved discs only: the gear rules
were not run, and "more like this" and morphing were not tried.

**Names.** Avoid "Spirograph" and "Spiro": the name is
[Hasbro's trademark](https://en.wikipedia.org/wiki/Spirograph), and PlayMonster sells the toy
[under license](https://toybook.com/playmonster-hasbro-extend-licensing-partnership-spirograph/). I
did not check the registers, or whether "Fishered" or "Trochoid" are taken. All the patents
above are old enough to have expired, going by their dates and Google Patents' status.

## Which shapes are liked

Hot-or-not rounds on grooved-disc patterns, judged by the person the module would be for
(2026-12-28). The page, scripts and settings are throwaway and are not in the repo.

**Round 1, 48 still pictures:** 25 hot. The comment was: less dense, and patterns that lend
themselves to motion.

- **No rule came out of the numbers.** Of 13 measures of the pictures and settings, the one that
  best split hot from not did so about as well as it would with the answers shuffled 14% of the time.
- By kind: copies turned in steps (the plate) did well, 5 of 6; two different discs laid over each
  other for moiré did badly, 1 of 5. Both counts are tiny.
- By eye (mine, not measured): pinwheels and rings of scallops were liked, and many of the rejects
  were nearly plain rings.

**Round 2, 42 moving pictures:** sparser, 21 shapes (9 of round 1's hot ones, 7 crossed from them,
5 new) with two motions each out of seven: spin, march outward, step on the beat, counter-rotating
pens, twist, pen morph, and drawn as you watch. 16 hot. The comment was: good spacing, and the
interference patterns are neat.

| Motion | Hot |
| --- | --- |
| pen morph (the pen's reach and angle swing) | 5 of 6 |
| two pens turning against each other | 4 of 6 |
| march outward, spin, drawn as you watch | 2 of 6 each |
| twist | 1 of 6 |
| step on the beat (a jump each beat, then still) | 0 of 6 |

- Differences this large between motions would turn up by luck about 6% of the time: a lead, not a
  result.
- The motion seemed to matter more than the shape: a shape's two motions agreed no more often than
  luck would have them.
- The two winners are the ones where lines cross and re-cross, which fits the comment (grouping them
  is my reading after the fact). Two different discs did badly in round 1 as still pictures, so the
  liked interference is one shape against itself, moving.

**What it suggests for Fishered:** sparse, evenly spaced lines (round 2 used 5 to 12 a pen); the pen
morph as a main control, for a Modulator; two pens turning against each other; and on the beat,
swells rather than jumps. Said after round 2: the beat jump was small and abrupt, and their taste is
swells and movement, not strobes. So the 0 of 6 is about that jump, not about following the beat.
Round 3, below, showed swells and tested these. Still not tried: morph and counter-turning
together, and a projector.

**Round 3, predictions written before it was shown.** 42 moving pictures, all pulsing with a beat
or not at all, with no jumps:

- 30: five shapes liked in round 2, each under six swells (shape, ripple outward, speed, size, glow,
  none).
- 6 new shapes that keep the rules, to see whether the rules carry to shapes not seen before.
- 6 that each break one rule: 2 dense, 2 pairs of different discs, 2 nearly plain rings.

Predicted hot, 26: items 1, 2, 3, 4, 6, 7, 9, 10, 11, 12, 14, 15, 18, 21, 22, 24, 25, 26, 28, 29,
31, 35, 36, 38, 39 and 40. That is the 6 new ones and, of the liked shapes, the shape, ripple, speed
and no-swell versions. Predicted not: the size and glow versions and the 6 rule-breakers. The
rule-breakers test the rules; which swell wins is a guess from "swells and movement", with no votes
behind it.

**Round 3 results:** 29 hot. The comment was: faster is less appealing, and 2 colours are better
than 3.

- **The predictions failed.** 23 of 42 were right, and shuffled answers do at least that well 62% of
  the time. Calling everything hot would have scored 29.
- **The rules did not hold up.** Rule-breakers were liked too: dense 2 of 2, pairs of discs 1 of 2,
  nearly plain 1 of 2. The new shapes got 3 of 6.
- **No swell won.** Of 5 each, shape swell and size got 3; ripple, speed, glow and no swell got 4.
- **The shape decided.** Four of the liked shapes got 22 of 24 whatever the swell; the fifth got 0
  of 6. It was the only one in three colours, so these votes cannot separate the colours from the
  shape (and rounds 1 and 2, with few three-colour pictures, showed no preference). The comment is
  the evidence for two colours.
- So round 2's reading that motion matters more than shape is in doubt. Round 2 compared quite
  different motions; this round laid gentle changes over the two liked ones.
- Weak spots: half the votes came within 2 seconds, under four beats; 69% hot (52% and 38%
  before) leaves little to tell apart; every vote was at 120 beats a minute.

**Round 4, pairs, predictions written before it was shown.** 45 pairs of moving patterns, the better
one picked: 15 between kinds of swell, 6 between swell lengths (1, 2 and 4 beats), 6 between movement
speeds, 6 between numbers of colours and 12 between shapes. In the first four the two sides differ in
one thing only. Predicted: the slower movement wins, the longer swell wins, and two colours beat
both one and three. No prediction for which kind of swell or which shape. With 6 to a question, only
a near clean sweep will mean anything.

**Round 4 results:** 10 of the 45 got "can't choose", none of them between shapes.

- **Shapes could be told apart.** All 12 shape pairs got a pick: two shapes won all three of theirs
  and two lost all three.
- **Faster won.** Round 3's speed beat half and quarter speed in all 4 pairs that got a pick
  (p = 0.12). I had predicted the reverse, from "faster is less appealing", so that comment did not
  mean slower than this. Nothing faster was shown.
- **Swell length: no answer.** 4 of 6 could not choose.
- **Swell kind: no clear answer.** Of 5 pairs each, ties counting half: size 4, none 3.5, glow 3,
  ripple 2, shape swell 1.5, turn swell 1. Size never lost. My reading after the fact: the two that
  bend or turn the drawing came last.
- **Colours: no support for two over three.** Three beat two in 2 of 3 pairs; one against two went
  1, 1 and a tie. Round 3's 0 of 6 may have been that shape.
- **Predictions:** right in 0 of 4 decided pairs on speed, 1 of 2 on length, 1 of 2 on one or two
  colours and 1 of 3 on two or three.

The two shapes that won all their pairs:

| | A | B |
| --- | --- | --- |
| movement | two pens turning against each other | pen morph |
| corners | 4 | 4 |
| bulge | 0.563 | 0.794 |
| corner depth | 1.541 | 1.743 |
| inner radius | 1.247 | 1.291 |
| arm | 1.440 | 1.378 |
| pen | -0.084 - 0.920i | -0.249 - 0.656i |

Shape A was also hot with both its motions in round 2 and with all six swells in round 3, so it is
the best supported of any.

**For Fishered, now** (replacing the advice above on speed and colour): the shape controls matter
most, with A and B as starting presets. Move at round 3's speed (a counter-turning pen goes once
round in 32 beats, the pen morph cycles in 8) with a control either side of it. Colour is the
performer's, two by default. The swell is a choice, size first. Line count stays a control with a
sparse default.
