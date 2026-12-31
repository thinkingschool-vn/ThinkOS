//! How much of each kind of work runs at once, how long a request waits for a place, and which folders are better left to
//! Python. Work that takes milliseconds never waits behind work that takes seconds.

use std::{
    collections::HashMap,
    sync::{Arc, Mutex, MutexGuard, PoisonError, Weak},
    thread,
    time::{Duration, Instant},
};

use thinkos_types::plan::{Plan, SearchMode};
use tokio::{
    sync::{OwnedSemaphorePermit, Semaphore},
    time::timeout,
};

/// How long a folder or database is left to Python after this server could not serve it.
const LEFT_FOR: Duration = Duration::from_secs(10 * 60);
const MOST_LEFT: usize = 256;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub(super) enum Lane {
    Chats,
    /// Some queries take many seconds.
    ChatSearch,
    Graph,
    Names,
    /// Reads every file, on several threads of its own.
    Contents,
}

impl Lane {
    pub fn of(plan: &Plan) -> Self {
        match plan {
            Plan::SessionsList(_) | Plan::SessionsGet(_) => Self::Chats,
            Plan::SessionsSearch(_) => Self::ChatSearch,
            Plan::Graph(_) => Self::Graph,
            Plan::FilesSearch(plan) if plan.mode == SearchMode::Name || plan.only_dirs => {
                Self::Names
            }
            Plan::FilesSearch(_) => Self::Contents,
        }
    }

    /// Waiting pays off only where this server is much faster than Python.
    fn patience(self) -> Duration {
        match self {
            Self::Chats => Duration::from_secs(1),
            Self::Graph | Self::Names => Duration::from_millis(300),
            Self::ChatSearch | Self::Contents => Duration::from_secs(2),
        }
    }
}

/// One kind of work on one folder or database.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub(super) struct Subject {
    pub lane: Lane,
    place: String,
}

impl Subject {
    pub fn of(plan: &Plan) -> Self {
        let place = match plan {
            Plan::FilesSearch(plan) => plan.root.clone(),
            Plan::Graph(plan) => plan.roots.join("\0"),
            Plan::SessionsList(plan) => plan.db.clone(),
            Plan::SessionsSearch(plan) => plan.db.clone(),
            Plan::SessionsGet(plan) => plan.db.clone(),
        };
        let lane = Lane::of(plan);
        Self { lane, place }
    }
}

/// Why something is left to Python: for a while, and as long as work on it is still stuck.
#[derive(Debug)]
struct Left {
    since: Instant,
    stuck: Vec<Weak<()>>,
}

impl Left {
    fn still(&self) -> bool {
        self.since.elapsed() < LEFT_FOR || self.stuck.iter().any(|work| work.strong_count() > 0)
    }
}

/// The clones share the places and the memory.
#[derive(Debug, Clone)]
pub(super) struct Lanes {
    chats: Arc<Semaphore>,
    chat_search: Arc<Semaphore>,
    graph: Arc<Semaphore>,
    names: Arc<Semaphore>,
    contents: Arc<Semaphore>,
    left: Arc<Mutex<HashMap<Subject, Left>>>,
}

impl Default for Lanes {
    fn default() -> Self {
        let cores = thread::available_parallelism().map_or(1, usize::from);
        let places = |count| Arc::new(Semaphore::new(count));
        Self {
            chats: places(cores.clamp(2, 8)),
            chat_search: places(2),
            graph: places(2),
            names: places(2),
            contents: places(2),
            left: Arc::default(),
        }
    }
}

impl Lanes {
    /// `None` when every place stays taken.
    pub async fn enter(&self, lane: Lane) -> Option<OwnedSemaphorePermit> {
        let places = match lane {
            Lane::Chats => &self.chats,
            Lane::ChatSearch => &self.chat_search,
            Lane::Graph => &self.graph,
            Lane::Names => &self.names,
            Lane::Contents => &self.contents,
        };
        timeout(lane.patience(), Arc::clone(places).acquire_owned())
            .await
            .ok()?
            .ok()
    }

    /// A folder that this server cannot serve as Python does would cost twice on every request. A chat is another matter:
    /// one that cannot be read says nothing about the others.
    pub fn unsuited(&self, subject: Subject) {
        if !matches!(subject.lane, Lane::Chats | Lane::ChatSearch) {
            self.leave(subject, None);
        }
    }

    /// `work` is gone once that work has ended.
    pub fn overdue(&self, subject: Subject, work: Weak<()>) {
        self.leave(subject, Some(work));
    }

    fn leave(&self, subject: Subject, work: Option<Weak<()>>) {
        let mut left = self.left();
        left.retain(|_, one| one.still());
        if left.len() >= MOST_LEFT && !left.contains_key(&subject) {
            return;
        }
        let one = left.entry(subject).or_insert_with(|| Left {
            since: Instant::now(),
            stuck: Vec::new(),
        });
        one.since = Instant::now();
        one.stuck.extend(work);
    }

    pub fn is_left_to_python(&self, subject: &Subject) -> bool {
        self.left().get(subject).is_some_and(Left::still)
    }

    fn left(&self) -> MutexGuard<'_, HashMap<Subject, Left>> {
        self.left.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn subject(root: &str, mode: &str) -> Subject {
        Subject::of(&search(root, mode, false))
    }

    fn search(root: &str, mode: &str, only_dirs: bool) -> Plan {
        let json = format!(
            r#"{{"kind":"files.search","root":"{root}","ceiling":"/","q":"x","limit":5,"mode":"{mode}","include_dirs":false,"only_dirs":{only_dirs}}}"#
        );
        serde_json::from_str(&json).unwrap()
    }

    #[test]
    fn a_folder_is_left_to_python_for_one_kind_of_work() {
        let lanes = Lanes::default();
        lanes.unsuited(subject("/a", "content"));
        assert!(lanes.is_left_to_python(&subject("/a", "all")));
        assert!(!lanes.is_left_to_python(&subject("/a", "name")));
        assert!(!lanes.is_left_to_python(&subject("/b", "content")));
    }

    #[test]
    fn a_folder_is_left_to_python_as_long_as_work_on_it_is_stuck() {
        let long_ago = Instant::now().checked_sub(LEFT_FOR * 2).unwrap();
        let work = Arc::new(());
        let left = Left {
            since: long_ago,
            stuck: vec![Arc::downgrade(&work)],
        };
        assert!(left.still());
        drop(work);
        assert!(!left.still());
    }

    #[test]
    fn a_search_that_opens_no_file_is_a_quick_one() {
        assert_eq!(Lane::of(&search("/a", "all", true)), Lane::Names);
        assert_eq!(Lane::of(&search("/a", "all", false)), Lane::Contents);
    }

    #[tokio::test]
    async fn heavy_work_never_takes_the_places_of_light_work() {
        let lanes = Lanes::default();
        let mut heavy = Vec::new();
        for lane in [Lane::Contents, Lane::ChatSearch] {
            for _ in 0..2 {
                heavy.push(lanes.enter(lane).await.unwrap());
            }
        }
        for lane in [Lane::Chats, Lane::Graph, Lane::Names] {
            assert!(lanes.enter(lane).await.is_some());
        }
        assert!(lanes.enter(Lane::Contents).await.is_none());
    }

    #[test]
    fn no_kind_of_work_takes_all_threads() {
        let lanes = Lanes::default();
        assert!((2..=8).contains(&lanes.chats.available_permits()));
        for places in [
            &lanes.chat_search,
            &lanes.graph,
            &lanes.names,
            &lanes.contents,
        ] {
            assert_eq!(places.available_permits(), 2);
        }
    }

    #[test]
    fn nobody_waits_long_for_a_place() {
        for lane in [
            Lane::Chats,
            Lane::ChatSearch,
            Lane::Graph,
            Lane::Names,
            Lane::Contents,
        ] {
            assert!(lane.patience() <= Duration::from_secs(2), "{lane:?}");
        }
    }
}
