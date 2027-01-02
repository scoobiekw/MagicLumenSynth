//! What a frame draws: lumensynth/graph.py's, routers.py's and on_air.py's questions, answered afresh each frame.
//!
//! Nothing here is kept from one frame to the next, so nothing can go stale: the whole patch is asked in less
//! time than the Python walk takes to ask one instance. An instance is its place in the patch (a slot), an
//! output its place among all the outputs (instance by instance), and a key of what is read (on_air._key) is a
//! slot, or for one output of a Matrix the number of slots plus the output.

use std::sync::Arc;

use crate::params::Val;

pub type Slot = usize;
pub type Out = usize;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Router {
    No,
    Bus,
    Matrix,
}

/// An input port, or a field-driven parameter (they come after the inputs).
#[derive(Clone, Debug)]
pub struct PortDef {
    pub input: bool,
    /// A grown port: an unwired one is passed over where its module cuts.
    pub row: bool,
    /// manifest "unread": (parameter, its port if it is field-driven, low, high).
    pub unread: Option<(usize, Option<usize>, f64, f64)>,
    /// What must hold for the module to cut to this input: (parameter, its port, the values allowed).
    pub cuts: Vec<(Option<usize>, Option<usize>, Vec<f64>)>,
}

/// Whether an output's wire carries a phase pair.
#[derive(Clone, Debug)]
pub enum Pair {
    Always(bool),
    On(usize, Vec<usize>),
}

#[derive(Clone, Debug)]
pub struct OutDef {
    pub picture: bool,
    pub kind: i64,
    pub pair: Pair,
    /// A Router's: the parameter that says which input it shows.
    pub shows: Option<usize>,
    /// Of a Bus router's Preview bus (routers.KEPT_PREVIEWED).
    pub kept: bool,
}

/// A manifest as far as the walk decides by it.
#[derive(Clone, Debug)]
pub struct ModuleDef {
    pub missing: bool,
    pub bypass: Option<usize>,
    pub mix: Option<usize>,
    pub rests: Option<(usize, f64)>,
    pub neutral: Vec<(usize, Option<usize>, f64)>,
    pub neutral_rates: Vec<usize>,
    pub half: Option<usize>,
    pub cuts: bool,
    pub ports: Vec<PortDef>,
    pub outputs: Vec<OutDef>,
    pub main_input: Option<usize>,
    pub router: Router,
    /// A Router's port of each input number (0: none).
    pub numbered: Vec<Option<usize>>,
    pub keep: Option<usize>,
    pub has_unread: bool,
}

/// How an Output says whether it sends (services.SendService.sends).
#[derive(Clone, Copy, Debug)]
pub enum Sends {
    No,
    Always,
    On(usize),
}

/// What a Viewer follows (viewers.shows), as its targets say.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Viewer {
    No,
    Wire,
    Chosen,
    Output(Slot),
}

/// An instance's place in the patch: what stays as it is until the graph is another.
#[derive(Clone, Debug)]
pub struct Place {
    pub wires: Vec<Option<Out>>,
    /// The ports a feedback wire comes into (Graph.feedback).
    pub closing: Vec<usize>,
    pub looped: bool,
    /// The instances that the feedback wires leaving it come into.
    pub fed_back: Vec<Slot>,
    pub sends: Sends,
    pub watched: bool,
    pub first_out: Out,
    /// The ports its pass samples, in texture-unit order.
    pub samplers: Vec<usize>,
}

/// What an instance says of itself this frame.
#[derive(Clone, Debug, Default)]
pub struct Facts {
    pub error: bool,
    pub refused: bool,
    pub bypassed: bool,
    pub still: bool,
    pub halved: bool,
    pub neutral: bool,
    pub cut: Option<usize>,
    pub selected: Vec<Option<usize>>,
    pub keeps: bool,
    pub unread: Vec<bool>,
    pub pairs: Vec<bool>,
    pub sends: bool,
}

impl Facts {
    /// The facts of an instance whose values (Graph.values) are `now`; `own` is the same without what follows
    /// the host, and `speed` a rate's speed as modulated.
    pub fn of(&mut self, m: &ModuleDef, place: &Place, now: &[Val], own: &[Val], speed: impl Fn(usize) -> f64) {
        let wired = |port: Option<usize>| port.is_some_and(|p| place.wires[p].is_some());
        self.bypassed = m.missing || m.bypass.is_some_and(|i| own[i].truthy());
        self.still =
            m.mix.is_some_and(|i| own[i].number() <= 0.0 || m.rests.is_some_and(|(r, low)| own[r].number() <= low));
        self.halved = !self.error && m.half.is_some_and(|i| own[i].truthy());
        self.neutral = m.mix.is_some()
            && !m.neutral.is_empty()
            && !self.halved
            && m.neutral.iter().all(|(i, port, at)| now[*i].number() == *at && !wired(*port))
            && !m.neutral_rates.iter().any(|i| speed(*i) != 0.0);
        self.unread.clear();
        if m.has_unread {
            let out = |p: &PortDef| p.unread.is_some_and(|(i, _, low, high)| (low..=high).contains(&now[i].number()));
            self.unread.extend(m.ports.iter().map(out));
        }
        self.cut = if m.cuts { self.cut_to(m, place, now) } else { None };
        self.pairs.clear();
        self.pairs.extend(m.outputs.iter().map(|o| match &o.pair {
            Pair::Always(pair) => *pair,
            Pair::On(i, places) => matches!(now[*i], Val::Pick(n) if places.contains(&n)),
        }));
        self.keeps = m.keep.is_none_or(|i| now[i].truthy());
        self.sends = match place.sends {
            Sends::No => false,
            Sends::Always => true,
            Sends::On(i) => now[i].truthy(),
        };
    }

    /// Manifest.cut_to.
    fn cut_to(&self, m: &ModuleDef, place: &Place, now: &[Val]) -> Option<usize> {
        let mut left = None;
        for (n, port) in m.ports.iter().enumerate().take_while(|(_, p)| p.input) {
            if let Some((_, by, _, _)) = port.unread
                && by.is_none_or(|p| place.wires[p].is_none())
                && self.unread[n]
            {
                continue;
            }
            if place.wires[n].is_none() {
                if port.row {
                    continue;
                }
                return None;
            }
            if left.is_some() {
                return None;
            }
            left = Some(n);
        }
        let holds = |(param, by, allowed): &(Option<usize>, Option<usize>, Vec<f64>)| {
            param.is_some_and(|i| allowed.contains(&now[i].number())) && by.is_none_or(|p| place.wires[p].is_none())
        };
        left.filter(|n| m.ports[*n].cuts.iter().all(holds))
    }

    /// routers.selected, `filter` a Matrix's (the input numbers its Filter leaves out of an output) and `routed`
    /// what is routed to an output whatever moves it.
    pub fn select(&mut self, m: &ModuleDef, now: &[Val], routed: &[Val], filter: &[(usize, Vec<i64>)]) {
        self.selected.clear();
        for (o, out) in m.outputs.iter().enumerate() {
            let mut n = out.shows.map_or(0, |i| now[i].number().round_ties_even() as i64);
            if let (Some(i), Some((_, off))) = (out.shows, filter.iter().find(|(at, _)| *at == o)) {
                let own = routed[i].number().round_ties_even() as i64;
                if n >= 1 && n != own && off.contains(&n) {
                    n = own;
                }
            }
            self.selected.push(usize::try_from(n).ok().and_then(|n| m.numbered.get(n).copied().flatten()));
        }
    }
}

/// What an Output sends, and the way there (on_air.sent): (slot, its output or None for every one) and the
/// (port, wire) each takes its picture from.
pub type Sent = Vec<((Slot, Option<Out>), Vec<(usize, Out)>)>;

/// A frame's answers, worked out as they are asked.
#[derive(Default)]
pub struct Answers {
    resting: Vec<Option<bool>>,
    through: Vec<Option<Option<Out>>>,
    cutting: Vec<Out>,
    pub live: Vec<bool>,
    pub shown: Vec<bool>,
    pub sent: Sent,
}

impl Answers {
    pub fn clear(&mut self, slots: usize, outs: usize) {
        self.resting.clear();
        self.resting.resize(slots, None);
        self.through.clear();
        self.through.resize(outs, None);
        self.cutting.clear();
    }
}

/// The patch as it is this frame.
#[derive(Default)]
pub struct Patch {
    pub modules: Vec<Arc<ModuleDef>>,
    pub places: Vec<Place>,
    pub facts: Vec<Facts>,
    pub viewers: Vec<Viewer>,
    /// The instance each output is of.
    pub owner: Vec<Slot>,
    /// The outputs read by a wire or Graph.read (Graph.read_out), and those drawn (Graph.watched).
    pub read_out: Vec<bool>,
    pub watched: Vec<bool>,
    pub chosen: Option<Out>,
}

impl Patch {
    pub fn output(&self, out: Out) -> (Slot, usize) {
        let slot = self.owner[out];
        (slot, out - self.places[slot].first_out)
    }

    fn main_wire(&self, slot: Slot) -> Option<Out> {
        self.modules[slot].main_input.and_then(|p| self.places[slot].wires[p])
    }

    /// Graph._describe: (its place among the outputs' kinds, whether it is a pair, whether it is a picture).
    pub fn describe(&self, out: Out) -> (i64, bool, bool) {
        let (mut out, mut seen) = (out, Vec::new());
        loop {
            let (slot, o) = self.output(out);
            if o == 0
                && (self.facts[slot].error || self.facts[slot].refused)
                && let Some(wire) = self.main_wire(slot)
                && !seen.contains(&out)
            {
                seen.push(out);
                out = wire;
                continue;
            }
            let def = &self.modules[slot].outputs[o];
            return (def.kind, self.facts[slot].pairs[o], def.picture);
        }
    }

    /// Graph._draws_picture.
    fn draws_picture(&self, wired: Out) -> bool {
        let (mut wired, mut seen) = (Some(wired), Vec::new());
        while let Some(out) = wired {
            if seen.contains(&out) {
                return false;
            }
            let (slot, o) = self.output(out);
            if !self.facts[slot].bypassed {
                return self.describe(out).2;
            }
            seen.push(out);
            let main = self.modules[slot].main_input;
            if o != 0 || main.is_none_or(|p| self.places[slot].closing.contains(&p)) {
                return false;
            }
            wired = self.main_wire(slot);
        }
        false
    }

    /// Graph._loop_bound.
    fn loop_bound(&self, slot: Slot) -> bool {
        let place = &self.places[slot];
        !place.closing.is_empty() || place.fed_back.iter().any(|i| self.facts[*i].bypassed)
    }

    /// Graph.resting.
    pub fn resting(&self, a: &mut Answers, slot: Slot) -> bool {
        if let Some(found) = a.resting[slot] {
            return found;
        }
        let (m, place, f) = (&*self.modules[slot], &self.places[slot], &self.facts[slot]);
        let found = m.mix.is_some()
            && !f.error
            && !self.loop_bound(slot)
            && (f.still || (!place.looped && f.neutral))
            && place.wires.first().copied().flatten().is_some_and(|wired| self.draws_picture(wired))
            && !(1..m.outputs.len()).any(|o| self.read_out[place.first_out + o]);
        a.resting[slot] = Some(found);
        found
    }

    /// Graph.cuts_to.
    pub fn cuts_to(&self, slot: Slot) -> Option<usize> {
        let (place, f) = (&self.places[slot], &self.facts[slot]);
        if f.error || place.looped || f.halved {
            return None;
        }
        f.cut.filter(|p| place.wires[*p].is_some_and(|wired| self.draws_picture(wired)))
    }

    /// Graph.passes_through.
    fn passes_through(&self, a: &mut Answers, slot: Slot) -> bool {
        self.facts[slot].bypassed || self.resting(a, slot)
    }

    /// Graph.through: remembered only where no cut is being worked out, as there.
    pub fn through(&self, a: &mut Answers, source: Out) -> Option<Out> {
        if !a.cutting.is_empty() {
            return self.through_now(a, source);
        }
        if let Some(found) = a.through[source] {
            return found;
        }
        let found = self.through_now(a, source);
        a.through[source] = Some(found);
        found
    }

    fn through_now(&self, a: &mut Answers, source: Out) -> Option<Out> {
        let (mut source, mut seen) = (Some(source), Vec::new());
        while let Some(out) = source {
            if seen.contains(&out) {
                return None;
            }
            let (slot, o) = self.output(out);
            let wires = &self.places[slot].wires;
            source = if self.passes_through(a, slot) {
                if o == 0 { self.main_wire(slot) } else { None }
            } else if self.modules[slot].router != Router::No && !self.facts[slot].error {
                match self.cut(a, slot, o) {
                    Cut::Draws => return Some(out),
                    Cut::To(wired) => wired,
                }
            } else {
                match self.cuts_to(slot) {
                    None => return Some(out),
                    Some(port) => wires[port],
                }
            };
            seen.push(out);
        }
        None
    }

    /// Graph._cut.
    pub fn cut(&self, a: &mut Answers, slot: Slot, o: usize) -> Cut {
        let place = &self.places[slot];
        let Some(port) = self.facts[slot].selected[o] else {
            return Cut::To(None);
        };
        let Some(wired) = place.wires[port] else {
            return Cut::To(None);
        };
        let out = place.first_out + o;
        if place.closing.contains(&port) || a.cutting.contains(&out) {
            return Cut::Draws;
        }
        a.cutting.push(out);
        let shown = self.through(a, wired);
        a.cutting.pop();
        if shown.is_none_or(|s| self.describe(s).2) { Cut::To(Some(wired)) } else { Cut::Draws }
    }

    /// Whether an instance that runs has no pass of its own (Graph._run), but for a Matrix, whose drawn
    /// outputs depend on what reads them (Graph._port_draws): that one is asked as its turn comes.
    pub fn no_pass(&self, a: &mut Answers, slot: Slot) -> bool {
        let (m, place) = (&*self.modules[slot], &self.places[slot]);
        m.outputs.is_empty()
            || self.passes_through(a, slot)
            || (m.router == Router::Bus
                && !self.facts[slot].error
                && (0..m.outputs.len())
                    .all(|o| !self.watched[place.first_out + o] || matches!(self.cut(a, slot, o), Cut::To(_))))
            || self.cuts_to(slot).is_some()
    }

    // ---------------------------------------------------------------- on_air.py
    /// Each (port, wire) an instance reads at its output `o` (None: every one): on_air._read_wires.
    fn read_wires(&self, a: &mut Answers, slot: Slot, o: Option<usize>, each: &mut dyn FnMut(usize, Out)) {
        let (m, place, f) = (&*self.modules[slot], &self.places[slot], &self.facts[slot]);
        if self.viewers[slot] != Viewer::No {
            if let Some(out) = self.viewed(slot) {
                each(0, out);
            }
            return;
        }
        if self.passes_through(a, slot) {
            if let (Some(port), Some(out)) = (m.main_input, self.main_wire(slot)) {
                each(port, out);
            }
            return;
        }
        for (port, wire) in place.wires.iter().enumerate() {
            let Some(out) = *wire else { continue };
            let read = if m.router == Router::No {
                !f.unread.get(port).copied().unwrap_or(false)
            } else if !m.ports[port].input {
                true
            } else if m.router == Router::Matrix && o.is_some() {
                o.is_some_and(|o| f.selected[o] == Some(port))
            } else {
                m.outputs.iter().zip(&f.selected).any(|(def, at)| *at == Some(port) && (f.keeps || !def.kept))
            };
            if read {
                each(port, out);
            }
        }
    }

    /// viewers.shows.
    fn viewed(&self, slot: Slot) -> Option<Out> {
        match self.viewers[slot] {
            Viewer::No => None,
            Viewer::Chosen => self.chosen,
            Viewer::Output(of) => {
                if self.modules[of].ports.first().is_some_and(|p| p.input) {
                    self.places[of].wires[0]
                } else {
                    None
                }
            }
            Viewer::Wire => self.places[slot].wires[0],
        }
    }

    /// The wires read there, with what a Bus router whose Preview bus only selects shows, through any such
    /// Bus routers in a row (on_air._reads).
    fn reads(&self, a: &mut Answers, slot: Slot, o: Option<usize>, found: &mut Vec<Out>) {
        self.read_wires(a, slot, o, &mut |_, out| found.push(out));
        for n in 0..found.len() {
            let mut wire = self.behind(found[n]);
            while let Some(out) = wire.filter(|out| !found.contains(out)) {
                found.push(out);
                wire = self.behind(out);
            }
        }
    }

    /// routers.behind.
    fn behind(&self, out: Out) -> Option<Out> {
        let (slot, o) = self.output(out);
        if !self.modules[slot].outputs[o].kept || self.facts[slot].keeps {
            return None;
        }
        self.facts[slot].selected[o].and_then(|port| self.places[slot].wires[port])
    }

    /// on_air._key.
    fn key(&self, out: Out) -> usize {
        let slot = self.owner[out];
        if self.modules[slot].router == Router::Matrix { self.places.len() + out } else { slot }
    }

    /// on_air._upstream, into `found` (a place for each key).
    fn upstream(&self, a: &mut Answers, todo: &mut Vec<usize>, found: &mut Vec<bool>) {
        let slots = self.places.len();
        found.clear();
        found.resize(slots + self.owner.len(), false);
        let mut wires = Vec::new();
        while let Some(key) = todo.pop() {
            if std::mem::replace(&mut found[key], true) {
                continue;
            }
            let (slot, o) = if key < slots {
                (key, None)
            } else {
                let (slot, o) = self.output(key - slots);
                (slot, Some(o))
            };
            wires.clear();
            self.reads(a, slot, o, &mut wires);
            todo.extend(wires.iter().map(|w| self.key(*w)).filter(|k| !found[*k]));
        }
    }

    /// What is on air (on_air.live_outputs), what is shown as well (previewed_outputs of `watching`), and
    /// what an Output sends (on_air.sent).
    pub fn on_air(&self, a: &mut Answers, watching: &[Slot]) {
        let slots = self.places.len();
        let outputs = || (0..slots).filter(|i| self.facts[*i].sends);
        let mut todo: Vec<usize> = outputs().chain((0..slots).filter(|i| self.places[*i].watched)).collect();
        let mut found = std::mem::take(&mut a.live);
        self.upstream(a, &mut todo, &mut found);
        a.live = found;
        todo.clear();
        todo.extend(watching);
        for slot in 0..slots {
            let (m, f, place) = (&*self.modules[slot], &self.facts[slot], &self.places[slot]);
            if m.router != Router::Bus || !f.keeps {
                continue;
            }
            for (_, port) in m.outputs.iter().zip(&f.selected).filter(|(def, _)| def.kept) {
                todo.extend(port.and_then(|p| place.wires[p]).map(|w| self.key(w)));
            }
        }
        let mut found = std::mem::take(&mut a.shown);
        self.upstream(a, &mut todo, &mut found);
        for (shown, live) in found.iter_mut().zip(&a.live) {
            *shown |= live;
        }
        a.shown = found;
        let mut sent = std::mem::take(&mut a.sent);
        sent.clear();
        let mut seen = vec![false; slots + self.owner.len()];
        let mut todo: Vec<(Slot, Option<Out>)> = outputs().map(|i| (i, None)).collect();
        while let Some((slot, out)) = todo.pop() {
            if std::mem::replace(&mut seen[out.map_or(slot, |o| slots + o)], true) {
                continue;
            }
            let feeds = self.feeds(a, slot, out);
            todo.extend(feeds.iter().map(|(_, w)| (self.owner[*w], Some(*w))));
            sent.push(((slot, out), feeds));
        }
        a.sent = sent;
    }

    /// on_air._feeds.
    fn feeds(&self, a: &mut Answers, slot: Slot, out: Option<Out>) -> Vec<(usize, Out)> {
        let (m, place, f) = (&*self.modules[slot], &self.places[slot], &self.facts[slot]);
        if self.viewers[slot] != Viewer::No {
            return Vec::new();
        }
        if self.passes_through(a, slot) {
            return m.main_input.zip(self.main_wire(slot)).into_iter().collect();
        }
        let wires = place.wires.iter().enumerate().filter_map(|(port, w)| w.map(|w| (port, w)));
        if m.router == Router::No {
            return wires.filter(|(port, _)| !f.unread.get(*port).copied().unwrap_or(false)).collect();
        }
        let shows = |port: usize| match out {
            None => f.selected.contains(&Some(port)),
            Some(out) => f.selected[out - place.first_out] == Some(port),
        };
        wires.filter(|(port, _)| !m.ports[*port].input || shows(*port)).collect()
    }
}

/// What a Router's output is read as (Graph._cut): what is wired into the input it shows (None: nothing), or
/// its own pass.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Cut {
    To(Option<Out>),
    Draws,
}
