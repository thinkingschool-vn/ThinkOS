//! Reads `conversations.db` and builds the JSON body that `server/main.py` would send.
//! See `docs/dev/rust/dot-3-dac-ta.md`, section 4. Python stays the only writer.
//!
//! Anything this crate is not sure to answer as Python would is an error: the server then lets Python answer.
//! All calls block.

mod error;
mod get;
mod list;
mod messages;
mod pool;
mod pyjson;
mod reactions;
mod rows;
mod scope;
mod search;

use std::path::PathBuf;
use std::sync::Arc;

use rusqlite::Connection;
use thinkos_types::plan::{Cancel, SessionsGet, SessionsList, SessionsSearch};

pub use error::StoreError;

/// Virtual machine steps of SQLite. Few, because one step can go through a very long message.
const STEPS_BETWEEN_LOOKS: i32 = 1_000;

/// One chat database. Cheap to clone; connections are opened on first use and shared by the clones.
#[derive(Debug, Clone)]
pub struct Store {
    pool: Arc<pool::Pool>,
}

impl Store {
    /// Make one store for each `db` named by the plans: a plan for another file is refused.
    pub fn new(db_path: impl Into<PathBuf>) -> Store {
        Store {
            pool: Arc::new(pool::Pool::new(db_path.into())),
        }
    }

    /// Body of `GET /sessions`.
    pub fn sessions_list(&self, plan: &SessionsList) -> Result<String, StoreError> {
        self.read(&plan.db, |conn| list::answer(conn, plan))
    }

    /// Body of `GET /sessions/search`. Some queries run for many seconds, so this one can be stopped.
    pub fn sessions_search(
        &self,
        plan: &SessionsSearch,
        cancel: &Cancel,
    ) -> Result<String, StoreError> {
        let mut lease = self.pool.lease(plan.db.as_ref())?;
        let stop = cancel.clone();
        let look = move || stop.is_cancelled();
        lease
            .conn_mut()
            .progress_handler(STEPS_BETWEEN_LOOKS, Some(look))?;
        let answer = in_one_snapshot(lease.conn(), |conn| search::answer(conn, plan));
        // An interrupted query must not pass for one that SQLite does not understand. The connection is not kept.
        if cancel.is_cancelled() {
            return Err(StoreError::Cancelled);
        }
        let answer = answer?;
        lease.conn_mut().progress_handler(0, None::<fn() -> bool>)?;
        self.pool.give_back(lease);
        Ok(answer)
    }

    /// Body of `GET /sessions/{id}`; `None` when the chat is gone.
    pub fn sessions_get(&self, plan: &SessionsGet) -> Result<Option<String>, StoreError> {
        self.read(&plan.db, |conn| get::answer(conn, plan))
    }

    /// Closes every connection, for when Python stops. A later call opens new ones.
    pub fn close(&self) {
        self.pool.close();
    }

    fn read<T>(
        &self,
        db: &str,
        answer: impl FnOnce(&Connection) -> Result<T, StoreError>,
    ) -> Result<T, StoreError> {
        let lease = self.pool.lease(db.as_ref())?;
        let done = in_one_snapshot(lease.conn(), answer)?;
        // Only a connection that worked goes back.
        self.pool.give_back(lease);
        Ok(done)
    }
}

/// Runs one answer in one read transaction, so a write of Python never shows half done.
fn in_one_snapshot<T>(
    conn: &Connection,
    answer: impl FnOnce(&Connection) -> Result<T, StoreError>,
) -> Result<T, StoreError> {
    let snapshot = conn.unchecked_transaction()?;
    answer(&snapshot)
}
