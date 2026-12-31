//! The JSON of `EngineEvent` must match what `server/claude_sdk_engine.py` yields.

use serde_json::{Value, json};
use thinkos_types::{EngineEvent, FinalEvent, TextEvent};

fn round_trip(value: &Value) -> Value {
    let event: EngineEvent = serde_json::from_value(value.clone()).expect("event must parse");
    serde_json::to_value(event).expect("event must serialize")
}

#[test]
fn events_recorded_from_the_python_engine_survive_a_round_trip() {
    // Output of `map_message` for real claude-agent-sdk message objects.
    let recorded: Vec<Value> =
        serde_json::from_str(include_str!("fixtures/claude_sdk_events.json")).unwrap();
    assert_eq!(recorded.len(), 8);
    for event in &recorded {
        assert_eq!(&round_trip(event), event);
    }
}

#[test]
fn events_built_in_query_survive_a_round_trip() {
    let events = [
        json!({"type": "final", "content": "ok", "session_id": "s", "completion_recovered": true}),
        json!({"type": "final", "content": "ok", "session_id": null, "completion_recovered": true}),
        json!({"type": "error", "content": "x"}),
        json!({"type": "error", "content": "x", "error_type": "TimeoutError", "status_code": null}),
        json!({"type": "error", "content": "x", "error_type": "ApiError", "status_code": 529}),
    ];
    for event in &events {
        assert_eq!(&round_trip(event), event);
    }
}

#[test]
fn a_missing_field_and_a_null_field_stay_different() {
    let missing: EngineEvent =
        serde_json::from_value(json!({"type": "final", "content": ""})).unwrap();
    let null: EngineEvent =
        serde_json::from_value(json!({"type": "final", "content": "", "session_id": null}))
            .unwrap();
    assert_eq!(
        missing,
        EngineEvent::Final(FinalEvent {
            session_id: None,
            ..Default::default()
        })
    );
    assert_eq!(
        null,
        EngineEvent::Final(FinalEvent {
            session_id: Some(None),
            ..Default::default()
        })
    );
}

#[test]
fn unknown_fields_are_kept() {
    let events = [
        json!({"type": "text", "content": "a", "later": [1, {"b": 2}]}),
        json!({"type": "tool_call", "name": "Read", "input": {}, "id": "1", "later": 1}),
        json!({"type": "tool_result", "content": "", "tool_use_id": "1", "is_error": true, "later": null}),
        json!({"type": "final", "content": "", "tokens_cache_read": 12}),
        json!({"type": "error", "content": "", "tam_thoi": true, "ma": 503}),
    ];
    for event in &events {
        assert_eq!(&round_trip(event), event);
    }
}

#[test]
fn the_type_tag_does_not_leak_into_the_unknown_fields() {
    let event: EngineEvent =
        serde_json::from_value(json!({"type": "text", "content": "a", "later": 1})).unwrap();
    let EngineEvent::Text(text) = event else {
        panic!("expected a text event");
    };
    assert_eq!(text.extra.keys().collect::<Vec<_>>(), ["later"]);
}

#[test]
fn a_tool_call_without_input_or_id_is_valid() {
    // server/engine.py yields these shapes for its own notices.
    let event = json!({"type": "tool_call", "name": "javis_wait_quota", "content": "waiting"});
    assert_eq!(round_trip(&event), event);
}

#[test]
fn tool_input_keeps_the_key_order_of_the_model() {
    let raw = r#"{"type":"tool_call","name":"t","input":{"z":1,"a":2},"id":"1"}"#;
    let event: EngineEvent = serde_json::from_str(raw).unwrap();
    assert_eq!(serde_json::to_string(&event).unwrap(), raw);
}

#[test]
fn a_text_event_built_in_rust_has_only_its_own_fields() {
    let event = EngineEvent::Text(TextEvent {
        content: "Chào".into(),
        ..Default::default()
    });
    assert_eq!(
        serde_json::to_string(&event).unwrap(),
        r#"{"type":"text","content":"Chào"}"#
    );
}

#[test]
fn bad_events_are_refused_with_the_reason() {
    let cases = [
        (json!({"content": "x"}), "missing field `type`"),
        (json!({"type": "text"}), "missing field `content`"),
        (
            json!({"type": "tool_call", "input": {}}),
            "missing field `name`",
        ),
        (
            json!({"type": "usage", "input": 1}),
            "unknown variant `usage`",
        ),
    ];
    for (value, reason) in cases {
        let error = serde_json::from_value::<EngineEvent>(value)
            .unwrap_err()
            .to_string();
        assert!(error.contains(reason), "{error}");
    }
}
