//! What only Anthropic needs: cache marks, and thinking blocks that the API checks against the history before them.

use serde_json::{Map, Value, json};

const BINDING_BETA: &str = "thinking-binding-controls-2026-08-01";
/// These think even when the request does not ask for it.
const ALWAYS_THINKING: [&str; 5] = ["opus-5", "sonnet-5", "fable-5", "mythos-5", "haiku-5"];

/// `_anthropic_mark_last`: a copy of the last message with the cache mark on its last block. The history itself stays
/// without marks, because the API takes four at most and every round would add one.
pub fn marked_last(message: &Value) -> Value {
    let mark = json!({"type": "ephemeral"});
    let mut marked = message.clone();
    match marked.get_mut("content") {
        Some(content) if content.as_str().is_some_and(|text| !text.is_empty()) => {
            *content = json!([{"type": "text", "text": content.take(), "cache_control": mark}]);
        }
        Some(Value::Array(blocks)) => {
            if let Some(Value::Object(last)) = blocks.last_mut() {
                last.insert("cache_control".into(), mark);
            }
        }
        _ => {}
    }
    marked
}

/// `_anthropic_thinking_binding`: asks the API to drop thinking blocks bound to an older history instead of refusing
/// the request. Gives back the beta the request then needs.
pub fn bind_thinking(payload: &mut Map<String, Value>, model: &str) -> Option<&'static str> {
    let low = model.to_lowercase();
    let mut thinking = match payload.get("thinking").filter(|value| !value.is_null()) {
        Some(asked) => asked.as_object()?.clone(),
        None if ALWAYS_THINKING.iter().any(|name| low.contains(name)) => {
            Map::from_iter([("type".to_owned(), json!("adaptive"))])
        }
        None => return None,
    };
    if thinking.get("type").and_then(Value::as_str) != Some("adaptive") {
        return None;
    }
    thinking.insert(
        "block_binding".into(),
        json!({"prefix_mismatch_behavior": "drop_block"}),
    );
    payload.insert("thinking".into(), Value::Object(thinking));
    Some(BINDING_BETA)
}

/// Adds a beta next to any already asked for.
pub fn with_beta(headers: &mut Vec<(String, String)>, beta: &str) {
    match headers
        .iter_mut()
        .rev()
        .find(|(name, _)| name == "anthropic-beta")
    {
        Some((_, value)) if !value.is_empty() => *value = format!("{value},{beta}"),
        Some((_, value)) => *value = beta.to_owned(),
        None => headers.push(("anthropic-beta".into(), beta.into())),
    }
}

/// The endpoint does not know the request of [`bind_thinking`].
pub fn refuses_binding(status: u16, body: &str) -> bool {
    let low = body.to_lowercase();
    status == 400
        && (low.contains("block_binding") || low.contains(BINDING_BETA))
        && !low.contains("bound to a different conversation")
}

/// A thinking block in the history no longer matches what stands before it.
pub fn is_bound_elsewhere(status: u16, body: &str) -> bool {
    let low = body.to_lowercase();
    status == 400
        && low.contains("thinking")
        && [
            "bound to a different conversation",
            "invalid `signature`",
            "invalid signature",
        ]
        .iter()
        .any(|sign| low.contains(sign))
}

/// `_strip_thinking`: takes every thinking block out of the assistant turns. A turn of nothing else keeps its blocks,
/// for an empty turn is refused too. Gives back how many went.
pub fn strip_thinking(messages: &mut [Value]) -> usize {
    let mut removed = 0;
    for message in messages {
        if message.get("role").and_then(Value::as_str) != Some("assistant") {
            continue;
        }
        let Some(Value::Array(blocks)) = message.get_mut("content") else {
            continue;
        };
        let is_thinking = |block: &Value| {
            matches!(
                block.get("type").and_then(Value::as_str),
                Some("thinking" | "redacted_thinking")
            )
        };
        if blocks.iter().all(is_thinking) {
            continue;
        }
        let before = blocks.len();
        blocks.retain(|block| !is_thinking(block));
        removed += before - blocks.len();
    }
    removed
}
