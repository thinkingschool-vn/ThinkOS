//! How many connections there may be, and how many requests may be on their way to Python at once. Every one takes a socket
//! of this machine, and the machine has only so many: without a limit a stranger could use them all up.

use std::{
    collections::HashMap,
    net::IpAddr,
    pin::Pin,
    sync::{Arc, Mutex, MutexGuard, PoisonError, Weak},
    task::{Context, Poll, ready},
};

use bytes::Bytes;
use hyper::body::{Body, Frame, SizeHint};

use crate::{
    body::ResponseBody,
    visitor::{Counted, network, wide_network},
};

#[derive(Clone)]
pub struct Gate {
    inside: Arc<Mutex<Inside>>,
    all: usize,
    one_caller: usize,
    /// For the networks of one owner together, and for an address near this machine.
    wide_network: usize,
    near: usize,
}

/// Those who share a limit: an address or an IPv6 /64, or the wider network around it.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
enum Group {
    Caller(IpAddr),
    Wide(IpAddr),
}

/// The groups somebody belongs to, each with its limit.
type Groups = [Option<(Group, usize)>; 2];

#[derive(Default)]
struct Inside {
    all: Count,
    by_group: HashMap<Group, Count>,
}

#[derive(Default, Clone, Copy)]
struct Count {
    places: usize,
    /// Those whose request is still arriving.
    uploads: usize,
}

/// The place of one connection, of one request, or of one WebSocket for as long as it is open. Given back when dropped.
#[derive(Clone)]
pub struct Place(Arc<Seat>);

/// A request whose body is still arriving. At most half of all places are for those, and half of those of one caller: a
/// body can arrive as slowly as a line may be.
pub struct Arriving(Arc<Seat>);

/// Whose place it is, and of which kind. The place is given back when this is dropped.
pub struct Seat {
    gate: Gate,
    groups: Groups,
    is_upload: bool,
}

impl Gate {
    pub fn new(all: usize, one_caller: usize) -> Self {
        Self {
            inside: Arc::default(),
            all,
            one_caller,
            wide_network: all,
            near: all,
        }
    }

    /// Other limits than that for all: for the networks of one owner together, and for an address near this machine.
    pub fn with_limits_for(self, wide_network: usize, near: usize) -> Self {
        Self {
            wide_network,
            near,
            ..self
        }
    }

    /// `None` when there is no room. Without a `caller` only the limit for all counts.
    pub fn enter(&self, caller: Option<Counted>) -> Option<Place> {
        let groups = self.groups(caller);
        let mut inside = self.lock();
        if inside.all.places >= self.all
            || !inside.has_room(&groups, |count, limit| count.places < limit)
        {
            return None;
        }
        inside.change(&groups, |count| count.places += 1);
        Some(Place(Arc::new(Seat {
            gate: self.clone(),
            groups,
            is_upload: false,
        })))
    }

    pub fn is_half_full(&self) -> bool {
        self.lock().all.places >= self.all.div_ceil(2)
    }

    /// How many would have to go until less than half of all places are taken, or less than half of those for uploads.
    pub fn too_many(&self) -> usize {
        let all = self.lock().all;
        over_half(all.places, self.all).max(over_half(all.uploads, room_for_uploads(self.all)))
    }

    fn groups(&self, caller: Option<Counted>) -> Groups {
        let Some(Counted { address, is_near }) = caller else {
            return [None, None];
        };
        let one = Group::Caller(network(address));
        if is_near {
            return [Some((one, self.near)), None];
        }
        let wide = wide_network(address).map(|wide| (Group::Wide(wide), self.wide_network));
        [Some((one, self.one_caller)), wide]
    }

    fn lock(&self) -> MutexGuard<'_, Inside> {
        self.inside.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

/// How many of `count` would have to go until less than half of `room` is taken.
fn over_half(count: usize, room: usize) -> usize {
    (count + 1).saturating_sub(room.div_ceil(2))
}

fn room_for_uploads(places: usize) -> usize {
    places.div_ceil(2)
}

impl Inside {
    fn has_room(&self, groups: &Groups, fits: impl Fn(Count, usize) -> bool) -> bool {
        groups.iter().flatten().all(|(group, limit)| {
            let count = self.by_group.get(group).copied();
            fits(count.unwrap_or_default(), *limit)
        })
    }

    fn change(&mut self, groups: &Groups, change: impl Fn(&mut Count)) {
        change(&mut self.all);
        for (group, _) in groups.iter().flatten() {
            let count = self.by_group.entry(*group).or_default();
            change(count);
            if count.places == 0 && count.uploads == 0 {
                self.by_group.remove(group);
            }
        }
    }
}

impl Place {
    /// `None` when too many others are still arriving.
    pub fn arriving(&self) -> Option<Arriving> {
        let Seat { gate, groups, .. } = &*self.0;
        let mut inside = gate.lock();
        let fits = |count: Count, limit: usize| count.uploads < room_for_uploads(limit);
        if !fits(inside.all, gate.all) || !inside.has_room(groups, fits) {
            return None;
        }
        inside.change(groups, |count| count.uploads += 1);
        Some(Arriving(Arc::new(Seat {
            gate: gate.clone(),
            groups: *groups,
            is_upload: true,
        })))
    }

    /// Gone as soon as the place is given back.
    pub fn seat(&self) -> Weak<Seat> {
        Arc::downgrade(&self.0)
    }
}

impl Arriving {
    pub fn seat(&self) -> Weak<Seat> {
        Arc::downgrade(&self.0)
    }
}

/// What a seat is part of: one kind of place at one gate, for one group.
#[derive(Clone, Copy, PartialEq, Eq, Hash)]
pub struct Share {
    gate: usize,
    is_upload: bool,
    group: Group,
}

impl Seat {
    /// Each share of this seat, and how many of that share would have to go until less than half of it is taken.
    pub fn shares(&self) -> impl Iterator<Item = (Share, usize)> {
        self.groups.iter().flatten().map(|(group, limit)| {
            let share = Share {
                gate: Arc::as_ptr(&self.gate.inside).addr(),
                is_upload: self.is_upload,
                group: *group,
            };
            let count = self.gate.lock().by_group.get(group).copied();
            let count = count.unwrap_or_default();
            let too_many = if self.is_upload {
                over_half(count.uploads, room_for_uploads(*limit))
            } else {
                over_half(count.places, *limit)
            };
            (share, too_many)
        })
    }
}

impl Drop for Seat {
    fn drop(&mut self) {
        self.gate.lock().change(&self.groups, |count| {
            if self.is_upload {
                count.uploads -= 1;
            } else {
                count.places -= 1;
            }
        });
    }
}

/// Handed to hyper at a time. It takes a piece of any size at once, and would then let go of the place.
const PIECE: usize = 64 * 1024;

/// An answer that keeps its place until its last piece is on its way.
pub struct Held {
    body: ResponseBody,
    /// What is left of the last frame.
    rest: Bytes,
    _place: Place,
}

impl Held {
    pub fn new(body: ResponseBody, place: Place) -> Self {
        Self {
            body,
            rest: Bytes::new(),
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
        if self.rest.is_empty() {
            let frame = match ready!(Pin::new(&mut self.body).poll_frame(cx)) {
                Some(Ok(frame)) => frame,
                end => return Poll::Ready(end),
            };
            match frame.into_data() {
                Ok(data) => self.rest = data,
                Err(other) => return Poll::Ready(Some(Ok(other))),
            }
        }
        let length = self.rest.len().min(PIECE);
        let piece = self.rest.split_to(length);
        Poll::Ready(Some(Ok(Frame::data(piece))))
    }

    fn is_end_stream(&self) -> bool {
        self.rest.is_empty() && self.body.is_end_stream()
    }

    fn size_hint(&self) -> SizeHint {
        let mut left = self.body.size_hint();
        let here = self.rest.len() as u64;
        if let Some(upper) = left.upper() {
            left.set_upper(upper + here);
        }
        left.set_lower(left.lower() + here);
        left
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ip(text: &str) -> Option<Counted> {
        let address = text.parse().unwrap();
        Some(Counted {
            address,
            is_near: false,
        })
    }

    fn near(text: &str) -> Option<Counted> {
        ip(text).map(|one| Counted {
            is_near: true,
            ..one
        })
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
        assert!(gate.lock().by_group.is_empty());
        assert_eq!(gate.lock().all.places, 0);
    }

    #[test]
    fn the_limit_for_all_holds_for_a_proxy_too() {
        let gate = Gate::new(3, 1);
        let places: Vec<_> = (0..4).filter_map(|_| gate.enter(None)).collect();
        assert_eq!(places.len(), 3);
    }

    #[test]
    fn an_ipv6_network_is_one_caller() {
        let gate = Gate::new(9, 1);
        let _place = gate.enter(ip("2001:db8::1")).unwrap();
        assert!(gate.enter(ip("2001:db8::2")).is_none());
        assert!(gate.enter(ip("2001:db8:0:1::1")).is_some());
    }

    #[test]
    fn the_networks_of_one_owner_have_a_higher_limit_together() {
        let gate = Gate::new(9, 2).with_limits_for(3, 9);
        let enter = |net: u8| gate.enter(ip(&format!("2001:db8:0:{net}::1")));
        let places: Vec<_> = (0..5).filter_map(enter).collect();
        assert_eq!(places.len(), 3);
        assert!(gate.enter(ip("2001:db8:1::1")).is_some());
        assert!(gate.enter(ip("192.0.2.1")).is_some());
        drop(places);
        assert!(gate.lock().by_group.is_empty());
    }

    #[test]
    fn a_near_address_gets_more_and_still_leaves_room() {
        let gate = Gate::new(8, 1).with_limits_for(2, 6);
        let enter = |_| gate.enter(near("172.17.0.1"));
        let places: Vec<_> = (0..9).filter_map(enter).collect();
        assert_eq!(places.len(), 6);
        let others = [gate.enter(near("172.17.0.2")), gate.enter(ip("192.0.2.1"))];
        assert!(others.iter().all(Option::is_some));
        assert!(gate.enter(None).is_none());
    }

    #[test]
    fn room_is_needed_from_the_first_place_of_the_second_half_on() {
        let gate = Gate::new(8, 8);
        let mut places: Vec<_> = (0..3).filter_map(|_| gate.enter(None)).collect();
        assert_eq!(gate.too_many(), 0);
        places.extend([gate.enter(None), gate.enter(None)].into_iter().flatten());
        assert_eq!(gate.too_many(), 2);
        places.truncate(3);
        let arriving: Vec<_> = places.iter().filter_map(Place::arriving).collect();
        assert_eq!((arriving.len(), gate.too_many()), (3, 2));
    }

    #[test]
    fn uploads_leave_half_of_the_places() {
        let gate = Gate::new(8, 4);
        let one: Vec<_> = (0..4).map_while(|_| gate.enter(ip("192.0.2.1"))).collect();
        let arriving: Vec<_> = one.iter().filter_map(Place::arriving).collect();
        assert_eq!((one.len(), arriving.len()), (4, 2));
        let others: Vec<_> = (0..4).map_while(|_| gate.enter(None)).collect();
        let more: Vec<_> = others.iter().filter_map(Place::arriving).collect();
        assert_eq!((others.len(), more.len()), (4, 2));
        // One that has arrived makes room for the next.
        drop(arriving);
        assert!(one[0].arriving().is_some());
        drop((one, others, more));
        assert!(gate.lock().by_group.is_empty());
        assert_eq!(gate.lock().all.uploads, 0);
    }
}
