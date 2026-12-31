//! How many requests may be on their way to Python at once. Every one takes a socket of this machine, and the machine has
//! only so many: without a limit a stranger could use them all up.

use std::{
    collections::HashMap,
    net::{IpAddr, Ipv6Addr},
    pin::Pin,
    sync::{Arc, Mutex, MutexGuard, PoisonError},
    task::{Context, Poll},
};

use bytes::Bytes;
use hyper::body::{Body, Frame, SizeHint};

use crate::body::ResponseBody;

/// An open page holds a few: its sockets, its streams and whatever it loads right now.
const ALL: usize = 1024;
const ONE_CALLER: usize = 128;
/// Kept for the question whether the server is alive: whoever asks it restarts a server that does not answer.
const HEALTH: usize = 16;

#[derive(Clone)]
pub struct Gate {
    inside: Arc<Mutex<Inside>>,
    all: usize,
    one_caller: usize,
}

#[derive(Default)]
struct Inside {
    all: usize,
    by_caller: HashMap<IpAddr, usize>,
}

/// The place of one request, or of one WebSocket for as long as it is open. Given back when dropped.
pub struct Place {
    gate: Gate,
    caller: Option<IpAddr>,
}

impl Default for Gate {
    fn default() -> Self {
        Self::new(ALL, ONE_CALLER)
    }
}

impl Gate {
    /// The places that only `/health` may take, once it finds no other.
    pub fn for_health() -> Self {
        Self::new(HEALTH, HEALTH)
    }

    pub fn new(all: usize, one_caller: usize) -> Self {
        Self {
            inside: Arc::default(),
            all,
            one_caller,
        }
    }

    /// `None` when there is no room.
    pub fn enter(&self, caller: IpAddr) -> Option<Place> {
        let caller = (!may_be_a_proxy(caller)).then(|| visitor(caller));
        let mut inside = self.lock();
        if inside.all >= self.all {
            return None;
        }
        if let Some(caller) = caller {
            let count = inside.by_caller.entry(caller).or_default();
            if *count >= self.one_caller {
                return None;
            }
            *count += 1;
        }
        inside.all += 1;
        Some(Place {
            gate: self.clone(),
            caller,
        })
    }

    fn lock(&self) -> MutexGuard<'_, Inside> {
        self.inside.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

impl Drop for Place {
    fn drop(&mut self) {
        let mut inside = self.gate.lock();
        inside.all -= 1;
        if let Some(caller) = self.caller
            && let Some(count) = inside.by_caller.get_mut(&caller)
        {
            *count -= 1;
            if *count == 0 {
                inside.by_caller.remove(&caller);
            }
        }
    }
}

/// Loopback, private and shared (100.64.0.0/10) addresses, much as `PROXY_NETS` in `server/security_log.py`: a tunnel or a reverse proxy there speaks
/// for everybody behind it, so a limit for one caller would hit them all.
fn may_be_a_proxy(address: IpAddr) -> bool {
    match address.to_canonical() {
        IpAddr::V4(v4) => {
            let [a, b, ..] = v4.octets();
            v4.is_loopback() || v4.is_private() || (a == 100 && b & 0xc0 == 64)
        }
        IpAddr::V6(v6) => v6.is_loopback() || v6.is_unique_local(),
    }
}

/// Who counts as one caller: an IPv4 address or an IPv6 /64, as in `server/login_guard.py`.
pub fn visitor(address: IpAddr) -> IpAddr {
    match address {
        IpAddr::V6(v6) if v6.to_ipv4_mapped().is_none() => {
            IpAddr::V6(Ipv6Addr::from_bits(v6.to_bits() & (u128::MAX << 64)))
        }
        other => other,
    }
}

/// An answer that keeps its place until its last byte is gone.
pub struct Held {
    body: ResponseBody,
    _place: Place,
}

impl Held {
    pub fn new(body: ResponseBody, place: Place) -> Self {
        Self {
            body,
            _place: place,
        }
    }
}

impl Body for Held {
    type Data = Bytes;
    type Error = hyper::Error;

    fn poll_frame(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
    ) -> Poll<Option<Result<Frame<Bytes>, hyper::Error>>> {
        Pin::new(&mut self.body).poll_frame(cx)
    }

    fn is_end_stream(&self) -> bool {
        self.body.is_end_stream()
    }

    fn size_hint(&self) -> SizeHint {
        self.body.size_hint()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ip(text: &str) -> IpAddr {
        text.parse().unwrap()
    }

    #[test]
    fn one_caller_cannot_take_every_place() {
        let gate = Gate::new(3, 2);
        let places = [gate.enter(ip("192.0.2.1")), gate.enter(ip("192.0.2.1"))];
        assert!(places.iter().all(Option::is_some));
        assert!(gate.enter(ip("192.0.2.1")).is_none());
        assert!(gate.enter(ip("192.0.2.2")).is_some());
        drop(places);
        assert!(gate.enter(ip("192.0.2.1")).is_some());
        assert!(gate.lock().by_caller.is_empty());
        assert_eq!(gate.lock().all, 0);
    }

    #[test]
    fn the_limit_for_all_holds_for_a_proxy_too() {
        let gate = Gate::new(3, 1);
        for proxy in [
            "127.0.0.1",
            "10.0.0.7",
            "100.100.1.1",
            "::ffff:172.17.0.1",
            "fd00::1",
        ] {
            let places: Vec<_> = (0..4).filter_map(|_| gate.enter(ip(proxy))).collect();
            assert_eq!(places.len(), 3, "{proxy}");
        }
    }

    #[test]
    fn a_public_address_never_has_all_places() {
        let gate = Gate::default();
        let places: Vec<_> = (0..ALL)
            .map_while(|_| gate.enter(ip("100.128.0.1")))
            .collect();
        assert_eq!(places.len(), ONE_CALLER);
        assert!(gate.enter(ip("192.0.2.2")).is_some());
    }

    #[test]
    fn an_ipv6_network_is_one_caller() {
        let gate = Gate::new(9, 1);
        let _place = gate.enter(ip("2001:db8::1")).unwrap();
        assert!(gate.enter(ip("2001:db8::2")).is_none());
        assert!(gate.enter(ip("2001:db8:0:1::1")).is_some());
    }
}
