use std::{
    collections::HashMap,
    sync::{Mutex, PoisonError},
};

use bytes::Bytes;
use thinkos_brain::{BrainError, GraphCache, files_search};
use thinkos_store::{Store, StoreError};
use thinkos_types::plan::{Cancel, Plan};
use thiserror::Error;

/// Does the work of plans for one run of the Python side. All of it may block.
pub trait Worker: Send + Sync {
    /// Once `cancel` says so nobody waits for the answer.
    fn work(&self, plan: &Plan, cancel: &Cancel) -> Result<Answer, WorkError>;

    /// That run is over: let go of its databases. Work asked for later is refused.
    fn close(&self) {}
}

/// A finished JSON body.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Answer {
    Json(Bytes),
    /// The caller may already have it. `etag` is the whole header value.
    Tagged {
        etag: String,
        body: Bytes,
    },
}

/// Without the cause: that can quote a search or the path of a note, and this text ends up in the log.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Error)]
pub enum WorkError {
    #[error("the conversations could not be read")]
    Database,
    #[error("the notes could not be read")]
    Notes,
    #[error("something in the notes or the conversations is read the same way only by Python")]
    Unsuited,
    #[error("what was asked for is read the same way only by Python")]
    OddQuestion,
    #[error("nobody waits for the answer")]
    Cancelled,
    /// Deleted since Python looked. Python has the words for that.
    #[error("the chat is gone")]
    Gone,
    #[error("the Python side has ended")]
    Closed,
}

impl From<StoreError> for WorkError {
    fn from(error: StoreError) -> Self {
        match error {
            StoreError::Unsupported(_) => Self::Unsuited,
            StoreError::Cancelled => Self::Cancelled,
            StoreError::Sqlite(_) | StoreError::OtherDatabase => Self::Database,
        }
    }
}

impl From<BrainError> for WorkError {
    fn from(error: BrainError) -> Self {
        match error {
            BrainError::Unsupported(_) => Self::Unsuited,
            BrainError::Question(_) => Self::OddQuestion,
            BrainError::Cancelled => Self::Cancelled,
            BrainError::Io(_) | BrainError::Json(_) => Self::Notes,
        }
    }
}

/// The real thing.
pub(crate) struct Readers {
    /// By path. `None` once the run is over.
    stores: Mutex<Option<HashMap<String, Store>>>,
    graphs: GraphCache,
}

impl Default for Readers {
    fn default() -> Self {
        Self {
            stores: Mutex::new(Some(HashMap::new())),
            graphs: GraphCache::new(),
        }
    }
}

impl Readers {
    fn store(&self, path: &str) -> Result<Store, WorkError> {
        let mut stores = self.stores.lock().unwrap_or_else(PoisonError::into_inner);
        let stores = stores.as_mut().ok_or(WorkError::Closed)?;
        // `Store::new` opens nothing yet, so the lock is not held for long.
        let store = stores
            .entry(path.to_owned())
            .or_insert_with(|| Store::new(path));
        Ok(store.clone())
    }
}

impl Worker for Readers {
    fn work(&self, plan: &Plan, cancel: &Cancel) -> Result<Answer, WorkError> {
        let json = match plan {
            Plan::SessionsList(plan) => self.store(&plan.db)?.sessions_list(plan)?,
            Plan::SessionsSearch(plan) => self.store(&plan.db)?.sessions_search(plan, cancel)?,
            Plan::SessionsGet(plan) => self
                .store(&plan.db)?
                .sessions_get(plan)?
                .ok_or(WorkError::Gone)?,
            Plan::FilesSearch(plan) => files_search(plan, cancel)?,
            Plan::Graph(plan) => {
                let graph = self.graphs.graph(plan)?;
                return Ok(Answer::Tagged {
                    etag: graph.etag,
                    body: graph.body,
                });
            }
        };
        Ok(Answer::Json(json.into()))
    }

    fn close(&self) {
        let stores = self
            .stores
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .take();
        for store in stores.into_iter().flat_map(HashMap::into_values) {
            store.close();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn there_is_one_store_per_database_and_none_after_the_end() {
        let readers = Readers::default();
        for path in ["a.db", "b.db", "a.db"] {
            assert!(readers.store(path).is_ok());
        }
        let count = |readers: &Readers| readers.stores.lock().unwrap().as_ref().map(HashMap::len);
        assert_eq!(count(&readers), Some(2));
        readers.close();
        assert_eq!(count(&readers), None);
        assert_eq!(readers.store("a.db").err(), Some(WorkError::Closed));
        readers.close();
    }
}
