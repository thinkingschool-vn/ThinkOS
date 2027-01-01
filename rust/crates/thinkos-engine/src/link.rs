//! The engine's side of the line to Python.

use serde_json::{Map, Value, json};
use thinkos_types::line::{FromEngine, ToEngine};
use tokio::sync::mpsc::{Receiver, Sender};

use crate::http::random_hex;
use crate::pyjson::settled;
use crate::text::{as_text, count};

/// The other end is gone: the turn stops without another word.
#[derive(Debug)]
pub struct Gone;

pub struct Link {
    to_python: Sender<FromEngine>,
    from_python: Receiver<ToEngine>,
    observe: bool,
    last_call: u64,
}

impl Link {
    pub fn new(
        to_python: Sender<FromEngine>,
        from_python: Receiver<ToEngine>,
        observe: bool,
    ) -> Self {
        Self {
            to_python,
            from_python,
            observe,
            last_call: 0,
        }
    }

    pub async fn send(&self, frame: FromEngine) -> Result<(), Gone> {
        self.to_python.send(frame).await.map_err(|_| Gone)
    }

    pub async fn event(&self, event: Value) -> Result<(), Gone> {
        let event = settled(event);
        self.send(FromEngine::Event { event }).await
    }

    pub async fn note(&self, what: &str, about: Value) -> Result<(), Gone> {
        let about = match settled(about) {
            Value::Object(map) => map,
            _ => Map::new(),
        };
        let what = what.to_owned();
        self.send(FromEngine::Note { what, about }).await
    }

    /// Runs one tool and gives back the text for the model. `args` is JSON, which Python reads by its own rules.
    pub async fn call(&mut self, name: &str, args: &str) -> Result<String, Gone> {
        self.last_call += 1;
        let id = self.last_call;
        self.send(FromEngine::Call {
            id,
            name: name.to_owned(),
            args: args.to_owned(),
        })
        .await?;
        loop {
            match self.from_python.recv().await.ok_or(Gone)? {
                ToEngine::Result { id: answered, text } if answered == id => return Ok(text),
                _ => tracing::warn!(id, "an answer nobody asked for"),
            }
        }
    }

    /// What the owner sent while the turn runs, as a note for the model.
    pub async fn steer(&mut self) -> Result<String, Gone> {
        self.send(FromEngine::Steer).await?;
        loop {
            match self.from_python.recv().await.ok_or(Gone)? {
                ToEngine::Steer { text } => return Ok(text),
                ToEngine::Result { .. } => tracing::warn!("a result nobody asked for"),
            }
        }
    }

    /// Every request is announced before it is sent, so that an interrupted one counts as well.
    pub async fn request_started(&self) -> Result<Option<String>, Gone> {
        if !self.observe {
            return Ok(None);
        }
        let id = random_hex(16);
        self.note(
            "request",
            json!({"event_id": id, "input": null, "output": null}),
        )
        .await?;
        Ok(Some(id))
    }

    pub async fn request_done(&self, id: Option<&str>, data: &Value) -> Result<(), Gone> {
        let Some(id) = id else { return Ok(()) };
        self.note("request", request_usage(data, id)).await
    }
}

/// `_request_usage`: the input of Anthropic counts what came from the cache as well.
pub fn request_usage(data: &Value, event_id: &str) -> Value {
    let none = Value::Null;
    let usage = data.get("usage").unwrap_or(&none);
    let pick = |new: &str, old: &str| usage.get(new).or_else(|| usage.get(old)).cloned();
    let mut input = pick("input_tokens", "prompt_tokens").unwrap_or(Value::Null);
    let anthropic = usage.get("input_tokens").is_some()
        && (usage.get("cache_read_input_tokens").is_some() || data.get("content").is_some());
    if anthropic && !input.is_null() {
        let cached =
            count(usage, "cache_read_input_tokens") + count(usage, "cache_creation_input_tokens");
        input = json!(count(usage, "input_tokens") + cached);
    }
    json!({
        "event_id": event_id,
        "request_id": data.get("id"),
        "input": input,
        "output": pick("output_tokens", "completion_tokens"),
        "cost": usage.get("cost"),
        "cache_read": usage.get("cache_read_input_tokens"),
        "cache_create": usage.get("cache_creation_input_tokens"),
    })
}

/// A tool name that a provider left out is no name, not the word null.
pub fn name_of(value: Option<&Value>) -> Option<String> {
    value.filter(|name| !name.is_null()).map(as_text)
}
