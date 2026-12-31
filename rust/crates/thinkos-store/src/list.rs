//! `list_sessions` and `count_archived`: pinned chats, then unread ones, then the rest newest first.

use std::collections::{HashMap, HashSet};

use rusqlite::types::Value;
use rusqlite::{Connection, Rows, params_from_iter};
use thinkos_types::plan::SessionsList;

use crate::StoreError;
use crate::pyjson::{Json, Object};
use crate::rows::{self, marks, text};
use crate::scope::{Archive, Filter};

const COLUMNS: &str = "s.id, s.title, s.brain, s.engine, s.model, s.channel, s.cli_session_id, s.created_at, \
     s.updated_at, s.msg_count, s.pinned, s.project_id, s.pinned_provider, s.pinned_model, s.archived, \
     s.rowid AS _rid";
const NEWEST: &str = "ORDER BY s.updated_at DESC, s.rowid DESC";
const UNREAD: &str = "(EXISTS (SELECT 1 FROM session_unread u WHERE u.session_id = s.id))";
pub(crate) const ON_CLOUD: &str = "EXISTS (SELECT 1 FROM cloud_bindings b WHERE b.sid = s.id \
     AND b.effective_target = 'cloud' AND b.locked_at IS NOT NULL)";
const HYDRATE_CHUNK: usize = 400;

struct Chat {
    id: String,
    updated_at: f64,
    rowid: i64,
    row: Object,
}

pub(crate) fn answer(conn: &Connection, plan: &SessionsList) -> Result<String, StoreError> {
    let filter = Filter {
        brain: plan.brain.as_deref(),
        project: plan.project.as_deref().filter(|p| !p.is_empty()),
        channel: plan.channel.as_deref().filter(|c| !c.is_empty()),
        also_channels: &plan.also_channels,
    };
    let chats = page(conn, plan, filter)?;
    let mut body = Object::new();
    body.insert("sessions".into(), Json::Array(hydrate(conn, chats)?));
    body.insert(
        "archived_count".into(),
        Json::Int(count_archived(conn, filter)?),
    );
    Json::Object(body).to_body()
}

fn page(
    conn: &Connection,
    plan: &SessionsList,
    filter: Filter<'_>,
) -> Result<Vec<Chat>, StoreError> {
    // SQLite reads a negative limit as "no limit".
    let limit = if plan.limit < 0 { 1 << 62 } else { plan.limit };
    if limit == 0 {
        return Ok(Vec::new());
    }
    let want = usize::try_from(limit).unwrap_or(usize::MAX);
    let archive = if plan.archived_only {
        Archive::Only
    } else {
        Archive::Hidden
    };
    let (condition, params) = filter.where_clause(archive);
    let mut chats = pinned(conn, &condition, &params, want)?;
    let mut taken = HashSet::new();
    if plan.unread_first && chats.len() < want {
        chats.extend(unread(conn, &condition, &params, want - chats.len())?);
        taken = chats.iter().map(|c| c.id.clone()).collect();
    }
    if chats.len() < want {
        let streams = streams(conn, filter, archive)?;
        let rest = newest(conn, &streams, want - chats.len(), &taken)?;
        chats.extend(rest);
    }
    Ok(chats)
}

fn with_limit(params: &[Value], limit: usize) -> Vec<Value> {
    let mut all = params.to_vec();
    all.push(Value::Integer(i64::try_from(limit).unwrap_or(1 << 62)));
    all
}

/// Pinned chats, in the order the owner dragged them into, unordered ones after.
fn pinned(
    conn: &Connection,
    condition: &str,
    params: &[Value],
    limit: usize,
) -> Result<Vec<Chat>, StoreError> {
    let sql = format!(
        "SELECT {COLUMNS} FROM sessions s INDEXED BY idx_sessions_pinned \
         LEFT JOIN pin_order po ON po.session_id = s.id \
         {condition} AND s.pinned = 1 \
         ORDER BY (po.pos IS NULL), po.pos, s.updated_at DESC, s.rowid DESC LIMIT ?"
    );
    read(conn, &sql, &with_limit(params, limit))
}

/// Unread chats that are not pinned: a walk over the small unread set.
fn unread(
    conn: &Connection,
    condition: &str,
    params: &[Value],
    limit: usize,
) -> Result<Vec<Chat>, StoreError> {
    let sql = format!(
        "SELECT {COLUMNS} FROM session_unread u CROSS JOIN sessions s ON s.id = u.session_id \
         {} AND s.pinned IS NOT 1 {NEWEST} LIMIT ?",
        unread_where(condition)
    );
    read(conn, &sql, &with_limit(params, limit))
}

/// Brain and channel are tested on the copy of the unread set, the other filters on the chat's row.
fn unread_where(condition: &str) -> String {
    [
        ("s.brain", "u.brain"),
        ("s.channel", "u.channel"),
        ("s.archived", "+s.archived"),
        ("s.project_id", "+s.project_id"),
    ]
    .iter()
    .fold(condition.to_owned(), |sql, (from, to)| {
        sql.replace(from, to)
    })
}

/// The reads whose merge is every unpinned chat of the list; each comes out of an index in order.
fn streams(
    conn: &Connection,
    filter: Filter<'_>,
    archive: Archive,
) -> Result<Vec<(String, Vec<Value>)>, StoreError> {
    if filter.one_project().is_some() {
        let (condition, params) = filter.where_clause(archive);
        let sql = format!(
            "SELECT {COLUMNS} FROM sessions s INDEXED BY idx_sessions_project {condition} \
             AND s.pinned IS NOT 1 {NEWEST}"
        );
        return Ok(vec![(sql, params)]);
    }
    let sql = format!(
        "SELECT {COLUMNS} FROM sessions s INDEXED BY idx_sessions_scope \
         WHERE s.brain = ? AND s.channel = ? AND s.archived = ? AND s.pinned IS NOT 1{} {NEWEST}",
        filter.ungrouped_sql()
    );
    let archived = i64::from(matches!(archive, Archive::Only));
    Ok(filter
        .scopes(conn)?
        .iter()
        .map(|(brain, channel)| {
            let params = vec![text(brain), text(channel), Value::Integer(archived)];
            (sql.clone(), params)
        })
        .collect())
}

fn next_chat(rows: &mut Rows<'_>) -> Result<Option<Chat>, StoreError> {
    let Some(row) = rows.next()? else {
        return Ok(None);
    };
    let mut object = rows::object(row)?;
    object.shift_remove("_rid");
    Ok(Some(Chat {
        id: row.get("id")?,
        updated_at: row.get("updated_at")?,
        rowid: row.get("_rid")?,
        row: object,
    }))
}

fn read(conn: &Connection, sql: &str, params: &[Value]) -> Result<Vec<Chat>, StoreError> {
    let mut statement = conn.prepare_cached(sql)?;
    let mut rows = statement.query(params_from_iter(params))?;
    let mut chats = Vec::new();
    while let Some(chat) = next_chat(&mut rows)? {
        chats.push(chat);
    }
    Ok(chats)
}

/// The first `want` chats of the newest-first merge, each stream stepped only as far as needed.
fn newest(
    conn: &Connection,
    streams: &[(String, Vec<Value>)],
    want: usize,
    skip: &HashSet<String>,
) -> Result<Vec<Chat>, StoreError> {
    let mut statements = Vec::with_capacity(streams.len());
    for (sql, _) in streams {
        statements.push(conn.prepare_cached(sql)?);
    }
    let mut cursors = Vec::with_capacity(streams.len());
    let mut heads = Vec::with_capacity(streams.len());
    for (statement, (_, params)) in statements.iter_mut().zip(streams) {
        let mut rows = statement.query(params_from_iter(params))?;
        heads.push(next_chat(&mut rows)?);
        cursors.push(rows);
    }
    let mut out = Vec::new();
    while out.len() < want {
        let best = heads
            .iter()
            .enumerate()
            .filter_map(|(i, head)| head.as_ref().map(|chat| (i, chat)))
            .max_by(|(_, a), (_, b)| {
                a.updated_at
                    .total_cmp(&b.updated_at)
                    .then(a.rowid.cmp(&b.rowid))
            })
            .map(|(i, _)| i);
        let Some(i) = best else { break };
        let following = next_chat(&mut cursors[i])?;
        if let Some(chat) = std::mem::replace(&mut heads[i], following)
            && !skip.contains(&chat.id)
        {
            out.push(chat);
        }
    }
    Ok(out)
}

/// Preview and unread and cloud marks, read for the chats of the page only.
fn hydrate(conn: &Connection, chats: Vec<Chat>) -> Result<Vec<Json>, StoreError> {
    let mut extra: HashMap<String, Object> = HashMap::new();
    for part in chats.chunks(HYDRATE_CHUNK) {
        let sql = format!(
            "SELECT s.id, (SELECT substr(content, 1, 80) FROM messages WHERE session_id = s.id \
             AND role = 'user' ORDER BY ts, id LIMIT 1) AS preview, \
             {UNREAD} AS unread, {ON_CLOUD} AS on_cloud \
             FROM sessions s WHERE s.id IN ({})",
            marks(part.len())
        );
        let ids: Vec<Value> = part.iter().map(|c| text(&c.id)).collect();
        for mut row in rows::all(conn, &sql, &ids)? {
            if let Some(Json::Str(id)) = row.shift_remove("id") {
                extra.insert(id, row);
            }
        }
    }
    let mut out = Vec::with_capacity(chats.len());
    for chat in chats {
        let Some(marked) = extra.get(&chat.id) else {
            continue;
        };
        let mut row = chat.row;
        let archived = row.get("archived").is_some_and(Json::truthy);
        row.insert("archived".into(), Json::Bool(archived));
        for (key, value) in marked {
            let value = if key == "unread" {
                Json::Bool(value.truthy())
            } else {
                value.clone()
            };
            row.insert(key.clone(), value);
        }
        out.push(Json::Object(row));
    }
    Ok(out)
}

/// Counted straight off an index, so it costs the archived chats and not the store.
fn count_archived(conn: &Connection, filter: Filter<'_>) -> Result<i64, StoreError> {
    if filter.one_project().is_some() {
        let (condition, params) = filter.where_clause(Archive::Only);
        let sql = format!(
            "SELECT COUNT(*) AS n FROM sessions s INDEXED BY idx_sessions_project {condition}"
        );
        let mut statement = conn.prepare_cached(&sql)?;
        return Ok(statement.query_row(params_from_iter(params), |r| r.get(0))?);
    }
    let sql = format!(
        "SELECT COUNT(*) FROM sessions s INDEXED BY idx_sessions_scope \
         WHERE s.brain = ? AND s.channel = ? AND s.archived = 1{}",
        filter.ungrouped_sql()
    );
    let mut statement = conn.prepare_cached(&sql)?;
    let mut total = 0;
    for (brain, channel) in filter.scopes(conn)? {
        total += statement.query_row([brain, channel], |r| r.get::<_, i64>(0))?;
    }
    Ok(total)
}
