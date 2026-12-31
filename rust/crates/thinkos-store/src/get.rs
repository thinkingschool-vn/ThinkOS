//! `GET /sessions/{id}`: the row of the chat, its messages and their marks.

use rusqlite::Connection;
use thinkos_types::plan::SessionsGet;

use crate::StoreError;
use crate::pyjson::{Json, Object};
use crate::rows::{self, text};
use crate::{messages, reactions};

/// Every column of `sessions`, in the order this database got them.
const SESSION: &str = "SELECT s.*, COALESCE(c.input_tokens,0) AS last_context_input_tokens, \
     COALESCE(c.provider,'') AS last_context_provider, \
     p.pinned_reasoning AS pinned_reasoning, p.pinned_by_owner AS pinned_by_owner, \
     b.locked_at AS execution_locked_at FROM sessions s \
     LEFT JOIN cloud_bindings b ON b.sid=s.id \
     LEFT JOIN subscription_request_context c ON c.session_id=s.id \
     LEFT JOIN session_prefs p ON p.session_id=s.id WHERE s.id = ?";

fn session(conn: &Connection, id: &str) -> Result<Option<Object>, StoreError> {
    // Not cached: a cached `s.*` would keep the columns of before an upgrade.
    let mut statement = conn.prepare(SESSION)?;
    let mut found = statement.query([id])?;
    found.next()?.map(rows::object).transpose()
}

pub(crate) fn answer(conn: &Connection, plan: &SessionsGet) -> Result<Option<String>, StoreError> {
    let Some(mut chat) = session(conn, &plan.session_id)? else {
        return Ok(None);
    };
    if plan.limit > 0 {
        let page = messages::page(conn, &plan.session_id, plan.limit, plan.tools)?;
        let mut shown = page.messages;
        reactions::attach(conn, plan, &mut shown)?;
        chat.insert("messages".into(), objects(shown));
        chat.insert("has_more".into(), Json::Bool(page.has_more));
        let count = "SELECT COUNT(*) AS n FROM messages WHERE session_id = ?";
        let total = rows::all(conn, count, &[text(&plan.session_id)])?
            .pop()
            .and_then(|mut row| row.shift_remove("n"));
        chat.insert("total".into(), total.unwrap_or(Json::Int(0)));
    } else {
        let mut all = messages::all(conn, &plan.session_id)?;
        reactions::attach(conn, plan, &mut all)?;
        chat.insert("messages".into(), objects(all));
    }
    for (key, value) in [
        ("brain_ui", &plan.brain_ui),
        ("brain_name", &plan.brain_name),
    ] {
        if let Some(value) = value {
            chat.insert(key.into(), Json::Str(value.clone()));
        }
    }
    Json::Object(chat).to_body().map(Some)
}

fn objects(all: Vec<Object>) -> Json {
    Json::Array(all.into_iter().map(Json::Object).collect())
}
