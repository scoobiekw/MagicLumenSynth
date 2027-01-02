//! One instance's parameters: lumensynth/params.py's and modulators.py's arithmetic, step for step.
//!
//! Every expression keeps Python's order of operations, its min and max (the first of two equals), its
//! rounding (half to even) and its float modulo, and calls the same C library for sin, exp, log and pow, so
//! every number is Python's bit for bit (tools/walk_compare.py checks). Where params.py is changed, so is this.

use std::f64::consts::PI;
use std::hint::black_box;

/// A parameter's value. An opaque one (a colour, a text) is a number that is another for another text.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Val {
    Real(f64),
    Pick(usize),
    Flag(bool),
    Count(i64),
    Opaque(u64),
}

impl Val {
    /// As a number to compare with one a manifest gives (a choice: its place in its choices).
    pub fn number(self) -> f64 {
        match self {
            Val::Real(v) => v,
            Val::Pick(n) => n as f64,
            Val::Flag(b) => f64::from(u8::from(b)),
            Val::Count(n) => n as f64,
            Val::Opaque(_) => f64::NAN,
        }
    }

    /// Python's truth of it (a choice's text is never empty).
    pub fn truthy(self) -> bool {
        match self {
            Val::Real(v) => v != 0.0,
            Val::Flag(b) => b,
            Val::Count(n) => n != 0,
            Val::Pick(_) | Val::Opaque(_) => true,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    Real,
    Pick,
    Flag,
    Count,
    Opaque,
}

/// What a host-wide value a parameter follows until it is set (manifest "follows").
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Follows {
    Nothing,
    StageWhite,
    CanvasWidth,
    CanvasHeight,
}

/// One condition of a bend: a choice on one of some, or a parameter that is on.
#[derive(Clone, Debug)]
pub enum Condition {
    OneOf(usize, Vec<usize>),
    On(usize),
}

#[derive(Clone, Debug)]
pub struct BendDef {
    pub rate: usize,
    pub conditions: Vec<Condition>,
    pub seconds: usize,
}

/// A manifest.Parameter, as far as its numbers need it; others of its module are named by their place.
#[derive(Clone, Debug)]
pub struct ParamDef {
    pub kind: Kind,
    pub text: bool,
    pub range: (f64, f64),
    pub log: bool,
    pub whole: bool,
    pub around: bool,
    pub rate: bool,
    pub per_bar: bool,
    pub field: bool,
    pub choices: usize,
    pub follows: Follows,
    pub weighs: Vec<usize>,
    pub weighed_by: Option<usize>,
    pub bend: Option<BendDef>,
}

#[derive(Clone, Copy, Debug)]
pub struct Clock {
    pub beat: f64,
    pub bpm: f64,
    pub beats_per_bar: f64,
    pub restart: bool,
}

/// Python's max(a, b) and min(a, b): the first of two equals, and of a NaN and anything.
fn py_max(a: f64, b: f64) -> f64 {
    if b > a { b } else { a }
}

fn py_min(a: f64, b: f64) -> f64 {
    if b < a { b } else { a }
}

/// Python's a % b.
pub fn py_mod(a: f64, b: f64) -> f64 {
    let m = a % b;
    if m == 0.0 {
        0.0_f64.copysign(b)
    } else if (b < 0.0) != (m < 0.0) {
        m + b
    } else {
        m
    }
}

fn from_norm(p: &ParamDef, v: f64, (lo, hi): (f64, f64)) -> f64 {
    let v = py_min(py_max(v, 0.0), 1.0);
    if p.log { lo * (hi / lo).powf(v) } else { lo + v * (hi - lo) }
}

fn come_round(p: &ParamDef, value: f64, (lo, hi): (f64, f64)) -> f64 {
    if p.around && !(lo <= value && value <= hi) { lo + py_mod(value - lo, hi - lo) } else { value }
}

fn to_norm(p: &ParamDef, value: f64, (lo, hi): (f64, f64)) -> f64 {
    if p.log { (value / lo).ln() / (hi / lo).ln() } else { (value - lo) / (hi - lo) }
}

fn motion(p: &ParamDef, v: f64) -> f64 {
    if p.log { v.ln() } else { v }
}

fn real(p: &ParamDef, m: f64) -> f64 {
    if p.log { m.exp() } else { m }
}

#[derive(Clone, Copy, Debug, Default)]
pub struct Glide {
    pub start: f64,
    pub target: f64,
    pub elapsed: f64,
    pub duration: f64,
}

impl Glide {
    pub fn value(&self) -> f64 {
        if self.elapsed >= self.duration {
            self.target
        } else {
            self.start + (self.target - self.start) * self.elapsed / self.duration
        }
    }

    fn area(&self, e: f64) -> f64 {
        if e <= 0.0 || self.duration <= 0.0 {
            return (if e <= 0.0 { self.start } else { self.target }) * e;
        }
        let d = py_min(e, self.duration);
        self.start * d + (self.target - self.start) * d * d / (2.0 * self.duration) + self.target * (e - d)
    }

    fn advance(&mut self, dt: f64) -> f64 {
        let e0 = self.elapsed;
        let area = self.area(e0 + dt) - self.area(e0);
        self.elapsed = py_max(e0 + dt, 0.0);
        area
    }
}

fn smoothstep(x: f64) -> f64 {
    let x = py_min(1.0, py_max(0.0, x));
    x * x * (3.0 - 2.0 * x)
}

fn unease(s: f64) -> f64 {
    // (black_box: pow as Python calls it, never turned into multiplications)
    s - s.powf(black_box(3.0)) + s.powf(black_box(4.0)) / 2.0
}

#[derive(Clone, Copy, Debug, Default)]
pub struct Bend {
    pub start: f64,
    pub to: f64,
    pub elapsed: f64,
    pub length: f64,
}

impl Bend {
    fn value(&self) -> f64 {
        if self.elapsed >= self.length {
            self.to
        } else {
            self.start + (self.to - self.start) * smoothstep(self.elapsed / self.length)
        }
    }

    fn turn(&mut self, to: f64, seconds: f64) {
        self.start = self.value();
        self.to = to;
        self.elapsed = 0.0;
        self.length = (self.to - self.start).abs() * seconds / 2.0;
    }

    fn settle(&mut self, to: f64) {
        *self = Bend { start: to, to, elapsed: 0.0, length: 0.0 };
    }

    fn advance(&mut self, dt: f64) -> f64 {
        if self.elapsed >= self.length {
            return 0.0;
        }
        let s0 = self.elapsed / self.length;
        self.elapsed += dt;
        let s1 = py_min(1.0, self.elapsed / self.length);
        (self.start - self.to) * self.length * (unease(s1) - unease(s0))
    }
}

const WEIGHT_RATE: f64 = 4.0;

#[derive(Clone, Copy, Debug, Default)]
pub struct Mass {
    pub position: f64,
    pub velocity: f64,
}

impl Mass {
    fn advance(&mut self, target: f64, dt: f64, weight: f64) {
        if weight <= 0.0 {
            *self = Mass { position: target, velocity: 0.0 };
            return;
        }
        if dt <= 0.0 {
            return;
        }
        let w = WEIGHT_RATE / weight;
        let a = self.position - target;
        let b = self.velocity + w * a;
        let fall = (-w * dt).exp();
        self.position = target + (a + b * dt) * fall;
        self.velocity = (self.velocity - w * b * dt) * fall;
    }
}

/// modulators.SHAPES, in its order.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Shape {
    Sine,
    Triangle,
    SawUp,
    SawDown,
    Square,
    RandomStep,
    SmoothRandom,
    Once,
}

pub const SHAPES: [Shape; 8] = [
    Shape::Sine,
    Shape::Triangle,
    Shape::SawUp,
    Shape::SawDown,
    Shape::Square,
    Shape::RandomStep,
    Shape::SmoothRandom,
    Shape::Once,
];

/// modulators.RESTARTS.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Restart {
    Clock,
    Bar,
    Free,
}

fn random(seed: i64, n: i64) -> f64 {
    // (modulo 2^32 throughout, as Python's masks leave it)
    let mut x = (seed as u32).wrapping_mul(0x9E37_79B1).wrapping_add((n as u32).wrapping_mul(0x85EB_CA77));
    x = (x ^ (x >> 16)).wrapping_mul(0x7FEB_352D);
    x = (x ^ (x >> 15)).wrapping_mul(0x846C_A68B);
    x ^= x >> 16;
    f64::from(x) / f64::from(0x7FFF_FFFF_u32) - 1.0
}

fn wave(shape: Shape, cycles: f64, seed: i64) -> f64 {
    if shape == Shape::Once {
        return 2.0 * py_min(py_max(cycles, 0.0), 1.0) - 1.0;
    }
    let n = cycles.floor();
    let f = cycles - n;
    match shape {
        Shape::Sine => (2.0 * PI * f).sin(),
        Shape::Triangle => {
            if f < 0.25 {
                4.0 * f
            } else if f < 0.75 {
                2.0 - 4.0 * f
            } else {
                4.0 * f - 4.0
            }
        }
        Shape::SawUp => 2.0 * f - 1.0,
        Shape::SawDown => 1.0 - 2.0 * f,
        Shape::Square => {
            if f < 0.5 {
                1.0
            } else {
                -1.0
            }
        }
        Shape::RandomStep => random(seed, n as i64),
        Shape::SmoothRandom | Shape::Once => {
            let (a, b) = (random(seed, n as i64), random(seed, n as i64 + 1));
            a + (b - a) * (1.0 - (PI * f).cos()) / 2.0
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Lfo {
    pub shape: Shape,
    pub sync: bool,
    pub restart: Restart,
    pub phase: f64,
    pub hz: f64,
    pub scale: f64,
    /// Its division: (length, whether that is in bars).
    pub division: (f64, bool),
    pub seed: i64,
    pub cycles: f64,
    pub passed: Option<f64>,
    pub starting: bool,
    pub waits: Option<f64>,
    pub beat: Option<f64>,
}

impl Lfo {
    fn restarts(&self, clock: &Clock) -> bool {
        self.restart == Restart::Bar || (self.restart == Restart::Clock && clock.restart && self.sync)
    }

    fn period(&self, clock: &Clock) -> f64 {
        if self.sync {
            let (length, bars) = self.division;
            length * (if bars { clock.beats_per_bar } else { 1.0 }) * self.scale
        } else {
            clock.bpm / 60.0 / self.hz * self.scale
        }
    }

    fn advance(&mut self, dt: f64, clock: &Clock) {
        self.cycles += dt * self.hz / self.scale;
        let beats = self.beat.map_or(0.0, |was| py_max(clock.beat - was, 0.0));
        self.beat = Some(clock.beat);
        if self.starting {
            self.starting = false;
            if self.restarts(clock) {
                let bar = clock.beats_per_bar;
                self.waits = Some((clock.beat / bar - 1e-9).ceil() * bar);
            } else {
                self.passed = Some(0.0);
                return;
            }
        }
        if let Some(waits) = self.waits.filter(|w| clock.beat >= *w) {
            self.passed = Some(if self.sync { (clock.beat - waits) / self.period(clock) } else { 0.0 });
            self.waits = None;
        } else if let Some(passed) = self.passed.filter(|p| *p < 1.0) {
            self.passed = Some(passed + if self.sync { beats / self.period(clock) } else { dt * self.hz / self.scale });
        }
    }

    fn value(&self, clock: &Clock) -> f64 {
        if self.shape == Shape::Once {
            return wave(Shape::Once, self.passed.map_or(-1.0, |p| p + self.phase), self.seed);
        }
        let cycles = if self.restarts(clock) {
            let period = self.period(clock);
            let bars = py_max(1.0, (period / clock.beats_per_bar - 1e-9).ceil());
            py_mod(clock.beat, bars * clock.beats_per_bar) / period
        } else if self.sync {
            clock.beat / self.period(clock)
        } else {
            self.cycles
        };
        wave(self.shape, cycles + self.phase, self.seed)
    }
}

/// A Measurement as a Follower sees it this frame: its value and its range, None if nobody offers it.
pub type Measured = Option<(f64, f64, f64)>;

#[derive(Clone, Copy, Debug)]
pub struct Follower {
    pub gain: f64,
    pub attack: f64,
    pub release: f64,
    pub level: f64,
}

impl Follower {
    fn advance(&mut self, dt: f64, measured: Measured) {
        let target = measured.map_or(0.0, |(value, lo, hi)| py_min(py_max(value * self.gain, lo), hi));
        let tau = if target > self.level { self.attack } else { self.release };
        if tau <= 0.0 || dt <= 0.0 {
            if tau <= 0.0 {
                self.level = target;
            }
            return;
        }
        self.level += (target - self.level) * (1.0 - (-dt / tau).exp());
    }
}

#[derive(Clone, Copy, Debug)]
pub enum Source {
    Lfo(Lfo),
    Follower(Follower),
}

#[derive(Clone, Copy, Debug)]
pub struct Modulator {
    pub param: usize,
    pub depth: f64,
    pub window: (f64, f64),
    pub source: Source,
}

impl Modulator {
    fn value(&self, clock: &Clock) -> f64 {
        match &self.source {
            Source::Lfo(lfo) => lfo.value(clock),
            Source::Follower(follower) => follower.level,
        }
    }

    fn place(&self, v: f64) -> f64 {
        let (lo, hi) = self.window;
        lo + (hi - lo) * py_min(py_max(v, 0.0), 1.0)
    }
}

/// params.Values: every vector but `mods` and `bends` has a place for each parameter, used or not.
#[derive(Clone, Debug)]
pub struct Values {
    pub clock: Clock,
    pub targets: Vec<Val>,
    pub glides: Vec<Glide>,
    pub ranges: Vec<(f64, f64)>,
    pub positions: Vec<f64>,
    pub masses: Vec<Mass>,
    pub per_beat: Vec<bool>,
    pub overrides: Vec<bool>,
    pub depths: Vec<f64>,
    pub mods: Vec<Modulator>,
    /// Each parameter's place in `mods`.
    pub modulated_by: Vec<Option<usize>>,
    pub bends: Vec<(usize, Bend)>,
}

impl Values {
    fn base(&self, defs: &[ParamDef], i: usize) -> Val {
        let p = &defs[i];
        if let Some(weight) = p.weighed_by
            && self.modulated(defs, weight).number() > 0.0
        {
            return Val::Real(real(p, self.masses[i].position));
        }
        if p.kind == Kind::Real { Val::Real(self.glides[i].value()) } else { self.targets[i] }
    }

    /// Values.modulated: a rate's speed, not its position.
    pub fn modulated(&self, defs: &[ParamDef], i: usize) -> Val {
        let (p, base) = (&defs[i], self.base(defs, i));
        let Some(m) = self.modulated_by[i].map(|n| &self.mods[n]) else {
            return base;
        };
        let swing = m.depth * m.value(&self.clock);
        match base {
            Val::Real(v) => {
                let span = self.ranges[i];
                let mut at = to_norm(p, v, span) + swing;
                if span == p.range {
                    at = come_round(p, at, (0.0, 1.0));
                }
                let value = from_norm(p, m.place(at), span);
                Val::Real(if p.whole { value.round_ties_even() } else { value })
            }
            Val::Pick(n) => {
                let last = (p.choices - 1) as f64;
                Val::Pick((m.place(n as f64 / py_max(last, 1.0) + swing) * last).round_ties_even() as usize)
            }
            other => Val::Flag(m.place((if other.truthy() { 1.0 } else { 0.0 }) + swing) >= 0.5),
        }
    }

    fn bend_to(&self, defs: &[ParamDef], bend: &BendDef, last: f64) -> f64 {
        let speed = self.modulated(defs, bend.rate).number();
        if speed > 0.0 {
            -1.0
        } else if speed < 0.0 {
            1.0
        } else {
            last
        }
    }

    fn bending(&self, defs: &[ParamDef], bend: &BendDef) -> bool {
        bend.conditions.iter().all(|c| match c {
            Condition::OneOf(i, places) => {
                matches!(self.modulated(defs, *i), Val::Pick(n) if places.contains(&n))
            }
            Condition::On(i) => self.modulated(defs, *i).truthy(),
        })
    }

    /// Values.advance. `measured` gives the Measurement that the Follower at a place in `mods` follows.
    pub fn advance(
        &mut self,
        defs: &[ParamDef],
        dt: f64,
        beats: f64,
        clock: Clock,
        measured: impl Fn(usize) -> Measured,
    ) {
        // (most instances have neither modulators nor bends, and these then hold nothing: no allocation)
        let start: Vec<(usize, f64)> = self
            .mods
            .iter()
            .filter(|m| defs[m.param].rate)
            .map(|m| (m.param, self.modulated(defs, m.param).number()))
            .collect();
        let mut bending: Vec<(usize, usize, f64)> = Vec::new();
        for n in 0..self.bends.len() {
            let (i, mut bend) = self.bends[n];
            let Some(def) = &defs[i].bend else { continue };
            let to = self.bend_to(defs, def, bend.to);
            if dt < 0.0 || !self.bending(defs, def) {
                bend.settle(to);
            } else {
                if to != bend.to {
                    bend.turn(to, py_max(self.modulated(defs, def.seconds).number(), 0.0));
                }
                bending.push((n, def.rate, self.modulated(defs, def.rate).number()));
            }
            self.bends[n].1 = bend;
        }
        self.clock = clock;
        for (n, m) in self.mods.iter_mut().enumerate() {
            match &mut m.source {
                Source::Lfo(lfo) => lfo.advance(dt, &clock),
                Source::Follower(follower) => follower.advance(dt, measured(n)),
            }
        }
        for (i, p) in defs.iter().enumerate() {
            if p.kind != Kind::Real {
                continue;
            }
            let g = &mut self.glides[i];
            if g.elapsed >= g.duration && !p.rate && dt >= 0.0 {
                continue;
            }
            let mut value = g.value();
            let mut area = g.advance(dt);
            if !p.rate {
                continue;
            }
            if let Some((_, speed)) = start.iter().find(|(at, _)| *at == i) {
                value = *speed;
                area = (value + self.modulated(defs, i).number()) / 2.0 * dt;
            }
            if self.per_beat[i] || p.per_bar {
                area = if dt > 0.0 { area / dt * beats } else { value * beats };
                if p.per_bar {
                    area /= clock.beats_per_bar;
                }
            }
            self.positions[i] += area;
        }
        for (n, rate, speed) in bending {
            let behind = self.bends[n].1.advance(dt);
            if behind != 0.0 && dt > 0.0 {
                let mut per = 1.0;
                if self.per_beat[rate] || defs[rate].per_bar {
                    per = beats / dt / (if defs[rate].per_bar { clock.beats_per_bar } else { 1.0 });
                }
                self.positions[rate] -= speed.abs() * per * behind;
            }
        }
        for (i, weight) in defs.iter().enumerate() {
            if weight.weighs.is_empty() {
                continue;
            }
            let seconds = py_max(self.modulated(defs, i).number(), 0.0);
            for &at in &weight.weighs {
                let target = motion(&defs[at], self.glides[at].value());
                self.masses[at].advance(target, dt, seconds);
            }
        }
    }

    /// Values.now, into `out`.
    pub fn now(&self, defs: &[ParamDef], out: &mut Vec<Val>) {
        out.clear();
        out.extend((0..defs.len()).map(|i| self.unbent(defs, i)));
        for n in 0..self.bends.len() {
            if let Some(bent) = self.bent(defs, n) {
                out[self.bends[n].0] = bent;
            }
        }
    }

    /// Values.current.
    pub fn current(&self, defs: &[ParamDef], i: usize) -> Val {
        let bend = self.bends.iter().position(|(at, _)| *at == i);
        bend.and_then(|n| self.bent(defs, n)).unwrap_or_else(|| self.unbent(defs, i))
    }

    fn unbent(&self, defs: &[ParamDef], i: usize) -> Val {
        let p = &defs[i];
        if p.rate {
            Val::Real(self.positions[i])
        } else if self.modulated_by[i].is_some() || p.weighed_by.is_some() {
            self.modulated(defs, i)
        } else if p.kind == Kind::Real {
            Val::Real(self.glides[i].value())
        } else {
            self.targets[i]
        }
    }

    /// Values.bent, of the bend at `n`.
    fn bent(&self, defs: &[ParamDef], n: usize) -> Option<Val> {
        let (i, bend) = &self.bends[n];
        defs[*i].bend.as_ref().filter(|def| self.bending(defs, def))?;
        let (lo, hi) = self.ranges[*i];
        Some(Val::Real(py_min(py_max(bend.value(), lo), hi)))
    }
}
