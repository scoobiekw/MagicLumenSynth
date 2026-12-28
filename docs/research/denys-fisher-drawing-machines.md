# Denys Fisher's drawing machines, and what exists in software

Research, 2026-12-27/28, for after the shows. Nothing was built and nothing in the app changed.
The pictures and checks are CPU-only Python from a throwaway script that is not kept; nothing was
tried in GLSL or on a GPU. Web pages were read on those two days.

The question: *did anyone implement Denys Fisher's designs in software*, above all the machine in a
short 1977 BBC film, with "an outer ring with a spiral groove like a record" and a plastic insert
inside that "could cam gear on the inside".

## What is weak

- **The identification is mine.** It rests on film frames at 640x480, a patent's drawings and a box
  photo that match them. The only thing I found naming the machine in this film is one viewer's
  comment under the video.
- **The pictures of it are not proof.** The cursor's proportions are estimated from a patent drawing
  that is not to scale, and I chose the groove shape and the pen position that look like the film.
- **One spiral groove or closed rings: not known.** The patent describes closed ("endless") grooves
  and panels of close-set grooves, and its text never says spiral or record.
- **The search for software has holes.** Shadertoy could not be searched (a bot check), YouTube's
  search did not load, and I did not search app stores.
- **The shader methods below are tested in Python only,** in double precision, not on a GPU.

## Short answer

- **The machine is Spiro 2000** (Denys Fisher Toys, about 1976), patented as
  [US 4,117,598](https://patents.google.com/patent/US4117598A). The film is BBC *Tomorrow's World*,
  12 May 1977, on the
  [BBC Archive channel](https://www.youtube.com/watch?v=vBvUahtCwqY).
- **I found no software that simulates it**, or Cyclex, his later machine.
- **Spirograph is done many times over.** The closest to the real mechanism are
  [Cogwheel](https://github.com/stoatworks-labs/cogwheel) (MIT) and
  [Inspirograph](https://nathanfriend.com/inspirograph/) (non-commercial license).

## The machine in the film

**What the film shows** (my frames, and YouTube's automatic captions, so wording is approximate):
Fisher says Spirograph began with the patterns on a banknote; that real banknote patterns come from
far more elaborate machines than gears; and that one night, listening to opera, he saw how much a
record's grooves can hold. He bought a milling machine to cut pattern grooves. We see it cutting a
ring of record-like grooves, then a clear plastic arm held over a red grooved disc by a stylus,
while pens in the middle draw dozens of nested closed lines round a blank four-petaled center.

**Why Spiro 2000:**

- A viewer's comment under the video says Fisher was working on what became Spiro 2000.
- The patent's drawings show the same parts: a toothed, grooved disc, an inner ring, and a clear
  arm with a row of pen holders.
- A [box on an ended eBay listing](https://www.ebay.co.uk/itm/236690071320) reads "Spiro 2000",
  "from the makers of Spirograph", and shows the ring, the arm and the four-petal sample.
- A [seller's description](https://www.worthpoint.com/worthopedia/spiro-2000-spirograph-denys-fisher-249961972)
  dates it 1976 and lists a base plate, memory discs, a pen guide and a pointer, for one to three
  pens.
- The V&A holds Denys Fisher engineering drawings for it, dated 1976
  ([tray](https://collections.vam.ac.uk/item/O34188/spirograph-2000-vac-form-tray-design-drawing-denys-fisher-group),
  [cavity detail](https://collections.vam.ac.uk/item/O33941/)).

**The description against the patent's parts:**

| As described | The part | What it does |
| --- | --- | --- |
| an outer ring with grooves like a record | the guide plate (sold as a "memory disc") | holds the pattern grooves; does not move while drawing |
| a plastic insert inside it | the inner ring | has a round groove on top |
| "cam gear on the inside" | two bosses on that ring lock into teeth on the plate's inside edge | turns the plate in steps between passes; drives nothing |
| the thing that moves | the cursor (a clear arm) | a peg underneath runs in the ring's round groove |

**How it moves.** You push a hand-held stylus through a hole in the cursor into a plate groove and
follow it round. The peg can only run round the ring's circle and the stylus only along the groove,
so the two together fix where the whole arm is. Every pen in the arm then draws its own distorted
copy of the groove. A button on the arm tilts the pens off the paper. No gear turns anything.

One difference: the patent's main drawing puts the teeth on the plate's inside edge, and the disc in
the film seems toothed on the outside. The patent allows that for a framed version.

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

### Spiro 2000

![The mechanism, and what its pens draw](denys-fisher-spiro2000.png)

**Compare with the film:** the second panel. Near-circular lines outside, turning into four petals
round a blank middle.

The ring's round groove has radius `R`. On the arm, the peg-to-stylus distance is `L`, and the pen
is a fixed complex multiple `c` of the peg-to-stylus arm. The stylus is at `b = rho(theta) e^(i theta)`,
`rho` being the groove's shape.

```
gamma = acos((R^2 + rho^2 - L^2) / (2 R rho))    angle at the center between peg and stylus
a     = R e^(i (theta + gamma))                  the peg
p     = (1 - c) a + c b                          the pen
```

- The stylus must stay in reach: `|R - L| <= rho <= R + L`.
- A **closed groove** closes after one turn. Turning the plate by some angle turns the drawing by
  the same angle, because the only other guide is a circle.
- A **spiral groove** (`rho` drifting from a circle to a shape over `N` turns, `s = theta / 2 pi N`,
  `rho = rho_in + s (shape(theta) - rho_in)`) never closes: one open line that changes shape as it
  goes. This is the "drifting radius" reading of the description.
- **It runs backwards exactly, with no search.** A pixel's radius gives the angle at the peg by the
  cosine rule, that gives `rho`, then `theta`, and so which groove (`s`) passes through the pixel.
  `N s` (or `N s - theta / 2 pi` for the spiral) is a whole number on the lines: it is a **Phase**,
  the same thing the app's Pattern makes. Checked for all three pens and for the spiral; the
  picture's bottom right panel is drawn that way.
- A pen whose distance from the center goes down and back up (pen B) folds the drawing over itself
  and needs both solutions.

The pictures use `R = 80`, `L = 113`, a stylus hole and three pen holders measured by eye from the
patent's figure 6, a circle of 105 and a rounded square of 130 to 155. All estimates.

Cyclex's curve was not worked out: the stencil moves while you trace it.

## Would any of it make a module?

Close to it already: **Pattern** (shape families with a Phase output, spirals among them),
**Interference** (takes two phases), **Edges** (draws lines from a phase), **Feedback**'s copies
(stamps a shape round in steps, which covers most of the Cyclex look with no new module) and FFGL
plugins. The repo and the shader survey have no gear-curve or guilloché module.

In the order I would try them:

### 1. Groove Plate: the film's machine

- **Turns:** groove sides, depth and roundness; number of lines; rings or spiral; the pen's reach and
  angle (the two numbers of `c`, which change the whole look); plate angle; one to three pens.
- **Beat:** the plate steps a tooth per beat; lines march through the change of shape one line per
  beat (adding to the phase, so it loops exactly); a Modulator swings the pen's angle.
- **Drawing:** the formula above, a few inverse trig calls per pen per pixel, no buffer. With a Phase
  output, two of them into Interference should give the moiré of two mechanical drawings (not
  tried).
- **Weak:** every look has the groove's symmetry, so it may be narrower than it sounds; only grooves
  with one radius per angle; a folding pen costs twice; lines bunch at the petal tips and will alias
  unless faded out there; nobody has seen it move.

### 2. Trochoid: the gears

- **Turns:** ring teeth, wheel teeth, pen hole, inside or outside, line width, how much is drawn,
  turned copies.
- **Beat:** it draws itself over a bar (the formula knows when each point is drawn); a Modulator on
  the hole morphs it smoothly; a new wheel on the downbeat.
- **Drawing:** the distance method above, the same cost at 1 turn or 31. Partly drawn, it has to try
  the neighboring lines too (three times the work), or the line breaks where lines bunch (seen in my
  picture; the partly drawn case was not tested against brute force).
- **Weak:** everyone knows the look; whole teeth cannot morph, only jump. **Try Cogwheel first:** the
  app loads FFGL plugins, so this may cost nothing. Not tried.

### 3. Rosette: banknote rings, what Fisher was after

- **Turns:** waves round the ring, their depth, ring spacing, and how far the wave shifts from one
  ring to the next.
- **Beat:** the shift sweeps one cycle per bar, so the rings' crossings run round and come back.
- **Drawing:** each ring's radius at this angle is a one-line formula; test only the few rings that
  can reach the pixel.
- **Weak:** closest to what Pattern's circles and wavy lines with a warp already do; not tested at
  all; the cost rises with deep, close rings.

**Names.** Avoid "Spirograph" and "Spiro": the name is
[Hasbro's trademark](https://en.wikipedia.org/wiki/Spirograph), and PlayMonster sells the toy
[under license](https://toybook.com/playmonster-hasbro-extend-licensing-partnership-spirograph/). I
did not check the registers, or whether "Groove Plate", "Trochoid" or "Rosette" are taken. All the
patents above are old enough to have expired, going by their dates and Google Patents' status.
