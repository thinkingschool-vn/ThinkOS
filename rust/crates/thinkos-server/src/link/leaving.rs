//! Connections to Python that carry a request nobody waits for any more.
//!
//! They are held until Python is known to have taken them, or has ended them itself, and then they are reset. None of them
//! is ever closed the usual way, which would keep its port for minutes. Only the knocks do that.

use std::{sync::atomic::Ordering, time::Duration};

use tokio::{
    net::TcpStream,
    pin,
    runtime::Handle,
    time::{Instant, sleep, timeout},
};

use super::{BETWEEN_TRIES, Kept, Links, is_open, lock, reset_when_dropped};

/// While so many are held, no new connection is opened. More than one address may have requests and WebSockets together,
/// also one near this machine: each keeps the place of its caller, so whoever leaves often meets its own limit first.
pub(super) const MOST_LEAVING: usize = 3072;
/// Each knock uses up a port for minutes, so there are 10 a second at most.
const BETWEEN_KNOCKS: Duration = Duration::from_millis(100);
/// How often to look for connections that have ended while a knock waits for its answer.
const LOOK_AFTER: Duration = Duration::from_secs(1);
/// How often the log says that a knock still waits.
const SAY_WAITING: Duration = Duration::from_secs(60);

#[derive(Default)]
pub(super) struct Leaving {
    /// Those that came after the last knock.
    new: Vec<(TcpStream, Kept)>,
    /// All of them, also those that wait for the answer to a knock.
    held: usize,
    is_attended: bool,
}

impl Links {
    pub(super) fn is_crowded(&self) -> bool {
        lock(&self.0.leaving).held >= self.0.most_leaving.load(Ordering::Relaxed)
    }

    /// Without a runtime, while the server ends, `stream` closes the usual way, and also after the end of Python.
    pub(super) fn see_off(&self, stream: TcpStream, kept: Kept) {
        let mut leaving = lock(&self.0.leaving);
        if self.is_retired() {
            return;
        }
        if !leaving.is_attended {
            let Ok(runtime) = Handle::try_current() else {
                return;
            };
            let links = self.clone();
            // What is held when Python ends is let go.
            runtime.spawn(async move { links.until_retired(links.see_all_off()).await });
            leaving.is_attended = true;
        }
        leaving.new.push((stream, kept));
        leaving.held += 1;
    }

    async fn see_all_off(&self) {
        while let Some(mut streams) = self.next_leaving() {
            let knock = self.knock_until_answered();
            pin!(knock);
            let mut has_waited = false;
            let (began, mut said) = (Instant::now(), Instant::now());
            while !streams.is_empty() {
                // Python takes connections in the order in which they came. One that is newer than all of these has been
                // taken. However long that lasts, this is one knock.
                let all_taken = timeout(LOOK_AFTER, knock.as_mut()).await.is_ok();
                if all_taken && has_waited {
                    // What came while Python was busy may be long, and a reset takes away what it has not read yet.
                    sleep(LOOK_AFTER).await;
                }
                has_waited = true;
                if !all_taken && said.elapsed() >= SAY_WAITING {
                    said = Instant::now();
                    let (seconds, held) = (began.elapsed().as_secs(), streams.len());
                    tracing::warn!(
                        seconds,
                        held,
                        "the Python side is busy and takes no new connection"
                    );
                }
                let (waiting, done): (Vec<_>, Vec<_>) = streams
                    .into_iter()
                    .partition(|(stream, _)| !all_taken && is_open(stream));
                done.iter()
                    .for_each(|(stream, _)| reset_when_dropped(stream));
                lock(&self.0.leaving).held -= done.len();
                streams = waiting;
            }
            sleep(BETWEEN_KNOCKS).await;
        }
    }

    async fn knock_until_answered(&self) {
        while self.knock().await.is_err() {
            sleep(BETWEEN_TRIES).await;
        }
    }

    /// After the end of Python, for those that no knock looks after yet.
    pub(super) fn let_go(&self) {
        lock(&self.0.leaving).new.clear();
    }

    fn next_leaving(&self) -> Option<Vec<(TcpStream, Kept)>> {
        let mut leaving = lock(&self.0.leaving);
        leaving.is_attended = !leaving.new.is_empty();
        let streams = std::mem::take(&mut leaving.new);
        leaving.is_attended.then_some(streams)
    }
}

#[cfg(test)]
mod tests {
    use std::io;

    use tokio::{
        io::{AsyncReadExt, AsyncWriteExt},
        net::{TcpListener, TcpSocket},
        time::Instant,
    };

    use super::*;

    /// Windows lets no more than 200 wait.
    const MANY: usize = if cfg!(windows) { 150 } else { 300 };
    const PATIENCE: Duration = Duration::from_secs(10);

    fn python() -> (TcpListener, Links) {
        let socket = TcpSocket::new_v4().unwrap();
        socket.bind("127.0.0.1:0".parse().unwrap()).unwrap();
        let listener = socket.listen(1000).unwrap();
        let links = Links::new(listener.local_addr().unwrap().port());
        (listener, links)
    }

    /// Opens `count` connections, each with a request whose caller then leaves.
    async fn leave(links: &Links, count: usize) {
        let mut all = Vec::new();
        for _ in 0..count {
            let mut link = links.clone().open(false).await.unwrap();
            link.write_all(b"x").await.unwrap();
            all.push(link);
        }
    }

    /// The next connection with a request. Knocks, which bring nothing, stay unanswered in `knocks`.
    async fn take(listener: &TcpListener, knocks: &mut Vec<TcpStream>) -> TcpStream {
        loop {
            let (mut stream, _) = listener.accept().await.unwrap();
            if stream.read(&mut [0; 1]).await.unwrap() > 0 {
                return stream;
            }
            knocks.push(stream);
        }
    }

    async fn eventually(what: &str, check: impl Fn() -> bool) {
        let start = Instant::now();
        while !check() {
            assert!(start.elapsed() < PATIENCE, "{what}");
            sleep(Duration::from_millis(5)).await;
        }
    }

    #[tokio::test]
    async fn they_are_held_until_python_has_taken_them() {
        let (listener, links) = python();
        leave(&links, MANY).await;
        // Much longer than one look takes.
        sleep(Duration::from_secs(3)).await;
        let (mut taken, mut knocks) = (Vec::new(), Vec::new());
        for _ in 0..MANY {
            taken.push(take(&listener, &mut knocks).await);
        }
        sleep(Duration::from_millis(200)).await;
        assert!(taken.iter().all(is_open));
        assert_eq!(lock(&links.0.leaving).held, MANY);
        if knocks.is_empty() {
            knocks.push(listener.accept().await.unwrap().0);
        }
        // Several seconds, and still only one knock.
        assert_eq!(knocks.len(), 1);
        drop(knocks);
        eventually("held", || lock(&links.0.leaving).held == 0).await;
        for mut stream in taken {
            let error = stream.read(&mut [0; 1]).await.unwrap_err();
            assert_eq!(error.kind(), io::ErrorKind::ConnectionReset);
        }
    }

    #[tokio::test]
    async fn those_that_python_ends_are_not_held() {
        let (listener, links) = python();
        leave(&links, 20).await;
        let mut knocks = Vec::new();
        for _ in 0..20 {
            drop(take(&listener, &mut knocks).await);
        }
        eventually("held", || lock(&links.0.leaving).held == 0).await;
    }

    #[tokio::test]
    async fn too_many_of_them_keep_new_ones_waiting() {
        const MOST: usize = 256;
        let (listener, links) = python();
        links.hold_at_most(MOST);
        // More than fit in the queue at once.
        let taking = tokio::spawn(async move {
            let (mut taken, mut knocks) = (Vec::new(), Vec::new());
            while taken.len() < MOST {
                taken.push(take(&listener, &mut knocks).await);
            }
            (listener, taken, knocks)
        });
        leave(&links, MOST).await;
        let (listener, taken, knocks) = taking.await.unwrap();
        assert!(links.is_crowded());
        // That has an end for each of them.
        let start = Instant::now();
        let error = links.clone().open(false).await.err().unwrap();
        assert_eq!(error.kind(), io::ErrorKind::TimedOut);
        assert!(start.elapsed() >= super::super::CONNECT_TIMEOUT);
        let opening = tokio::spawn(links.clone().open(false));
        sleep(Duration::from_secs(1)).await;
        assert!(!opening.is_finished());
        drop((taken, knocks));
        let opened = timeout(PATIENCE, opening).await.unwrap().unwrap();
        assert!(opened.is_ok());
        drop(listener);
    }

    #[tokio::test]
    async fn they_are_let_go_when_python_ends() {
        let (listener, links) = python();
        leave(&links, 20).await;
        let (mut taken, mut knocks) = (Vec::new(), Vec::new());
        for _ in 0..20 {
            taken.push(take(&listener, &mut knocks).await);
        }
        links.retire();
        eventually("still open", || !taken.iter().any(is_open)).await;
    }

    /// Linux leaves the last ones without an answer instead of refusing them.
    #[cfg(target_os = "linux")]
    #[tokio::test]
    async fn a_knock_arrives_soon_after_python_has_room_again() {
        let socket = TcpSocket::new_v4().unwrap();
        socket.bind("127.0.0.1:0".parse().unwrap()).unwrap();
        let listener = socket.listen(1).unwrap();
        let links = Links::new(listener.local_addr().unwrap().port());
        let filling: Vec<_> = (0..4)
            .map(|_| {
                let links = links.clone();
                tokio::spawn(async move { links.reach().await })
            })
            .collect();
        sleep(Duration::from_millis(200)).await;
        let knocking = tokio::spawn(async move { links.knock().await });
        sleep(Duration::from_secs(8)).await;
        assert!(!knocking.is_finished());
        let taking = tokio::spawn(async move {
            loop {
                drop(listener.accept().await.unwrap());
            }
        });
        let knocked = timeout(Duration::from_secs(5), knocking).await;
        assert!(knocked.unwrap().unwrap().is_ok());
        drop((filling, taking));
    }
}
