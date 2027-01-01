use std::{
    collections::VecDeque,
    sync::{Arc, Mutex, PoisonError},
};

use tokio::io::{AsyncRead, AsyncReadExt};

/// A nested Python traceback has more than twenty lines, and its last one is the reason.
const KEPT_LINES: usize = 50;
const SHOWN_LINES: usize = 8;
const SHOWN_CHARS: usize = 900;
/// A writer that never ends its line is cut here instead of filling memory.
const MAX_PENDING: usize = 64 * 1024;

/// The last lines a server wrote on stderr. They go into error messages for the owner, never into a log.
#[derive(Clone, Default)]
pub(crate) struct StderrTail(Arc<Mutex<VecDeque<String>>>);

impl StderrTail {
    /// Reads until the pipe closes: a full one would stop the server.
    pub(crate) async fn drain(self, mut stderr: impl AsyncRead + Unpin) {
        let mut chunk = vec![0; 16 * 1024];
        let mut pending: Vec<u8> = Vec::new();
        while let Ok(count @ 1..) = stderr.read(&mut chunk).await {
            for piece in chunk[..count].split_inclusive(|&byte| byte == b'\n') {
                pending.extend_from_slice(piece);
                if piece.ends_with(b"\n") || pending.len() > MAX_PENDING {
                    self.add(&pending);
                    pending.clear();
                }
            }
        }
        self.add(&pending);
    }

    fn add(&self, line: &[u8]) {
        let line = String::from_utf8_lossy(line);
        let line = line.trim_end();
        if line.trim().is_empty() {
            return;
        }
        let mut lines = self.0.lock().unwrap_or_else(PoisonError::into_inner);
        if lines.len() == KEPT_LINES {
            lines.pop_front();
        }
        lines.push_back(line.to_owned());
    }

    /// The end of what was written: that is where the reason is.
    pub(crate) fn text(&self) -> Option<String> {
        let lines = self.0.lock().unwrap_or_else(PoisonError::into_inner);
        let first = lines.len().saturating_sub(SHOWN_LINES);
        let shown: Vec<&str> = lines.iter().skip(first).map(String::as_str).collect();
        let text = shown.join(" | ");
        let extra = text.chars().count().saturating_sub(SHOWN_CHARS);
        match extra {
            0 => (!text.is_empty()).then_some(text),
            _ => Some("...".chars().chain(text.chars().skip(extra)).collect()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn the_end_is_kept() {
        let tail = StderrTail::default();
        assert_eq!(tail.text(), None);
        let text: String = (0..100).map(|n| format!("line {n}  \n\n")).collect();
        tail.clone().drain(text.as_bytes()).await;
        assert!(tail.text().unwrap().starts_with("line 92 | line 93 | "));
        tail.clone().drain("x".repeat(2000).as_bytes()).await;
        let long = tail.text().unwrap();
        assert!(long.starts_with("...xxx"));
        assert_eq!(long.len(), 903);
    }
}
