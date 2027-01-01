//! `tool_result_reuse.RepeatResults`: a result that is the same again becomes one line that points to the first copy.

use serde_json::Value;

use crate::conversation::{Cell, edit, read};
use crate::text::{dumps, len, loads, sorted};

const SHORTEST: usize = 800;
const REFERENCE_MARK: &str = "[ThinkOS: identical to another result";

struct Entry {
    tool: String,
    args: String,
    text: String,
    /// The copy that is whole.
    cell: Cell,
    /// References to it, oldest first, with their text.
    references: Vec<(Cell, String)>,
}

impl Entry {
    fn is_whole(&self, messages: &[Value]) -> bool {
        read(messages, self.cell).is_some_and(|now| now.starts_with(&self.text))
    }
}

pub struct RepeatResults {
    enabled: bool,
    entries: Vec<Entry>,
}

impl RepeatResults {
    pub fn new(enabled: bool) -> Self {
        Self {
            enabled,
            entries: Vec::new(),
        }
    }

    fn position(&self, tool: &str, args: &str, text: &str) -> Option<usize> {
        self.entries
            .iter()
            .position(|entry| entry.tool == tool && entry.args == args && entry.text == text)
    }

    /// The text that goes to the model for a fresh result which will sit in `cell`: the result itself, or a reference
    /// (then the second value is true) when the same call gave the same text before and that copy is still whole.
    pub fn place(
        &mut self,
        messages: &[Value],
        cell: Cell,
        tool: &str,
        args: &str,
        text: String,
    ) -> (String, bool) {
        if !self.enabled || len(&text) < SHORTEST || text.starts_with(REFERENCE_MARK) {
            return (text, false);
        }
        // A call without arguments is the same call, whichever way the model wrote that.
        let args = match loads(args) {
            Ok(Value::Null) | Err(_) => "{}".to_owned(),
            Ok(args) => dumps(&sorted(&args)),
        };
        let known = self.position(tool, &args, &text);
        if let Some(entry) = known.and_then(|at| self.entries.get_mut(at)) {
            if entry.is_whole(messages) {
                let reference = reference(tool);
                entry.references.push((cell, reference.clone()));
                return (reference, true);
            }
            entry.cell = cell;
            entry.references.clear();
            return (text, false);
        }
        self.entries.push(Entry {
            tool: tool.to_owned(),
            args,
            text: text.clone(),
            cell,
            references: Vec::new(),
        });
        (text, false)
    }

    /// Where a trim cut a copy that references point to, the newest reference gets the whole text back. The older ones
    /// do not: the next trim would cut them again. Gives back how many were restored.
    pub fn after_trim(&mut self, messages: &mut [Value]) -> usize {
        let mut restored = 0;
        for entry in &mut self.entries {
            if entry.references.is_empty() || entry.is_whole(messages) {
                continue;
            }
            let Some((cell, reference)) = entry.references.pop() else {
                continue;
            };
            entry.references.clear();
            let Some(content) = edit(messages, cell) else {
                continue;
            };
            let Some(notes) = content.strip_prefix(&reference) else {
                continue;
            };
            *content = format!("{}{notes}", entry.text);
            entry.cell = cell;
            restored += 1;
        }
        restored
    }
}

fn reference(tool: &str) -> String {
    format!(
        "{REFERENCE_MARK} of this same {tool} call (same arguments) in this turn, which is kept in full in \
         this conversation. Not repeated, to save tokens: use that result.]"
    )
}
