//! The JSON-RPC part that both transports share.

use serde::{Deserialize, de::IgnoredAny};
use serde_json::{Map, Value, json};

use crate::json::Unreadable;

pub(crate) const PROTOCOL: &str = "2025-06-18";
pub(crate) const INITIALIZE: &str = "initialize";
pub(crate) const INITIALIZED: &str = "notifications/initialized";

/// once_ledger.py looks for this name in a text: the call may have been carried out, so a job must not repeat it.
pub(crate) const UNSURE: &str = "RemoteProtocolError";

/// Why a request has no result.
#[derive(Debug, Clone)]
pub(crate) enum Problem {
    /// The server answered with a JSON-RPC error.
    Rpc(Value),
    Failed {
        /// The class that Python raises at the same place.
        kind: &'static str,
        message: String,
    },
}

impl Problem {
    pub(crate) fn failed(kind: &'static str, message: impl Into<String>) -> Self {
        Self::Failed {
            kind,
            message: message.into(),
        }
    }

    /// An answer that came and that nobody can read. Waiting longer would not bring another one.
    pub(crate) fn unreadable(why: Unreadable) -> Self {
        let why = match why {
            Unreadable::TooDeep => "lồng nhau quá sâu",
            Unreadable::LongNumber => "có số quá dài",
            Unreadable::NotJson => "không phải JSON",
        };
        let message = format!(
            "máy chủ đã trả lời nhưng câu trả lời {why} nên không đọc được, không rõ kết quả ra sao ({UNSURE})"
        );
        Self::failed("ValueError", message)
    }

    /// The server turned the handshake down.
    pub(crate) fn of_handshake(self, kind: &'static str) -> Self {
        match self {
            Self::Rpc(error) => {
                let text: String = crate::json::dumps(&error).chars().take(300).collect();
                Self::failed(kind, format!("initialize lỗi: {text}"))
            }
            failed => failed,
        }
    }
}

pub(crate) fn hello() -> Value {
    json!({
        "protocolVersion": PROTOCOL,
        "capabilities": {},
        "clientInfo": {"name": "javis-os", "version": "1.0"},
    })
}

/// One message as it goes out. Without `id` it is a notification.
pub(crate) fn message(method: &str, id: Option<u64>, params: Option<&Value>) -> String {
    let mut fields = Map::new();
    fields.insert("jsonrpc".into(), "2.0".into());
    fields.insert("method".into(), method.into());
    if let Some(id) = id {
        fields.insert("id".into(), id.into());
    }
    if let Some(params) = params {
        fields.insert("params".into(), params.clone());
    }
    Value::Object(fields).to_string()
}

/// The request that a message answers. A request of the server can carry the same number.
pub(crate) fn answered(message: &Value) -> Option<u64> {
    let id = message.get("id").and_then(number_of);
    id.filter(|_| message.get("method").is_none())
}

/// Some servers keep every number as a float and answer request 1 with the id 1.0. To Python that is the same.
fn number_of(id: &Value) -> Option<u64> {
    id.as_u64().or_else(|| {
        let float = id.as_f64()?;
        // As far as a float counts without gaps.
        let whole = float.fract() == 0.0 && (0.0..9e15).contains(&float);
        whole.then_some(float as u64)
    })
}

/// The same for a message that cannot be read as a whole.
#[derive(Deserialize)]
pub(crate) struct Head {
    id: Value,
    method: Option<IgnoredAny>,
}

impl Head {
    pub(crate) fn answered(self) -> Option<u64> {
        number_of(&self.id).filter(|_| self.method.is_none())
    }
}

/// The result in an answer; an answer without one counts as empty.
pub(crate) fn outcome(mut answer: Value) -> Result<Value, Problem> {
    let mut take = |name| {
        let value = answer.get_mut(name).map(Value::take);
        value.filter(|value| !value.is_null())
    };
    if let Some(error) = take("error") {
        return Err(Problem::Rpc(error));
    }
    Ok(take("result").unwrap_or_else(|| json!({})))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_id_is_compared_as_a_number() {
        let read = |id: &str| {
            let text = format!(r#"{{"id":{id},"result":{{}}}}"#);
            let whole = answered(&serde_json::from_str(&text).unwrap());
            assert_eq!(whole, crate::json::answered(&text), "{id}");
            whole
        };
        for id in ["7", "7.0", "7e0", "0.7e1"] {
            assert_eq!(read(id), Some(7), "{id}");
        }
        for id in ["7.5", "-7", "\"7\"", "null", "1e300", "[7]"] {
            assert_eq!(read(id), None, "{id}");
        }
    }
}
