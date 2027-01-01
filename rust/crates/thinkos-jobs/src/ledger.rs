//! `firings.sqlite3`. Only this crate writes it.

use std::{path::Path, sync::Arc, time::Duration};

use rusqlite::{Connection, OpenFlags, OptionalExtension, Row, TransactionBehavior, params};
use serde_json::Value;
use thinkos_types::line::Firing;
use thiserror::Error;
use tokio::{
    sync::{Mutex, OwnedMutexGuard},
    task::spawn_blocking,
};

use crate::row::{Claim, State, key_of, kind_name, kind_of};

const FILE: &str = "firings.sqlite3";
const VERSION: i64 = 1;
const BUSY_WAIT: Duration = Duration::from_secs(5);
/// A slot is started so many times. Cut short once more, it is given up.
const MAX_ATTEMPTS: u32 = 3;

const TABLE: &str = "
CREATE TABLE IF NOT EXISTS firings (
    key TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    brain TEXT NOT NULL,
    item TEXT NOT NULL,
    slot TEXT NOT NULL,
    state TEXT NOT NULL,
    attempts INTEGER NOT NULL,
    outcome TEXT,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
) STRICT;
PRAGMA user_version = 1;
";

#[derive(Debug, Error)]
pub enum LedgerError {
    #[error(transparent)]
    Database(#[from] rusqlite::Error),
    #[error("it was written by a newer version ({0})")]
    Newer(i64),
    #[error("an outcome in it is not JSON")]
    Outcome(#[from] serde_json::Error),
    #[error("the work on it ended unexpectedly")]
    Panicked,
}

/// Only one ledger is open at a time: a write of the last run of Python ends before the next run reads.
#[derive(Debug, Clone, Default)]
pub struct Seat(Arc<Mutex<()>>);

impl Seat {
    /// Waits for the last one to be closed. The folder has to exist.
    pub async fn open(&self, state_dir: &Path) -> Result<Ledger, LedgerError> {
        let seat = Arc::clone(&self.0).lock_owned().await;
        let path = state_dir.join(FILE);
        spawn_blocking(move || Ledger::open(&path, seat))
            .await
            .map_err(|_| LedgerError::Panicked)?
    }
}

#[derive(Debug)]
pub struct Ledger {
    db: Connection,
    /// After `db`: closed first.
    _seat: OwnedMutexGuard<()>,
}

impl Ledger {
    fn open(path: &Path, seat: OwnedMutexGuard<()>) -> Result<Self, LedgerError> {
        let flags = OpenFlags::SQLITE_OPEN_READ_WRITE
            | OpenFlags::SQLITE_OPEN_CREATE
            | OpenFlags::SQLITE_OPEN_NO_MUTEX;
        let db = Connection::open_with_flags(path, flags)?;
        db.busy_timeout(BUSY_WAIT)?;
        db.pragma_update(None, "journal_mode", "wal")?;
        // What is started has to be on the disk first, even if the power fails.
        db.pragma_update(None, "synchronous", "full")?;
        // What is removed leaves no readable trace in the file.
        db.pragma_update(None, "secure_delete", true)?;
        match db.query_row("PRAGMA user_version", [], |row| row.get(0))? {
            0 => db.execute_batch(TABLE)?,
            VERSION => {}
            newer => return Err(LedgerError::Newer(newer)),
        }
        let ledger = Self { db, _seat: seat };
        ledger.finished()?;
        Ok(ledger)
    }

    /// Decides about a firing that is due and that nobody works on. A run is written down here, before it starts.
    pub(crate) fn claim(&mut self, firing: &Firing, now: i64) -> Result<Claim, LedgerError> {
        let key = key_of(firing);
        let change = self
            .db
            .transaction_with_behavior(TransactionBehavior::Immediate)?;
        let found: Option<(State, u32, Option<String>)> = change
            .query_row(
                "SELECT state, attempts, outcome FROM firings WHERE key = ?",
                [&key],
                |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
            )
            .optional()?;
        let attempts = match found {
            None => 0,
            Some((State::Running, attempts, _)) if attempts < MAX_ATTEMPTS => attempts,
            Some((State::Finished | State::Settled, _, Some(outcome))) => {
                let outcome = serde_json::from_str(&outcome)?;
                // Until Python says once more that it is written.
                change.execute(
                    "UPDATE firings SET state = ?, updated_at = ? WHERE key = ?",
                    params![State::Finished.name(), now, key],
                )?;
                change.commit()?;
                return Ok(Claim::Finish { outcome });
            }
            // Given up before, or now.
            Some((_, attempts, _)) => return Ok(Claim::GiveUp { attempts }),
        };
        let attempt = attempts + 1;
        change.execute(
            "INSERT INTO firings (key, kind, brain, item, slot, state, attempts, created_at, updated_at)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?8)
             ON CONFLICT (key) DO UPDATE SET attempts = excluded.attempts, updated_at = excluded.updated_at",
            params![
                key,
                kind_name(firing.kind),
                firing.brain,
                firing.item,
                firing.slot,
                State::Running.name(),
                attempt,
                now
            ],
        )?;
        change.commit()?;
        Ok(Claim::Run { attempt })
    }

    pub(crate) fn finish(&self, key: &str, outcome: &str, now: i64) -> Result<(), LedgerError> {
        self.db.execute(
            "UPDATE firings SET state = ?, outcome = ?, updated_at = ? WHERE key = ?",
            params![State::Finished.name(), outcome, now, key],
        )?;
        Ok(())
    }

    pub(crate) fn settle(&self, key: &str, now: i64) -> Result<(), LedgerError> {
        self.db.execute(
            "UPDATE firings SET state = ?, updated_at = ? WHERE key = ?",
            params![State::Settled.name(), now, key],
        )?;
        Ok(())
    }

    pub(crate) fn forget(&self, key: &str) -> Result<(), LedgerError> {
        self.db
            .execute("DELETE FROM firings WHERE key = ?", [key])?;
        Ok(())
    }

    /// What is known about these keys.
    pub(crate) fn find(&self, keys: &[String]) -> Result<Vec<(Firing, State)>, LedgerError> {
        let mut select = self.db.prepare(
            "SELECT kind, brain, item, slot, state FROM firings
             WHERE key IN (SELECT value FROM json_each(?))",
        )?;
        let rows = select.query_map([Value::from(keys).to_string()], |row| {
            Ok((firing_of(row)?, row.get(4)?))
        })?;
        Ok(rows.collect::<Result<_, _>>()?)
    }

    /// Forgets what came of settled runs, except for `in_use`. That they ran stays known.
    pub(crate) fn empty_outcomes(&self, in_use: &[String]) -> Result<(), LedgerError> {
        let emptied = self.db.execute(
            "UPDATE firings SET outcome = 'null' WHERE state = ? AND outcome <> 'null'
             AND key NOT IN (SELECT value FROM json_each(?))",
            params![State::Settled.name(), Value::from(in_use).to_string()],
        )?;
        if emptied > 0 {
            // The write-ahead file still holds them.
            self.db
                .query_row("PRAGMA wal_checkpoint(TRUNCATE)", [], |_| Ok(()))?;
        }
        Ok(())
    }

    /// Everything that has an outcome and is not settled, oldest first.
    pub(crate) fn finished(&self) -> Result<Vec<(Firing, Value)>, LedgerError> {
        let mut select = self.db.prepare(
            "SELECT kind, brain, item, slot, outcome FROM firings WHERE state = ? ORDER BY created_at, rowid",
        )?;
        let rows = select.query_map([State::Finished.name()], |row| {
            Ok((firing_of(row)?, row.get::<_, String>(4)?))
        })?;
        rows.map(|row| {
            let (firing, outcome) = row?;
            Ok((firing, serde_json::from_str(&outcome)?))
        })
        .collect()
    }

    /// Removes what nobody has touched since `before`, except for `in_use` and for outcomes that wait to be reported.
    pub(crate) fn prune(&self, before: i64, in_use: &[String]) -> Result<usize, LedgerError> {
        let removed = self.db.execute(
            "DELETE FROM firings WHERE updated_at < ? AND state <> ?
             AND key NOT IN (SELECT value FROM json_each(?))",
            params![
                before,
                State::Finished.name(),
                Value::from(in_use).to_string()
            ],
        )?;
        Ok(removed)
    }
}

/// Of a row that begins with kind, brain, item and slot.
fn firing_of(row: &Row<'_>) -> rusqlite::Result<Firing> {
    Ok(Firing {
        kind: kind_of(row.get_ref(0)?.as_str()?)?,
        brain: row.get(1)?,
        item: row.get(2)?,
        slot: row.get(3)?,
    })
}
