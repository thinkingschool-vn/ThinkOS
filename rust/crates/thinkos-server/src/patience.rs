//! How long to wait for the other end of a connection.

use std::{
    future::Future,
    pin::Pin,
    sync::Weak,
    task::{Context, Poll, ready},
    time::Duration,
};

use tokio::time::{Instant, Sleep, sleep};

use crate::{
    gate::Seat,
    room::{Latecomer, Room},
};

/// Bytes a second that earn a caller more time. Slower than any real line, several requests side by side included.
const SLOWEST: f64 = 1024.0;
/// How often a caller who is slower than usual is looked at.
const LOOK_AGAIN: Duration = Duration::from_secs(1);

/// Ends when nothing moves for too long, or when so little moves that it only serves to keep a place. As long as there is
/// room for others, that is hardly ever.
pub struct Patience {
    room: Room,
    usual_pause: Duration,
    /// Runs only while this side is ready to go on and the other one is not.
    waiting: Option<(Instant, Pin<Box<Sleep>>)>,
    /// All the time the other side was waited for, and what came of it.
    waited: Duration,
    moved: u64,
    /// Since when the other side is slower than usual.
    late_since: Option<Instant>,
    late: Option<Latecomer>,
}

impl Patience {
    pub fn new(room: &Room, usual_pause: Duration) -> Self {
        Self {
            room: room.clone(),
            usual_pause,
            waiting: None,
            waited: Duration::ZERO,
            moved: 0,
            late_since: None,
            late: None,
        }
    }

    /// The other side took or sent `bytes`.
    pub fn moved(&mut self, bytes: usize) {
        if let Some((since, _)) = self.waiting.take() {
            self.waited += since.elapsed();
        }
        self.moved += bytes as u64;
        self.late = None;
        if !self.time_left().is_zero() {
            self.late_since = None;
        }
    }

    /// Nothing moves right now. Ready when that has lasted too long. `seats` are the places that would be free then.
    pub fn poll_over(
        &mut self,
        cx: &mut Context<'_>,
        seats: impl Fn() -> Vec<Weak<Seat>>,
    ) -> Poll<()> {
        let left = self.time_left();
        let (_, alarm) = self
            .waiting
            .get_or_insert_with(|| (Instant::now(), Box::pin(sleep(left))));
        loop {
            ready!(alarm.as_mut().poll(cx));
            let since = *self.late_since.get_or_insert_with(Instant::now);
            let late = self
                .late
                .get_or_insert_with(|| self.room.late(since, seats()));
            let longest = self.room.limits().longest_pause;
            if since.elapsed() + self.usual_pause >= longest || late.has_to_leave() {
                return Poll::Ready(());
            }
            alarm.as_mut().reset(Instant::now() + LOOK_AGAIN);
        }
    }

    fn time_left(&self) -> Duration {
        let earned = Duration::from_secs_f64(self.moved as f64 / SLOWEST);
        (self.usual_pause + earned)
            .saturating_sub(self.waited)
            .min(self.usual_pause)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{gate::Place, limits::Limits};
    use std::future::poll_fn;

    const PAUSE: Duration = Duration::from_secs(300);

    /// A server with one caller in it, and with room for one or for more.
    fn patience(is_full: bool) -> (Patience, Option<Place>) {
        let requests = if is_full { 1 } else { 4 };
        let room = Room::new(Limits {
            requests,
            ..Limits::default()
        });
        let place = room.requests().enter(None);
        (Patience::new(&room, PAUSE), place)
    }

    /// Waits for `pause` and says whether the patience lasted.
    async fn lasts(patience: &mut Patience, pause: Duration) -> bool {
        let over = poll_fn(|cx| patience.poll_over(cx, Vec::new));
        tokio::time::timeout(pause, over).await.is_err()
    }

    #[tokio::test(start_paused = true)]
    async fn a_slow_phone_may_take_hours() {
        let (mut patience, _place) = patience(true);
        // 128 KiB at a time over a line of 2 KiB a second.
        for _ in 0..500 {
            assert!(lasts(&mut patience, Duration::from_secs(64)).await);
            patience.moved(128 * 1024);
        }
    }

    #[tokio::test(start_paused = true)]
    async fn silence_with_nothing_to_send_costs_nothing() {
        let (mut patience, _place) = patience(true);
        for _ in 0..50 {
            tokio::time::sleep(Duration::from_secs(3600)).await;
            assert!(lasts(&mut patience, Duration::from_secs(1)).await);
            patience.moved(2000);
        }
    }

    #[tokio::test(start_paused = true)]
    async fn a_trickle_ends() {
        let (mut patience, _place) = patience(true);
        let mut rounds = 0;
        while lasts(&mut patience, Duration::from_secs(10)).await {
            patience.moved(10);
            rounds += 1;
            assert!(rounds < 100);
        }
        assert!(rounds > 25, "{rounds}");
    }

    #[tokio::test(start_paused = true)]
    async fn with_room_for_others_a_pause_may_last_an_hour() {
        let (mut patience, _place) = patience(false);
        assert!(lasts(&mut patience, Duration::from_secs(3500)).await);
        // What it takes after that earns it the next pause.
        patience.moved(4 << 20);
        assert!(lasts(&mut patience, Duration::from_secs(3500)).await);
        assert!(!lasts(&mut patience, Duration::from_secs(200)).await);
    }

    #[tokio::test(start_paused = true)]
    async fn a_pause_ends_when_the_place_is_needed() {
        let (mut patience, _place) = patience(false);
        assert!(lasts(&mut patience, 2 * PAUSE).await);
        let _second = patience.room.requests().enter(None);
        assert!(!lasts(&mut patience, 2 * LOOK_AGAIN).await);
    }

    #[tokio::test(start_paused = true)]
    async fn who_has_caught_up_is_not_late_any_more() {
        let (mut patience, _place) = patience(false);
        assert!(lasts(&mut patience, 2 * PAUSE).await);
        patience.moved(1);
        assert!(patience.late_since.is_some() && patience.late.is_none());
        patience.moved(1 << 20);
        assert!(patience.late_since.is_none());
    }
}
