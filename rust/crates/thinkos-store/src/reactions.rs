//! `_gan_reaction` of `server/main.py`: the owner's reaction and pin on answers, the assistant's emoji on questions.

use std::collections::{HashMap, HashSet};

use rusqlite::Connection;
use rusqlite::types::Value;
use thinkos_types::plan::SessionsGet;

use crate::StoreError;
use crate::pyjson::{self, Json, Object};
use crate::rows::{self, marks, text};

const AGENT_PREFIX: &str = "agent:";

pub(crate) fn attach(
    conn: &Connection,
    plan: &SessionsGet,
    messages: &mut [Object],
) -> Result<(), StoreError> {
    let session = plan.session_id.as_str();
    let answers = ids_of(messages, "assistant");
    let owner = owner_reactions(conn, session, &answers)?;
    let pinned = pinned(conn, session, &answers)?;
    let questions = ids_of(messages, "user");
    let mut agents = agent_reactions(conn, session, &questions, &plan.agent_name)?;
    for message in messages {
        let Some(id) = id_of(message) else { continue };
        match role_of(message) {
            "assistant" => {
                let reaction = owner.get(&id).cloned().unwrap_or(Json::Null);
                message.insert("reaction".into(), reaction);
                message.insert("pinned".into(), Json::Bool(pinned.contains(&id)));
            }
            "user" => {
                if let Some(chips) = agents.remove(&id) {
                    message.insert("agent_reactions".into(), Json::Array(chips));
                }
            }
            _ => {}
        }
    }
    Ok(())
}

fn id_of(row: &Object) -> Option<i64> {
    match row.get("id").or_else(|| row.get("message_id")) {
        Some(Json::Int(id)) => Some(*id),
        _ => None,
    }
}

fn role_of(message: &Object) -> &str {
    match message.get("role") {
        Some(Json::Str(role)) => role,
        _ => "",
    }
}

fn ids_of(messages: &[Object], role: &str) -> Vec<i64> {
    messages
        .iter()
        .filter(|m| role_of(m) == role)
        .filter_map(id_of)
        .collect()
}

/// Rows of one chat about some of its messages; `sql` ends where the id list starts.
fn about(
    conn: &Connection,
    sql: &str,
    session: &str,
    ids: &[i64],
    tail: &str,
) -> Result<Vec<Object>, StoreError> {
    if ids.is_empty() {
        return Ok(Vec::new());
    }
    let sql = format!("{sql} ({}){tail}", marks(ids.len()));
    let mut params = vec![text(session)];
    params.extend(ids.iter().map(|id| Value::Integer(*id)));
    rows::all(conn, &sql, &params)
}

fn column<'a>(row: &'a Object, name: &str) -> Result<&'a Json, StoreError> {
    row.get(name).ok_or(StoreError::Unsupported(
        "a column of dm_reactions is missing",
    ))
}

fn or_else(value: &Json, fallback: &str) -> Json {
    if value.truthy() {
        value.clone()
    } else {
        Json::Str(fallback.to_owned())
    }
}

/// `list(json.loads(reasons_json or "[]") or [])`.
fn reasons(row: &Object) -> Result<Vec<Json>, StoreError> {
    const BAD: StoreError = StoreError::Unsupported("stored reasons");
    let stored = column(row, "reasons_json")?;
    let parsed = match stored {
        Json::Str(s) if !s.is_empty() => pyjson::loads(s).map_err(|_| BAD)?,
        value if value.truthy() => return Err(BAD),
        _ => return Ok(Vec::new()),
    };
    match parsed {
        Json::Array(items) => Ok(items),
        value if value.truthy() => Err(BAD),
        _ => Ok(Vec::new()),
    }
}

fn revision(value: &Json) -> Result<Json, StoreError> {
    match value {
        Json::Int(n) => Ok(Json::Int(*n)),
        value if !value.truthy() => Ok(Json::Int(0)),
        _ => Err(StoreError::Unsupported("a revision that is not a number")),
    }
}

/// `reaction_values.public`, keys in the order of `PUBLIC_FIELDS`.
fn public(row: &Object) -> Result<Json, StoreError> {
    let entries = [
        ("value", column(row, "value")?.clone()),
        ("reasons", Json::Array(reasons(row)?)),
        ("axis", or_else(column(row, "axis")?, "")),
        ("comment", or_else(column(row, "comment")?, "")),
        ("stale", Json::Bool(column(row, "stale")?.truthy())),
        ("status", or_else(column(row, "status")?, "received")),
        ("status_reason", or_else(column(row, "status_reason")?, "")),
        ("source_kind", or_else(column(row, "source_kind")?, "owner")),
        ("revision", revision(column(row, "revision")?)?),
        ("updated_at", column(row, "updated_at")?.clone()),
    ];
    Ok(Json::Object(
        entries
            .into_iter()
            .map(|(key, value)| (key.to_owned(), value))
            .collect(),
    ))
}

fn owner_reactions(
    conn: &Connection,
    session: &str,
    ids: &[i64],
) -> Result<HashMap<i64, Json>, StoreError> {
    let sql =
        "SELECT * FROM dm_reactions WHERE session_id = ? AND reactor = 'owner' AND message_id IN";
    let mut out = HashMap::new();
    for row in about(conn, sql, session, ids, "")? {
        if let Some(id) = id_of_reaction(&row) {
            out.insert(id, public(&row)?);
        }
    }
    Ok(out)
}

fn id_of_reaction(row: &Object) -> Option<i64> {
    match row.get("message_id") {
        Some(Json::Int(id)) => Some(*id),
        _ => None,
    }
}

fn pinned(conn: &Connection, session: &str, ids: &[i64]) -> Result<HashSet<i64>, StoreError> {
    let sql = "SELECT message_id FROM message_pins WHERE session_id = ? AND message_id IN";
    let found = about(conn, sql, session, ids, "")?;
    Ok(found.iter().filter_map(id_of_reaction).collect())
}

/// Read-only chips of the chat's assistant, oldest first. A message whose rows hold no emoji gets `[]`.
fn agent_reactions(
    conn: &Connection,
    session: &str,
    ids: &[i64],
    name: &str,
) -> Result<HashMap<i64, Vec<Json>>, StoreError> {
    let sql = "SELECT * FROM dm_reactions WHERE session_id = ? AND reactor LIKE 'agent:%' AND message_id IN";
    let name = if name.is_empty() { "?" } else { name };
    let mut out: HashMap<i64, Vec<Json>> = HashMap::new();
    for row in about(conn, sql, session, ids, " ORDER BY updated_at")? {
        // Python reads every row whole, so bad reasons fail here too.
        reasons(&row)?;
        let Some(id) = id_of_reaction(&row) else {
            continue;
        };
        let chips = out.entry(id).or_default();
        let value = column(&row, "value")?;
        if !value.truthy() {
            continue;
        }
        let Json::Str(reactor) = column(&row, "reactor")? else {
            return Err(StoreError::Unsupported("a reactor that is not text"));
        };
        let key: String = reactor.chars().skip(AGENT_PREFIX.len()).collect();
        let chip = [
            ("agent_key", Json::Str(key)),
            ("name", Json::Str(name.to_owned())),
            ("source_kind", Json::Str("member".to_owned())),
            ("value", value.clone()),
            ("reasons", Json::Array(Vec::new())),
            ("comment", Json::Str(String::new())),
        ];
        chips.push(Json::Object(
            chip.into_iter().map(|(k, v)| (k.to_owned(), v)).collect(),
        ));
    }
    Ok(out)
}
