//! The events of an Anthropic stream as the one message that the same request gives without a stream.

use std::collections::HashMap;

use serde_json::{Map, Value, json};

use crate::text::{dict_key, dumps, get, get_str, loads, strip, truthy};

#[derive(Default)]
pub struct AnthropicMerge {
    id: Value,
    usage: Map<String, Value>,
    stop_reason: Value,
    blocks: Vec<Block>,
    /// Where the block of an index is.
    places: HashMap<String, usize>,
    size: usize,
}

/// What a block takes besides its text.
const BLOCK_BYTES: usize = 256;

struct Block {
    index: Value,
    fields: Map<String, Value>,
    /// The input of a tool call, which arrives as pieces of JSON.
    input: String,
}

pub enum Step {
    /// New text of the answer, maybe none.
    Text(String),
    Over,
    Failed(Value),
}

impl AnthropicMerge {
    pub fn add(&mut self, event: &Value) -> Step {
        let none = Value::Null;
        let part = |key| event.get(key).unwrap_or(&none);
        match get_str(event, "type").unwrap_or_default() {
            "message_start" => {
                let message = part("message");
                self.id = message.get("id").cloned().unwrap_or_default();
                self.add_usage(message, true);
            }
            "content_block_start" => return self.start(event.get("index"), part("content_block")),
            "content_block_delta" => return self.extend(event.get("index"), part("delta")),
            "message_delta" => {
                if let Some(reason) = get(part("delta"), "stop_reason") {
                    self.stop_reason = reason.clone();
                }
                self.add_usage(event, false);
            }
            "error" => {
                let cause = get(event, "error").cloned();
                return Step::Failed(cause.unwrap_or_else(|| json!({})));
            }
            "message_stop" => return Step::Over,
            _ => {}
        }
        Step::Text(String::new())
    }

    fn add_usage(&mut self, holder: &Value, with_nulls: bool) {
        let usage = holder.get("usage").and_then(Value::as_object);
        for (key, value) in usage.into_iter().flatten() {
            if with_nulls || !value.is_null() {
                self.usage.insert(key.clone(), value.clone());
            }
        }
    }

    /// A block that starts again replaces the first one.
    fn start(&mut self, index: Option<&Value>, content: &Value) -> Step {
        let index = index.cloned().unwrap_or_else(|| json!(self.blocks.len()));
        let fields = content.as_object().cloned().unwrap_or_default();
        let text = get_str(content, "text").unwrap_or_default().to_owned();
        let is_text = get_str(content, "type") == Some("text");
        let input = String::new();
        let block = Block {
            index,
            fields,
            input,
        };
        self.size += dumps(content).len() + BLOCK_BYTES;
        match self.places.get(&dict_key(&block.index)) {
            Some(at) => self.blocks[*at] = block,
            None => {
                self.push(block);
            }
        }
        Step::Text(if is_text { text } else { String::new() })
    }

    fn extend(&mut self, index: Option<&Value>, delta: &Value) -> Step {
        let index = index.cloned().unwrap_or_else(|| json!(0));
        let at = self.places.get(&dict_key(&index)).copied();
        let at = at.unwrap_or_else(|| {
            let fields = Map::from_iter([
                ("type".to_owned(), json!("text")),
                ("text".to_owned(), json!("")),
            ]);
            self.size += BLOCK_BYTES;
            self.push(Block {
                index,
                fields,
                input: String::new(),
            })
        });
        let block = &mut self.blocks[at];
        let key = match get_str(delta, "type").unwrap_or_default() {
            "text_delta" => "text",
            "input_json_delta" => "partial_json",
            "thinking_delta" => "thinking",
            "signature_delta" => "signature",
            _ => return Step::Text(String::new()),
        };
        let piece = get_str(delta, key).unwrap_or_default();
        self.size += piece.len();
        if key == "partial_json" {
            block.input.push_str(piece);
        } else {
            append(&mut block.fields, key, piece);
        }
        Step::Text(if key == "text" {
            piece.to_owned()
        } else {
            String::new()
        })
    }

    /// Gives back where the block is.
    fn push(&mut self, block: Block) -> usize {
        let at = self.blocks.len();
        self.places.insert(dict_key(&block.index), at);
        self.blocks.push(block);
        at
    }

    /// How much there is to hold, roughly.
    pub fn size(&self) -> usize {
        self.size
    }

    pub fn finish(mut self) -> Value {
        self.blocks
            .sort_by_key(|block| block.index.as_i64().map_or((1, 0), |index| (0, index)));
        let content: Vec<Value> = self.blocks.into_iter().map(Block::finish).collect();
        json!({
            "id": self.id, "type": "message", "role": "assistant", "content": content,
            "stop_reason": self.stop_reason, "usage": self.usage,
        })
    }
}

fn append(fields: &mut Map<String, Value>, key: &str, piece: &str) {
    match fields.get_mut(key) {
        Some(Value::String(text)) => text.push_str(piece),
        _ => {
            fields.insert(key.to_owned(), json!(piece));
        }
    }
}

impl Block {
    fn finish(mut self) -> Value {
        let is_call = self.fields.get("type").and_then(Value::as_str) == Some("tool_use");
        if is_call {
            let given = self.fields.get("input").filter(|input| truthy(input));
            let given = given.cloned().unwrap_or_else(|| json!({}));
            let input = if strip(&self.input).is_empty() {
                given
            } else {
                loads(&self.input).unwrap_or(given)
            };
            self.fields.insert("input".into(), input);
        }
        Value::Object(self.fields)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Looking through all blocks for each event would take hours here.
    #[test]
    fn very_many_blocks_are_merged_at_once() {
        let mut merge = AnthropicMerge::default();
        for index in 0..400_000 {
            let block = json!({"type": "text", "text": ""});
            merge.add(
                &json!({"type": "content_block_start", "index": index, "content_block": block}),
            );
        }
        assert_eq!(merge.blocks.len(), 400_000);
        assert!(merge.size() > 400_000 * BLOCK_BYTES);
    }
}
