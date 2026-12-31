//! `POST /auth/login`: the finding that goes along, and the body that stays as it was.
#![allow(clippy::unwrap_used, reason = "tests")]

mod common;

use std::{
    sync::{
        Arc, Condvar, Mutex,
        atomic::{AtomicUsize, Ordering},
    },
    time::Duration,
};

use common::{Head, PATIENCE, QUIET, Rig};
use thinkos_server::Judge;
use thinkos_types::bridge::SignInVerdict;
use tokio::time::{sleep, timeout};

const FORM: &str = "application/x-www-form-urlencoded";

fn verdict(password: &str, code: &str) -> SignInVerdict {
    SignInVerdict {
        v: 1,
        auth: "auth".into(),
        password_sha256: password.into(),
        code_sha256: code.into(),
        password_ok: true,
        totp_step: Some(7),
    }
}

async fn rig(judge: Judge) -> Rig {
    Rig::with(|app| app.with_judge(judge), Duration::from_secs(30)).await
}

/// A server whose judge repeats what it was asked, so that the test sees which form it read.
async fn echo_rig() -> Rig {
    rig(Arc::new(|_, password, code, _| {
        Some(verdict(password, code))
    }))
    .await
}

fn post(path: &str, content_type: &str, body: &str) -> String {
    let length = body.len();
    format!(
        "POST {path} HTTP/1.1\r\nHost: a\r\nX-Thinkos-Sign-In: forged\r\nContent-Type: {content_type}\r\n\
         Content-Length: {length}\r\n\r\n{body}"
    )
}

/// What Python gets for `request`: the head and `length` bytes of body.
async fn received(rig: &Rig, request: &str, length: usize) -> (Head, Vec<u8>) {
    let mut caller = rig.call(request).await;
    let mut python = rig.accept().await;
    let head = python.read_head().await;
    let body = python.read(length).await;
    // A caller that leaves without its answer is not checked the next time.
    python
        .send("HTTP/1.1 200 OK\r\ncontent-length: 0\r\nconnection: close\r\n\r\n")
        .await;
    caller.read_head().await;
    (head, body)
}

#[tokio::test]
async fn the_finding_goes_along_with_the_untouched_form() {
    let rig = echo_rig().await;
    let url_encoded = "username=a&password=p%20q&code=123456";
    let multipart = "--X\r\nContent-Disposition: form-data; name=\"username\"\r\n\r\na\r\n\
        --X\r\nContent-Disposition: form-data; name=\"password\"\r\n\r\np q\r\n\
        --X\r\nContent-Disposition: form-data; name=\"code\"\r\n\r\n123456\r\n--X--\r\n";
    for (content_type, body) in [
        (FORM, url_encoded),
        ("multipart/form-data; boundary=X", multipart),
    ] {
        let request = post("/auth/login", content_type, body);
        let (head, sent) = received(&rig, &request, body.len()).await;
        assert_eq!(sent, body.as_bytes());
        assert_eq!(head.one("content-length"), body.len().to_string());
        assert!(!head.has("transfer-encoding"));
        let found: SignInVerdict = serde_json::from_str(&head.one("x-thinkos-sign-in")).unwrap();
        assert_eq!(found, verdict("p q", "123456"));
    }
}

#[tokio::test]
async fn every_doubt_sends_the_request_without_a_finding() {
    let rig = echo_rig().await;
    let good = "username=a&password=p";
    let large = format!("username=a&password={}", "p".repeat(64 * 1024));
    for (path, content_type, body) in [
        ("/auth/login", FORM, "username=a&password=p&password=q"),
        ("/auth/login", FORM, "username=a&password=p&code=%C3%A9"),
        ("/auth/login", FORM, large.as_str()),
        ("/auth/login", "application/json", good),
        ("/auth/login/", FORM, good),
        ("/auth//login", FORM, good),
        ("/auth/%6cogin", FORM, good),
        ("/auth/password", FORM, good),
    ] {
        let request = post(path, content_type, body);
        let (head, sent) = received(&rig, &request, body.len()).await;
        assert!(!head.has("x-thinkos-sign-in"), "{path} {content_type}");
        assert!(sent == body.as_bytes(), "{path} {content_type}");
        assert_eq!(head.one("content-length"), body.len().to_string());
    }
    let get = "GET /auth/login HTTP/1.1\r\nHost: a\r\nx-thinkos-sign-in: forged\r\n\r\n";
    let (head, _) = received(&rig, get, 0).await;
    assert!(!head.has("x-thinkos-sign-in"));
}

#[tokio::test]
async fn a_chunked_form_stays_chunked() {
    let rig = echo_rig().await;
    let request = format!(
        "POST /auth/login HTTP/1.1\r\nHost: a\r\nContent-Type: {FORM}\r\nTransfer-Encoding: chunked\r\n\r\n\
         a\r\nusername=a\r\nb\r\n&password=p\r\n0\r\n\r\n"
    );
    let _caller = rig.call(request).await;
    let mut python = rig.accept().await;
    let head = python.read_head().await;
    assert_eq!(head.one("transfer-encoding"), "chunked");
    assert!(!head.has("content-length"));
    assert!(head.has("x-thinkos-sign-in"));
    let body = python.read_until(b"0\r\n\r\n").await;
    let body = String::from_utf8(body).unwrap();
    assert!(
        body.contains("username=a") && body.contains("&password=p"),
        "{body}"
    );
}

#[tokio::test]
async fn a_body_past_the_limit_is_streamed_on_without_waiting_for_its_end() {
    let rig = echo_rig().await;
    let first = "p".repeat(70 * 1024);
    let request = format!(
        "POST /auth/login HTTP/1.1\r\nHost: a\r\nContent-Type: {FORM}\r\nContent-Length: {}\r\n\r\n{first}",
        first.len() + 4
    );
    let mut caller = rig.call(request).await;
    let mut python = rig.accept().await;
    assert!(!python.read_head().await.has("x-thinkos-sign-in"));
    assert!(python.read(first.len()).await == first.as_bytes());
    caller.send("tail").await;
    assert_eq!(python.read(4).await, b"tail");
}

#[tokio::test]
async fn a_form_that_trickles_in_goes_on_without_a_finding() {
    let rig = echo_rig().await;
    let request = format!(
        "POST /auth/login HTTP/1.1\r\nHost: a\r\nContent-Type: {FORM}\r\nContent-Length: 21\r\n\r\nusername"
    );
    let mut caller = rig.call(request).await;
    // Longer than the time a form gets.
    sleep(Duration::from_secs(5)).await;
    let mut python = rig.accept().await;
    assert!(!python.read_head().await.has("x-thinkos-sign-in"));
    assert_eq!(python.read(8).await, b"username");
    caller.send("=a&password=p").await;
    assert_eq!(python.read(13).await, b"=a&password=p");
}

#[tokio::test]
async fn a_form_beyond_the_most_read_at_a_time_goes_on_without_a_finding() {
    let rig = echo_rig().await;
    let mut slow = Vec::new();
    for _ in 0..32 {
        let request = format!(
            "POST /auth/login HTTP/1.1\r\nHost: a\r\nContent-Type: {FORM}\r\nContent-Length: 21\r\n\r\nuser"
        );
        slow.push(rig.call(request).await);
    }
    sleep(QUIET).await;
    let request = post("/auth/login", FORM, "username=a&password=p");
    let (head, _) = received(&rig, &request, 21).await;
    assert!(!head.has("x-thinkos-sign-in"));
}

#[tokio::test]
async fn a_form_finished_after_python_went_is_not_sent_to_its_old_port() {
    let rig = echo_rig().await;
    let request = format!(
        "POST /auth/login HTTP/1.1\r\nHost: a\r\nContent-Type: {FORM}\r\nContent-Length: 21\r\n\r\nusername"
    );
    let mut caller = rig.call(request).await;
    sleep(QUIET).await;
    rig.upstream.send_replace(None);
    caller.send("=a&password=p").await;
    assert_eq!(caller.read_head().await.status(), 503);
    rig.expect_no_connection().await;
}

#[tokio::test]
async fn after_an_answer_that_nobody_counts_a_caller_is_not_checked() {
    for status in [429, 403] {
        let rig = echo_rig().await;
        let request = post("/auth/login", FORM, "username=a&password=p");
        for expected in [true, false] {
            let mut caller = rig.call(&request).await;
            let mut python = rig.accept().await;
            let head = python.read_head().await;
            assert_eq!(head.has("x-thinkos-sign-in"), expected, "{status}");
            python.read(21).await;
            let answer =
                format!("HTTP/1.1 {status} No\r\ncontent-length: 0\r\nconnection: close\r\n\r\n");
            python.send(answer).await;
            assert_eq!(caller.read_head().await.status(), status);
        }
    }
}

#[tokio::test]
async fn the_real_check_without_settings_leaves_it_to_python() {
    let rig = Rig::new().await;
    let request = post("/auth/login", FORM, "username=a&password=p");
    let (head, _) = received(&rig, &request, 21).await;
    assert!(!head.has("x-thinkos-sign-in"));
}

#[tokio::test]
async fn a_check_that_fails_badly_leaves_it_to_python() {
    let rig = rig(Arc::new(|_, _, _, _| panic!("expected in this test"))).await;
    let request = post("/auth/login", FORM, "username=a&password=p");
    let (head, _) = received(&rig, &request, 21).await;
    assert!(!head.has("x-thinkos-sign-in"));
}

#[cfg(not(target_os = "macos"))]
#[tokio::test]
async fn at_most_two_checks_run_at_a_time() {
    let started = Arc::new(AtomicUsize::new(0));
    let gate = Arc::new((Mutex::new(false), Condvar::new()));
    let judge: Judge = {
        let (started, gate) = (Arc::clone(&started), Arc::clone(&gate));
        Arc::new(move |_, password, code, _| {
            started.fetch_add(1, Ordering::SeqCst);
            let (open, changed) = &*gate;
            // With a limit, so that a failing test still ends.
            drop(changed.wait_timeout_while(open.lock().unwrap(), 2 * PATIENCE, |open| !*open));
            Some(verdict(password, code))
        })
    };
    let rig = rig(judge).await;
    let request = post("/auth/login", FORM, "username=a&password=p");
    let running = async |checks| {
        while started.load(Ordering::SeqCst) < checks {
            sleep(Duration::from_millis(5)).await;
        }
    };
    // One caller hangs up: its check still counts until it is done.
    let first = rig.call_from([127, 0, 0, 2], &request).await;
    timeout(PATIENCE, running(1)).await.unwrap();
    drop(first);
    let _second = rig.call(&request).await;
    timeout(PATIENCE, running(2)).await.unwrap();
    sleep(QUIET).await;

    let (head, _) = received(&rig, &request, 21).await;
    assert!(!head.has("x-thinkos-sign-in"));
    assert_eq!(started.load(Ordering::SeqCst), 2);

    *gate.0.lock().unwrap() = true;
    gate.1.notify_all();
    assert!(
        rig.accept()
            .await
            .read_head()
            .await
            .has("x-thinkos-sign-in")
    );
}
