//! The line between `server/thinkos_line.py` and the Rust server: one TCP connection per engine turn, MCP session,
//! child process or clock, one JSON value per line. See `docs/dev/rust/dot-4-dac-ta.md`, sections 3 to 6.

use std::fmt;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

pub use crate::clock::*;
use crate::exact::plain;
pub use crate::frame::McpFrame;

pub const LINE_VERSION: u32 = 1;
/// A longer line closes the connection.
pub const MAX_LINE_BYTES: usize = 64 * 1024 * 1024;

/// The first line of a connection.
#[derive(Deserialize)]
pub struct Opening {
    pub v: u32,
    pub key: String,
    #[serde(flatten)]
    pub open: Open,
}

#[derive(Debug, Deserialize)]
#[serde(tag = "open", content = "job", rename_all = "snake_case")]
pub enum Open {
    Engine(Box<EngineJob>),
    Mcp(Box<McpJob>),
    Process(Box<ProcessJob>),
    Clock(ClockJob),
}

/// The answer to an [`Opening`]. Until it is `ready`, Python may still do the work itself.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum OpeningAnswer {
    Ready,
    Refused { why: String },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Wire {
    /// OpenAI Chat Completions and everything that copies it: `_cc_tool_loop`.
    Cc,
    /// Anthropic Messages: `anthropic_chat_with_mcp`.
    Anthropic,
}

/// How httpx of the Python process would reach the address of a job. Python alone works it out, exceptions such as
/// `NO_PROXY` included; the environment and the system settings of this process play no part.
#[derive(Clone, Default, PartialEq, Eq, Deserialize)]
pub struct Net {
    /// For this address. `None` is a direct connection.
    #[serde(default)]
    pub proxy: Option<NetProxy>,
    /// The trusted certificates: a file, or else a folder as OpenSSL reads it. With neither only plain http works.
    #[serde(default)]
    pub ca_file: Option<String>,
    #[serde(default)]
    pub ca_dir: Option<String>,
}

#[derive(Clone, PartialEq, Eq, Deserialize)]
pub struct NetProxy {
    /// `http`, `https` or `socks5`.
    pub scheme: String,
    /// IPv6 without brackets.
    pub host: String,
    #[serde(deserialize_with = "plain")]
    pub port: u16,
    /// Name and password.
    #[serde(default)]
    pub auth: Option<(String, String)>,
}

impl fmt::Debug for Net {
    /// Without the proxy: it may hold a password.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Net")
            .field("has_proxy", &self.proxy.is_some())
            .finish_non_exhaustive()
    }
}

/// A prepared turn. Python has settled the address, the headers, the reasoning fields and the limits.
#[derive(Clone, Deserialize)]
pub struct EngineJob {
    pub wire: Wire,
    /// Name in messages for people: `OpenRouter`, `Anthropic Compatible`.
    pub label: String,
    /// Name in `limit_exceeded` and for the memory of Python: the label for `cc`, `anthropic` or `anthropic-compat`.
    pub provider: String,
    pub url: String,
    /// Holds the API key.
    pub headers: Vec<(String, String)>,
    pub net: Net,
    pub model: String,
    /// `cc`: Chat Completions messages, cache mark included. `anthropic`: user and assistant messages only.
    pub messages: Vec<Value>,
    /// `anthropic` only: the system text.
    #[serde(default)]
    pub system: String,
    /// As they go into the request, cache mark included.
    pub tools: Vec<Value>,
    /// Fields added to every request: reasoning, service tier.
    #[serde(default)]
    pub extra: Map<String, Value>,
    /// `cc`: thinking is on, and these fields turn it off.
    #[serde(default)]
    pub thinking_fallback: Option<Map<String, Value>>,
    /// `anthropic`: the fast mode header and field.
    #[serde(default)]
    pub fast_headers: Vec<(String, String)>,
    #[serde(default)]
    pub fast_body: Map<String, Value>,
    /// `anthropic`: may ask the provider to drop thinking blocks that no longer match.
    #[serde(default)]
    pub thinking_binding: bool,
    /// `cc`: `required` or the name of the tool the first answer must call.
    #[serde(default)]
    pub required_tool: Option<String>,
    #[serde(default)]
    pub retry_empty_stream: bool,
    /// Ask for a stream; off when this provider refused one before.
    pub stream: bool,
    #[serde(deserialize_with = "plain")]
    pub max_rounds: u32,
    /// The owner gave this work: the message about used up rounds then names the setting of the owner.
    #[serde(default)]
    pub owner_turn: bool,
    /// Old tool results are shortened above this many characters in all; 0 never.
    #[serde(deserialize_with = "plain")]
    pub budget_chars: u64,
    /// Repeated results become references.
    pub repeat_refs: bool,
    /// `vi` or `en`.
    pub lang: String,
    /// Report every request for the usage ledger of a team.
    #[serde(default)]
    pub observe: bool,
}

impl fmt::Debug for EngineJob {
    /// Without headers and messages: a log must hold neither keys nor what people wrote.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("EngineJob")
            .field("wire", &self.wire)
            .field("provider", &self.provider)
            .field("model", &self.model)
            .finish_non_exhaustive()
    }
}

/// What an engine turn sends to Python.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum FromEngine {
    /// Yielded as it is.
    Event {
        event: Value,
    },
    /// Python checks it, announces it, runs it and answers [`ToEngine::Result`].
    Call {
        #[serde(deserialize_with = "plain")]
        id: u64,
        name: String,
        /// The arguments as JSON text, as the provider wrote them: numbers and nesting that only Python reads stay.
        args: String,
    },
    /// What the owner sent meanwhile; answered by [`ToEngine::Steer`].
    Steer,
    /// Something Python remembers after the turn: `limit`, `fast`, `no_stream`, `binding_off`, `request`, `saving`.
    Note {
        what: String,
        #[serde(flatten)]
        about: Map<String, Value>,
    },
    End,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum ToEngine {
    Result {
        #[serde(deserialize_with = "plain")]
        id: u64,
        text: String,
    },
    Steer {
        text: String,
    },
}

/// One MCP session. Closing the connection ends it, and with it every process it started.
#[derive(Clone, Deserialize)]
#[serde(tag = "transport", rename_all = "snake_case")]
pub enum McpJob {
    Stdio {
        label: String,
        program: String,
        args: Vec<String>,
        /// The whole environment, secrets included.
        env: Vec<(String, String)>,
        cwd: Option<String>,
    },
    Http {
        label: String,
        url: String,
        headers: Vec<(String, String)>,
        #[serde(default)]
        net: Net,
    },
}

impl fmt::Debug for McpJob {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let (kind, label) = match self {
            Self::Stdio { label, .. } => ("Stdio", label),
            Self::Http { label, .. } => ("Http", label),
        };
        f.debug_struct(kind)
            .field("label", label)
            .finish_non_exhaustive()
    }
}

/// One request on an MCP session. Requests of a session run side by side and are answered in any order.
#[derive(Clone, Deserialize)]
pub struct McpRequest {
    pub id: u64,
    #[serde(flatten)]
    pub ask: McpAsk,
    /// Milliseconds for this request. HTTP: for the longest silence of the server instead, as with httpx.
    pub timeout_ms: u64,
    /// HTTP: replaces headers of the same name for this request, for a renewed sign-in.
    #[serde(default)]
    pub headers: Vec<(String, String)>,
}

#[derive(Clone, Deserialize)]
#[serde(tag = "ask", rename_all = "snake_case")]
pub enum McpAsk {
    Initialize,
    ListTools,
    CallTool {
        tool: String,
        args: Value,
        /// `null` is a call outside the hub. The key must be there: a forgotten gate is not an open one.
        #[serde(deserialize_with = "Option::deserialize")]
        gate: Option<Box<Gate>>,
    },
}

/// What the last check before sending needs to know.
#[derive(Debug, Clone, Deserialize)]
pub struct Gate {
    /// The connector entry of the catalog.
    pub rule: Value,
    /// `readonly`, `safe` or `full`.
    pub perm: String,
    /// `suggest`, `auto`, `full` or `gated`.
    pub mode: String,
    /// The call runs for an account that is not the owner.
    pub account: bool,
    /// Mode `gated`: a person agreed to exactly this call.
    #[serde(default)]
    pub approved: bool,
}

/// The `id` of a last frame that answers no request: the process of the session has ended by itself. Requests start at 1.
pub const SESSION_ENDED: u64 = 0;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct McpAnswer {
    /// The request, or [`SESSION_ENDED`].
    pub id: u64,
    /// The server said that its tools changed since the last list: a list that Python remembers is old.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub tools_changed: bool,
    #[serde(flatten)]
    pub outcome: McpOutcome,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "outcome", rename_all = "snake_case")]
pub enum McpOutcome {
    /// The `result` of the server, unchanged.
    Ok { result: Value },
    /// The server answered with a JSON-RPC error.
    RpcError { error: Value },
    /// The last check said no. Nothing was sent.
    Denied { why: String },
    Failed {
        /// The same class names as `mcp_client.py` and httpx, so that the pool decides as before.
        kind: String,
        message: String,
        /// The request may have reached the server: it must not be sent again.
        sent: bool,
    },
}

/// A program with its pipes. Python writes the command; nothing here is looked up or added.
#[derive(Clone, Deserialize)]
pub struct ProcessJob {
    pub program: String,
    pub args: Vec<String>,
    pub env: Vec<(String, String)>,
    pub cwd: Option<String>,
}

impl fmt::Debug for ProcessJob {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("ProcessJob")
            .field("program", &self.program)
            .finish_non_exhaustive()
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum ToProcess {
    Stdin {
        text: String,
    },
    /// The polite end: the program may finish, and what it left running stays.
    CloseStdin,
    /// Everything it started goes.
    Kill,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum FromProcess {
    Started {
        #[serde(deserialize_with = "plain")]
        pid: u32,
    },
    Stdout {
        text: String,
    },
    Stderr {
        text: String,
    },
    /// The program left by itself, and what it started is on its own from now on. More output may follow.
    Left {
        code: Option<i32>,
    },
    /// The last frame. `code` is missing when a signal ended it.
    Exited {
        #[serde(default, deserialize_with = "plain")]
        code: Option<i32>,
    },
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn a_call_without_a_gate_is_refused_and_an_explicit_null_is_not() {
        let ask = |gate: Value| {
            let mut value =
                json!({"id": 1, "ask": "call_tool", "tool": "t", "args": {}, "timeout_ms": 1});
            if gate != "missing" {
                value["gate"] = gate;
            }
            serde_json::from_value::<McpRequest>(value)
        };
        assert!(ask(json!("missing")).is_err());
        assert!(ask(json!({"rule": {}, "perm": "full"})).is_err());
        assert!(matches!(
            ask(Value::Null).unwrap().ask,
            McpAsk::CallTool { gate: None, .. }
        ));
    }

    #[test]
    fn the_debug_output_holds_no_secret() {
        let opening: Opening = serde_json::from_value(json!({
            "v": 1, "key": "marker", "open": "engine",
            "job": {"wire": "cc", "label": "L", "provider": "p", "url": "u", "headers": [["Authorization", "marker"]],
                    "net": {"proxy": {"scheme": "http", "host": "h", "port": 1, "auth": ["marker", "marker"]}}, "model": "m", "messages": [{"content": "marker"}], "tools": [], "stream": true, "max_rounds": 1,
                    "budget_chars": 0, "repeat_refs": true, "lang": "vi"}
        }))
        .unwrap();
        assert!(!format!("{:?}", opening.open).contains("marker"));
        let process = ProcessJob {
            program: "p".into(),
            args: vec!["marker".into()],
            env: vec![("K".into(), "marker".into())],
            cwd: None,
        };
        assert!(!format!("{process:?}").contains("marker"));
    }
}
