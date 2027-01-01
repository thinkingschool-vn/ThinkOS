//! When Python is started again.

use std::time::Duration;

/// When to start again, and when to stop trying.
#[derive(Debug, Clone)]
pub struct RestartPolicy {
    pub first_delay: Duration,
    pub longest_delay: Duration,
    /// This many crashes within `window` are followed by a new start. One more is the end. The same number of starts in a
    /// row may fail to get ready, however long each of them takes.
    pub crashes: usize,
    pub window: Duration,
    /// How long Python may take to end by itself.
    pub stop_timeout: Duration,
    /// How long Python may take to get ready. Long: the first start on a slow disk compiles everything, and a large
    /// data folder may have to be converted.
    pub ready_timeout: Duration,
    /// How often the log says that Python is still not ready.
    pub say_starting: Duration,
}

impl Default for RestartPolicy {
    fn default() -> Self {
        Self {
            first_delay: Duration::from_secs(1),
            longest_delay: Duration::from_secs(8),
            crashes: 5,
            window: Duration::from_secs(5 * 60),
            stop_timeout: Duration::from_secs(10),
            ready_timeout: Duration::from_secs(30 * 60),
            say_starting: Duration::from_secs(60),
        }
    }
}

impl RestartPolicy {
    pub(super) fn delay(&self, crash: usize) -> Duration {
        let doublings = u32::try_from(crash.saturating_sub(1)).unwrap_or(u32::MAX);
        self.first_delay
            .saturating_mul(2_u32.saturating_pow(doublings))
            .min(self.longest_delay)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn delays_double_up_to_the_longest() {
        let policy = RestartPolicy::default();
        let seconds: Vec<_> = (1..=5).map(|n| policy.delay(n).as_secs()).collect();
        assert_eq!(seconds, [1, 2, 4, 8, 8]);
        assert_eq!(policy.delay(usize::MAX).as_secs(), 8);
    }
}
