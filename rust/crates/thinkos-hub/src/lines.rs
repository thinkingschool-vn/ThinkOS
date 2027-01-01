/// The limit of Python's reader: a `tools/list` of several hundred KB is one line.
pub(crate) const MAX_LINE: usize = 16 * 1024 * 1024;

#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Line {
    Text(Vec<u8>),
    /// Dropped. The line after it is read as usual.
    TooLong,
}

/// Puts lines back together from reads that can end anywhere.
pub(crate) struct LineReader {
    pending: Vec<u8>,
    /// Bytes of `pending` without a line break.
    scanned: usize,
    limit: usize,
    skipping: bool,
}

impl LineReader {
    pub(crate) fn new(limit: usize) -> Self {
        Self {
            pending: Vec::new(),
            scanned: 0,
            limit,
            skipping: false,
        }
    }

    pub(crate) fn push(&mut self, chunk: &[u8]) {
        self.pending.extend_from_slice(chunk);
    }

    pub(crate) fn next_line(&mut self) -> Option<Line> {
        loop {
            let found = self.pending[self.scanned..]
                .iter()
                .position(|&byte| byte == b'\n');
            let Some(offset) = found else {
                return self.wait_for_more();
            };
            let end = self.scanned + offset;
            let rest = self.pending.split_off(end + 1);
            let mut line = std::mem::replace(&mut self.pending, rest);
            self.scanned = 0;
            line.pop();
            if std::mem::take(&mut self.skipping) {
                continue;
            }
            let too_long = line.len() > self.limit;
            return Some(if too_long {
                Line::TooLong
            } else {
                Line::Text(line)
            });
        }
    }

    /// What came behind the last line break, when nothing more will come.
    pub(crate) fn rest(&mut self) -> Option<Line> {
        self.scanned = 0;
        let rest = std::mem::take(&mut self.pending);
        let skipping = std::mem::take(&mut self.skipping);
        (!rest.is_empty() && !skipping).then_some(Line::Text(rest))
    }

    fn wait_for_more(&mut self) -> Option<Line> {
        self.scanned = self.pending.len();
        if self.skipping || self.scanned > self.limit {
            self.pending.clear();
            self.scanned = 0;
            let first = !std::mem::replace(&mut self.skipping, true);
            return first.then_some(Line::TooLong);
        }
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(raw: &[u8], size: usize, limit: usize) -> Vec<Line> {
        let mut reader = LineReader::new(limit);
        let mut lines = Vec::new();
        for chunk in raw.chunks(size) {
            reader.push(chunk);
            while let Some(line) = reader.next_line() {
                lines.push(line);
            }
            assert!(reader.pending.len() <= limit);
        }
        lines.extend(reader.rest());
        lines
    }

    #[test]
    fn a_long_line_is_reported_once_and_the_next_one_is_read() {
        let text = |text: &str| Line::Text(text.into());
        for size in 1..30 {
            let lines = read(b"one\n\n12345678901234\ntwo\n12345\nrest", size, 5);
            assert_eq!(
                lines,
                [
                    text("one"),
                    text(""),
                    Line::TooLong,
                    text("two"),
                    text("12345"),
                    text("rest")
                ],
                "in pieces of {size}"
            );
            assert_eq!(read(b"1\n1234567890", size, 5), [text("1"), Line::TooLong]);
        }
    }
}
