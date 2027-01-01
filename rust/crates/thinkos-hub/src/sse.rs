use encoding_rs::Encoding;
use serde_json::Value;

use crate::{
    json::{self, Unreadable},
    protocol::{Problem, answered},
};

type Answer = Result<Value, Problem>;

/// The messages of an event stream, one per `data:` line.
pub(crate) struct EventStream {
    encoding: &'static Encoding,
    pending: Vec<u8>,
}

impl EventStream {
    pub(crate) fn new(encoding: &'static Encoding) -> Self {
        Self {
            encoding,
            pending: Vec::new(),
        }
    }

    /// The answer to `id`, as soon as its line is complete.
    pub(crate) fn push(&mut self, chunk: &[u8], id: u64) -> Option<Answer> {
        // The start of the last line stays until the rest of it comes.
        let end = chunk.iter().rposition(|&byte| is_break(byte));
        let end = end.map(|end| self.pending.len() + end + 1);
        self.pending.extend_from_slice(chunk);
        let end = end?;
        let rest = self.pending.split_off(end);
        let lines = std::mem::replace(&mut self.pending, rest);
        self.find(&lines, id)
    }

    /// The last line when the stream ends without a line break.
    pub(crate) fn finish(self, id: u64) -> Option<Answer> {
        self.find(&self.pending, id)
    }

    fn find(&self, lines: &[u8], id: u64) -> Option<Answer> {
        lines.split(|&byte| is_break(byte)).find_map(|line| {
            let (line, _) = self.encoding.decode_without_bom_handling(line);
            let text = line.trim().strip_prefix("data:")?.trim();
            match json::parse(text) {
                Ok(message) => (answered(&message) == Some(id)).then_some(Ok(message)),
                Err(Unreadable::NotJson) => None,
                Err(why) => {
                    (json::answered(text) == Some(id)).then(|| Err(Problem::unreadable(why)))
                }
            }
        })
    }
}

fn is_break(byte: u8) -> bool {
    byte == b'\n' || byte == b'\r'
}

#[cfg(test)]
mod tests {
    use encoding_rs::UTF_8;

    use super::*;

    #[test]
    fn the_answer_is_found_in_any_split() {
        let raw = concat!(
            ": note\r\nevent: message\r\ndata: {\"id\":4,\"method\":\"ping\"}\r\n\r\n",
            "data: {\"id\":3,\"result\":{}}\n\ndata: broken\n\ndata:{\"id\":4,\"result\":{\"a\":\"ế\u{2028}\"}}\n\n"
        );
        for size in 1..raw.len() {
            let mut stream = EventStream::new(UTF_8);
            let found = raw
                .as_bytes()
                .chunks(size)
                .find_map(|chunk| stream.push(chunk, 4));
            assert_eq!(
                found.unwrap().unwrap()["result"]["a"],
                "ế\u{2028}",
                "in pieces of {size}"
            );
        }
        let mut stream = EventStream::new(UTF_8);
        assert!(stream.push(b"data: {\"id\":4}", 4).is_none());
        assert!(stream.finish(4).is_some());
        let deep = "[".repeat(200) + &"]".repeat(200);
        let line = format!("data: {{\"id\":4,\"result\":{deep}}}\n");
        let mut stream = EventStream::new(UTF_8);
        assert!(stream.push(line.as_bytes(), 3).is_none());
        assert!(stream.push(line.as_bytes(), 4).unwrap().is_err());
    }
}
