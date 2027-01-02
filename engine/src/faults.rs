//! Faults put in on purpose, to see that tools/walk_compare.py and the tests find them: built only with
//! `tools/build_engine.py --faults`, never into the app. LUMEN_FAULT names one: a fact that stays what it was when
//! it was first asked, or a part of a hold key, a uniform or a value that isn't looked at.

use std::sync::OnceLock;

use crate::walk::{Facts, Viewer};

fn named() -> &'static str {
    static FAULT: OnceLock<String> = OnceLock::new();
    FAULT.get_or_init(|| std::env::var("LUMEN_FAULT").unwrap_or_default())
}

pub fn is(name: &str) -> bool {
    named() == name
}

/// What each instance first said, and whom each Viewer first followed.
#[derive(Default)]
pub struct First {
    facts: Vec<Facts>,
    viewers: Vec<Viewer>,
}

impl First {
    pub fn spoil(&mut self, facts: &mut [Facts], viewers: &mut [Viewer]) {
        if self.facts.len() != facts.len() {
            (self.facts, self.viewers) = (facts.to_vec(), viewers.to_vec());
        }
        for (now, was) in facts.iter_mut().zip(&self.facts) {
            match named() {
                "bypassed" => now.bypassed = was.bypassed,
                "still" => now.still = was.still,
                "neutral" => now.neutral = was.neutral,
                "halved" => now.halved = was.halved,
                "cut" => now.cut = was.cut,
                "selected" => now.selected.clone_from(&was.selected),
                "keeps" => now.keeps = was.keeps,
                "unread" => now.unread.clone_from(&was.unread),
                "pairs" => now.pairs.clone_from(&was.pairs),
                "sends" => now.sends = was.sends,
                "error" => now.error = was.error,
                "refused" => now.refused = was.refused,
                _ => {}
            }
        }
        if is("follows") {
            viewers.copy_from_slice(&self.viewers);
        }
    }
}
