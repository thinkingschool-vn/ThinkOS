//! `_LapGuard`: the brake for a model that asks for the same thing round after round.

use std::collections::BTreeSet;
use std::collections::VecDeque;
use std::hash::{DefaultHasher, Hash, Hasher};

const WARN_AT: u32 = 3;
const STOP_AT: u32 = 5;
/// The same call with a changing answer waits for real work, but not for ever.
const STOP_POLLING_AT: u32 = 30;
const WARN_POLLING_AT: u32 = STOP_POLLING_AT - 5;
const CYCLE_REPEATS: usize = 4;
const ROUNDS_KEPT: usize = 12;

#[derive(Clone, PartialEq, Eq)]
struct Round {
    /// Name and arguments of every call, in order of name.
    calls: Vec<(String, String)>,
    results: u64,
}

#[derive(Default)]
pub struct Guard {
    same: u32,
    polling: u32,
    rounds: VecDeque<Round>,
}

impl Guard {
    pub fn record<'a>(
        &mut self,
        mut calls: Vec<(String, String)>,
        results: impl Iterator<Item = &'a str>,
    ) {
        calls.sort();
        let mut hasher = DefaultHasher::new();
        results.for_each(|result| result.hash(&mut hasher));
        let round = Round {
            calls,
            results: hasher.finish(),
        };
        match self.rounds.back() {
            Some(last) if last.calls == round.calls && last.results != round.results => {
                self.polling += 1;
                self.same = 1;
            }
            Some(last) if last.calls == round.calls => self.same += 1,
            _ => {
                self.same = 1;
                self.polling = 0;
            }
        }
        self.rounds.push_back(round);
        if self.rounds.len() > ROUNDS_KEPT {
            self.rounds.pop_front();
        }
    }

    fn cycling(&self) -> bool {
        [2, 3].into_iter().any(|period| {
            let Some(start) = self.rounds.len().checked_sub(period * CYCLE_REPEATS) else {
                return false;
            };
            let tail = || self.rounds.iter().skip(start);
            let repeats = tail().zip(tail().skip(period)).all(|(a, b)| a == b);
            repeats
                && tail()
                    .take(period)
                    .any(|round| round != &self.rounds[start])
        })
    }

    /// What the model reads at the end of the last result, or nothing.
    pub fn warning(&self) -> String {
        if self.polling == WARN_POLLING_AT {
            return format!(
                "\n\n⚠ [ThinkOS] Bạn đã gọi lại đúng lời gọi này {} lần để chờ một việc \
                 đang chạy. Nếu việc còn lâu, hãy chuyển nó chạy nền (javis_job op=then) rồi trả lời \
                 người dùng thay vì ngồi chờ tiếp.",
                self.polling
            );
        }
        if self.same != WARN_AT {
            return String::new();
        }
        format!(
            "\n\n⚠ [ThinkOS] Bạn vừa gọi đúng tool này với đúng tham số này {WARN_AT} vòng \
             liên tiếp - kết quả sẽ không đổi. ĐỪNG gọi lại nữa: trả lời ngay bằng dữ liệu \
             đã có, hoặc đổi tham số nếu thật sự cần dữ liệu khác."
        )
    }

    pub fn stuck(&self) -> bool {
        self.same >= STOP_AT || self.polling >= STOP_POLLING_AT || self.cycling()
    }

    pub fn describe(&self) -> String {
        let (how, rounds) = if self.polling >= STOP_POLLING_AT {
            (format!("polled {} times in a row", self.polling), 1)
        } else if self.same >= STOP_AT {
            (format!("same call {} times in a row", self.same), 1)
        } else {
            ("the same cycle of calls".to_owned(), 3)
        };
        let names: BTreeSet<&str> = self
            .rounds
            .iter()
            .rev()
            .take(rounds)
            .flat_map(|round| round.calls.iter().map(|(name, _)| name.as_str()))
            .collect();
        let names = names.into_iter().collect::<Vec<_>>().join(", ");
        format!("{} ({how})", if names.is_empty() { "?" } else { &names })
    }
}
