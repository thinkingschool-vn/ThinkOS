//! What Python writes to its standard output: announcements for this server, and lines for everybody.

use thinkos_types::bridge::{ANNOUNCEMENT_PREFIX, Announcement};
use tokio::{
    io::{AsyncBufReadExt, AsyncRead, AsyncReadExt, AsyncWriteExt, BufReader},
    sync::mpsc,
};

/// A longer line is passed on in pieces.
const MAX_LINE: u64 = 64 * 1024;

/// Copies `from` to `to`, except for the announcements up to the one that says ready. Later ones could come from any code
/// in that process, and must not send requests with their key to another port.
pub(super) async fn pass_output(
    from: impl AsyncRead + Unpin,
    mut to: impl tokio::io::AsyncWrite + Unpin,
    announce: mpsc::Sender<Announcement>,
) {
    let mut from = BufReader::new(from);
    let mut line = Vec::new();
    let (mut at_line_start, mut ready) = (true, false);
    loop {
        line.clear();
        match (&mut from)
            .take(MAX_LINE)
            .read_until(b'\n', &mut line)
            .await
        {
            Ok(0) | Err(_) => return,
            Ok(_) => {}
        }
        let announcement = if at_line_start && !ready {
            parse_announcement(&line)
        } else {
            None
        };
        at_line_start = line.ends_with(b"\n");
        if let Some(announcement) = announcement {
            ready = announcement.ready;
            // The receiver lives as long as the process is wanted.
            let _ = announce.send(announcement).await;
            continue;
        }
        // Without a reader of our own output, Python must still be able to write.
        let _ = to.write_all(&line).await;
        let _ = to.flush().await;
    }
}

fn parse_announcement(line: &[u8]) -> Option<Announcement> {
    let json = line.strip_prefix(ANNOUNCEMENT_PREFIX.as_bytes())?;
    let parsed = serde_json::from_slice(json);
    if parsed.is_err() {
        tracing::warn!("the Python side sent an announcement that is not valid");
    }
    parsed.ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    async fn passed(output: &[u8]) -> (Vec<u8>, Vec<Announcement>) {
        let (announce, mut announced) = mpsc::channel(8);
        let mut copy = Vec::new();
        pass_output(output, &mut copy, announce).await;
        let mut heard = Vec::new();
        while let Some(announcement) = announced.recv().await {
            heard.push(announcement);
        }
        (copy, heard)
    }

    #[tokio::test]
    async fn announcements_are_taken_out_and_the_rest_is_copied() {
        let (copy, heard) = passed(
            b"hello \xff\nTHINKOS-BRIDGE {\"v\":1,\"port\":5}\r\nno THINKOS-BRIDGE {\"v\":1}\n\
              THINKOS-BRIDGE {\"v\":1,\"ready\":true,\"state_dir\":\"/d\"}\nlast",
        )
        .await;
        assert_eq!(copy, b"hello \xff\nno THINKOS-BRIDGE {\"v\":1}\nlast");
        assert_eq!(heard.len(), 2);
        assert_eq!(heard[0].port, Some(5));
        assert!(heard[1].ready);
    }

    #[tokio::test]
    async fn an_announcement_after_ready_is_ordinary_output() {
        let late = b"THINKOS-BRIDGE {\"v\":1,\"port\":6,\"ready\":true,\"state_dir\":\"/e\"}\n";
        let first = b"THINKOS-BRIDGE {\"v\":1,\"port\":5,\"ready\":true,\"state_dir\":\"/d\"}\n";
        let (copy, heard) = passed(&[first.as_slice(), late].concat()).await;
        assert_eq!(copy, late);
        assert_eq!(heard.len(), 1);
    }

    #[tokio::test]
    async fn a_line_without_an_end_does_not_pile_up() {
        let long = vec![b'x'; 200_000];
        let (copy, _) = passed(&long).await;
        assert_eq!(copy, long);
    }
}
