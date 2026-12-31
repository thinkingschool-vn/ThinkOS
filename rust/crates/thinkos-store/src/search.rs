//! `SessionStore.search`: FTS5 first, LIKE when the query is nothing FTS5 can read.

use rusqlite::types::Value;
use rusqlite::{Connection, ErrorCode, params_from_iter};
use thinkos_types::plan::SessionsSearch;

use crate::StoreError;
use crate::list::ON_CLOUD;
use crate::pyjson::{Json, Object};
use crate::rows::{self, marks, text};
use crate::scope::{brain_condition, brain_keys};

/// `str.strip()` of Python, which also takes the four separator controls.
fn strip(value: &str) -> &str {
    value.trim_matches(|c: char| c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c))
}

/// `_sanitize_fts`: drops what would make FTS5 raise.
fn sanitize(query: &str) -> String {
    let mut q = strip(query).to_owned();
    if q.matches('"').count() % 2 != 0 {
        q = q.replace('"', "");
    }
    let q = q.replace(['(', ')', ':', '^', '{', '}', '[', ']'], " ");
    strip(&q).to_owned()
}

/// The narrowing by brain and channel, with its parameters.
fn narrowing(plan: &SessionsSearch) -> (String, Vec<Value>) {
    let keys = brain_keys(plan.brain.as_deref());
    let mut sql = brain_condition(&keys)
        .map(|c| format!(" AND {c}"))
        .unwrap_or_default();
    let mut params: Vec<Value> = keys.iter().map(|k| text(k)).collect();
    let channel = strip(plan.channel.as_deref().unwrap_or_default());
    if channel.is_empty() {
        // A search over everything leaves the chats of a team out.
        sql.push_str(
            " AND COALESCE(s.channel, '') NOT LIKE 'team:%' \
             AND COALESCE(s.channel, '') NOT LIKE 'teammate:%'",
        );
        return (sql, params);
    }
    let also = plan.also_channels.iter().map(String::as_str);
    let channels: Vec<&str> = std::iter::once(channel)
        .chain(also.filter(|c| !c.is_empty() && *c != channel))
        .collect();
    match channels.len() {
        1 => sql.push_str(" AND s.channel = ?"),
        n => sql.push_str(&format!(" AND s.channel IN ({})", marks(n))),
    }
    params.extend(channels.iter().map(|c| text(c)));
    (sql, params)
}

fn columns(snippet: &str) -> String {
    format!(
        "SELECT m.session_id, m.role, m.ts, {snippet} AS snippet, \
         s.title, s.brain, s.engine, s.updated_at, COALESCE(s.pinned, 0) AS pinned, \
         COALESCE(s.archived, 0) AS archived, s.project_id, s.channel, {ON_CLOUD} AS on_cloud "
    )
}

/// `None` when SQLite refuses the query itself, which Python answers with LIKE.
fn full_text(
    conn: &Connection,
    sql: &str,
    params: &[Value],
) -> Result<Option<Vec<Object>>, StoreError> {
    // A missing table or column fails here and stays an error.
    let mut statement = conn.prepare_cached(sql)?;
    let mut rows = statement.query(params_from_iter(params))?;
    let mut out = Vec::new();
    loop {
        match rows.next() {
            Ok(Some(row)) => out.push(rows::object(row)?),
            Ok(None) => return Ok(Some(out)),
            // SQLITE_ERROR: the MATCH expression; a locked or broken file has a code of its own.
            Err(rusqlite::Error::SqliteFailure(e, _)) if e.code == ErrorCode::Unknown => {
                return Ok(None);
            }
            Err(e) => return Err(e.into()),
        }
    }
}

fn like(conn: &Connection, plan: &SessionsSearch, q: &str) -> Result<Vec<Object>, StoreError> {
    let escaped = q
        .replace('\\', "\\\\")
        .replace('%', "\\%")
        .replace('_', "\\_");
    let (narrow, narrow_params) = narrowing(plan);
    let sql = format!(
        "{}FROM messages m JOIN sessions s ON s.id = m.session_id \
         WHERE m.content LIKE ? ESCAPE '\\'{narrow} ORDER BY pinned DESC, m.ts DESC LIMIT ?",
        columns("substr(m.content, max(1, instr(m.content, ?) - 30), 120)")
    );
    let mut params = vec![text(q), text(&format!("%{escaped}%"))];
    params.extend(narrow_params);
    params.push(Value::Integer(plan.limit));
    rows::all(conn, &sql, &params)
}

fn results(conn: &Connection, plan: &SessionsSearch) -> Result<Vec<Object>, StoreError> {
    let q = strip(&plan.query);
    if q.is_empty() {
        return Ok(Vec::new());
    }
    let fts_query = sanitize(q);
    if !fts_query.is_empty() {
        let (narrow, narrow_params) = narrowing(plan);
        let sql = format!(
            "{}FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid \
             JOIN sessions s ON s.id = m.session_id \
             WHERE messages_fts MATCH ?{narrow} ORDER BY pinned DESC, rank LIMIT ?",
            columns("snippet(messages_fts, 0, '>>>', '<<<', '\u{2026}', 12)")
        );
        let mut params = vec![text(&fts_query)];
        params.extend(narrow_params);
        params.push(Value::Integer(plan.limit));
        if let Some(found) = full_text(conn, &sql, &params)? {
            return Ok(found);
        }
    }
    like(conn, plan, q)
}

pub(crate) fn answer(conn: &Connection, plan: &SessionsSearch) -> Result<String, StoreError> {
    let found = results(conn, plan)?.into_iter().map(Json::Object).collect();
    let mut body = Object::new();
    body.insert("results".into(), Json::Array(found));
    Json::Object(body).to_body()
}
