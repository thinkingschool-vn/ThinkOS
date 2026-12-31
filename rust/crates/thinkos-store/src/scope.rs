//! Which chats a list covers: `loc_brain`, `_list_where` and `_scopes` of `server/sessions.py`.

use rusqlite::Connection;
use rusqlite::types::Value;

use crate::StoreError;
use crate::rows::{marks, text};

const WORK_CHANNELS: [&str; 3] = ["agent:", "workflow:", "coding:"];
const BOT_CHANNELS: &str = "bot:";
const TEAM_CHANNELS: [&str; 2] = ["team:", "teammate:"];
const INBOX_CHANNELS: &str = "inbox@";
const MEMBER_CHANNELS: &str = "member-agent:";
/// The most distinct values one loose scan walks.
const SCAN_MAX: usize = 20_000;

/// The spellings of the brain, each once; empty means every brain.
pub(crate) fn brain_keys(brain: Option<&[String]>) -> Vec<&str> {
    let mut keys: Vec<&str> = Vec::new();
    for key in brain.unwrap_or_default() {
        if !key.is_empty() && !keys.contains(&key.as_str()) {
            keys.push(key);
        }
    }
    keys
}

/// The condition of `loc_brain` on `s.brain`.
pub(crate) fn brain_condition(keys: &[&str]) -> Option<String> {
    match keys.len() {
        0 => None,
        1 => Some("s.brain = ?".to_owned()),
        n => Some(format!("s.brain IN ({})", marks(n))),
    }
}

#[derive(Debug, Clone, Copy)]
pub(crate) struct Filter<'a> {
    pub(crate) brain: Option<&'a [String]>,
    pub(crate) project: Option<&'a str>,
    pub(crate) channel: Option<&'a str>,
    pub(crate) also_channels: &'a [String],
}

/// The states of `sessions.archived` a list shows.
#[derive(Debug, Clone, Copy)]
pub(crate) enum Archive {
    Hidden,
    Only,
}

impl Filter<'_> {
    /// The project that has its own index; "none" means the chats of no project.
    pub(crate) fn one_project(&self) -> Option<&str> {
        self.project.filter(|p| *p != "none")
    }

    pub(crate) fn ungrouped_sql(&self) -> &'static str {
        if self.project == Some("none") {
            " AND (s.project_id IS NULL OR s.project_id = '')"
        } else {
            ""
        }
    }

    fn named_channel(&self) -> Option<&str> {
        self.channel.filter(|c| *c != "*" && *c != "owner")
    }

    /// The channel and those shown with it.
    fn named_channels<'s>(&'s self, channel: &'s str) -> Vec<&'s str> {
        let also = self.also_channels.iter().map(String::as_str);
        std::iter::once(channel)
            .chain(also.filter(|c| !c.is_empty() && *c != channel))
            .collect()
    }

    fn skip_prefixes(&self) -> Vec<&'static str> {
        match self.channel {
            Some("*") => Vec::new(),
            Some("owner") => vec![BOT_CHANNELS, MEMBER_CHANNELS],
            _ => [
                &WORK_CHANNELS[..],
                &[BOT_CHANNELS],
                &TEAM_CHANNELS,
                &[INBOX_CHANNELS, MEMBER_CHANNELS],
            ]
            .concat(),
        }
    }

    /// The `WHERE` of `_list_where`; empty when nothing narrows the list.
    pub(crate) fn where_clause(&self, archive: Archive) -> (String, Vec<Value>) {
        let mut conditions = Vec::new();
        let mut params = Vec::new();
        let keys = brain_keys(self.brain);
        if let Some(condition) = brain_condition(&keys) {
            conditions.push(condition);
            params.extend(keys.iter().map(|k| text(k)));
        }
        conditions.push(match archive {
            Archive::Only => "s.archived = 1".to_owned(),
            Archive::Hidden => "s.archived = 0".to_owned(),
        });
        if self.project == Some("none") {
            conditions.push("(s.project_id IS NULL OR s.project_id = '')".to_owned());
        } else if let Some(project) = self.project {
            conditions.push("s.project_id = ?".to_owned());
            params.push(text(project));
        }
        if let Some(channel) = self.named_channel() {
            let channels = self.named_channels(channel);
            conditions.push(match channels.len() {
                1 => "s.channel = ?".to_owned(),
                n => format!("s.channel IN ({})", marks(n)),
            });
            params.extend(channels.iter().map(|c| text(c)));
        } else {
            for prefix in self.skip_prefixes() {
                conditions.push("s.channel NOT LIKE ?".to_owned());
                params.push(text(&format!("{prefix}%")));
            }
        }
        (format!("WHERE {}", conditions.join(" AND ")), params)
    }

    /// Every (brain, channel) pair of the list, as index keys.
    pub(crate) fn scopes(&self, conn: &Connection) -> Result<Vec<(String, String)>, StoreError> {
        let mut brains: Vec<String> = brain_keys(self.brain)
            .into_iter()
            .map(str::to_owned)
            .collect();
        if brains.is_empty() {
            brains = distinct_brains(conn)?;
        }
        let mut pairs = Vec::new();
        for brain in &brains {
            let channels = match self.named_channel() {
                Some(channel) => unique(self.named_channels(channel)),
                None => channels_of(conn, brain, &self.skip_prefixes())?,
            };
            pairs.extend(channels.into_iter().map(|c| (brain.clone(), c)));
        }
        Ok(pairs)
    }
}

fn unique(values: Vec<&str>) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    for value in values {
        if !out.iter().any(|v| v == value) {
            out.push(value.to_owned());
        }
    }
    out
}

/// One seek: the single text value of the first row, `None` for NULL.
fn seek(conn: &Connection, sql: &str, params: &[&str]) -> Result<Option<String>, StoreError> {
    let mut statement = conn.prepare_cached(sql)?;
    Ok(statement.query_row(rusqlite::params_from_iter(params), |r| r.get(0))?)
}

fn distinct_brains(conn: &Connection) -> Result<Vec<String>, StoreError> {
    let mut out: Vec<String> = Vec::new();
    let mut next = seek(conn, "SELECT MIN(brain) FROM sessions", &[])?;
    while let Some(brain) = next {
        if out.len() >= SCAN_MAX {
            break;
        }
        let sql = "SELECT MIN(brain) FROM sessions WHERE brain > ?";
        next = seek(conn, sql, &[&brain])?;
        out.push(brain);
    }
    Ok(out)
}

/// The channels of one brain without the skipped families, by seeks on `idx_sessions_scope`.
fn channels_of(conn: &Connection, brain: &str, skip: &[&str]) -> Result<Vec<String>, StoreError> {
    const FIRST: &str =
        "SELECT MIN(channel) FROM sessions INDEXED BY idx_sessions_scope WHERE brain = ?";
    let mut out = Vec::new();
    let mut next = seek(conn, FIRST, &[brain])?;
    for _ in 0..SCAN_MAX {
        let Some(channel) = next else { break };
        let lower = channel.to_lowercase();
        let hit = skip.iter().find(|p| lower.starts_with(**p));
        let (after, op) = match hit {
            // Step over the whole family: the smallest text after every "<prefix>...".
            Some(prefix) if channel.starts_with(*prefix) => (successor(prefix), ">="),
            _ => (channel.clone(), ">"),
        };
        if hit.is_none() {
            out.push(channel);
        }
        next = seek(
            conn,
            &format!("{FIRST} AND channel {op} ?"),
            &[brain, &after],
        )?;
    }
    Ok(out)
}

/// The prefix with its last character, always ASCII punctuation, raised by one.
fn successor(prefix: &str) -> String {
    let mut bytes = prefix.as_bytes().to_vec();
    if let Some(last) = bytes.last_mut() {
        *last += 1;
    }
    String::from_utf8_lossy(&bytes).into_owned()
}
