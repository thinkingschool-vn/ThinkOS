//! The places of this server, and who has to leave first when they are needed.

use std::{
    collections::{BTreeMap, HashMap},
    net::IpAddr,
    sync::{Arc, Mutex, MutexGuard, PoisonError, Weak},
    time::Duration,
};

use tokio::time::Instant;

use crate::{
    gate::{Gate, Place, Seat, Share},
    limits::Limits,
    visitor::{Counted, is_near},
};

/// Kept for questions about the health of the server, once there is no other place: whoever asks them starts a server again
/// that does not answer. So many for this machine, and as many for all its neighbours.
const HEALTH_PLACES: usize = 16;
const HEALTH_PLACES_OF_A_NEIGHBOUR: usize = 4;

#[derive(Clone)]
pub struct Room(Arc<Inside>);

struct Inside {
    limits: Limits,
    connections: Gate,
    requests: Gate,
    websockets: Gate,
    late: Mutex<Late>,
}

/// How long a choice of those who have to leave holds. Each of many slow callers asks once a second.
const CHOICE_HOLDS: Duration = Duration::from_millis(500);

/// Callers who are waited for and are slower than usual, by the time since when they are, the slowest first, with the
/// places that each would give back.
#[derive(Default)]
struct Late {
    all: BTreeMap<(Instant, u64), Waiting>,
    next: u64,
    chosen_at: Option<Instant>,
}

struct Waiting {
    seats: Vec<Weak<Seat>>,
    has_to_leave: bool,
    /// It was told to leave, and counts until its places are free, or somebody else would have to go in its stead.
    was_told: bool,
    is_gone: bool,
}

impl Late {
    /// Looks at everybody once. `too_many` is how many have to leave whoever they are.
    fn choose(&mut self, mut too_many: usize) {
        let has_places =
            |waiting: &Waiting| waiting.seats.iter().any(|seat| seat.strong_count() > 0);
        self.all
            .retain(|_, waiting| !waiting.is_gone || has_places(waiting));
        let mut needed: HashMap<Share, usize> = HashMap::new();
        for waiting in self.all.values_mut() {
            waiting.has_to_leave = too_many > 0;
            too_many = too_many.saturating_sub(1);
            for seat in waiting.seats.iter().filter_map(Weak::upgrade) {
                for (share, too_many) in seat.shares() {
                    let left = needed.entry(share).or_insert(too_many);
                    waiting.has_to_leave |= *left > 0;
                    *left = left.saturating_sub(1);
                }
            }
        }
        self.chosen_at = Some(Instant::now());
    }
}

impl Room {
    pub fn new(limits: Limits) -> Self {
        Self(Arc::new(Inside {
            connections: Gate::new(limits.connections, limits.connections_of_one)
                .with_limits_for(limits.connections_of_network, limits.connections_of_near),
            requests: Gate::new(limits.requests, limits.requests_of_one)
                .with_limits_for(limits.requests_of_network, limits.requests_of_near),
            websockets: Gate::new(limits.websockets, limits.websockets_of_one)
                .with_limits_for(limits.websockets_of_network, limits.websockets_of_near),
            late: Mutex::default(),
            limits,
        }))
    }

    pub fn limits(&self) -> &Limits {
        &self.0.limits
    }

    pub fn connections(&self) -> &Gate {
        &self.0.connections
    }

    pub fn requests(&self) -> &Gate {
        &self.0.requests
    }

    /// Apart from the requests: an office with many open tabs still gets its pages.
    pub fn websockets(&self) -> &Gate {
        &self.0.websockets
    }

    /// Whoever has `seats` is slower than usual since `since`, and is waited for until the value is dropped.
    pub fn late(&self, since: Instant, seats: Vec<Weak<Seat>>) -> Latecomer {
        let mut late = self.lock();
        let key = (since, late.next);
        late.next += 1;
        let waiting = Waiting {
            seats,
            has_to_leave: false,
            was_told: false,
            is_gone: false,
        };
        late.all.insert(key, waiting);
        Latecomer {
            room: self.clone(),
            key,
        }
    }

    /// How many would have to go until there is room of every kind.
    fn too_many(&self) -> usize {
        let gates = [self.connections(), self.requests(), self.websockets()];
        gates.map(Gate::too_many).into_iter().max().unwrap_or(0)
    }

    fn lock(&self) -> MutexGuard<'_, Late> {
        self.0.late.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

pub struct Latecomer {
    room: Room,
    key: (Instant, u64),
}

impl Latecomer {
    /// Whether places are needed, by all or by those who share a limit with this caller, and no slower callers are left to
    /// make enough room.
    pub fn has_to_leave(&self) -> bool {
        let mut late = self.room.lock();
        let holds = |at: Instant| at.elapsed() < CHOICE_HOLDS;
        if !late.chosen_at.is_some_and(holds) {
            late.choose(self.room.too_many());
        }
        let Some(waiting) = late.all.get_mut(&self.key) else {
            return false;
        };
        waiting.was_told |= waiting.has_to_leave;
        waiting.has_to_leave
    }
}

impl Drop for Latecomer {
    fn drop(&mut self) {
        let mut late = self.room.lock();
        if let Some(waiting) = late.all.get_mut(&self.key)
            && waiting.was_told
        {
            waiting.is_gone = true;
        } else {
            late.all.remove(&self.key);
        }
    }
}

/// The places for questions about the health of the server.
#[derive(Clone)]
pub struct HealthPlaces {
    here: Gate,
    neighbours: Gate,
}

impl Default for HealthPlaces {
    fn default() -> Self {
        Self {
            here: Gate::new(HEALTH_PLACES, HEALTH_PLACES),
            neighbours: Gate::new(HEALTH_PLACES, HEALTH_PLACES_OF_A_NEIGHBOUR)
                .with_limits_for(HEALTH_PLACES, HEALTH_PLACES_OF_A_NEIGHBOUR),
        }
    }
}

impl HealthPlaces {
    /// `None` for a stranger, and without room.
    pub fn enter(&self, peer: IpAddr) -> Option<Place> {
        let address = peer.to_canonical();
        if address.is_loopback() {
            return self.here.enter(None);
        }
        let neighbour = Counted {
            address,
            is_near: true,
        };
        is_near(address).then(|| self.neighbours.enter(Some(neighbour)))?
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    impl Room {
        /// What was chosen before does not hold any more.
        fn look_again(&self) {
            self.lock().choose(self.too_many());
        }
    }

    #[test]
    fn the_slowest_leave_first_and_only_as_many_as_have_to() {
        let limits = Limits {
            requests: 8,
            ..Limits::default()
        };
        let room = Room::new(limits);
        let now = Instant::now();
        let late =
            [3, 1, 2].map(|minute| room.late(now + Duration::from_secs(60 * minute), vec![]));
        let leaving = || {
            room.look_again();
            [0, 1, 2].map(|who| late[who].has_to_leave())
        };
        let mut places: Vec<_> = (0..3).map(|_| room.requests().enter(None)).collect();
        assert_eq!(leaving(), [false; 3]);
        places.push(room.requests().enter(None));
        assert_eq!(leaving(), [false, true, false]);
        places.push(room.requests().enter(None));
        assert_eq!(leaving(), [false, true, true]);
    }

    #[test]
    fn those_who_share_a_limit_leave_before_it_is_used_up() {
        let limits = Limits {
            requests_of_one: 4,
            ..Limits::default()
        };
        let room = Room::new(limits);
        let now = Instant::now();
        let mut minute = 0;
        // The first one is the slowest.
        let mut enter = |last: u8| {
            minute += 1;
            let visitor = Counted {
                address: [192, 0, 2, last].into(),
                is_near: false,
            };
            let place = room.requests().enter(Some(visitor)).unwrap();
            let since = now + Duration::from_secs(60 * minute);
            (room.late(since, vec![place.seat()]), place)
        };
        let other = enter(2);
        let mut own = vec![enter(1)];
        room.look_again();
        assert!(!own[0].0.has_to_leave());
        own.extend([enter(1), enter(1)]);
        room.look_again();
        let leaving: Vec<_> = own.iter().map(|(late, _)| late.has_to_leave()).collect();
        assert_eq!(leaving, [true, true, false]);
        assert!(!other.0.has_to_leave());
        // Two are on their way out. The third one stays, also while their places are not free yet.
        let stays = own.split_off(2);
        let free: Vec<_> = own
            .into_iter()
            .map(|(late, place)| (drop(late), place))
            .collect();
        room.look_again();
        assert!(!stays[0].0.has_to_leave());
        drop(free);
        room.look_again();
        assert!(!stays[0].0.has_to_leave());
        drop((stays, other));
        // Forgotten as soon as somebody looks.
        room.look_again();
        assert!(room.lock().all.is_empty());
    }

    #[test]
    fn one_look_holds_for_everybody_who_asks_after_it() {
        let room = Room::new(Limits::default());
        let late: Vec<_> = (0..50).map(|_| room.late(Instant::now(), vec![])).collect();
        assert!(!late[0].has_to_leave());
        let chosen_at = room.lock().chosen_at;
        assert!(late.iter().all(|one| !one.has_to_leave()));
        assert_eq!(room.lock().chosen_at, chosen_at);
        std::thread::sleep(CHOICE_HOLDS);
        assert!(!late[0].has_to_leave());
        assert_ne!(room.lock().chosen_at, chosen_at);
    }

    #[test]
    fn this_machine_shares_its_health_places_with_nobody() {
        let places = HealthPlaces::default();
        let enter = |address: &str| places.enter(address.parse().unwrap());
        assert!(enter("192.0.2.1").is_none());
        let one: Vec<_> = (0..9).filter_map(|_| enter("172.17.0.1")).collect();
        assert_eq!(one.len(), HEALTH_PLACES_OF_A_NEIGHBOUR);
        let others = (2..60).filter_map(|n| enter(&format!("192.168.1.{n}")));
        assert_eq!(others.collect::<Vec<_>>().len(), HEALTH_PLACES - one.len());
        let own: Vec<_> = (0..40).filter_map(|_| enter("127.0.0.1")).collect();
        assert_eq!(own.len(), HEALTH_PLACES);
    }
}
