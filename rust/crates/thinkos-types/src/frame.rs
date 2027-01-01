//! Reads the frames that Python sends over the line.

use serde::Deserialize;
use serde_json::Error;

use crate::line::{McpAnswer, McpOutcome, McpRequest, ToClock, ToEngine, ToProcess};

/// What Python sends on an MCP session.
#[derive(Clone)]
pub enum McpFrame {
    Ask(Box<McpRequest>),
    /// Nobody waits for the answer to this request any more: what has not been sent stays unsent. Gets no answer.
    Cancel {
        id: u64,
    },
    /// The answer to a request that cannot be carried out as it stands. Nothing is sent for it.
    Unfit(McpAnswer),
}

/// A frame from Python. `None` for anything that is none: the line is closed then.
pub trait FromLine: Sized {
    fn from_line(line: &[u8]) -> Option<Self>;
}

impl FromLine for ToEngine {
    fn from_line(line: &[u8]) -> Option<Self> {
        serde_json::from_slice(line).ok()
    }
}

impl FromLine for ToProcess {
    fn from_line(line: &[u8]) -> Option<Self> {
        serde_json::from_slice(line).ok()
    }
}

impl FromLine for ToClock {
    fn from_line(line: &[u8]) -> Option<Self> {
        serde_json::from_slice(line).ok()
    }
}

/// A request that is not complete fails alone: the other calls of the session go on.
impl FromLine for McpFrame {
    fn from_line(line: &[u8]) -> Option<Self> {
        let error = match serde_json::from_slice::<McpRequest>(line) {
            Ok(request) => return Some(Self::Ask(Box::new(request))),
            Err(error) => error,
        };
        let Head { id, ask } = serde_json::from_slice(line).ok()?;
        if ask == "cancel" {
            return Some(Self::Cancel { id });
        }
        let outcome = if is_too_deep(&error) {
            McpOutcome::Failed {
                kind: "ValueError".to_owned(),
                message: "tham số lồng nhau quá sâu, lời gọi chưa được gửi đi".to_owned(),
                sent: false,
            }
        } else {
            McpOutcome::Denied {
                why: "yêu cầu thiếu hoặc sai thông tin, kể cả thông tin quyền, nên không được gửi đi."
                    .to_owned(),
            }
        };
        Some(Self::Unfit(McpAnswer {
            id,
            tools_changed: false,
            outcome,
        }))
    }
}

/// What every frame of an MCP session has. The rest is passed over however deep it is.
#[derive(Deserialize)]
struct Head {
    id: u64,
    ask: String,
}

/// serde_json reads 128 levels. It has no other way to say that this was the reason.
fn is_too_deep(error: &Error) -> bool {
    error.to_string().starts_with("recursion limit exceeded")
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::line::{McpAsk, Open, Opening};
    use serde_json::json;

    fn read(line: &str) -> Option<McpFrame> {
        McpFrame::from_line(line.as_bytes())
    }

    fn call(args: &str, gate: &str) -> String {
        format!(r#"{{"id":7,"ask":"call_tool","timeout_ms":5,"tool":"t","args":{args}{gate}}}"#)
    }

    #[test]
    fn a_request_that_is_not_complete_fails_alone() {
        let gates = [
            "",
            r#","gate":{"rule":{},"perm":"full"}"#,
            r#","gate":{"rule":{},"perm":"full","mode":"full","account":1}"#,
        ];
        for gate in gates {
            let Some(McpFrame::Unfit(answer)) = read(&call("{}", gate)) else {
                panic!("{gate}");
            };
            assert_eq!(answer.id, 7);
            assert!(matches!(answer.outcome, McpOutcome::Denied { .. }));
        }
    }

    #[test]
    fn arguments_that_are_too_deep_are_not_sent() {
        let deep = |levels: usize| format!("{}1{}", r#"{"a":"#.repeat(levels), "}".repeat(levels));
        let ready = read(&call(&deep(100), r#","gate":null"#));
        assert!(matches!(ready, Some(McpFrame::Ask(_))));
        for levels in [140, 100_000] {
            let Some(McpFrame::Unfit(answer)) = read(&call(&deep(levels), r#","gate":null"#))
            else {
                panic!("{levels}");
            };
            assert!(
                matches!(answer.outcome, McpOutcome::Failed { kind, sent: false, .. } if kind == "ValueError")
            );
        }
    }

    #[test]
    fn cancelling_needs_only_the_number() {
        let cancel = read(r#"{"id":3,"ask":"cancel"}"#);
        assert!(matches!(cancel, Some(McpFrame::Cancel { id: 3 })));
        for none in [
            "",
            "{}",
            "[1]",
            r#"{"id":3}"#,
            r#"{"ask":"cancel"}"#,
            "{broken",
        ] {
            assert!(read(none).is_none(), "{none}");
        }
    }

    #[test]
    fn numbers_reach_the_arguments_digit_by_digit() {
        let numbers = r#"[123456789012345678901234567890123456789012345,18446744073709551616,-9223372036854775809,0.1,1e+22,-0.0,1.0]"#;
        let args = format!(r#"{{"n":{numbers}}}"#);
        let Some(McpFrame::Ask(request)) = read(&call(&args, r#","gate":null"#)) else {
            panic!("refused");
        };
        let McpAsk::CallTool { args: found, .. } = request.ask else {
            panic!("another request");
        };
        assert_eq!(found.to_string(), args);
    }

    #[test]
    fn numbers_of_tagged_frames_are_read() {
        let result = ToEngine::from_line(br#"{"type":"result","id":4,"text":"x"}"#);
        assert!(matches!(result, Some(ToEngine::Result { id: 4, .. })));
        let exited = |code| json!({"type": "exited", "code": code});
        for code in [Some(-1), None] {
            let frame: crate::line::FromProcess = serde_json::from_value(exited(code)).unwrap();
            assert_eq!(frame, crate::line::FromProcess::Exited { code });
            let text = exited(code).to_string();
            assert_eq!(
                serde_json::from_str::<crate::line::FromProcess>(&text).unwrap(),
                frame
            );
        }
    }

    #[test]
    fn a_job_is_read_from_text_with_its_numbers() {
        let line = r#"{"v":1,"key":"k","open":"engine","job":{"wire":"cc","label":"L","provider":"p","url":"u",
            "headers":[],"net":{"proxy":{"scheme":"http","host":"h","port":3128}},"model":"m","messages":[{"n":123456789012345678901234567890123456789012345}],"tools":[],
            "extra":{"effort":2},"stream":true,"max_rounds":500,"budget_chars":9000000000,"repeat_refs":true,
            "lang":"vi"}}"#;
        let opening: Opening = serde_json::from_str(line).unwrap();
        let Open::Engine(job) = opening.open else {
            panic!("another job");
        };
        assert_eq!((job.max_rounds, job.budget_chars), (500, 9_000_000_000));
        assert_eq!(
            job.messages[0]["n"].to_string(),
            "123456789012345678901234567890123456789012345"
        );
        assert_eq!(job.extra["effort"], 2);
        assert_eq!(job.net.proxy.unwrap().port, 3128);
    }
}
