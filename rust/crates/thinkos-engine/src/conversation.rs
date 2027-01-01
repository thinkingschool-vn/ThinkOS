//! The messages of a turn, and where tool results sit in them.

use serde_json::Value;

use crate::text::{self, head, thousands};

const KEEP_NEWEST: usize = 8;
const KEEP_AT_LEAST: usize = 2;
const HEAD_CHARS: usize = 1200;
const TRIMMED_MARK: &str = "[Javis đã rút gọn kết quả tool cũ này";

/// The place of one tool result: a `tool` message of Chat Completions, or a block in a user message of Anthropic.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Cell {
    pub message: usize,
    pub block: Option<usize>,
}

pub fn read(messages: &[Value], cell: Cell) -> Option<&str> {
    let message = messages.get(cell.message)?;
    match cell.block {
        None => message.get("content")?.as_str(),
        Some(block) => message.get("content")?.get(block)?.get("content")?.as_str(),
    }
}

pub fn edit(messages: &mut [Value], cell: Cell) -> Option<&mut String> {
    let message = messages.get_mut(cell.message)?;
    let content = match cell.block {
        None => message.get_mut("content")?,
        Some(block) => message
            .get_mut("content")?
            .get_mut(block)?
            .get_mut("content")?,
    };
    match content {
        Value::String(text) => Some(text),
        _ => None,
    }
}

/// Joins a note to the end of a result, where the model is sure to read it.
pub fn append(messages: &mut [Value], cell: Cell, note: &str) {
    if let Some(text) = edit(messages, cell) {
        text.push_str(note);
    }
}

/// `_o_ket_qua_tool`: every tool result that is text, oldest first.
fn results(messages: &[Value]) -> Vec<Cell> {
    let mut cells = Vec::new();
    for (index, message) in messages.iter().enumerate() {
        let role = message.get("role").and_then(Value::as_str);
        let content = message.get("content");
        match (role, content) {
            (Some("tool"), Some(Value::String(_))) => cells.push(Cell {
                message: index,
                block: None,
            }),
            (Some("user"), Some(Value::Array(blocks))) => {
                let found = blocks.iter().enumerate().filter(|(_, block)| {
                    block.get("type").and_then(Value::as_str) == Some("tool_result")
                        && block.get("content").is_some_and(Value::is_string)
                });
                cells.extend(found.map(|(block, _)| Cell {
                    message: index,
                    block: Some(block),
                }));
            }
            _ => {}
        }
    }
    cells
}

/// `_gon_ket_qua_cu`: shortens old results once all of them together exceed the budget, down to 60 percent of it in one
/// go, so that the prompt cache of the provider breaks once and not every round. Gives back how many were cut.
pub fn trim_old_results(messages: &mut [Value], budget: u64) -> usize {
    let budget = usize::try_from(budget).unwrap_or(usize::MAX);
    if budget == 0 {
        return 0;
    }
    let cells: Vec<(Cell, usize)> = results(messages)
        .into_iter()
        .map(|cell| (cell, read(messages, cell).map_or(0, text::len)))
        .collect();
    let mut total: usize = cells.iter().map(|(_, len)| len).sum();
    if total <= budget {
        return 0;
    }
    let target = (budget as f64 * 0.6) as usize;
    let old = cells.len() - newest_kept(&cells, budget);
    let mut cut = 0;
    for (cell, len) in &cells[..old] {
        if total <= target {
            break;
        }
        let Some(content) = edit(messages, *cell) else {
            continue;
        };
        if *len <= HEAD_CHARS * 2 || content.contains(TRIMMED_MARK) {
            continue;
        }
        *content = trimmed(content, *len);
        total = total - len + text::len(content);
        cut += 1;
    }
    cut
}

/// How many of the newest results stay whole: at most eight, and only while they fit half the budget.
fn newest_kept(cells: &[(Cell, usize)], budget: usize) -> usize {
    let (mut kept, mut chars) = (0, 0);
    for (_, len) in cells.iter().rev() {
        if kept >= KEEP_NEWEST || (kept >= KEEP_AT_LEAST && chars + len > budget / 2) {
            break;
        }
        kept += 1;
        chars += len;
    }
    kept
}

fn trimmed(content: &str, len: usize) -> String {
    let start = head(content, HEAD_CHARS);
    // A stored result keeps its reference in its first lines: reading it back is cheaper and never acts twice.
    let again = if start.contains("javis_stored_result") {
        "Cần lại thì đọc bằng javis_query(ref=...) với ref ở trên, đừng gọi lại tool nguồn."
    } else {
        "Cần lại thì gọi lại tool."
    };
    format!(
        "{start}\n\n… {TRIMMED_MARK} để lượt dài không tràn ngữ cảnh: bỏ {} ký tự. {again}] …",
        thousands(len - HEAD_CHARS)
    )
}
