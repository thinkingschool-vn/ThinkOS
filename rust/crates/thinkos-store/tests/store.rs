//! The three answers over a small database, and what the store refuses to guess.

#![allow(clippy::unwrap_used)]

mod common;

use std::sync::atomic::{AtomicBool, Ordering};

use common::{fixture, get, list, search};
use serde_json::Value;
use thinkos_store::{Store, StoreError};
use thinkos_types::plan::Cancel;

fn json(body: &str) -> Value {
    serde_json::from_str(body).unwrap()
}

fn ids(rows: &Value, key: &str) -> Vec<String> {
    rows.as_array()
        .unwrap()
        .iter()
        .map(|r| r[key].as_str().unwrap().to_owned())
        .collect()
}

#[test]
fn a_list_has_pinned_then_newest_chats_and_the_archived_count() {
    let db = fixture();
    let store = Store::new(&db.path);
    let body = json(&store.sessions_list(&list(&db)).unwrap());

    assert_eq!(ids(&body["sessions"], "id"), ["p", "b", "a"]);
    assert_eq!(body["archived_count"], 1);

    let mut unread_first = list(&db);
    unread_first.unread_first = true;
    unread_first.limit = 2;
    let body = json(&store.sessions_list(&unread_first).unwrap());
    assert_eq!(ids(&body["sessions"], "id"), ["p", "a"]);
}

#[test]
fn a_row_has_the_bytes_python_would_send() {
    let db = fixture();
    let mut plan = list(&db);
    plan.limit = 1;
    plan.unread_first = false;
    plan.channel = Some("web".into());
    let body = Store::new(&db.path).sessions_list(&plan).unwrap();

    assert_eq!(
        body,
        concat!(
            r#"{"sessions":[{"id":"p","title":null,"brain":"brain","engine":null,"model":null,"#,
            r#""channel":"web","cli_session_id":null,"created_at":1.0,"updated_at":5.0,"#,
            r#""msg_count":0,"pinned":1,"project_id":null,"pinned_provider":null,"#,
            r#""pinned_model":null,"archived":false,"preview":null,"unread":false,"on_cloud":0}],"#,
            r#""archived_count":1}"#
        )
    );
}

#[test]
fn search_uses_fts_and_falls_back_to_like() {
    let db = fixture();
    let store = Store::new(&db.path);

    let body = json(
        &store
            .sessions_search(&search(&db, "doanh"), &Cancel::default())
            .unwrap(),
    );
    assert_eq!(body["results"][0]["snippet"], ">>>doanh<<< thu foo-bar");

    // "foo-bar" is no FTS5 query: the plain text is looked for.
    let body = json(
        &store
            .sessions_search(&search(&db, "foo-bar"), &Cancel::default())
            .unwrap(),
    );
    assert_eq!(body["results"][0]["snippet"], "doanh thu foo-bar");

    let body = store
        .sessions_search(&search(&db, "  "), &Cancel::default())
        .unwrap();
    assert_eq!(body, r#"{"results":[]}"#);
}

#[test]
fn a_chat_carries_its_messages_and_marks() {
    let db = fixture();
    let store = Store::new(&db.path);
    let body = store.sessions_get(&get(&db, "a")).unwrap().unwrap();

    assert!(body.contains(r#""tool_calls":[{"n":1.0}]"#), "{body}");
    let body = json(&body);
    let question = &body["messages"][0];
    assert_eq!(question["agent_reactions"][0]["name"], "Sale");
    let answer = &body["messages"][1];
    assert_eq!(answer["pinned"], true);
    assert_eq!(answer["reaction"]["reasons"][0], "missing");
    assert_eq!(answer["reaction"]["status"], "received");

    let mut page = get(&db, "a");
    page.limit = 1;
    page.tools = false;
    page.brain_ui = Some("brain".into());
    let body = json(&store.sessions_get(&page).unwrap().unwrap());
    assert_eq!(body["has_more"], true);
    assert_eq!(body["total"], 2);
    assert_eq!(body["brain_ui"], "brain");
    assert!(body["messages"][0].get("tool_calls").is_none());

    assert!(store.sessions_get(&get(&db, "gone")).unwrap().is_none());
}

#[test]
fn a_missing_table_or_column_is_an_error() {
    for change in [
        "DROP TABLE message_pins",
        "ALTER TABLE dm_reactions DROP COLUMN comment",
        "DROP INDEX idx_sessions_scope",
    ] {
        let db = fixture();
        db.writer.execute_batch(change).unwrap();
        let store = Store::new(&db.path);
        let failed =
            store.sessions_get(&get(&db, "a")).is_err() || store.sessions_list(&list(&db)).is_err();
        assert!(failed, "{change}");
    }
    let db = fixture();
    db.writer
        .execute_batch("DROP TABLE messages_fts")
        .unwrap_or(());
    assert!(
        Store::new(&db.path)
            .sessions_search(&search(&db, "kho"), &Cancel::default())
            .is_err()
    );
}

#[test]
fn data_python_would_treat_differently_is_left_to_python() {
    let db = fixture();
    db.writer
        .execute(
            "UPDATE messages SET tool_calls_json = '[NaN]' WHERE id = 2",
            [],
        )
        .unwrap();
    let answer = Store::new(&db.path).sessions_get(&get(&db, "a"));
    assert!(matches!(answer, Err(StoreError::Unsupported(_))));
}

#[test]
fn the_largest_page_limit_is_left_to_python() {
    // Python adds one to it, which SQLite cannot take.
    let db = fixture();
    let plan = thinkos_types::plan::SessionsGet {
        limit: i64::MAX,
        ..get(&db, "a")
    };
    assert!(Store::new(&db.path).sessions_get(&plan).is_err());
}

#[test]
fn it_reads_one_database_and_never_creates_one() {
    let db = fixture();
    let other = format!("{}.none", db.path);
    let mut plan = list(&db);
    plan.db = other.clone();

    let refused = Store::new(&db.path).sessions_list(&plan);
    assert!(matches!(refused, Err(StoreError::OtherDatabase)));
    assert!(Store::new(&other).sessions_list(&plan).is_err());
    assert!(!std::path::Path::new(&other).exists());
}

#[test]
fn a_clone_reads_again_after_close_and_sees_a_new_column() {
    let db = fixture();
    let store = Store::new(&db.path);
    store.sessions_get(&get(&db, "a")).unwrap();

    db.writer
        .execute_batch("ALTER TABLE sessions ADD COLUMN later TEXT DEFAULT 'x'")
        .unwrap();
    let body = store.clone().sessions_get(&get(&db, "a")).unwrap().unwrap();
    assert!(
        body.contains(r#""later":"x","last_context_input_tokens":0"#),
        "{body}"
    );

    store.close();
    assert!(store.sessions_get(&get(&db, "a")).unwrap().is_some());
}

#[test]
fn a_write_in_progress_never_shows_half_done() {
    let db = fixture();
    let store = Store::new(&db.path);
    let mut plan = get(&db, "b");
    plan.limit = 100_000;
    let stop = AtomicBool::new(false);

    std::thread::scope(|scope| {
        let writer = rusqlite::Connection::open(&db.path).unwrap();
        let stop = &stop;
        scope.spawn(move || {
            // A bounded number: every read goes through all of them.
            for _ in 0..3_000 {
                if stop.load(Ordering::Relaxed) {
                    break;
                }
                writer
                    .execute_batch(
                        "BEGIN IMMEDIATE;
                         INSERT INTO messages (session_id, role, content, ts) VALUES ('b', 'user', 'x', 4);
                         UPDATE sessions SET msg_count = msg_count + 1 WHERE id = 'b';
                         COMMIT;",
                    )
                    .unwrap();
            }
        });
        // Also when a check below fails, or the test would never end.
        let _stop = StopAtEnd(stop);
        for _ in 0..200 {
            let body = json(&store.sessions_get(&plan).unwrap().unwrap());
            let shown = body["messages"].as_array().unwrap().len();
            assert_eq!(body["total"].as_u64().unwrap() as usize, shown);
            assert_eq!(body["msg_count"], body["total"]);
        }
    });
}

struct StopAtEnd<'a>(&'a AtomicBool);

impl Drop for StopAtEnd<'_> {
    fn drop(&mut self) {
        self.0.store(true, Ordering::Relaxed);
    }
}

#[test]
fn a_search_nobody_waits_for_stops_and_the_store_goes_on() {
    let db = fixture();
    // Enough rows for SQLite to look at the signal.
    db.writer
        .execute_batch(
            "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 20000)
             INSERT INTO messages (session_id, role, content, ts) SELECT 'a', 'user', 'kho ' || i, i FROM n",
        )
        .unwrap();
    let store = Store::new(&db.path);
    let gone = Cancel::default();
    gone.cancel();
    let answer = store.sessions_search(&search(&db, "kho"), &gone);
    assert!(matches!(answer, Err(StoreError::Cancelled)), "{answer:?}");
    assert!(
        store
            .sessions_search(&search(&db, "kho"), &Cancel::default())
            .is_ok()
    );
}

#[test]
fn the_signal_of_one_search_does_not_stop_later_reads() {
    let db = fixture();
    db.writer
        .execute_batch(
            "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 5000)
             INSERT INTO sessions (id, brain, channel, created_at, updated_at) SELECT 's' || i, 'brain', 'web', i, i FROM n",
        )
        .unwrap();
    let store = Store::new(&db.path);
    let over = Cancel::default();
    store.sessions_search(&search(&db, "kho"), &over).unwrap();
    // As the server does once it has the answer.
    over.cancel();
    store.sessions_list(&list(&db)).unwrap();
}
