//! A small chat database with the tables of `server/sessions.py` that the crate reads.

use rusqlite::Connection;
use tempfile::TempDir;
use thinkos_types::plan::{SessionsGet, SessionsList, SessionsSearch};

const SCHEMA: &str = "
PRAGMA journal_mode=WAL;
CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT, brain TEXT NOT NULL DEFAULT 'brain', engine TEXT,
    model TEXT, channel TEXT NOT NULL DEFAULT 'web', cli_session_id TEXT, created_at REAL NOT NULL,
    updated_at REAL NOT NULL, msg_count INTEGER NOT NULL DEFAULT 0, archived INTEGER NOT NULL DEFAULT 0,
    pinned INTEGER NOT NULL DEFAULT 0, project_id TEXT, pinned_provider TEXT, pinned_model TEXT);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, role TEXT NOT NULL,
    content TEXT, ts REAL NOT NULL, tool_calls_json TEXT, visual_content TEXT);
CREATE TABLE voice_receipts (session_id TEXT, utterance_id TEXT, message_id INTEGER, response_policy TEXT,
    answer_requested INTEGER, state TEXT);
CREATE TABLE cloud_bindings (sid TEXT PRIMARY KEY, locked_at REAL, effective_target TEXT);
CREATE TABLE subscription_request_context (session_id TEXT PRIMARY KEY, provider TEXT, input_tokens INTEGER);
CREATE TABLE session_prefs (session_id TEXT PRIMARY KEY, pinned_reasoning TEXT, pinned_by_owner INTEGER);
CREATE TABLE pin_order (session_id TEXT PRIMARY KEY, pos INTEGER NOT NULL);
CREATE TABLE session_unread (session_id TEXT PRIMARY KEY, brain TEXT NOT NULL, channel TEXT NOT NULL);
CREATE TABLE message_pins (session_id TEXT, message_id INTEGER, created_at REAL);
CREATE TABLE dm_reactions (session_id TEXT, message_id INTEGER, reactor TEXT, source_kind TEXT, value TEXT,
    reasons_json TEXT, axis TEXT, comment TEXT, stale INTEGER, revision INTEGER, status TEXT,
    status_reason TEXT, updated_at REAL);
CREATE INDEX idx_sessions_project ON sessions(project_id, updated_at DESC);
CREATE INDEX idx_sessions_scope ON sessions(brain, channel, archived, updated_at);
CREATE INDEX idx_sessions_pinned ON sessions(brain, channel) WHERE pinned = 1;
CREATE VIRTUAL TABLE messages_fts USING fts5(content);
CREATE TRIGGER messages_fts_ins AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts(rowid, content) VALUES (new.id, COALESCE(new.content, ''));
END;

INSERT INTO sessions (id, title, channel, created_at, updated_at, msg_count) VALUES
    ('a', 'Đơn hàng', 'web', 1, 10, 2), ('b', NULL, 'web', 2, 20, 1), ('bot', NULL, 'bot:shop', 3, 30, 0);
INSERT INTO sessions (id, channel, created_at, updated_at, pinned) VALUES ('p', 'web', 1, 5, 1);
INSERT INTO sessions (id, channel, created_at, updated_at, archived) VALUES ('old', 'web', 1, 40, 1);
INSERT INTO session_unread VALUES ('a', 'brain', 'web');
INSERT INTO messages (session_id, role, content, ts, tool_calls_json) VALUES
    ('a', 'user', 'doanh thu foo-bar', 1.5, NULL),
    ('a', 'assistant', 'xin chào', 2, '[{\"n\": 1.0, \"_sa\": 0}]'),
    ('b', 'user', 'kho', 3, NULL);
INSERT INTO message_pins VALUES ('a', 2, 1);
INSERT INTO dm_reactions VALUES ('a', 2, 'owner', '', 'like', '[\"missing\"]', '', NULL, 0, 1, '', NULL, 9);
INSERT INTO dm_reactions (session_id, message_id, reactor, value, reasons_json, updated_at)
    VALUES ('a', 1, 'agent:sale', 'wow', '[]', 9);
";

pub struct Fixture {
    _dir: TempDir,
    pub path: String,
    /// Stays open, as the writer of Python does.
    pub writer: Connection,
}

pub fn fixture() -> Fixture {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("conversations.db");
    let writer = Connection::open(&path).unwrap();
    writer.execute_batch(SCHEMA).unwrap();
    Fixture {
        path: path.to_str().unwrap().to_owned(),
        _dir: dir,
        writer,
    }
}

pub fn list(db: &Fixture) -> SessionsList {
    SessionsList {
        db: db.path.clone(),
        limit: 50,
        brain: Some(vec!["brain".into()]),
        project: None,
        channel: None,
        also_channels: Vec::new(),
        archived_only: false,
        unread_first: false,
    }
}

pub fn search(db: &Fixture, query: &str) -> SessionsSearch {
    SessionsSearch {
        db: db.path.clone(),
        query: query.into(),
        limit: 30,
        brain: None,
        channel: None,
        also_channels: Vec::new(),
    }
}

pub fn get(db: &Fixture, id: &str) -> SessionsGet {
    SessionsGet {
        db: db.path.clone(),
        session_id: id.into(),
        limit: 0,
        tools: true,
        brain_ui: None,
        brain_name: None,
        agent_name: "Sale".into(),
    }
}
