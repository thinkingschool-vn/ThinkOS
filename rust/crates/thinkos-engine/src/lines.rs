//! The lines of a stream, and how long an answer may be.

use crate::http::Failure;

/// Of one line, of one whole answer, and of what a stream adds up to.
pub const LONGEST_ANSWER: usize = 64 * 1024 * 1024;

/// Not a failure of the network: the same request would get the same answer.
pub fn too_long() -> Failure {
    let limit = LONGEST_ANSWER / (1024 * 1024);
    Failure::new("ResponseTooLarge", format!("more than {limit} MiB"))
}

/// Cuts bytes into lines. A character split between two reads stays whole.
#[derive(Default)]
pub struct Lines {
    bytes: Vec<u8>,
    start: usize,
    /// Searched up to here without an end of line.
    searched: usize,
    over: bool,
}

impl Lines {
    /// None is the end of the stream: what is left is the last line.
    pub fn add(&mut self, more: Option<&[u8]>) -> Result<(), Failure> {
        self.bytes.drain(..self.start);
        self.searched -= self.start;
        self.start = 0;
        let Some(more) = more else {
            self.over = true;
            return Ok(());
        };
        if self.bytes.len() + more.len() > LONGEST_ANSWER {
            return Err(too_long());
        }
        self.bytes.extend_from_slice(more);
        Ok(())
    }

    pub fn next(&mut self) -> Option<String> {
        let found = self.bytes[self.searched..]
            .iter()
            .position(|byte| matches!(byte, b'\n' | b'\r'));
        let end = match found {
            Some(at) => self.searched + at,
            None if self.over && self.start < self.bytes.len() => self.bytes.len(),
            None => {
                self.searched = self.bytes.len();
                return None;
            }
        };
        let line = String::from_utf8_lossy(&self.bytes[self.start..end]).into_owned();
        self.start = (end + 1).min(self.bytes.len());
        self.searched = self.start;
        Some(line)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_line_cut_anywhere_reads_the_same() {
        let text = "data: một\r\n\ndata: hai\rba".as_bytes();
        for cut in 0..=text.len() {
            let mut lines = Lines::default();
            let mut read = Vec::new();
            for part in [Some(&text[..cut]), Some(&text[cut..]), None] {
                lines.add(part).unwrap();
                while let Some(line) = lines.next() {
                    read.push(line);
                }
            }
            read.retain(|line| !line.is_empty());
            assert_eq!(read, ["data: một", "data: hai", "ba"], "cut at {cut}");
        }
    }

    #[test]
    fn a_line_without_an_end_is_given_up() {
        let mut lines = Lines::default();
        let piece = vec![b'x'; 1024 * 1024];
        let pieces = (0..65).map(|_| {
            let added = lines.add(Some(&piece));
            assert!(lines.next().is_none());
            added
        });
        let failure = pieces.last().unwrap().unwrap_err();
        assert!(!failure.is_network(), "{failure:?}");
    }
}
