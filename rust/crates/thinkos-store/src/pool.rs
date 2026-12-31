//! A few read-only connections, kept between answers.

use std::path::{Path, PathBuf};
use std::sync::{Mutex, MutexGuard, PoisonError};
use std::time::Duration;

use rusqlite::{Connection, OpenFlags};

use crate::StoreError;

const MAX_IDLE: usize = 4;
const BUSY_WAIT: Duration = Duration::from_secs(5);

#[derive(Debug)]
pub(crate) struct Pool {
    path: PathBuf,
    idle: Mutex<Idle>,
}

#[derive(Debug, Default)]
struct Idle {
    conns: Vec<Connection>,
    /// Goes up on every close, so a connection lent out before it is not kept.
    generation: u64,
}

pub(crate) struct Lease {
    conn: Connection,
    generation: u64,
}

impl Lease {
    pub(crate) fn conn_mut(&mut self) -> &mut Connection {
        &mut self.conn
    }

    pub(crate) fn conn(&self) -> &Connection {
        &self.conn
    }
}

impl Pool {
    pub(crate) fn new(path: PathBuf) -> Pool {
        Pool {
            path,
            idle: Mutex::default(),
        }
    }

    pub(crate) fn lease(&self, asked: &Path) -> Result<Lease, StoreError> {
        if asked != self.path {
            return Err(StoreError::OtherDatabase);
        }
        let (kept, generation) = {
            let mut idle = self.idle();
            (idle.conns.pop(), idle.generation)
        };
        let conn = match kept {
            Some(conn) => conn,
            None => open(&self.path)?,
        };
        Ok(Lease { conn, generation })
    }

    pub(crate) fn give_back(&self, lease: Lease) {
        let mut idle = self.idle();
        if lease.generation == idle.generation && idle.conns.len() < MAX_IDLE {
            idle.conns.push(lease.conn);
        }
    }

    pub(crate) fn close(&self) {
        let mut idle = self.idle();
        idle.generation += 1;
        idle.conns.clear();
    }

    fn idle(&self) -> MutexGuard<'_, Idle> {
        self.idle.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

/// Never creates the file, never writes, never changes the journal mode.
fn open(path: &Path) -> Result<Connection, StoreError> {
    let flags = OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX;
    let conn = Connection::open_with_flags(path, flags)?;
    conn.busy_timeout(BUSY_WAIT)?;
    conn.pragma_update(None, "query_only", true)?;
    Ok(conn)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_connection_lent_before_the_end_is_not_kept() {
        let folder = tempfile::tempdir().unwrap();
        let path = folder.path().join("a.db");
        Connection::open(&path)
            .unwrap()
            .execute_batch("CREATE TABLE a (b)")
            .unwrap();
        let pool = Pool::new(path.clone());
        let lent = pool.lease(&path).unwrap();
        pool.close();
        pool.give_back(lent);
        assert_eq!(pool.idle().conns.len(), 0);
        let lent = pool.lease(&path).unwrap();
        pool.give_back(lent);
        assert_eq!(pool.idle().conns.len(), 1);
    }
}
