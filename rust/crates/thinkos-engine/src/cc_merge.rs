//! `_GomCC`: the chunks of a Chat Completions stream as the one answer that the same request gives without a stream.

use std::collections::{BTreeSet, HashMap};

use serde_json::{Map, Value, json};

use crate::http::random_hex;
use crate::text::{dict_key, dumps, get, get_str, strip, truthy};

#[derive(Default)]
pub struct CcMerge {
    id: Value,
    content: String,
    reasoning_content: String,
    reasoning: String,
    /// In order of arrival.
    calls: Vec<Map<String, Value>>,
    /// Where the call of an index is.
    places: HashMap<String, usize>,
    /// Where the calls with an id are: the first one counts.
    ids: HashMap<String, BTreeSet<usize>>,
    size: usize,
    refusal: bool,
    usage: Option<Value>,
    finish: Value,
}

impl CcMerge {
    /// Takes one chunk and gives back the new text of the answer, if it has any.
    pub fn add(&mut self, chunk: &Value) -> String {
        if !truthy(&self.id)
            && let Some(id) = get(chunk, "id")
        {
            self.id = id.clone();
        }
        let usage = get(chunk, "usage").or_else(|| get(get(chunk, "x_groq")?, "usage"));
        if let Some(usage) = usage {
            self.usage = Some(usage.clone());
        }
        let mut piece = String::new();
        let choices = chunk.get("choices").and_then(Value::as_array);
        for choice in choices.into_iter().flatten() {
            // Only the first answer counts.
            if get(choice, "index").is_none() {
                self.add_choice(choice, &mut piece);
            }
        }
        piece
    }

    fn add_choice(&mut self, choice: &Value, piece: &mut String) {
        if let Some(delta) = get(choice, "delta").or_else(|| get(choice, "message")) {
            self.refusal |= get(delta, "refusal").is_some();
            if let Some(text) = get_str(delta, "content") {
                self.content.push_str(text);
                self.size += text.len();
                piece.push_str(text);
            }
            let thought = |key| get_str(delta, key).unwrap_or_default();
            let (long, short) = (thought("reasoning_content"), thought("reasoning"));
            self.reasoning_content.push_str(long);
            self.reasoning.push_str(short);
            self.size += long.len() + short.len();
            let calls = delta.get("tool_calls").and_then(Value::as_array);
            for call in calls.into_iter().flatten().filter_map(Value::as_object) {
                self.add_call(call);
            }
        }
        if let Some(finish) = get(choice, "finish_reason") {
            self.finish = finish.clone();
        }
    }

    fn add_call(&mut self, piece: &Map<String, Value>) {
        let at = self.place_of(piece);
        let Some(call) = self.calls.get_mut(at) else {
            return;
        };
        if let Some(id) = piece.get("id").filter(|id| truthy(id)) {
            if let Some(places) = call
                .get("id")
                .and_then(|old| self.ids.get_mut(&dict_key(old)))
            {
                places.remove(&at);
            }
            self.ids.entry(dict_key(id)).or_default().insert(at);
        }
        for (key, value) in piece {
            match key.as_str() {
                "index" => {}
                "function" => add_function(call, value),
                "id" | "type" if !truthy(value) => {}
                // Whatever else a provider adds goes back with the history: Gemini signs its calls there.
                _ => {
                    call.insert(key.clone(), value.clone());
                }
            }
            self.size += value_size(value);
        }
    }

    /// How much there is to hold, roughly.
    pub fn size(&self) -> usize {
        self.size
    }

    /// Some endpoints (Gemini) give no index: a new id is then a new call, and a piece without id belongs to the last.
    fn place_of(&mut self, piece: &Map<String, Value>) -> usize {
        let id = piece.get("id").filter(|id| truthy(id));
        let index = match piece.get("index").filter(|index| !index.is_null()) {
            Some(index) => index.clone(),
            None => {
                let known = id.and_then(|id| self.ids.get(&dict_key(id))?.first());
                match (known, id, self.calls.len()) {
                    (Some(at), _, _) => return *at,
                    (None, None, 1..) => return self.calls.len() - 1,
                    (None, _, count) => json!(count),
                }
            }
        };
        if let Some(at) = self.places.get(&dict_key(&index)) {
            return *at;
        }
        let blank =
            json!({"id": "", "type": "function", "function": {"name": "", "arguments": ""}});
        let at = self.calls.len();
        if let Value::Object(call) = blank {
            self.places.insert(dict_key(&index), at);
            self.calls.push(call);
            self.size += CALL_BYTES;
        }
        at
    }

    /// The answer as it looks without a stream.
    pub fn finish(self) -> Value {
        let mut message = Map::new();
        message.insert("role".into(), json!("assistant"));
        let content = Some(self.content).filter(|text| !text.is_empty());
        message.insert("content".into(), json!(content));
        if self.refusal {
            message.insert("refusal".into(), json!(true));
        }
        if !self.reasoning_content.is_empty() {
            message.insert("reasoning_content".into(), json!(self.reasoning_content));
        }
        if !self.reasoning.is_empty() {
            message.insert("reasoning".into(), json!(self.reasoning));
        }
        let calls: Vec<Value> = self.calls.into_iter().map(whole).collect();
        if !calls.is_empty() {
            message.insert("tool_calls".into(), Value::Array(calls));
        }
        json!({
            "id": self.id,
            "choices": [{"message": message, "finish_reason": self.finish}],
            "usage": self.usage.unwrap_or_else(|| json!({})),
        })
    }
}

/// What a call takes besides its text.
const CALL_BYTES: usize = 512;

fn value_size(value: &Value) -> usize {
    match value {
        Value::String(text) => text.len(),
        Value::Array(items) => items.iter().map(value_size).sum(),
        Value::Object(map) => map
            .iter()
            .map(|(key, item)| key.len() + value_size(item))
            .sum(),
        _ => size_of::<Value>(),
    }
}

fn add_function(call: &mut Map<String, Value>, piece: &Value) {
    let (Some(Value::Object(function)), Value::Object(piece)) = (call.get_mut("function"), piece)
    else {
        return;
    };
    for (key, value) in piece {
        match (key.as_str(), value) {
            ("name", Value::String(name)) if !name.is_empty() => {
                let known = function
                    .get("name")
                    .and_then(Value::as_str)
                    .unwrap_or_default();
                // Some send the whole name again with every piece.
                let name = if name.starts_with(known) {
                    name.clone()
                } else {
                    format!("{known}{name}")
                };
                function.insert("name".into(), Value::String(name));
            }
            ("arguments", Value::String(text)) => push_arguments(function, text),
            ("arguments", Value::Object(_)) => push_arguments(function, &dumps(value)),
            ("name" | "arguments", _) => {}
            _ => {
                function.insert(key.clone(), value.clone());
            }
        }
    }
}

fn push_arguments(function: &mut Map<String, Value>, text: &str) {
    if let Some(Value::String(arguments)) = function.get_mut("arguments") {
        arguments.push_str(text);
    }
}

/// Every call needs an id to answer, and arguments that parse.
fn whole(mut call: Map<String, Value>) -> Value {
    if !call.get("id").is_some_and(truthy) {
        call.insert("id".into(), json!(format!("call_{}", random_hex(6))));
    }
    if let Some(Value::String(arguments)) = call
        .get_mut("function")
        .and_then(|function| function.get_mut("arguments"))
        && strip(arguments).is_empty()
    {
        *arguments = "{}".to_owned();
    }
    Value::Object(call)
}

/// The stream ended well but brought nothing. Ollama does this after a tool.
pub fn ended_empty(data: &Value) -> bool {
    let choice = data.pointer("/choices/0").unwrap_or(&Value::Null);
    let message = choice.get("message").unwrap_or(&Value::Null);
    let ended_well = matches!(
        choice.get("finish_reason").unwrap_or(&Value::Null),
        Value::Null
    ) || get_str(choice, "finish_reason") == Some("stop");
    ended_well
        && [
            "content",
            "tool_calls",
            "refusal",
            "reasoning",
            "reasoning_content",
        ]
        .iter()
        .all(|key| get(message, key).is_none())
}

/// The arguments of a call as their text.
pub fn arguments(function: &Value) -> Option<String> {
    get(function, "arguments").map(|args| match args {
        Value::String(raw) => raw.clone(),
        args => dumps(args),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Looking through all calls for each piece would take hours here.
    #[test]
    fn very_many_calls_are_merged_at_once() {
        let mut merge = CcMerge::default();
        for number in 0..400_000 {
            let id = format!("c{number}");
            let call = if number % 2 == 0 {
                json!({"id": id, "index": number})
            } else {
                json!({"id": id})
            };
            merge.add(&json!({"choices": [{"delta": {"tool_calls": [call]}}]}));
        }
        assert_eq!(merge.calls.len(), 400_000);
        assert!(merge.size() > 400_000 * CALL_BYTES);
    }

    #[test]
    fn a_call_is_found_by_the_id_it_has_now() {
        let mut merge = CcMerge::default();
        let mut add = |call: Value| {
            merge.add(&json!({"choices": [{"delta": {"tool_calls": [call]}}]}));
        };
        let words = |text: &str| json!({"arguments": text});
        add(json!({"index": 0, "id": "a", "function": words("1")}));
        add(json!({"index": 1, "id": "b", "function": words("2")}));
        add(json!({"index": 0, "id": "c"}));
        add(json!({"id": "c", "function": words("3")}));
        add(json!({"id": "a", "function": words("4")}));
        let arguments: Vec<_> = merge
            .calls
            .iter()
            .map(|call| call["function"]["arguments"].clone())
            .collect();
        assert_eq!(arguments, ["13", "2", "4"]);
    }
}
