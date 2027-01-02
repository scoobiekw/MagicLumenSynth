//! TRIAL (docs/research/rust-walk-trial.md): a frame's bookkeeping for lumensynth/rust_walk.py.
//!
//! `Module` is a manifest as the walk needs it, `Engine` a graph: its instances' parameters, and each frame what
//! draws. Python is asked nothing while the engine is borrowed but what runs no Python code (attributes, dicts
//! and comparisons of plain objects), so no other thread can come in half way.
//!
//! Who holds an instance's parameters. What is set (targets, Ranges, modulators) is always Python's, and is read
//! from there (`push`) after Python said that it wrote something (`touch`). What moves (glides, positions, masses,
//! bends, where an LFO is) is the engine's from the first advance after that, and is written back (`pull`) before
//! Python reads or writes any of it.

#[cfg(feature = "faults")]
mod faults;
mod params;
mod walk;

use std::sync::Arc;

use pyo3::exceptions::PyValueError;
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PySet, PyString};

use params::{
    Bend, BendDef, Clock, Condition, Follower, Follows, Glide, Kind, Lfo, Mass, Measured, Modulator, ParamDef, Restart,
    SHAPES, Source, Val, Values,
};
use walk::{
    Answers, Cut, Facts, ModuleDef, Out, OutDef, Pair, Patch, Place, PortDef, Router, Sends, Sent, Slot, Viewer,
};

const SHAPE_NAMES: [&str; 8] =
    ["sine", "triangle", "saw_up", "saw_down", "square", "random_step", "smooth_random", "once"];

// ------------------------------------------------------------------ a manifest, as rust_walk.py describes it
type RawBend = (usize, Vec<(usize, Option<Vec<usize>>)>, usize);

#[derive(FromPyObject)]
#[pyo3(from_item_all)]
struct RawParam {
    id: String,
    kind: u8,
    text: bool,
    low: f64,
    high: f64,
    log: bool,
    whole: bool,
    around: bool,
    rate: bool,
    per_bar: bool,
    field: bool,
    choices: Vec<String>,
    follows: u8,
    weighs: Vec<usize>,
    weighed_by: Option<usize>,
    bend: Option<RawBend>,
}

type RawCut = (Option<usize>, Option<usize>, Vec<f64>);

#[derive(FromPyObject)]
#[pyo3(from_item_all)]
struct RawPort {
    input: bool,
    row: bool,
    unread: Option<(usize, Option<usize>, f64, f64)>,
    cuts: Vec<RawCut>,
}

#[derive(FromPyObject)]
#[pyo3(from_item_all)]
struct RawOut {
    kind: i64,
    picture: bool,
    pair: bool,
    pair_on: Option<(usize, Vec<usize>)>,
    shows: Option<usize>,
    kept: bool,
}

#[derive(FromPyObject)]
#[pyo3(from_item_all)]
struct RawModule {
    params: Vec<RawParam>,
    ports: Vec<RawPort>,
    outputs: Vec<RawOut>,
    missing: bool,
    bypass: Option<usize>,
    mix: Option<usize>,
    rests: Option<(usize, f64)>,
    neutral: Vec<(usize, Option<usize>, f64)>,
    neutral_rates: Vec<usize>,
    half: Option<usize>,
    cuts: bool,
    main_input: Option<usize>,
    router: u8,
    numbered: Vec<Option<usize>>,
    keep: Option<usize>,
    follow: Option<(usize, usize, usize, usize)>,
}

/// A manifest as the walk needs it: made once, and shared by its instances.
#[pyclass(frozen)]
struct Module {
    params: Vec<ParamDef>,
    ids: Vec<Py<PyString>>,
    choices: Vec<Vec<Py<PyString>>>,
    walk: Arc<ModuleDef>,
    /// A Viewer's: its `follows`, that choice's "selected" and "output", and its `output`.
    follow: Option<(usize, usize, usize, usize)>,
    any_follows: bool,
}

#[pymethods]
impl Module {
    #[new]
    fn new(py: Python<'_>, raw: RawModule) -> PyResult<Self> {
        let count = raw.params.len();
        let kind = |k: u8| match k {
            0 => Kind::Real,
            1 => Kind::Pick,
            2 => Kind::Flag,
            3 => Kind::Count,
            _ => Kind::Opaque,
        };
        let places = raw.params.iter().flat_map(|p| {
            let bend = p.bend.iter().flat_map(|(r, c, s)| c.iter().map(|(i, _)| *i).chain([*r, *s]));
            p.weighs.iter().copied().chain(p.weighed_by).chain(bend)
        });
        if places.into_iter().any(|i| i >= count) {
            return Err(PyValueError::new_err("a parameter names one that isn't there"));
        }
        let choices = raw.params.iter().map(|p| p.choices.iter().map(|c| PyString::intern(py, c).unbind()).collect());
        let choices = choices.collect();
        let ids = raw.params.iter().map(|p| PyString::intern(py, &p.id).unbind()).collect();
        let condition = |(i, places): (usize, Option<Vec<usize>>)| match places {
            Some(places) => Condition::OneOf(i, places),
            None => Condition::On(i),
        };
        let params: Vec<ParamDef> = raw
            .params
            .into_iter()
            .map(|p| ParamDef {
                kind: kind(p.kind),
                text: p.text,
                range: (p.low, p.high),
                log: p.log,
                whole: p.whole,
                around: p.around,
                rate: p.rate,
                per_bar: p.per_bar,
                field: p.field,
                choices: p.choices.len(),
                follows: [Follows::Nothing, Follows::StageWhite, Follows::CanvasWidth, Follows::CanvasHeight]
                    [usize::from(p.follows.min(3))],
                weighs: p.weighs,
                weighed_by: p.weighed_by,
                bend: p.bend.map(|(rate, conditions, seconds)| BendDef {
                    rate,
                    conditions: conditions.into_iter().map(condition).collect(),
                    seconds,
                }),
            })
            .collect();
        let has_unread = raw.ports.iter().any(|p| p.unread.is_some());
        let walk = ModuleDef {
            missing: raw.missing,
            bypass: raw.bypass,
            mix: raw.mix,
            rests: raw.rests,
            neutral: raw.neutral,
            neutral_rates: raw.neutral_rates,
            half: raw.half,
            cuts: raw.cuts,
            ports: raw
                .ports
                .into_iter()
                .map(|p| PortDef { input: p.input, row: p.row, unread: p.unread, cuts: p.cuts })
                .collect(),
            outputs: raw
                .outputs
                .into_iter()
                .map(|o| OutDef {
                    picture: o.picture,
                    kind: o.kind,
                    pair: o.pair_on.map_or(Pair::Always(o.pair), |(i, places)| Pair::On(i, places)),
                    shows: o.shows,
                    kept: o.kept,
                })
                .collect(),
            main_input: raw.main_input,
            router: [Router::No, Router::Bus, Router::Matrix][usize::from(raw.router.min(2))],
            numbered: raw.numbered,
            keep: raw.keep,
            has_unread,
        };
        let any_follows = params.iter().any(|p| p.follows != Follows::Nothing);
        Ok(Module { params, ids, choices, walk: Arc::new(walk), follow: raw.follow, any_follows })
    }
}

// ------------------------------------------------------------------ an instance
/// Where a uniform of one name is: (the uniform, its program's {name: the value last set}) for each of an
/// instance's programs that has it (Graph._set).
struct Uses {
    name: Py<PyString>,
    at: Vec<(Py<PyAny>, Py<PyDict>)>,
}

impl Uses {
    /// To be set to `value`: into `sets`, and remembered as set.
    fn set(&self, py: Python<'_>, value: &Bound<'_, PyAny>, sets: &Bound<'_, PyList>) -> PyResult<()> {
        for (uniform, last) in &self.at {
            last.bind(py).set_item(&self.name, value)?;
            sets.append((uniform, value))?;
        }
        Ok(())
    }
}

/// The uniforms of an instance's pass and of those before it, and what each was last set from.
struct Pass {
    params: Vec<Uses>,
    depths: Vec<Uses>,
    frame: [Uses; 4],
    seed: Uses,
    samplers: Vec<[Uses; 3]>,
    /// The main input's place among the samplers, where the host mixes it in, and its uniforms.
    dry: Option<(usize, [Uses; 2])>,
    sent: Option<(Vec<Val>, Vec<f64>)>,
    sent_frame: [Option<f64>; 4],
    sent_seed: Option<i64>,
    wired: Vec<Option<(Option<Out>, i64, bool)>>,
}

/// What an instance's pass draws from (Graph._hold_key).
#[derive(Default)]
struct Key {
    valid: bool,
    now: Vec<Val>,
    depths: Vec<f64>,
    seed: i64,
    inputs: Vec<Option<(Out, u64)>>,
}

/// An instance's parameters, before what Python has of them is read.
fn unread(module: &Module) -> Values {
    let count = module.params.len();
    Values {
        clock: Clock { beat: 0.0, bpm: 120.0, beats_per_bar: 4.0, restart: false },
        targets: vec![Val::Real(0.0); count],
        glides: vec![Glide::default(); count],
        ranges: module.params.iter().map(|p| p.range).collect(),
        positions: vec![0.0; count],
        masses: vec![Mass::default(); count],
        per_beat: vec![false; count],
        overrides: vec![false; count],
        depths: vec![0.0; count],
        mods: Vec::new(),
        modulated_by: vec![None; count],
        bends: Vec::new(),
    }
}

struct Held {
    inst: Py<PyAny>,
    module: Py<Module>,
    manifest: Py<PyAny>,
    /// Its values' own manifest: a staged edit's, which they took on, while this graph plays on.
    played: Py<PyAny>,
    wires: Py<PyAny>,
    /// Its params.Values, None until one is attached.
    values: Option<Py<PyAny>>,
    v: Values,
    /// Each colour and text it has had lately, the last one last, with its number (Val::Opaque).
    opaque: Vec<Vec<(u64, Py<PyAny>)>>,
    /// Python wrote to it, and is to be read.
    dirty: bool,
    /// What moves has moved on since Python last saw it.
    ahead: bool,
    glides: Vec<Option<Py<PyAny>>>,
    followed: Vec<Option<Py<PyString>>>,
    may_hold: bool,
    seed: i64,
    /// Its values now: its own, and with those that follow the host filled in.
    own: Vec<Val>,
    now: Vec<Val>,
    dict: Option<(Py<PyDict>, Vec<Val>)>,
    filter: Vec<(usize, Vec<i64>)>,
    pass: Option<Pass>,
    key: Key,
    drawn: u64,
}

fn get<'py>(from: &Bound<'py, PyAny>, name: &Bound<'py, PyString>) -> PyResult<f64> {
    from.getattr(name)?.extract()
}

fn clock_of(reading: &Bound<'_, PyAny>) -> PyResult<Clock> {
    let py = reading.py();
    Ok(Clock {
        beat: get(reading, intern!(py, "beat"))?,
        bpm: get(reading, intern!(py, "bpm"))?,
        beats_per_bar: get(reading, intern!(py, "beats_per_bar"))?,
        restart: reading.getattr(intern!(py, "restart"))?.is_truthy()?,
    })
}

fn dict_at<'py>(of: &Bound<'py, PyAny>, name: &Bound<'py, PyString>) -> PyResult<Bound<'py, PyDict>> {
    Ok(of.getattr(name)?.cast_into::<PyDict>()?)
}

fn item<'py>(of: &Bound<'py, PyDict>, key: &Py<PyString>) -> PyResult<Bound<'py, PyAny>> {
    of.get_item(key)?.ok_or_else(|| PyValueError::new_err(format!("no {key} in an instance's parameters")))
}

impl Held {
    /// Read what Python set, and where what moves is.
    fn push(&mut self, py: Python<'_>, lengths: &Bound<'_, PyDict>, next: &mut u64) -> PyResult<()> {
        let Some(values) = self.values.as_ref().map(|v| v.bind(py).clone()) else {
            return Err(PyValueError::new_err("no Values attached"));
        };
        let module = self.module.clone_ref(py);
        let module = module.get();
        let targets = dict_at(&values, intern!(py, "_targets"))?;
        let glides = dict_at(&values, intern!(py, "_glides"))?;
        let positions = dict_at(&values, intern!(py, "_positions"))?;
        let masses = dict_at(&values, intern!(py, "_masses"))?;
        let bends = dict_at(&values, intern!(py, "_bends"))?;
        let depths = dict_at(&values, intern!(py, "_depths"))?;
        let ranges = dict_at(&values, intern!(py, "_ranges"))?;
        let mods = dict_at(&values, intern!(py, "_mods"))?;
        let overrides = values.getattr(intern!(py, "_overrides"))?.cast_into::<PySet>()?;
        let per_beat = values.getattr(intern!(py, "_per_beat"))?.cast_into::<PySet>()?;
        self.v.clock = clock_of(&values.getattr(intern!(py, "_clock"))?)?;
        let (start, target) = (intern!(py, "start"), intern!(py, "target"));
        let (elapsed, duration) = (intern!(py, "elapsed"), intern!(py, "duration"));
        let has_bends = !bends.is_empty();
        self.v.bends.clear();
        for (i, p) in module.params.iter().enumerate() {
            let id = &module.ids[i];
            let set = item(&targets, id)?;
            self.v.targets[i] = match p.kind {
                Kind::Real => Val::Real(set.extract()?),
                Kind::Flag => Val::Flag(set.is_truthy()?),
                Kind::Count => Val::Count(set.extract()?),
                Kind::Pick => {
                    let at = module.choices[i].iter().position(|c| c.is(&set));
                    let at = match at {
                        Some(at) => Some(at),
                        None => {
                            let text = set.cast::<PyString>()?.to_cow()?.into_owned();
                            let same = |c: &Py<PyString>| c.bind(py).to_cow().is_ok_and(|c| c == text.as_str());
                            module.choices[i].iter().position(same)
                        }
                    };
                    Val::Pick(at.ok_or_else(|| PyValueError::new_err(format!("{id} isn't one of its choices")))?)
                }
                Kind::Opaque => self.opaque(i, set, next)?,
            };
            if p.kind == Kind::Real {
                let g = item(&glides, id)?;
                self.v.glides[i] = Glide {
                    start: get(&g, start)?,
                    target: get(&g, target)?,
                    elapsed: get(&g, elapsed)?,
                    duration: get(&g, duration)?,
                };
                self.glides[i] = Some(g.unbind());
                self.v.ranges[i] = ranges.get_item(id)?.map_or(Ok(p.range), |r| r.extract())?;
            }
            if p.rate {
                self.v.positions[i] = item(&positions, id)?.extract()?;
                self.v.per_beat[i] = per_beat.contains(id)?;
            }
            if p.field {
                self.v.depths[i] = item(&depths, id)?.extract()?;
            }
            if p.weighed_by.is_some() {
                let m = item(&masses, id)?;
                self.v.masses[i] =
                    Mass { position: get(&m, intern!(py, "position"))?, velocity: get(&m, intern!(py, "velocity"))? };
            }
            if p.follows != Follows::Nothing {
                self.v.overrides[i] = overrides.contains(id)?;
            }
            if has_bends && p.bend.is_some() {
                let b = item(&bends, id)?;
                let bend = Bend {
                    start: get(&b, start)?,
                    to: get(&b, intern!(py, "to"))?,
                    elapsed: get(&b, elapsed)?,
                    length: get(&b, intern!(py, "length"))?,
                };
                self.v.bends.push((i, bend));
            }
        }
        self.v.mods.clear();
        self.v.modulated_by.iter_mut().for_each(|m| *m = None);
        self.followed.clear();
        if !mods.is_empty() {
            for (i, id) in module.ids.iter().enumerate() {
                if let Some(found) = mods.get_item(id)? {
                    let (modulator, source) = read_modulator(&found, i, lengths)?;
                    self.v.modulated_by[i] = Some(self.v.mods.len());
                    self.v.mods.push(modulator);
                    self.followed.push(source);
                }
            }
        }
        self.dirty = false;
        Ok(())
    }

    /// A colour's or text's number: the one it had before where it is one of the last few again.
    fn opaque(&mut self, i: usize, set: Bound<'_, PyAny>, next: &mut u64) -> PyResult<Val> {
        let had = &mut self.opaque[i];
        for at in (0..had.len()).rev() {
            if had[at].1.is(&set) || had[at].1.bind(set.py()).eq(&set)? {
                let found = had.remove(at);
                had.push(found);
                return Ok(Val::Opaque(had[had.len() - 1].0));
            }
        }
        if had.len() == 4 {
            had.remove(0);
        }
        *next += 1;
        had.push((*next, set.unbind()));
        Ok(Val::Opaque(*next))
    }

    /// Write where what moves is into Python's objects.
    fn pull(&mut self, py: Python<'_>, clock: Option<&Py<PyAny>>, measures: Option<&Py<PyAny>>) -> PyResult<()> {
        self.ahead = false;
        let Some(values) = self.values.as_ref().map(|v| v.bind(py)) else { return Ok(()) };
        let module = self.module.get();
        let positions = dict_at(values, intern!(py, "_positions"))?;
        let masses = dict_at(values, intern!(py, "_masses"))?;
        let bends = dict_at(values, intern!(py, "_bends"))?;
        let elapsed = intern!(py, "elapsed");
        for (i, p) in module.params.iter().enumerate() {
            // (only an advance moves these: a glide's start, target and duration are as Python set them)
            if let Some(g) = &self.glides[i] {
                g.bind(py).setattr(elapsed, self.v.glides[i].elapsed)?;
            }
            if p.rate {
                positions.set_item(&module.ids[i], self.v.positions[i])?;
            }
            if p.weighed_by.is_some() {
                let m = item(&masses, &module.ids[i])?;
                m.setattr(intern!(py, "position"), self.v.masses[i].position)?;
                m.setattr(intern!(py, "velocity"), self.v.masses[i].velocity)?;
            }
        }
        for (i, bend) in &self.v.bends {
            let b = item(&bends, &module.ids[*i])?;
            b.setattr(intern!(py, "start"), bend.start)?;
            b.setattr(intern!(py, "to"), bend.to)?;
            b.setattr(elapsed, bend.elapsed)?;
            b.setattr(intern!(py, "length"), bend.length)?;
        }
        if !self.v.mods.is_empty() {
            let mods = dict_at(values, intern!(py, "_mods"))?;
            for m in &self.v.mods {
                let to = item(&mods, &module.ids[m.param])?;
                match &m.source {
                    Source::Lfo(lfo) => {
                        to.setattr(intern!(py, "cycles"), lfo.cycles)?;
                        to.setattr(intern!(py, "passed"), lfo.passed)?;
                        to.setattr(intern!(py, "starting"), lfo.starting)?;
                        to.setattr(intern!(py, "waits"), lfo.waits)?;
                        to.setattr(intern!(py, "beat"), lfo.beat)?;
                    }
                    Source::Follower(follower) => to.setattr(intern!(py, "level"), follower.level)?,
                }
            }
        }
        if let Some(clock) = clock {
            values.setattr(intern!(py, "_clock"), clock)?;
        }
        if let Some(measures) = measures {
            values.setattr(intern!(py, "_measures"), measures)?;
        }
        Ok(())
    }

    /// Its values now, as Graph.values gives them.
    fn work_out(&mut self, white: f64, size: (f64, f64)) {
        let module = self.module.get();
        self.v.now(&module.params, &mut self.own);
        #[cfg(feature = "faults")]
        if faults::is("last_digit") {
            for (v, _) in self.own.iter_mut().zip(&self.v.glides).filter(|(_, g)| g.elapsed < g.duration) {
                if let Val::Real(x) = v {
                    *x = x.next_up();
                }
            }
        }
        self.now.clone_from(&self.own);
        if module.any_follows {
            for (i, p) in module.params.iter().enumerate() {
                if p.follows != Follows::Nothing && !self.v.overrides[i] {
                    self.now[i] = Val::Real(match p.follows {
                        Follows::StageWhite => white,
                        Follows::CanvasWidth => size.0,
                        _ => size.1,
                    });
                }
            }
        }
    }

    /// Parameter `i`'s `value` as Python has it.
    fn object<'py>(&self, py: Python<'py>, i: usize, value: Val) -> Bound<'py, PyAny> {
        match value {
            Val::Real(v) => PyFloat::new(py, v).into_any(),
            Val::Flag(b) => PyBool::new(py, b).to_owned().into_any(),
            Val::Count(n) => PyInt::new(py, n).into_any(),
            Val::Pick(n) => self.module.get().choices[i][n].bind(py).clone().into_any(),
            Val::Opaque(_) => {
                self.opaque[i].last().map_or_else(|| py.None().into_bound(py), |(_, o)| o.bind(py).clone())
            }
        }
    }

    /// Its values as a dict: the same one until one of them is another.
    fn as_dict(&mut self, py: Python<'_>) -> PyResult<Py<PyDict>> {
        if let Some((dict, was)) = &self.dict {
            if *was == self.now {
                return Ok(dict.clone_ref(py));
            }
            let found = dict.bind(py).copy()?;
            for i in (0..was.len()).filter(|i| was[*i] != self.now[*i]) {
                found.set_item(&self.module.get().ids[i], self.object(py, i, self.now[i]))?;
            }
            self.dict = Some((found.clone().unbind(), self.now.clone()));
            return Ok(found.unbind());
        }
        let found = PyDict::new(py);
        for (i, id) in self.module.get().ids.iter().enumerate() {
            found.set_item(id, self.object(py, i, self.now[i]))?;
        }
        self.dict = Some((found.clone().unbind(), self.now.clone()));
        Ok(found.unbind())
    }
}

/// A modulator, and the name of the Measurement it follows.
fn read_modulator(
    of: &Bound<'_, PyAny>,
    param: usize,
    lengths: &Bound<'_, PyDict>,
) -> PyResult<(Modulator, Option<Py<PyString>>)> {
    let py = of.py();
    let (mut source, mut name) = (None, None);
    if let Some(follows) = of.getattr_opt(intern!(py, "source"))? {
        name = Some(follows.cast_into::<PyString>()?.unbind());
        source = Some(Source::Follower(Follower {
            gain: get(of, intern!(py, "gain"))?,
            attack: get(of, intern!(py, "attack"))?,
            release: get(of, intern!(py, "release"))?,
            level: get(of, intern!(py, "level"))?,
        }));
    }
    let source = match source {
        Some(source) => source,
        None => {
            let shape: String = of.getattr(intern!(py, "shape"))?.extract()?;
            let shape = SHAPE_NAMES.iter().position(|s| *s == shape);
            let restart: String = of.getattr(intern!(py, "restart"))?.extract()?;
            let division = lengths.get_item(of.getattr(intern!(py, "division"))?)?;
            let division: (f64, bool) =
                division.ok_or_else(|| PyValueError::new_err("an LFO's rate isn't one of DIVISIONS"))?.extract()?;
            Source::Lfo(Lfo {
                shape: SHAPES[shape.ok_or_else(|| PyValueError::new_err("an LFO's shape isn't one of SHAPES"))?],
                sync: of.getattr(intern!(py, "sync"))?.is_truthy()?,
                restart: match restart.as_str() {
                    "bar" => Restart::Bar,
                    "free" => Restart::Free,
                    _ => Restart::Clock,
                },
                phase: get(of, intern!(py, "phase"))?,
                hz: get(of, intern!(py, "hz"))?,
                scale: get(of, intern!(py, "scale"))?,
                division,
                seed: of.getattr(intern!(py, "seed"))?.extract()?,
                cycles: get(of, intern!(py, "cycles"))?,
                passed: of.getattr(intern!(py, "passed"))?.extract()?,
                starting: of.getattr(intern!(py, "starting"))?.is_truthy()?,
                waits: of.getattr(intern!(py, "waits"))?.extract()?,
                beat: of.getattr(intern!(py, "beat"))?.extract()?,
            })
        }
    };
    let window = (get(of, intern!(py, "min"))?, get(of, intern!(py, "max"))?);
    Ok((Modulator { param, depth: get(of, intern!(py, "depth"))?, window, source }, name))
}

// ------------------------------------------------------------------ a graph
#[derive(FromPyObject)]
#[pyo3(from_item_all)]
struct RawPlace {
    inst: Py<PyAny>,
    module: Py<Module>,
    manifest: Py<PyAny>,
    played: Py<PyAny>,
    wired: Py<PyAny>,
    wires: Vec<(usize, Out)>,
    closing: Vec<usize>,
    looped: bool,
    fed_back: Vec<Slot>,
    sends: Option<usize>,
    always_sends: bool,
    watched: bool,
    may_hold: bool,
    samplers: Vec<usize>,
    drawn: u64,
}

/// What a frame decided, to tell whether the next one decided the same.
#[derive(Default, PartialEq)]
struct Plan {
    live: Vec<bool>,
    shown: Vec<bool>,
    sent: Sent,
    no_pass: Vec<bool>,
}

type Given = Option<Py<PyAny>>;

/// The Python side is to do something before this is asked again (Engine.look, Engine.advance).
const OTHER_VALUES: i64 = -1;
const OTHER_SHAPE: i64 = -2;

#[pyclass]
struct Engine {
    held: Vec<Held>,
    patch: Patch,
    answers: Answers,
    plan: Plan,
    edition: i64,
    size: (f64, f64),
    lengths: Py<PyDict>,
    clock: Option<Py<PyAny>>,
    measures: Option<Py<PyAny>>,
    /// The frame's time, beat, bpm and beats_per_bar, as every pass is given them.
    frame: [(f64, Option<Py<PyAny>>); 4],
    opaques: u64,
    /// What each input of the instance asked last (`Engine::find_sources`) shows.
    sources: Vec<Option<Out>>,
    sources_of: Option<Slot>,
    #[cfg(feature = "faults")]
    first: faults::First,
}

impl Engine {
    /// What Python wrote is read: OTHER_VALUES or OTHER_SHAPE if it can't be.
    fn push(&mut self, py: Python<'_>) -> PyResult<i64> {
        let lengths = self.lengths.bind(py).clone();
        for h in &mut self.held {
            let inst = h.inst.bind(py);
            let values = inst.getattr(intern!(py, "values"))?;
            if !h.values.as_ref().is_some_and(|v| v.is(&values)) {
                return Ok(OTHER_VALUES);
            }
            if h.dirty {
                if !values.getattr(intern!(py, "manifest"))?.is(&h.played) {
                    return Ok(OTHER_VALUES);
                }
                h.push(py, &lengths, &mut self.opaques)?;
            }
        }
        Ok(0)
    }

    /// What each instance says of itself now, and nothing asked yet.
    fn ask(&mut self, py: Python<'_>) -> PyResult<()> {
        let none = |of: &Bound<'_, PyAny>, name| of.getattr(name).map(|v| v.is_none());
        for (slot, h) in self.held.iter().enumerate() {
            let (module, inst) = (h.module.get(), h.inst.bind(py));
            let f = &mut self.patch.facts[slot];
            f.error = !none(inst, intern!(py, "error"))?;
            f.refused = !none(inst, intern!(py, "refused"))?;
            let speed = |i| h.v.modulated(&module.params, i).number();
            f.of(&module.walk, &self.patch.places[slot], &h.now, &h.own, speed);
            if module.walk.router != Router::No {
                f.select(&module.walk, &h.now, &h.v.targets, &h.filter);
            }
        }
        #[cfg(feature = "faults")]
        self.first.spoil(&mut self.patch.facts, &mut self.patch.viewers);
        self.answers.clear(self.held.len(), self.patch.owner.len());
        self.sources_of = None;
        Ok(())
    }

    /// The Matrix Filters, and whom each Viewer follows.
    fn look_around(&mut self, py: Python<'_>, slots: &Bound<'_, PyDict>) -> PyResult<()> {
        for (slot, h) in self.held.iter_mut().enumerate() {
            let module = h.module.get();
            if module.walk.router == Router::Matrix {
                h.filter.clear();
                let extra = dict_at(h.inst.bind(py), intern!(py, "extra"))?;
                if let Some(raw) = extra.get_item(intern!(py, "filter"))?.and_then(|f| f.cast_into::<PyDict>().ok()) {
                    for (o, out) in module.walk.outputs.iter().enumerate() {
                        let Some(i) = out.shows else { continue };
                        let Some(off) = raw.get_item(&module.ids[i])?.and_then(|l| l.cast_into::<PyList>().ok()) else {
                            continue;
                        };
                        let number = |n: Bound<'_, PyAny>| {
                            let v: f64 =
                                if n.is_instance_of::<PyBool>() { f64::NAN } else { n.extract().unwrap_or(f64::NAN) };
                            (v.is_finite() && v >= 1.0).then_some(v as i64)
                        };
                        h.filter.push((o, off.iter().filter_map(number).collect()));
                    }
                }
            }
            if let Some((follows, chosen, output, of)) = module.follow {
                self.patch.viewers[slot] = match h.v.targets[follows] {
                    Val::Pick(n) if n == chosen => Viewer::Chosen,
                    Val::Pick(n) if n == output => {
                        let id = h.opaque[of].last().map(|(_, o)| o.bind(py).clone());
                        let at = match id {
                            Some(id) => slots.get_item(id)?.map(|n| n.extract::<usize>()).transpose()?,
                            None => None,
                        };
                        at.filter(|n| !matches!(self.patch.places[*n].sends, Sends::No))
                            .map_or(Viewer::Wire, Viewer::Output)
                    }
                    _ => Viewer::Wire,
                };
            }
        }
        Ok(())
    }

    /// Graph.through for each wire its pass samples.
    fn find_sources(&mut self, slot: Slot) {
        if self.sources_of == Some(slot) {
            return;
        }
        let Engine { patch, answers, sources, .. } = self;
        let place = &patch.places[slot];
        sources.clear();
        for port in &place.samplers {
            let wired = place.wires[*port].filter(|_| !place.closing.contains(port));
            sources.push(wired.and_then(|w| patch.through(answers, w)));
        }
        self.sources_of = Some(slot);
    }

    fn uses(&self, py: Python<'_>, uniforms: &Bound<'_, PyList>, name: &str) -> PyResult<Uses> {
        let (name, mut at) = (PyString::intern(py, name), Vec::new());
        for row in uniforms.iter() {
            let (_, members, last): (Bound<'_, PyAny>, Bound<'_, PyDict>, Bound<'_, PyDict>) = row.extract()?;
            if let Some(uniform) = members.get_item(&name)? {
                at.push((uniform.unbind(), last.unbind()));
            }
        }
        Ok(Uses { name: name.unbind(), at })
    }
}

#[pymethods]
impl Engine {
    /// `places`: each instance in the patch's order, as rust_walk.py describes it. `lengths`: modulators._LENGTHS.
    #[new]
    fn new(places: Vec<RawPlace>, size: (f64, f64), lengths: Py<PyDict>) -> PyResult<Self> {
        let (mut held, mut patch, mut first_out) = (Vec::new(), Patch::default(), 0);
        for (slot, raw) in places.into_iter().enumerate() {
            let module = raw.module.get();
            let (count, outs) = (module.params.len(), module.walk.outputs.len());
            let mut wires = vec![None; module.walk.ports.len()];
            for (port, out) in raw.wires {
                *wires.get_mut(port).ok_or_else(|| PyValueError::new_err("a wire into no port"))? = Some(out);
            }
            patch.modules.push(module.walk.clone());
            patch.places.push(Place {
                wires,
                closing: raw.closing,
                looped: raw.looped,
                fed_back: raw.fed_back,
                sends: match raw.sends {
                    Some(i) => Sends::On(i),
                    None if raw.always_sends => Sends::Always,
                    None => Sends::No,
                },
                watched: raw.watched,
                first_out,
                samplers: raw.samplers,
            });
            patch.facts.push(Facts::default());
            patch.viewers.push(Viewer::No);
            patch.owner.extend(std::iter::repeat_n(slot, outs));
            first_out += outs;
            held.push(Held {
                v: unread(module),
                inst: raw.inst,
                manifest: raw.manifest,
                played: raw.played,
                wires: raw.wired,
                values: None,
                opaque: std::iter::repeat_with(Vec::new).take(count).collect(),
                dirty: true,
                ahead: false,
                glides: std::iter::repeat_with(|| None).take(count).collect(),
                followed: Vec::new(),
                may_hold: raw.may_hold,
                seed: 0,
                own: Vec::new(),
                now: Vec::new(),
                dict: None,
                filter: Vec::new(),
                pass: None,
                key: Key::default(),
                drawn: raw.drawn,
                module: raw.module,
            });
        }
        let outs = patch.owner.len();
        if patch.places.iter().any(|p| p.wires.iter().flatten().any(|w| *w >= outs)) {
            return Err(PyValueError::new_err("a wire from no output"));
        }
        patch.read_out = vec![false; outs];
        patch.watched = vec![false; outs];
        Ok(Engine {
            held,
            patch,
            answers: Answers::default(),
            plan: Plan::default(),
            edition: 0,
            size,
            lengths,
            clock: None,
            measures: None,
            frame: [(f64::NAN, None), (f64::NAN, None), (f64::NAN, None), (f64::NAN, None)],
            opaques: 0,
            sources: Vec::new(),
            sources_of: None,
            #[cfg(feature = "faults")]
            first: faults::First::default(),
        })
    }

    // ---------------------------------------------------------------- whose the parameters are
    /// `values` are the instance's from now on; read before the next frame.
    fn attach(&mut self, slot: usize, values: Py<PyAny>) {
        let h = &mut self.held[slot];
        h.values = Some(values);
        h.dirty = true;
        h.ahead = false;
    }

    /// The instance's Values took on another manifest (Held::played), and `module` is the instance's with that
    /// one's parameters, where they are others. What the rest of the graph last drew stays known.
    fn takes_on(&mut self, slot: usize, played: Py<PyAny>, module: Option<Py<Module>>) {
        let h = &mut self.held[slot];
        h.played = played;
        if let Some(module) = module {
            let m = module.get();
            h.v = unread(m);
            h.opaque = std::iter::repeat_with(Vec::new).take(m.params.len()).collect();
            h.glides = std::iter::repeat_with(|| None).take(m.params.len()).collect();
            (h.pass, h.dict, h.key) = (None, None, Key::default());
            h.now.clear();
            h.followed.clear();
            self.patch.modules[slot] = m.walk.clone();
            h.module = module;
        }
        h.dirty = true;
        h.ahead = false;
    }

    /// The instance's Values are another engine's from now on.
    fn let_go(&mut self, py: Python<'_>, slot: usize) -> PyResult<()> {
        self.pull(py, slot)?;
        self.held[slot].values = None;
        Ok(())
    }

    /// Python is about to read what moves, or write to it.
    fn pull(&mut self, py: Python<'_>, slot: usize) -> PyResult<()> {
        let Engine { held, clock, measures, .. } = self;
        if held[slot].ahead { held[slot].pull(py, clock.as_ref(), measures.as_ref()) } else { Ok(()) }
    }

    /// Python wrote something of it.
    fn touch(&mut self, py: Python<'_>, slot: usize) -> PyResult<()> {
        #[cfg(feature = "faults")]
        if faults::is("touch") {
            return Ok(());
        }
        #[cfg(feature = "faults")]
        if faults::is("pull") {
            self.held[slot].dirty = true;
            return Ok(());
        }
        self.pull(py, slot)?;
        self.held[slot].dirty = true;
        Ok(())
    }

    /// Whose Values the slot's are.
    fn plays(&self, py: Python<'_>, slot: usize) -> Option<Py<PyAny>> {
        self.held[slot].values.as_ref().map(|v| v.clone_ref(py))
    }

    // ---------------------------------------------------------------- a frame
    /// The Measurements that Followers follow, by name.
    fn followed(&mut self, py: Python<'_>) -> PyResult<(i64, Vec<Py<PyString>>)> {
        let said = self.push(py)?;
        let names = self.held.iter().flat_map(|h| h.followed.iter().flatten().map(|n| n.clone_ref(py)));
        Ok((said, names.collect()))
    }

    /// Graph.advance: every instance's parameters moved on. `measured`: {name: (value, low, high)} of `followed`.
    /// Gives the instances whose memory empties while their Mix is at 0.
    #[allow(clippy::too_many_arguments)]
    fn advance(
        &mut self,
        dt: f64,
        beats: f64,
        clock: Option<Bound<'_, PyAny>>,
        measures: Option<Py<PyAny>>,
        measured: Option<Bound<'_, PyDict>>,
        remember: Vec<usize>,
    ) -> PyResult<Option<Vec<usize>>> {
        let reading = clock.as_ref().map(clock_of).transpose()?;
        if let Some(clock) = clock {
            self.clock = Some(clock.unbind());
        }
        if measures.is_some() {
            self.measures = measures;
        }
        for h in &mut self.held {
            let mut found: Vec<Measured> = Vec::new();
            if let Some(measured) = measured.as_ref().filter(|_| h.followed.iter().any(Option::is_some)) {
                for name in &h.followed {
                    let at = name.as_ref().map(|n| measured.get_item(n)).transpose()?.flatten();
                    found.push(at.map(|m| m.extract()).transpose()?);
                }
            }
            let clock = reading.unwrap_or(h.v.clock);
            h.v.advance(&h.module.get().params, dt, beats, clock, |n| found.get(n).copied().flatten());
            h.ahead = true;
        }
        let mut still = Vec::new();
        for slot in remember {
            let h = &self.held[slot];
            let (params, walk) = (&h.module.get().params, &h.module.get().walk);
            let low = |i: usize, at: f64| h.v.modulated(params, i).number() <= at;
            if walk.mix.is_some_and(|i| low(i, 0.0)) || walk.rests.is_some_and(|(i, at)| low(i, at)) {
                still.push(slot);
            }
        }
        Ok((!still.is_empty()).then_some(still))
    }

    /// Before a frame's questions: everything read and answered as it is now. Gives the plan's edition (the same
    /// number while what runs, rests and is sent is the same), or why it can't.
    #[allow(clippy::too_many_arguments)]
    fn look(
        &mut self,
        py: Python<'_>,
        slots: &Bound<'_, PyDict>,
        watching: Vec<usize>,
        chosen: Option<usize>,
        white: f64,
        time: f64,
        clock: &Bound<'_, PyAny>,
    ) -> PyResult<i64> {
        for h in &mut self.held {
            let inst = h.inst.bind(py);
            if !inst.getattr(intern!(py, "manifest"))?.is(&h.manifest)
                || !inst.getattr(intern!(py, "wires"))?.is(&h.wires)
            {
                return Ok(OTHER_SHAPE);
            }
            h.seed = inst.getattr(intern!(py, "seed"))?.extract()?;
        }
        let said = self.push(py)?;
        if said < 0 {
            return Ok(said);
        }
        let reading = clock_of(clock)?;
        for (n, v) in [time, reading.beat, reading.bpm, reading.beats_per_bar].into_iter().enumerate() {
            if self.frame[n].0 != v {
                let object = if n == 3 { PyInt::new(py, v as i64).into_any() } else { PyFloat::new(py, v).into_any() };
                self.frame[n] = (v, Some(object.unbind()));
            }
        }
        for h in &mut self.held {
            h.work_out(white, self.size);
        }
        self.look_around(py, slots)?;
        self.patch.chosen = chosen;
        self.ask(py)?;
        let Engine { patch, answers, plan, .. } = self;
        patch.on_air(answers, &watching);
        let runs = |shown: &[bool], slot: usize| {
            let (first, outs) = (patch.places[slot].first_out, patch.modules[slot].outputs.len());
            shown[slot]
                || (patch.modules[slot].router == Router::Matrix
                    && (first..first + outs).any(|o| shown[patch.places.len() + o]))
        };
        let mut no_pass = vec![false; patch.places.len()];
        let shown = std::mem::take(&mut answers.shown);
        for (slot, none) in no_pass.iter_mut().enumerate() {
            *none = runs(&shown, slot) && patch.no_pass(answers, slot);
        }
        answers.shown = shown;
        if plan.live != answers.live
            || plan.shown != answers.shown
            || plan.sent != answers.sent
            || plan.no_pass != no_pass
        {
            *plan =
                Plan { live: answers.live.clone(), shown: answers.shown.clone(), sent: answers.sent.clone(), no_pass };
            self.edition += 1;
        }
        Ok(self.edition)
    }

    /// Within a frame, an instance failed or works again: every question is asked afresh, of the same values.
    fn ask_again(&mut self, py: Python<'_>) -> PyResult<()> {
        self.ask(py)
    }

    /// The plan: (each key on air, each key on air or previewed, [((slot, output or None), [(port, output)])] of what
    /// is sent, whether each instance that runs has no pass). A key is a slot, or the slots' number plus an output.
    #[allow(clippy::type_complexity)]
    fn planned(&self) -> (Vec<usize>, Vec<usize>, Sent, Vec<bool>) {
        let keys = |of: &[bool]| of.iter().enumerate().filter(|(_, on)| **on).map(|(n, _)| n).collect();
        (keys(&self.plan.live), keys(&self.plan.shown), self.plan.sent.clone(), self.plan.no_pass.clone())
    }

    /// Graph.read_out and Graph.watched, as outputs.
    fn read(&mut self, read_out: Vec<Out>, watched: Vec<Out>) {
        read_out.into_iter().for_each(|o| self.patch.read_out[o] = true);
        watched.into_iter().for_each(|o| self.patch.watched[o] = true);
    }

    /// `look` without the walk's questions: every instance's values, for Python to walk by.
    fn fill(&mut self, py: Python<'_>, white: f64) -> PyResult<i64> {
        let said = self.push(py)?;
        if said == 0 {
            self.held.iter_mut().for_each(|h| h.work_out(white, self.size));
        }
        Ok(said)
    }

    // ---------------------------------------------------------------- params.Values' questions, at any time
    /// Values.current of parameter `i`, None where Python has written since the engine read it.
    fn current<'py>(&self, py: Python<'py>, slot: usize, i: usize) -> Option<Bound<'py, PyAny>> {
        let h = &self.held[slot];
        (!h.dirty).then(|| h.object(py, i, h.v.current(&h.module.get().params, i)))
    }

    /// Values.modulated of parameter `i`, as `current`.
    fn modulated<'py>(&self, py: Python<'py>, slot: usize, i: usize) -> Option<Bound<'py, PyAny>> {
        let h = &self.held[slot];
        (!h.dirty).then(|| h.object(py, i, h.v.modulated(&h.module.get().params, i)))
    }

    /// Values.now, as `current`.
    fn now<'py>(&self, py: Python<'py>, slot: usize) -> PyResult<Option<Bound<'py, PyDict>>> {
        let h = &self.held[slot];
        if h.dirty {
            return Ok(None);
        }
        let (mut now, found) = (Vec::new(), PyDict::new(py));
        h.v.now(&h.module.get().params, &mut now);
        for (i, id) in h.module.get().ids.iter().enumerate() {
            found.set_item(id, h.object(py, i, now[i]))?;
        }
        Ok(Some(found))
    }

    /// The (clock, Measurements) of its last advance, where Python hasn't been given them.
    fn reading(&self, py: Python<'_>, slot: usize) -> Option<(Given, Given)> {
        let given = |of: &Option<Py<PyAny>>| of.as_ref().map(|o| o.clone_ref(py));
        self.held[slot].ahead.then(|| (given(&self.clock), given(&self.measures)))
    }

    // ---------------------------------------------------------------- Graph's questions, within a frame
    fn values(&mut self, py: Python<'_>, slot: usize) -> PyResult<Py<PyDict>> {
        self.held[slot].as_dict(py)
    }

    fn bypassed(&self, slot: usize) -> bool {
        self.patch.facts[slot].bypassed
    }

    fn halved(&self, slot: usize) -> bool {
        self.patch.facts[slot].halved
    }

    fn neutral(&self, slot: usize) -> bool {
        self.patch.facts[slot].neutral
    }

    fn resting(&mut self, slot: usize) -> bool {
        self.patch.resting(&mut self.answers, slot)
    }

    fn cuts_to(&self, slot: usize) -> Option<usize> {
        self.patch.cuts_to(slot)
    }

    fn no_pass(&mut self, slot: usize) -> bool {
        self.patch.no_pass(&mut self.answers, slot)
    }

    fn through(&mut self, out: Out) -> Option<Out> {
        self.patch.through(&mut self.answers, out)
    }

    /// (its kind's place in manifest.KINDS, whether it is a pair)
    fn describe(&self, out: Out) -> (i64, bool) {
        let (kind, pair, _) = self.patch.describe(out);
        (kind, pair)
    }

    /// The port each of a Router's outputs shows.
    fn selected(&self, slot: usize) -> Vec<Option<usize>> {
        self.patch.facts[slot].selected.clone()
    }

    /// Graph._cut: False where the Router's own pass draws it, else the output it cuts to or None.
    fn cut<'py>(&mut self, py: Python<'py>, out: Out) -> PyResult<Bound<'py, PyAny>> {
        let (slot, o) = self.patch.output(out);
        Ok(match self.patch.cut(&mut self.answers, slot, o) {
            Cut::Draws => PyBool::new(py, false).to_owned().into_any(),
            Cut::To(wired) => wired.into_pyobject(py)?,
        })
    }

    // ---------------------------------------------------------------- its passes
    /// Whether the instance holds last frame's picture: it may, and all its pass draws from is as it was when it
    /// last drew (Graph._hold_key). `same`: what its services say (Service.hold_key) is, too.
    fn holds(&mut self, slot: usize, same: bool) -> bool {
        self.find_sources(slot);
        let Engine { held, patch, sources, .. } = self;
        if !held[slot].may_hold {
            return false;
        }
        let (place, m, selected) = (&patch.places[slot], &patch.modules[slot], &patch.facts[slot].selected);
        let seen = |(port, source): (&usize, &Option<Out>)| {
            let out = source
                .filter(|_| m.router == Router::No || !m.ports[*port].input || selected.contains(&Some(*port)))?;
            Some((out, held[patch.owner[out]].drawn))
        };
        let inputs: Vec<Option<(Out, u64)>> = place.samplers.iter().zip(sources.iter()).map(seen).collect();
        #[cfg(feature = "faults")]
        let inputs = if faults::is("inputs") { Vec::new() } else { inputs };
        #[cfg(feature = "faults")]
        let same = same || faults::is("services");
        let h = &mut held[slot];
        let key = &mut h.key;
        if key.valid
            && same
            && key.inputs == inputs
            && key.seed == h.seed
            && key.depths == h.v.depths
            && key.now == h.now
        {
            return true;
        }
        key.valid = false;
        key.now.clone_from(&h.now);
        key.depths.clone_from(&h.v.depths);
        key.seed = h.seed;
        key.inputs = inputs;
        false
    }

    /// An instance's uniforms (graph.Instance.uniforms), which it has from now on: all are set at its next pass.
    /// `samplers`: the ports' names in texture-unit order; `names`: each parameter's uniform.
    fn set_pass(
        &mut self,
        py: Python<'_>,
        slot: usize,
        uniforms: &Bound<'_, PyList>,
        samplers: Vec<String>,
        names: Vec<String>,
        dry: bool,
    ) -> PyResult<()> {
        let h = &self.held[slot];
        let module = h.module.get();
        let find = |name: &str| self.uses(py, uniforms, name);
        let (mut params, mut depths, mut wired) = (Vec::new(), Vec::new(), Vec::new());
        for (i, p) in module.params.iter().enumerate() {
            let nothing = || Uses { name: module.ids[i].clone_ref(py), at: Vec::new() };
            params.push(if p.text { nothing() } else { find(&names[i])? });
            depths.push(if p.field { find(&format!("depth_{}", module.ids[i]))? } else { nothing() });
        }
        for port in &samplers {
            wired.push([
                find(&format!("plug_{port}"))?,
                find(&format!("kind_{port}"))?,
                find(&format!("pair_{port}"))?,
            ]);
        }
        let pass = Pass {
            params,
            depths,
            frame: [find("time")?, find("beat")?, find("bpm")?, find("beats_per_bar")?],
            seed: find("seed")?,
            dry: if dry && !samplers.is_empty() {
                Some((0, [find("lumen_dry_plug")?, find("lumen_dry_kind")?]))
            } else {
                None
            },
            wired: vec![None; samplers.len()],
            samplers: wired,
            sent: None,
            sent_frame: [None; 4],
            sent_seed: None,
        };
        self.held[slot].pass = Some(pass);
        Ok(())
    }

    /// The instance's pass, about to draw (`holds` said no): whether what its inputs show is another than at its
    /// last pass, [(uniform, value)] of those to be set, and [(colour, name, [(uniform, its program's {name: the
    /// value last set})])] of the colours' (None: none), which Python works out: a Python function called from
    /// here could let another thread in while the engine is at work. None: set_pass is to be called first.
    #[allow(clippy::type_complexity)]
    fn draw<'py>(
        &mut self,
        py: Python<'py>,
        slot: usize,
    ) -> PyResult<Option<(bool, Bound<'py, PyList>, Option<Bound<'py, PyList>>)>> {
        self.find_sources(slot);
        let Engine { held, patch, sources, frame, .. } = self;
        let Some(mut pass) = held[slot].pass.take() else { return Ok(None) };
        let (h, sets, mut rewired) = (&held[slot], PyList::empty(py), false);
        let mut colours: Option<Bound<'_, PyList>> = None;
        for (unit, source) in sources.iter().enumerate() {
            let (kind, pair, _) = source.map_or((0, false, true), |out| patch.describe(out));
            #[cfg(feature = "faults")]
            let pair = pair && !faults::is("pair_uniform");
            if pass.wired[unit] == Some((*source, kind, pair)) {
                continue;
            }
            rewired = true;
            pass.wired[unit] = Some((*source, kind, pair));
            let plug = PyInt::new(py, i64::from(source.is_some())).into_any();
            let kind = PyInt::new(py, kind).into_any();
            let [plugs, kinds, pairs] = &pass.samplers[unit];
            plugs.set(py, &plug, &sets)?;
            kinds.set(py, &kind, &sets)?;
            pairs.set(py, &PyInt::new(py, i64::from(pair)).into_any(), &sets)?;
            if let Some((_, [plugs, kinds])) = pass.dry.as_ref().filter(|(at, _)| *at == unit) {
                plugs.set(py, &plug, &sets)?;
                kinds.set(py, &kind, &sets)?;
            }
        }
        for (n, (v, object)) in frame.iter().enumerate() {
            if !pass.frame[n].at.is_empty() && pass.sent_frame[n] != Some(*v) {
                pass.sent_frame[n] = Some(*v);
                if let Some(object) = object {
                    pass.frame[n].set(py, object.bind(py), &sets)?;
                }
            }
        }
        if pass.sent_seed != Some(h.seed) {
            pass.sent_seed = Some(h.seed);
            pass.seed.set(py, &PyInt::new(py, h.seed).into_any(), &sets)?;
        }
        let same = pass.sent.as_ref().is_some_and(|(now, depths)| *now == h.now && *depths == h.v.depths);
        if !same {
            let module = h.module.get();
            for i in 0..h.now.len() {
                let was = pass.sent.as_ref();
                if !pass.depths[i].at.is_empty() && was.is_none_or(|(_, depths)| depths[i] != h.v.depths[i]) {
                    pass.depths[i].set(py, &PyFloat::new(py, h.v.depths[i]).into_any(), &sets)?;
                }
                if pass.params[i].at.is_empty() || was.is_some_and(|(now, _)| now[i] == h.now[i]) {
                    continue;
                }
                let value = match h.now[i] {
                    Val::Pick(n) => PyInt::new(py, n).into_any(),
                    Val::Flag(b) => PyInt::new(py, i64::from(b)).into_any(),
                    Val::Opaque(_) if !module.params[i].text => {
                        let uses = &pass.params[i];
                        let at: Vec<_> = uses.at.iter().map(|(u, l)| (u.bind(py), l.bind(py))).collect();
                        let row = (h.object(py, i, h.now[i]), &uses.name, at);
                        colours.get_or_insert_with(|| PyList::empty(py)).append(row)?;
                        continue;
                    }
                    _ => h.object(py, i, h.now[i]),
                };
                pass.params[i].set(py, &value, &sets)?;
            }
            match &mut pass.sent {
                Some((now, depths)) => {
                    now.clone_from(&h.now);
                    depths.clone_from(&h.v.depths);
                }
                None => pass.sent = Some((h.now.clone(), h.v.depths.clone())),
            }
        }
        self.held[slot].pass = Some(pass);
        Ok(Some((rewired, sets, colours)))
    }

    /// What each input of its pass shows.
    fn inputs(&mut self, slot: usize) -> Vec<Option<Out>> {
        self.find_sources(slot);
        self.sources.clone()
    }

    /// The instance drew, as the graph's draw number `n`; `own`: by `draw`, else its uniforms are as graph.py left them.
    fn drew(&mut self, slot: usize, n: u64, own: bool) {
        let h = &mut self.held[slot];
        h.drawn = n;
        h.key.valid = h.may_hold;
        if !own {
            h.pass = None;
        }
    }
}

#[pymodule]
mod lumen_engine {
    #[pymodule_export]
    use super::Engine;
    #[pymodule_export]
    use super::Module;
}
