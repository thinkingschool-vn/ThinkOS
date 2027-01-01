use serde::{Deserialize, Deserializer, Serialize, de::DeserializeOwned};
use serde_json::{Map, Value};

use crate::exact::plain;

/// One event of an engine turn, as `query()` yields it in `server/claude_sdk_engine.py`.
///
/// Fields this crate does not know are kept in `extra`, so an event passes through Rust unchanged. Other values of
/// `type` (`usage`, `meta`, ... from `server/engine.py`) are outside this contract and are refused when parsing.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum EngineEvent {
    Text(TextEvent),
    ToolCall(ToolCallEvent),
    ToolResult(ToolResultEvent),
    Final(FinalEvent),
    Error(ErrorEvent),
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct TextEvent {
    pub content: String,
    #[serde(flatten)]
    pub extra: Map<String, Value>,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct ToolCallEvent {
    pub name: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub input: Option<Value>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub id: Option<String>,
    #[serde(flatten)]
    pub extra: Map<String, Value>,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct ToolResultEvent {
    pub content: String,
    /// `id` of the `tool_call` this answers; empty when the engine did not say.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tool_use_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub is_error: Option<bool>,
    #[serde(flatten)]
    pub extra: Map<String, Value>,
}

/// The end of a turn. In the `Option<Option<_>>` fields the outer `None` means the key is absent and the inner one
/// means it is `null`: Python sends `session_id: null` to say that the old session is dead.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct FinalEvent {
    pub content: String,
    /// The turn hit a sign-in refresh and the sign-in still holds: sending again works.
    #[serde(rename = "dua_token", default, skip_serializing_if = "Option::is_none")]
    pub token_race: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub resume_failed: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub is_error: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub subtype: Option<String>,
    /// The turn ended because of a sign-in refresh, whatever the state of the sign-in now.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub auth_refresh_race: Option<bool>,
    #[serde(
        default,
        deserialize_with = "present",
        skip_serializing_if = "Option::is_none"
    )]
    pub session_id: Option<Option<String>>,
    #[serde(
        default,
        deserialize_with = "present",
        skip_serializing_if = "Option::is_none"
    )]
    pub cost_usd: Option<Option<f64>>,
    #[serde(
        default,
        deserialize_with = "plain",
        skip_serializing_if = "Option::is_none"
    )]
    pub duration_ms: Option<u64>,
    #[serde(
        default,
        deserialize_with = "plain",
        skip_serializing_if = "Option::is_none"
    )]
    pub tokens_in: Option<u64>,
    #[serde(
        default,
        deserialize_with = "plain",
        skip_serializing_if = "Option::is_none"
    )]
    pub tokens_out: Option<u64>,
    /// The answer was complete but the engine never sent its closing summary.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub completion_recovered: Option<bool>,
    #[serde(flatten)]
    pub extra: Map<String, Value>,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct ErrorEvent {
    pub content: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub resume_failed: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub error_type: Option<String>,
    /// Absent and `null` differ, see [`FinalEvent`].
    #[serde(
        default,
        deserialize_with = "present",
        skip_serializing_if = "Option::is_none"
    )]
    pub status_code: Option<Option<i64>>,
    #[serde(flatten)]
    pub extra: Map<String, Value>,
}

/// Called only when the key is there, so `null` becomes `Some(None)`.
fn present<'de, D, T>(deserializer: D) -> Result<Option<Option<T>>, D::Error>
where
    D: Deserializer<'de>,
    T: DeserializeOwned,
{
    plain(deserializer).map(Some)
}
