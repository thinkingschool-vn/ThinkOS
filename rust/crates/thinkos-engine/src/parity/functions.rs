use hyper::header::{HeaderMap, HeaderName, HeaderValue};
use serde_json::{Map, Value, json};

use super::cases;
use crate::conversation::{Cell, append, edit, read, trim_old_results};
use crate::errors::{
    failure_event, http_error, is_tool_syntax_failure, refuses_fast, refuses_stream,
    refuses_thinking, status_of_stream_error, stream_error_event,
};
use crate::guard::Guard;
use crate::http::Failure;
use crate::limits::parse_limit_error;
use crate::link::request_usage;
use crate::repeat::RepeatResults;
use crate::retry_after::retry_after_at;
use crate::text::{dumps, head, len, loads};
use crate::thinking::{
    bind_thinking, is_bound_elsewhere, marked_last, refuses_binding, strip_thinking, with_beta,
};
use crate::words::{Lang, rounds_left, rounds_used};

/// 2026-08-09T09:50:00Z
const NOW: f64 = 1_786_269_000.0;

fn string(value: &Value) -> &str {
    value.as_str().unwrap()
}

fn strings(map: &Value) -> Vec<(String, String)> {
    let pairs = map.as_object().unwrap().iter();
    pairs
        .map(|(key, value)| (key.clone(), string(value).to_owned()))
        .collect()
}

fn headers(map: &Value) -> HeaderMap {
    strings(map)
        .into_iter()
        .map(|(name, value)| {
            (
                name.parse::<HeaderName>().unwrap(),
                value.parse::<HeaderValue>().unwrap(),
            )
        })
        .collect()
}

/// Compared as text, so that the order of keys counts.
fn same(ours: &Value, python: &Value, case: &Value) {
    assert_eq!(dumps(ours), dumps(python), "case {}", dumps(case));
}

fn status(value: &Value) -> u16 {
    u16::try_from(value.as_u64().unwrap()).unwrap()
}

#[test]
fn limits() {
    for case in cases("pure.json", "limits") {
        let ours = parse_limit_error(string(&case[0])).map(|fact| {
            json!({
                "kind": fact.kind, "limit": fact.limit, "requested": fact.requested, "source": fact.source,
                "used": fact.used, "retry_after": fact.retry_after, "raw": fact.raw,
                "window_full": fact.window_full(), "remedy": fact.remedy(), "shrink": fact.shrink_target(),
            })
        });
        same(&json!(ours), &case[1], &case);
    }
}

#[test]
fn http_errors() {
    for case in cases("pure.json", "http_error") {
        let body = string(&case[1]);
        let fact = parse_limit_error(body);
        let ours = http_error(
            "Nhà",
            status(&case[0]),
            body,
            &headers(&case[2]),
            fact.as_ref(),
        );
        same(&ours, &case[3], &case);
    }
}

#[test]
fn time_to_wait() {
    for case in cases("pure.json", "retry_after") {
        let ours = retry_after_at(&headers(&case[0]), NOW);
        match (ours, case[1].as_f64()) {
            (Some(ours), Some(python)) => assert!((ours - python).abs() < 1e-5, "{case}: {ours}"),
            (ours, python) => assert_eq!(ours, python, "{case}"),
        }
    }
}

#[test]
fn errors_inside_a_stream() {
    for case in cases("pure.json", "stream_error") {
        let ours = stream_error_event(string(&case[0]), "ChatGPT", &case[1]);
        same(&ours, &case[2], &case);
    }
}

#[test]
fn failures() {
    for case in cases("pure.json", "failure") {
        let mut failure = Failure::new(string(&case[1]).to_owned().leak(), string(&case[2]));
        failure.sent_times = u32::try_from(case[3].as_u64().unwrap()).unwrap();
        let ours = failure_event(Lang::of(string(&case[0])), "Nhà lỗi", &failure);
        same(&ours, &case[4], &case);
    }
}

#[test]
fn reasons_of_a_refusal() {
    for case in cases("pure.json", "refusals") {
        let (code, body) = (status(&case[0]), string(&case[1]));
        let ours = json!({
            "stream": refuses_stream(code, body), "fast": refuses_fast(code, body, "service_tier"),
            "speed": refuses_fast(code, body, "speed"), "thinking": refuses_thinking(code, body),
            "syntax": is_tool_syntax_failure(body), "binding": refuses_binding(code, body),
            "elsewhere": is_bound_elsewhere(code, body), "status": status_of_stream_error(&case[2]),
        });
        same(&ours, &case[3], &case);
    }
}

#[test]
fn thinking_blocks_and_cache_marks() {
    for case in cases("pure.json", "thinking") {
        let mut messages = case[0].as_array().unwrap().clone();
        same(&marked_last(messages.last().unwrap()), &case[1], &case);
        assert_eq!(json!(strip_thinking(&mut messages)), case[3], "{case}");
        same(&json!(messages), &case[2], &case);

        let mut payload: Map<String, Value> = case[5].as_object().unwrap().clone();
        let beta = bind_thinking(&mut payload, string(&case[4]));
        same(&json!(payload), &case[6], &case);
        let mut headers = strings(&case[7]);
        if let Some(beta) = beta {
            with_beta(&mut headers, beta);
        }
        assert_eq!(headers, strings(&case[8]), "{case}");
    }
}

/// A long text by its length and ends, as the script writes it.
fn shape(text: &str) -> Value {
    let all = len(text);
    let start = text
        .char_indices()
        .nth(all.saturating_sub(330))
        .map_or(0, |(at, _)| at);
    json!([all, head(text, 30), text[start..]])
}

#[test]
fn old_results_are_trimmed() {
    for case in cases("pure.json", "trim") {
        let spec = case[0].as_array().unwrap();
        let mut messages: Vec<Value> = spec
            .iter()
            .map(|one| {
                let times = usize::try_from(one[2].as_u64().unwrap()).unwrap();
                let text = string(&one[1]).repeat(times);
                match string(&one[0]) {
                    "user" => json!({"role": "user", "content": [
                        {"type": "text", "text": "a"}, {"type": "tool_result", "content": text}]}),
                    "text" => json!({"role": "user", "content": text}),
                    role => json!({"role": role, "content": text}),
                }
            })
            .collect();
        let cut = trim_old_results(&mut messages, case[1].as_u64().unwrap());
        assert_eq!(json!(cut), case[2], "{}", case[0]);
        let shapes: Vec<Value> = (0..messages.len())
            .map(|message| {
                let whole = read(
                    &messages,
                    Cell {
                        message,
                        block: None,
                    },
                );
                let block = || {
                    read(
                        &messages,
                        Cell {
                            message,
                            block: Some(1),
                        },
                    )
                };
                shape(whole.or_else(block).unwrap())
            })
            .collect();
        same(&json!(shapes), &case[3], &case[0]);
    }
}

#[test]
fn repeated_results() {
    for case in cases("pure.json", "repeat") {
        let mut repeat = RepeatResults::new(case[0].as_bool().unwrap());
        let mut messages: Vec<Value> = Vec::new();
        let cell = |message| Cell {
            message,
            block: None,
        };
        let number = |value: &Value| usize::try_from(value.as_u64().unwrap()).unwrap();
        for op in case[1].as_array().unwrap() {
            if op[0] == "cut" {
                let text = edit(&mut messages, cell(number(&op[1]))).unwrap();
                *text = head(text, number(&op[2])).to_owned();
                assert_eq!(json!(repeat.after_trim(&mut messages)), op[3], "{case}");
                continue;
            }
            let text = string(&op[3]).repeat(number(&op[4]));
            let at = cell(messages.len());
            let text = repeat.place(&messages, at, string(&op[1]), &dumps(&op[2]), text);
            let text = text.0;
            messages.push(json!({"role": "tool", "content": text}));
            append(&mut messages, at, string(&op[5]));
        }
        let shapes: Vec<Value> = (0..messages.len())
            .map(|message| shape(read(&messages, cell(message)).unwrap()))
            .collect();
        same(&json!(shapes), &case[2], &case[1]);
    }
}

#[test]
fn the_guard() {
    for rounds in cases("pure.json", "guard") {
        let mut guard = Guard::default();
        for round in rounds.as_array().unwrap() {
            let calls = round[0].as_array().unwrap().iter();
            let calls =
                calls.map(|call| (string(&call[0]).to_owned(), string(&call[1]).to_owned()));
            guard.record(
                calls.collect(),
                round[1].as_array().unwrap().iter().map(string),
            );
            let ours = json!([guard.warning(), guard.stuck().then(|| guard.describe()),]);
            same(&ours, &json!([round[2], round[3]]), &rounds);
        }
    }
}

#[test]
fn json_is_read_and_written_as_python_does() {
    for case in cases("pure.json", "json") {
        let ours = loads(string(&case[0])).ok().map(|value| dumps(&value));
        assert_eq!(json!(ours), case[1], "{:.300}", case[0]);
    }
}

#[test]
fn the_end_of_the_rounds() {
    for case in cases("pure.json", "words") {
        let rounds = u32::try_from(case[2].as_u64().unwrap()).unwrap();
        let ours = rounds_used(Lang::of(string(&case[0])), rounds, case[1] == true);
        same(&ours, &case[3], &case);
        let first = (0..rounds).position(|round| !rounds_left(round, rounds).is_empty());
        let python = usize::try_from(case[4].as_i64().unwrap()).ok();
        assert_eq!(first, python, "{case}");
    }
}

#[test]
fn usage_of_a_request() {
    for case in cases("pure.json", "usage") {
        same(&request_usage(&case[0], "e"), &case[1], &case);
    }
}
