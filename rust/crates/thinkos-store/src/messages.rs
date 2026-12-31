//! `get_messages`, `get_messages_page` and `_tin`: messages as they leave the store.

use rusqlite::Connection;
use rusqlite::types::Value;
use sha2::{Digest, Sha256};

use crate::StoreError;
use crate::pyjson::{self, Json, Object};
use crate::rows::{self, text};

const VOICE: &str = "(SELECT json_object('utterance_id',utterance_id,'message_id',message_id,\
     'response_policy',response_policy,'answer_requested',answer_requested,'state',state) \
     FROM voice_receipts WHERE message_id=messages.id) AS voice_metadata FROM messages";

pub(crate) struct Page {
    pub(crate) messages: Vec<Object>,
    pub(crate) has_more: bool,
}

pub(crate) fn all(conn: &Connection, session: &str) -> Result<Vec<Object>, StoreError> {
    let sql = format!(
        "SELECT id, role, content, ts, tool_calls_json, {VOICE} \
         WHERE session_id = ? ORDER BY ts, id"
    );
    let found = rows::all(conn, &sql, &[text(session)])?;
    found.into_iter().map(message).collect()
}

/// The newest `limit` messages, oldest first. One more is read to learn whether older ones exist.
pub(crate) fn page(
    conn: &Connection,
    session: &str,
    limit: i64,
    tools: bool,
) -> Result<Page, StoreError> {
    let extra = if tools {
        "tool_calls_json"
    } else {
        "visual_content"
    };
    let sql = format!(
        "SELECT id, role, content, ts, {extra}, {VOICE} \
         WHERE session_id = ? ORDER BY ts DESC, id DESC LIMIT ?"
    );
    let with_one_more = limit
        .checked_add(1)
        .ok_or(StoreError::Unsupported("a page limit that leaves no room"))?;
    let params = [text(session), Value::Integer(with_one_more)];
    let mut found = rows::all(conn, &sql, &params)?;
    let keep = usize::try_from(limit).unwrap_or(usize::MAX);
    let has_more = found.len() > keep;
    found.truncate(keep);
    found.reverse();
    let messages = found.into_iter().map(message).collect::<Result<_, _>>()?;
    Ok(Page { messages, has_more })
}

/// `content_sha` of the stored text.
fn content_sha(content: Option<&Json>) -> Result<String, StoreError> {
    let raw = match content {
        Some(Json::Str(s)) => s.as_str(),
        None | Some(Json::Null) => "",
        _ => return Err(StoreError::Unsupported("content that is not text")),
    };
    let digest = Sha256::digest(raw.as_bytes());
    Ok(digest.iter().map(|byte| format!("{byte:02x}")).collect())
}

/// The text of a JSON column, when there is any.
fn stored(row: &mut Object, column: &str) -> Result<Option<String>, StoreError> {
    match row.shift_remove(column) {
        Some(Json::Str(s)) if !s.is_empty() => Ok(Some(s)),
        Some(value) if value.truthy() => Err(StoreError::Unsupported("JSON that is not text")),
        _ => Ok(None),
    }
}

fn message(mut row: Object) -> Result<Object, StoreError> {
    let tool_calls = stored(&mut row, "tool_calls_json")?;
    let voice = stored(&mut row, "voice_metadata")?;
    if row
        .get("visual_content")
        .is_some_and(|value| !value.truthy())
    {
        row.shift_remove("visual_content");
    }
    let sha = content_sha(row.get("content"))?;
    row.insert("content_sha".into(), Json::Str(sha));
    if let Some(stored) = tool_calls {
        let parsed = match pyjson::loads(&stored) {
            Ok(value) => value,
            Err(pyjson::LoadError::Invalid) => Json::Null,
            Err(pyjson::LoadError::Unsupported) => {
                return Err(StoreError::Unsupported("stored tool calls"));
            }
        };
        row.insert("tool_calls".into(), parsed);
    }
    if let Some(stored) = voice {
        let parsed =
            pyjson::loads(&stored).map_err(|_| StoreError::Unsupported("stored voice metadata"))?;
        row.insert("voice_metadata".into(), parsed);
    }
    Ok(row)
}
