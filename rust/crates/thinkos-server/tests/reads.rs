//! Reads that Python hands over with a plan: who may ask for one, what is taken for one, and what the caller gets.
#![allow(clippy::unwrap_used, reason = "tests")]

mod common;

use std::{
    io::Read,
    sync::{
        Arc, Barrier, Mutex,
        atomic::{AtomicUsize, Ordering},
        mpsc,
    },
    time::Duration,
};

use common::{Head, PATIENCE, Peer, QUIET, Rig};
use flate2::read::GzDecoder;
use thinkos_server::reads::{Answer, WorkError, Worker};
use thinkos_types::plan::{Cancel, Plan};
use tokio::{io::AsyncWriteExt, time::sleep};

const SEARCH: &str = r#"{"kind":"files.search","root":"/b","ceiling":"/b","q":"x","limit":5,"mode":"all","include_dirs":false,"only_dirs":false}"#;
const LIST: &str = r#"{"kind":"sessions.list","db":"/s.db","limit":5,"brain":null,"project":null,"channel":null,"also_channels":[],"archived_only":false,"unread_first":false}"#;
const GRAPH: &str =
    r#"{"kind":"graph","roots":["/b"],"orphans":false,"max_files":5,"max_nodes":5}"#;

/// A worker made of a closure.
struct Doing<F>(F);

impl<F: Fn(&Plan) -> Result<Answer, WorkError> + Send + Sync> Worker for Doing<F> {
    fn work(&self, plan: &Plan, _: &Cancel) -> Result<Answer, WorkError> {
        (self.0)(plan)
    }
}

async fn rig(work: impl Fn(&Plan) -> Result<Answer, WorkError> + Send + Sync + 'static) -> Rig {
    Rig::with_worker(Arc::new(Doing(work))).await
}

/// A server that must not take what Python sends for a plan it may carry out.
async fn idle_rig() -> Rig {
    rig(|_| panic!("the plan was carried out")).await
}

fn get(target: &str, headers: &str) -> String {
    format!("GET {target} HTTP/1.1\r\nHost: a\r\n{headers}\r\n")
}

fn plan(kind: &str, headers: &str, json: &str) -> String {
    let length = json.len();
    format!(
        "HTTP/1.1 200 OK\r\ncontent-type: application/x-thinkos-plan\r\nx-thinkos-plan: {kind}\r\n\
         content-length: {length}\r\n{headers}\r\n{json}"
    )
}

async fn body(caller: &mut Peer, head: &Head) -> Vec<u8> {
    let length = head.one("content-length").parse().unwrap();
    caller.read(length).await
}

/// Sends `request`, answers it with `answer`, and returns what the caller gets.
async fn exchange(rig: &Rig, request: &str, answer: &str) -> (Head, Peer) {
    let mut caller = rig.call(request).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python.send(answer).await;
    let head = caller.read_head().await;
    assert!(
        head.headers
            .iter()
            .all(|(name, _)| !name.to_lowercase().starts_with("x-thinkos-")),
        "{head:?}"
    );
    (head, caller)
}

/// The second request to Python, on the first connection or on a new one.
async fn asked_again(rig: &Rig, python: &mut Peer) -> (Head, Option<Peer>) {
    tokio::select! {
        head = python.read_head() => (head, None),
        mut other = rig.accept() => (other.read_head().await, Some(other)),
    }
}

fn without_offer(head: &Head) -> Vec<(String, Vec<u8>)> {
    let mut headers = head.headers.clone();
    headers.retain(|(name, _)| !name.eq_ignore_ascii_case("x-thinkos-can"));
    headers.sort();
    headers
}

/// Has Python send `first` to a request for a file search, and checks that it is asked once more, without the offer, and
/// that the caller gets that second answer. After a plan that does not end the first connection is of no more use.
async fn expect_fallback(rig: &Rig, first: &[u8], plan_ends: bool) -> Head {
    let request = get(
        "/files/search?q=a%20b",
        "Cookie: a=1\r\nCookie: b=2\r\nx-thinkos-can: graph\r\n",
    );
    let mut caller = rig.call(request).await;
    let mut python = rig.accept().await;
    let asked = python.read_head().await;
    assert_eq!(asked.one("x-thinkos-can"), "files.search");
    // The server may hang up in the middle of a plan that is too large.
    python.stream.write_all(first).await.ok();
    let (again, other) = if plan_ends {
        asked_again(rig, &mut python).await
    } else {
        let mut other = rig.accept().await;
        (other.read_head().await, Some(other))
    };
    assert!(!again.has("x-thinkos-can"));
    assert_eq!(again.first, asked.first);
    assert_eq!(without_offer(&again), without_offer(&asked));
    other.unwrap_or(python).answer("python").await;
    let head = caller.read_head().await;
    assert_eq!(head.status(), 200);
    assert_eq!(body(&mut caller, &head).await, b"python");
    head
}

// --- asking ---

#[tokio::test]
async fn only_the_reads_this_server_can_do_are_offered() {
    let rig = idle_rig().await;
    let forged = "x-thinkos-can: graph\r\nX-Thinkos-Plan: graph\r\n";
    for (target, expected) in [
        ("/sessions?limit=5", Some("sessions.list")),
        ("/sessions/search?q=a", Some("sessions.search")),
        ("/sessions/0123abc", Some("sessions.get")),
        ("/files/search?q=a", Some("files.search")),
        ("/graph", Some("graph")),
        ("/sessions/unread-summary", None),
        ("/sessions/a/messages", None),
        ("/graph/counts", None),
        ("/files/list", None),
    ] {
        let _caller = rig.call(get(target, forged)).await;
        let head = rig.accept().await.read_head().await;
        assert_eq!(head.first, format!("GET {target} HTTP/1.1"));
        assert!(!head.has("x-thinkos-plan"));
        match expected {
            Some(kind) => assert_eq!(head.one("x-thinkos-can"), kind),
            None => assert!(!head.has("x-thinkos-can"), "{target}"),
        }
    }
}

#[tokio::test]
async fn other_forms_of_request_offer_nothing() {
    let rig = idle_rig().await;
    for request in [
        "HEAD /sessions HTTP/1.1\r\nHost: a\r\n\r\n",
        "POST /sessions HTTP/1.1\r\nHost: a\r\nContent-Length: 0\r\n\r\n",
        "GET /sessions HTTP/1.1\r\nHost: a\r\nContent-Length: 1\r\n\r\nx",
        "GET /sessions HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n",
        "GET /graph HTTP/1.1\r\nHost: a\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n\r\n",
    ] {
        let _caller = rig.call(request).await;
        let head = rig.accept().await.read_head().await;
        assert!(!head.has("x-thinkos-can"), "{request}");
    }
}

#[tokio::test]
async fn nothing_is_offered_when_switched_off() {
    let rig = Rig::with(|app| app.with_rust_reads(false), PATIENCE).await;
    let _caller = rig.call(get("/sessions", "")).await;
    let head = rig.accept().await.read_head().await;
    assert!(!head.has("x-thinkos-can"));
}

// --- the work ---

#[tokio::test]
async fn the_caller_gets_the_work_with_the_headers_of_python() {
    let (sender, seen) = mpsc::channel();
    let rig = rig(move |plan| {
        sender.send(plan.clone()).unwrap();
        Ok(Answer::Json("[\"é\"]".into()))
    })
    .await;
    let headers = "Set-Cookie: a=1; Path=/\r\nset-cookie: b=2\r\nx-robots-tag: noindex\r\nserver-timing: app;dur=1.0\r\n\
        etag: \"plan\"\r\nlast-modified: x\r\nx-thinkos-other: 1\r\n";
    let answer = plan("files.search", headers, SEARCH);
    let (head, mut caller) = exchange(&rig, &get("/files/search?q=x", ""), &answer).await;
    assert_eq!(head.status(), 200);
    assert_eq!(body(&mut caller, &head).await, "[\"é\"]".as_bytes());
    assert_eq!(head.one("content-type"), "application/json");
    assert_eq!(head.all("set-cookie"), [b"a=1; Path=/" as &[u8], b"b=2"]);
    assert_eq!(head.one("x-robots-tag"), "noindex");
    assert_eq!(head.one("server-timing"), "app;dur=1.0");
    for name in ["etag", "last-modified", "vary", "content-encoding"] {
        assert!(!head.has(name), "{name}");
    }
    let expected: Plan = serde_json::from_str(SEARCH).unwrap();
    assert_eq!(seen.try_iter().collect::<Vec<_>>(), [expected]);
}

#[tokio::test]
async fn a_large_answer_is_compressed_for_who_takes_it() {
    let text = format!("[\"{}\"]", "a".repeat(100_000));
    let sent = text.clone();
    let rig = rig(move |_| Ok(Answer::Json(sent.clone().into()))).await;
    let answer = plan("sessions.list", "vary: Origin\r\n", LIST);
    let request = get("/sessions", "Accept-Encoding: gzip, br\r\n");
    let (head, mut caller) = exchange(&rig, &request, &answer).await;
    assert_eq!(head.one("content-encoding"), "gzip");
    assert_eq!(head.one("vary"), "Accept-Encoding, Origin");
    let packed = body(&mut caller, &head).await;
    let mut plain = String::new();
    GzDecoder::new(&packed[..])
        .read_to_string(&mut plain)
        .unwrap();
    assert!(plain == text);

    let (head, _) = exchange(&rig, &get("/sessions", ""), &answer).await;
    assert_eq!(head.one("content-length"), text.len().to_string());
    assert!(!head.has("content-encoding"));
}

#[tokio::test]
async fn a_graph_the_caller_has_is_not_sent_again() {
    let rig = rig(|_| {
        Ok(Answer::Tagged {
            etag: "\"g-1\"".into(),
            body: "{}".into(),
        })
    })
    .await;
    let answer = plan("graph", "set-cookie: a=1\r\n", GRAPH);
    let (head, mut caller) = exchange(&rig, &get("/graph", ""), &answer).await;
    assert_eq!((head.status(), head.one("etag")), (200, "\"g-1\"".into()));
    assert_eq!(head.one("cache-control"), "no-cache");
    assert_eq!(body(&mut caller, &head).await, b"{}");

    let request = get("/graph", "If-None-Match: W/\"g-1\"\r\n");
    let (head, mut caller) = exchange(&rig, &request, &answer).await;
    assert_eq!((head.status(), head.one("etag")), (304, "\"g-1\"".into()));
    assert_eq!(head.one("cache-control"), "no-cache");
    assert_eq!(head.one("set-cookie"), "a=1");
    assert!(!head.has("content-length") && !head.has("content-type"));
    caller.expect_silence().await;
}

#[tokio::test]
async fn a_full_answer_of_python_passes_as_it_is() {
    let rig = idle_rig().await;
    for status in ["200 OK", "401 Unauthorized", "404 Not Found"] {
        let answer = format!(
            "HTTP/1.1 {status}\r\ncontent-type: application/json\r\ncontent-encoding: gzip\r\n\
             x-thinkos-note: 1\r\ncontent-length: 2\r\n\r\n{{}}"
        );
        let (head, mut caller) = exchange(&rig, &get("/sessions/a", ""), &answer).await;
        assert!(head.first.contains(&status[..3]), "{head:?}");
        assert_eq!(head.one("content-encoding"), "gzip");
        assert_eq!(body(&mut caller, &head).await, b"{}");
    }
    rig.expect_no_connection().await;
}

// --- plans that are not taken ---

#[tokio::test]
async fn a_plan_nobody_asked_for_never_reaches_the_caller() {
    let rig = idle_rig().await;
    let good = plan("graph", "set-cookie: a=1\r\n", GRAPH);
    for (target, answer) in [
        ("/files/list", good.clone()),
        ("/sessions", good.clone()),
        ("/graph", good.replace("200 OK", "404 Not Found")),
        ("/graph", good.replace("x-thinkos-plan: graph\r\n", "")),
        (
            "/graph",
            good.replace("application/x-thinkos-plan", "application/json"),
        ),
    ] {
        let (head, mut caller) = exchange(&rig, &get(target, ""), &answer).await;
        assert_eq!(head.status(), 502, "{target}");
        assert!(!head.has("set-cookie"));
        let body = String::from_utf8(body(&mut caller, &head).await).unwrap();
        assert_eq!(body, r#"{"error":"the server did not answer"}"#);
    }
    rig.expect_no_connection().await;
}

#[tokio::test]
async fn a_plan_that_makes_no_sense_leaves_the_work_to_python() {
    let rig = idle_rig().await;
    for json in ["", "{", "[]", r#"{"kind":"files.write"}"#, GRAPH] {
        expect_fallback(&rig, plan("files.search", "", json).as_bytes(), true).await;
    }
    let endless = format!(
        "HTTP/1.1 200 OK\r\ncontent-type: application/x-thinkos-plan\r\nx-thinkos-plan: files.search\r\n\r\n{}",
        " ".repeat(300 * 1024)
    );
    expect_fallback(&rig, endless.as_bytes(), false).await;
}

#[tokio::test]
async fn a_plan_that_does_not_end_leaves_the_work_to_python() {
    let rig = idle_rig().await;
    let whole = plan("files.search", "", SEARCH);
    expect_fallback(&rig, &whole.as_bytes()[..whole.len() - 1], false).await;
}

// --- work that fails ---

#[tokio::test]
async fn failed_work_is_done_by_python() {
    for error in [WorkError::Database, WorkError::Gone, WorkError::Closed] {
        let rig = rig(move |_| Err(error)).await;
        let first = plan("files.search", "set-cookie: a=1; Path=/\r\n", SEARCH);
        let head = expect_fallback(&rig, first.as_bytes(), true).await;
        // Python says only once that it renewed a sign-in.
        assert_eq!(head.one("set-cookie"), "a=1; Path=/");
    }
    let rig = idle_rig().await;
    expect_fallback(&rig, plan("files.search", "", SEARCH).as_bytes(), true).await;
}

#[tokio::test]
async fn a_second_plan_is_not_an_answer() {
    let rig = rig(|_| Err(WorkError::Notes)).await;
    let mut caller = rig.call(get("/graph", "")).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    let plan = plan("graph", "", GRAPH);
    python.send(&plan).await;
    let (_, other) = asked_again(&rig, &mut python).await;
    other.unwrap_or(python).send(&plan).await;
    assert_eq!(caller.read_head().await.status(), 502);
}

#[tokio::test]
async fn without_python_failed_work_has_no_second_way() {
    let (failing, fail) = mpsc::channel::<()>();
    let fail = Mutex::new(fail);
    let rig = rig(move |_| {
        fail.lock().unwrap().recv().ok();
        Err(WorkError::Closed)
    })
    .await;
    let mut caller = rig.call(get("/graph", "")).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python
        .send(plan("graph", "set-cookie: a=1; Path=/\r\n", GRAPH))
        .await;
    sleep(QUIET).await;
    rig.upstream.send_replace(None);
    drop(failing);
    let head = caller.read_head().await;
    assert_eq!(head.status(), 503);
    // The renewed sign-in is not lost with it.
    assert_eq!(head.one("set-cookie"), "a=1; Path=/");
    rig.expect_no_connection().await;
}

#[tokio::test]
async fn failed_work_goes_to_the_python_there_is_now() {
    let (failing, fail) = mpsc::channel::<()>();
    let fail = Mutex::new(fail);
    let rig = rig(move |_| {
        fail.lock().unwrap().recv().ok();
        Err(WorkError::Closed)
    })
    .await;
    let mut caller = rig.call(get("/graph", "")).await;
    let mut python = rig.accept().await;
    let old = python.read_head().await.one("x-thinkos-key");
    python.send(plan("graph", "", GRAPH)).await;
    sleep(QUIET).await;
    rig.restart_python("the-new-key");
    drop(failing);
    let mut python = rig.accept().await;
    let new = python.read_head().await.one("x-thinkos-key");
    assert_ne!(old, new);
    assert_eq!(new, "the-new-key");
    python.answer("python").await;
    assert_eq!(caller.read_head().await.status(), 200);
}

/// How often the work of `answer` starts when `request` is sent twice and Python answers in the end each time.
async fn starts_in_two_tries(rig: &Rig, started: &AtomicUsize) -> usize {
    for _ in 0..2 {
        let first = plan("files.search", "", SEARCH);
        expect_fallback(rig, first.as_bytes(), true).await;
    }
    started.load(Ordering::SeqCst)
}

#[tokio::test]
async fn a_folder_this_server_cannot_serve_is_left_to_python() {
    for (error, expected) in [
        (WorkError::Unsuited, 1),
        (WorkError::Notes, 2),
        (WorkError::OddQuestion, 2),
    ] {
        let started = Arc::new(AtomicUsize::new(0));
        let count = Arc::clone(&started);
        let rig = rig(move |_| {
            count.fetch_add(1, Ordering::SeqCst);
            Err(error)
        })
        .await;
        assert_eq!(
            starts_in_two_tries(&rig, &started).await,
            expected,
            "{error:?}"
        );
    }
}

/// Works until nobody waits any more.
struct Endless {
    started: Arc<AtomicUsize>,
    stopped: Arc<AtomicUsize>,
}

impl Worker for Endless {
    fn work(&self, _: &Plan, cancel: &Cancel) -> Result<Answer, WorkError> {
        self.started.fetch_add(1, Ordering::SeqCst);
        while !cancel.is_cancelled() {
            std::thread::sleep(Duration::from_millis(5));
        }
        self.stopped.fetch_add(1, Ordering::SeqCst);
        Err(WorkError::Cancelled)
    }
}

fn endless() -> (Arc<AtomicUsize>, Arc<AtomicUsize>, Arc<Endless>) {
    let (started, stopped) = (Arc::default(), Arc::default());
    let worker = Endless {
        started: Arc::clone(&started),
        stopped: Arc::clone(&stopped),
    };
    (started, stopped, Arc::new(worker))
}

#[tokio::test]
async fn work_that_does_not_end_is_done_by_python_from_then_on() {
    let (started, stopped, worker) = endless();
    let rig = Rig::with_worker_for(worker, Duration::from_millis(300)).await;
    assert_eq!(starts_in_two_tries(&rig, &started).await, 1);
    wait_for(&stopped, 1).await;
}

#[tokio::test]
async fn work_stops_when_the_caller_hangs_up() {
    let (started, stopped, worker) = endless();
    let rig = Rig::with_worker(worker).await;
    let caller = rig.call(get("/files/search?q=x", "")).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python.send(plan("files.search", "", SEARCH)).await;
    wait_for(&started, 1).await;
    caller.reset();
    wait_for(&stopped, 1).await;
}

// --- several at a time ---

#[tokio::test]
async fn two_requests_are_worked_on_at_the_same_time() {
    let both = Barrier::new(2);
    let rig = rig(move |_| {
        both.wait();
        Ok(Answer::Json("[]".into()))
    })
    .await;
    let (request, answer) = (get("/sessions", ""), plan("sessions.list", "", LIST));
    let (one, two) = tokio::join!(
        exchange(&rig, &request, &answer),
        exchange(&rig, &request, &answer)
    );
    assert_eq!((one.0.status(), two.0.status()), (200, 200));
}

/// Counts the searches at work. Each one waits for a word on the channel.
fn searches() -> (
    Arc<AtomicUsize>,
    mpsc::Sender<()>,
    impl Fn(&Plan) -> Result<Answer, WorkError> + Send + Sync + 'static,
) {
    let started = Arc::new(AtomicUsize::new(0));
    let (finish, finished) = mpsc::channel::<()>();
    let (count, finished) = (Arc::clone(&started), Mutex::new(finished));
    let work = move |plan: &Plan| {
        if matches!(plan, Plan::FilesSearch(_)) {
            count.fetch_add(1, Ordering::SeqCst);
            finished.lock().unwrap().recv().ok();
        }
        Ok(Answer::Json("[]".into()))
    };
    (started, finish, work)
}

async fn wait_for(count: &AtomicUsize, expected: usize) {
    for _ in 0..500 {
        if count.load(Ordering::SeqCst) == expected {
            return;
        }
        sleep(Duration::from_millis(10)).await;
    }
    assert_eq!(count.load(Ordering::SeqCst), expected);
}

#[tokio::test]
async fn searches_wait_for_a_place_that_a_lost_caller_keeps_until_the_work_ends() {
    let (started, finish, work) = searches();
    let rig = rig(work).await;
    let answer = plan("files.search", "", SEARCH);
    let mut callers = Vec::new();
    for _ in 0..3 {
        callers.push(rig.call(get("/files/search?q=x", "")).await);
        let mut python = rig.accept().await;
        python.read_head().await;
        python.send(&answer).await;
    }
    wait_for(&started, 2).await;
    // Chats do not wait for searches.
    let list = plan("sessions.list", "", LIST);
    let (head, _) = exchange(&rig, &get("/sessions", ""), &list).await;
    assert_eq!(head.status(), 200);

    for lost in callers.drain(..) {
        lost.reset();
    }
    let mut patient = rig.call(get("/files/search?q=x", "")).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python.send(&answer).await;
    sleep(QUIET).await;
    assert_eq!(started.load(Ordering::SeqCst), 2);
    finish.send(()).unwrap();
    finish.send(()).unwrap();
    finish.send(()).unwrap();
    assert_eq!(patient.read_head().await.status(), 200);
    // The one that was still waiting when its caller left never started.
    assert_eq!(started.load(Ordering::SeqCst), 3);
}

/// Stuck on one folder for good, quick on any other.
struct StuckOn(&'static str, Mutex<mpsc::Receiver<()>>, Arc<AtomicUsize>);

impl Worker for StuckOn {
    fn work(&self, plan: &Plan, _: &Cancel) -> Result<Answer, WorkError> {
        if matches!(plan, Plan::Graph(graph) if graph.roots == [self.0]) {
            self.2.fetch_add(1, Ordering::SeqCst);
            // One waits for the end of the test, the others for the one that does.
            self.1.lock().unwrap().recv().ok();
        }
        Ok(Answer::Json("[]".into()))
    }
}

#[tokio::test]
async fn a_stuck_folder_does_not_take_the_places_of_the_others() {
    let (_end, ended) = mpsc::channel();
    let started = Arc::new(AtomicUsize::new(0));
    let worker = StuckOn("/dead", Mutex::new(ended), Arc::clone(&started));
    let rig = Rig::with_worker_for(Arc::new(worker), Duration::from_millis(200)).await;
    let dead = plan("graph", "", &GRAPH.replace("/b", "/dead"));
    let mut lost = Vec::new();
    for _ in 0..2 {
        lost.push(rig.call(get("/graph", "")).await);
        let mut python = rig.accept().await;
        python.read_head().await;
        python.send(&dead).await;
    }
    wait_for(&started, 2).await;
    // Nobody is there any more when their time is over.
    lost.into_iter().for_each(Peer::reset);
    sleep(Duration::from_millis(400)).await;
    let (head, mut caller) = exchange(&rig, &get("/graph", ""), &plan("graph", "", GRAPH)).await;
    assert_eq!(head.status(), 200);
    assert_eq!(body(&mut caller, &head).await, b"[]");
}
