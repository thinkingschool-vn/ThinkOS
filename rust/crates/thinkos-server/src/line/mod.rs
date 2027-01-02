//! The line to Python: a second port, on loopback only, where Python hands over engine turns, MCP sessions, child
//! processes and the clock. One connection each. See `docs/dev/rust/dot-4-dac-ta.md`, section 3.

mod door;
mod frames;
mod relay;

use std::{
    collections::VecDeque,
    io,
    net::Ipv4Addr,
    pin::{Pin, pin},
    sync::{
        Arc, Mutex, PoisonError,
        atomic::{AtomicBool, Ordering},
    },
    time::{Duration, Instant},
};

use serde::Deserialize;
use subtle::ConstantTimeEq;
use thinkos_config::RustEngine;
use thinkos_jobs::{Ledger, Seat};
use thinkos_types::line::{
    ClockJob, EngineJob, FromClock, FromEngine, FromProcess, LINE_VERSION, McpAnswer, McpFrame,
    McpJob, Open, Opening, OpeningAnswer, ProcessJob, ToClock, ToEngine, ToProcess,
};
use tokio::{
    net::{
        TcpListener, TcpStream,
        tcp::{OwnedReadHalf, OwnedWriteHalf},
    },
    sync::{
        Semaphore,
        mpsc::{Receiver, Sender},
        oneshot, watch,
    },
    task::JoinSet,
    time::{sleep, timeout},
};

use crate::{listen::listen, python::stopped};
pub use door::Door;
use door::Run;
use frames::Frames;
use relay::{OnLoss, relay, send};

const FIRST_LINE: Duration = Duration::from_secs(5);
const MAX_LINES: usize = 512;
/// Connections that have not shown the key. Any program of this machine can open them.
const MAX_STRANGERS: usize = 64;
const COMPLAIN_EVERY: Duration = Duration::from_secs(60);
/// Longer than thinkos-process takes to end a tree.
const CLOSE_LIMIT: Duration = Duration::from_secs(14);
/// For what a Python that is gone told its clock last.
const LAST_WORDS: Duration = Duration::from_secs(2);
/// The key has to come within so many bytes. Nobody without it can make this server hold more.
const KEY_WITHIN: usize = 1024;
const ACCEPT_PAUSE: Duration = Duration::from_millis(500);

pub type Running = Pin<Box<dyn Future<Output = ()> + Send>>;

/// Who does what Python hands over. Dropping the future has to end the work.
pub trait Work: Send + Sync + 'static {
    fn engine(&self, job: EngineJob, to: Sender<FromEngine>, from: Receiver<ToEngine>) -> Running;
    fn mcp(&self, job: McpJob, requests: Receiver<McpFrame>, to: Sender<McpAnswer>) -> Running;
    fn process(
        &self,
        job: ProcessJob,
        from: Receiver<ToProcess>,
        to: Sender<FromProcess>,
    ) -> Running;
    fn clock(
        &self,
        job: ClockJob,
        ledger: Ledger,
        from: Receiver<ToClock>,
        to: Sender<FromClock>,
    ) -> Running;
}

/// The crates of this workspace.
pub struct Crates;

impl Work for Crates {
    fn engine(&self, job: EngineJob, to: Sender<FromEngine>, from: Receiver<ToEngine>) -> Running {
        Box::pin(thinkos_engine::run(job, to, from))
    }

    fn mcp(&self, job: McpJob, requests: Receiver<McpFrame>, to: Sender<McpAnswer>) -> Running {
        Box::pin(thinkos_hub::serve(job, requests, to))
    }

    fn process(
        &self,
        job: ProcessJob,
        from: Receiver<ToProcess>,
        to: Sender<FromProcess>,
    ) -> Running {
        Box::pin(thinkos_process::serve(job, from, to))
    }

    fn clock(
        &self,
        job: ClockJob,
        ledger: Ledger,
        from: Receiver<ToClock>,
        to: Sender<FromClock>,
    ) -> Running {
        Box::pin(thinkos_jobs::serve(job, ledger, from, to))
    }
}

pub struct Line {
    listener: TcpListener,
    door: Door,
    wanted: RustEngine,
    work: Arc<dyn Work>,
}

impl Line {
    pub async fn bind(wanted: RustEngine, work: impl Work) -> io::Result<Self> {
        // No other program may share the port: it would be sent the key.
        let listener = listen((Ipv4Addr::LOCALHOST, 0).into())?;
        let port = listener.local_addr()?.port();
        Ok(Self {
            listener,
            door: Door::new(port),
            wanted,
            work: Arc::new(work),
        })
    }

    pub fn door(&self) -> Door {
        self.door.clone()
    }

    /// Serves until `stop` turns true, then drops everything that runs.
    pub async fn serve(self, mut stop: watch::Receiver<bool>) {
        let mut connections = JoinSet::new();
        let mut strangers = VecDeque::new();
        let crowd = Arc::new(Crowd::default());
        let hall = Hall {
            wanted: self.wanted,
            work: self.work,
            places: Arc::new(Semaphore::new(MAX_LINES)),
            crowd: Arc::clone(&crowd),
            seat: Seat::default(),
        };
        loop {
            tokio::select! {
                () = stopped(&mut stop) => break,
                accepted = self.listener.accept() => match accepted {
                    Ok((stream, _)) => {
                        if !make_room(&mut strangers) {
                            crowd.complain("many connections to the line show no key");
                        }
                        let (send_off, sent_off) = oneshot::channel();
                        strangers.push_back(send_off);
                        let run = self.door.current();
                        connections.spawn(connection(stream, run, hall.clone(), sent_off));
                    }
                    Err(error) => {
                        tracing::warn!(%error, "cannot accept a line from Python");
                        sleep(ACCEPT_PAUSE).await;
                    }
                },
                Some(ended) = connections.join_next() => {
                    if ended.is_err_and(|error| error.is_panic()) {
                        tracing::error!("the work of a line failed unexpectedly");
                    }
                }
            }
        }
        connections.shutdown().await;
    }
}

/// The one that has waited longest goes when there are too many: Python shows its key at once. False when one had to.
fn make_room(strangers: &mut VecDeque<oneshot::Sender<()>>) -> bool {
    strangers.retain(|stranger| !stranger.is_closed());
    strangers.len() < MAX_STRANGERS || strangers.pop_front().is_none()
}

/// Says that there are too many, but not each time: whoever makes them come must not be able to fill the log.
#[derive(Default)]
struct Crowd(Mutex<Option<Instant>>);

impl Crowd {
    fn complain(&self, what: &str) {
        let mut last = self.0.lock().unwrap_or_else(PoisonError::into_inner);
        if last.is_none_or(|last| last.elapsed() > COMPLAIN_EVERY) {
            *last = Some(Instant::now());
            tracing::warn!("{what}");
        }
    }
}

/// What every connection needs.
#[derive(Clone)]
struct Hall {
    wanted: RustEngine,
    work: Arc<dyn Work>,
    places: Arc<Semaphore>,
    crowd: Arc<Crowd>,
    seat: Seat,
}

/// `sent_off` ends when the place is needed. It only counts until the key has been shown.
async fn connection(
    stream: TcpStream,
    mut current: watch::Receiver<Option<Arc<Run>>>,
    hall: Hall,
    sent_off: oneshot::Receiver<()>,
) {
    let Some(run) = current.borrow_and_update().clone() else {
        return;
    };
    let is_clock = AtomicBool::new(false);
    let mut talk = pin!(talk(stream, &run, hall, sent_off, &is_clock));
    let is_over = |now: &Option<Arc<Run>>| now.as_ref().is_none_or(|now| !Arc::ptr_eq(now, &run));
    tokio::select! {
        // An error means that nobody can open this door any more.
        _ = current.wait_for(is_over) => {}
        () = &mut talk => return,
    }
    if is_clock.load(Ordering::Relaxed) {
        let _ = timeout(LAST_WORDS, talk).await;
    }
}

async fn talk(
    stream: TcpStream,
    run: &Run,
    hall: Hall,
    sent_off: oneshot::Receiver<()>,
    is_clock: &AtomicBool,
) {
    let key = &run.key;
    if let Err(error) = stream.set_nodelay(true) {
        tracing::debug!(%error, "cannot turn off send delays");
    }
    let (reader, mut writer) = stream.into_split();
    let mut frames = Frames::new(reader);
    let has_key = tokio::select! {
        has_key = timeout(FIRST_LINE, shows_key(&mut frames, key)) => has_key.unwrap_or(false),
        _ = sent_off => false,
    };
    if !has_key {
        return;
    }
    // Closed without an answer: Python does the work itself.
    let Ok(_place) = hall.places.try_acquire() else {
        return hall.crowd.complain("too many lines from Python");
    };
    let Ok(Some(opening)) = timeout(FIRST_LINE, read_opening(&mut frames, key)).await else {
        return;
    };
    let open = opening.and_then(|open| match allowed(&open, hall.wanted) {
        true => Ok(open),
        false => Err(OFF),
    });
    let work = &hall.work;
    if let Ok(Open::Clock(job)) = open {
        let taken = answer(&mut writer, run.take_clock(&hall.seat).await).await;
        let Some((ledger, _place)) = taken else {
            return;
        };
        is_clock.store(true, Ordering::Relaxed);
        let heard = OnLoss::HearOut(CLOSE_LIMIT);
        return relay(frames, writer, heard, |to, from| {
            work.clock(job, ledger, from, to)
        })
        .await;
    }
    let Some(open) = answer(&mut writer, open).await else {
        return;
    };
    let close = OnLoss::Close(CLOSE_LIMIT);
    match open {
        Open::Engine(job) => {
            let run = |to, from| work.engine(*job, to, from);
            relay(frames, writer, OnLoss::Drop, run).await
        }
        Open::Mcp(job) => relay(frames, writer, close, |to, from| work.mcp(*job, from, to)).await,
        Open::Process(job) => {
            let run = |to, from| work.process(*job, from, to);
            relay(frames, writer, close, run).await
        }
        // Above.
        Open::Clock(_) => {}
    }
}

/// Tells Python whether its job is taken, and gives back what is.
async fn answer<T>(writer: &mut OwnedWriteHalf, job: Result<T, &'static str>) -> Option<T> {
    let answer = match &job {
        Ok(_) => OpeningAnswer::Ready,
        Err(why) => OpeningAnswer::Refused {
            why: (*why).to_owned(),
        },
    };
    send(writer, &answer).await.ok()?;
    job.ok()
}

/// `thinkos_line.py` knows this word: it does not ask again for a kind that is off.
const OFF: &str = "off";

fn allowed(open: &Open, wanted: RustEngine) -> bool {
    match open {
        Open::Engine(_) => wanted.api,
        Open::Mcp(_) => wanted.mcp,
        Open::Process(_) => wanted.process,
        Open::Clock(_) => wanted.jobs,
    }
}

async fn shows_key(frames: &mut Frames<OwnedReadHalf>, key: &str) -> bool {
    let head = frames.head(KEY_WITHIN).await;
    head.is_ok_and(|head| starts_with_key(head, key))
}

/// `None` for anything without the right key, which gets no answer. Inside, why the job is refused.
async fn read_opening(
    frames: &mut Frames<OwnedReadHalf>,
    key: &str,
) -> Option<Result<Open, &'static str>> {
    #[derive(Deserialize)]
    struct Caller {
        v: u32,
        key: String,
    }
    let line = frames.next().await.ok()??;
    let caller: Caller = serde_json::from_slice(&line).ok()?;
    if !same(caller.key.as_bytes(), key) {
        return None;
    }
    if caller.v != LINE_VERSION {
        return Some(Err("another version of the line"));
    }
    // Without the error of the parser: it can quote a header.
    Some(
        serde_json::from_slice::<Opening>(&line)
            .map(|opening| opening.open)
            .map_err(|_| "the job is not valid"),
    )
}

fn starts_with_key(head: &[u8], key: &str) -> bool {
    const NAME: &[u8] = b"\"key\"";
    let Some(at) = head.windows(NAME.len()).position(|part| part == NAME) else {
        return false;
    };
    let value = head[at + NAME.len()..]
        .iter()
        .position(|byte| *byte == b'"')
        .map(|quote| at + NAME.len() + quote + 1);
    value
        .and_then(|start| head.get(start..start + key.len()))
        .is_some_and(|found| same(found, key))
}

fn same(found: &[u8], key: &str) -> bool {
    found.ct_eq(key.as_bytes()).into()
}
