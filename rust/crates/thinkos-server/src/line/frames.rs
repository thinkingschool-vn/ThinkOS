//! Lines of JSON from a socket. A read that is dropped half way loses nothing.

use std::io;

use bytes::{Bytes, BytesMut};
use thinkos_types::line::MAX_LINE_BYTES;
use tokio::io::{AsyncRead, AsyncReadExt};

const READ_BYTES: usize = 64 * 1024;

pub struct Frames<R> {
    from: R,
    read: BytesMut,
    /// So many bytes of `read` hold no line break.
    searched: usize,
}

impl<R: AsyncRead + Unpin> Frames<R> {
    pub fn new(from: R) -> Self {
        Self {
            from,
            read: BytesMut::new(),
            searched: 0,
        }
    }

    /// The next line without its end, `None` at the end of the connection. A last line without an end is dropped.
    pub async fn next(&mut self) -> io::Result<Option<Bytes>> {
        loop {
            if let Some(end) = self.line_end() {
                let mut line = self.read.split_to(end + 1).freeze();
                self.searched = 0;
                line.truncate(end);
                return Ok(Some(line));
            }
            if !self.more().await? {
                return Ok(None);
            }
        }
    }

    /// The first `limit` bytes, or fewer when the line or the connection ends before. They stay to be read.
    pub async fn head(&mut self, limit: usize) -> io::Result<&[u8]> {
        while self.read.len() < limit && self.line_end().is_none() {
            if !self.more().await? {
                break;
            }
        }
        Ok(&self.read[..self.read.len().min(limit)])
    }

    fn line_end(&mut self) -> Option<usize> {
        let found = self.read[self.searched..]
            .iter()
            .position(|byte| *byte == b'\n')
            .map(|at| self.searched + at);
        self.searched = found.unwrap_or(self.read.len());
        found
    }

    async fn more(&mut self) -> io::Result<bool> {
        if self.read.len() > MAX_LINE_BYTES {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "a line is too long",
            ));
        }
        self.read.reserve(READ_BYTES);
        Ok(self.from.read_buf(&mut self.read).await? > 0)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;
    use tokio::io::AsyncWriteExt;

    #[tokio::test]
    async fn lines_come_one_by_one_however_they_arrive() {
        let (mut python, rust) = tokio::io::duplex(8);
        let writing = tokio::spawn(async move {
            python
                .write_all("{\"a\":1}\n\n{\"b\":\"dài\"}\nrest".as_bytes())
                .await
                .unwrap();
        });
        let mut frames = Frames::new(rust);
        assert_eq!(frames.head(3).await.unwrap(), b"{\"a");
        assert_eq!(frames.next().await.unwrap().unwrap(), "{\"a\":1}");
        assert_eq!(frames.next().await.unwrap().unwrap(), "");
        assert_eq!(frames.next().await.unwrap().unwrap(), "{\"b\":\"dài\"}");
        assert!(frames.next().await.unwrap().is_none());
        writing.await.unwrap();
    }

    #[tokio::test]
    async fn a_dropped_read_loses_nothing() {
        let (mut python, rust) = tokio::io::duplex(64);
        let mut frames = Frames::new(rust);
        python.write_all(b"half").await.unwrap();
        let waiting = tokio::time::timeout(Duration::from_millis(50), frames.next());
        assert!(waiting.await.is_err());
        python.write_all(b" and half\n").await.unwrap();
        assert_eq!(frames.next().await.unwrap().unwrap(), "half and half");
    }

    #[tokio::test]
    async fn a_line_that_never_ends_is_an_error() {
        let mut frames = Frames::new(tokio::io::repeat(b'x'));
        assert!(frames.next().await.is_err());
    }
}
