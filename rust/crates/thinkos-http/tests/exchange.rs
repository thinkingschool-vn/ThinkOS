//! One request against a server that misbehaves, by raw bytes.

#![allow(clippy::unwrap_used)]

use std::time::{Duration, Instant};

use bytes::Bytes;
use hyper::HeaderMap;
use thinkos_http::{Client, Limits, Problem};
use thinkos_types::line::{Net, NetProxy};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::oneshot;

const SOON: Duration = Duration::from_millis(300);
const LIMITS: Limits = Limits {
    silence: SOON,
    connect: Duration::from_secs(10),
    idle: SOON,
};
const OK: &[u8] = b"HTTP/1.1 200 OK\r\ncontent-length: 2\r\n\r\nok";
const TOO_LARGE: &[u8] =
    b"HTTP/1.1 413 Too Large\r\nconnection: close\r\ncontent-length: 9\r\n\r\ntoo large";
const BIG: usize = 8_000_000;

async fn post(
    net: &Net,
    limits: Limits,
    url: &str,
    body: Bytes,
) -> Result<(u16, Vec<u8>), Problem> {
    let client = Client::new(net, limits);
    let mut response = client.post(url, HeaderMap::new(), body).await?;
    let mut whole = Vec::new();
    while let Some(piece) = response.chunk().await? {
        whole.extend_from_slice(&piece);
    }
    Ok((response.status(), whole))
}

async fn listen() -> (TcpListener, String) {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}/", listener.local_addr().unwrap());
    (listener, url)
}

async fn read_head(stream: &mut TcpStream) -> String {
    let mut head = Vec::new();
    while !head.ends_with(b"\r\n\r\n") {
        head.push(stream.read_u8().await.unwrap());
    }
    String::from_utf8(head).unwrap()
}

fn reset(stream: TcpStream) {
    socket2::SockRef::from(&stream)
        .set_linger(Some(Duration::ZERO))
        .unwrap();
}

fn keep_open(stream: TcpStream) {
    tokio::spawn(async move {
        tokio::time::sleep(SOON * 4).await;
        drop(stream);
    });
}

/// What comes of a server that answers with `reply` and then closes, resets or keeps quiet.
async fn kind(reply: &'static [u8], end: fn(TcpStream)) -> &'static str {
    let (listener, url) = listen().await;
    tokio::spawn(async move {
        let (mut stream, _) = listener.accept().await.unwrap();
        let _ = stream.read(&mut [0; 4096]).await;
        stream.write_all(reply).await.unwrap();
        tokio::time::sleep(Duration::from_millis(100)).await;
        end(stream);
    });
    let outcome = post(&Net::default(), LIMITS, &url, Bytes::from_static(b"{}")).await;
    outcome.unwrap_err().kind
}

#[tokio::test]
async fn a_broken_exchange_has_the_name_httpx_gives_it() {
    let half: &[u8] = b"HTTP/1.1 200 OK\r\ntransfer-encoding: chunked\r\n\r\n5\r\nabcde\r\n";
    let bad: &[u8] = b"HTTP/1.1 200 OK\r\ntransfer-encoding: chunked\r\n\r\nzz\r\nabcde\r\n";
    let short: &[u8] = b"HTTP/1.1 200 OK\r\ncontent-length: 50\r\n\r\nabcde";
    assert_eq!(kind(b"", drop).await, "RemoteProtocolError");
    assert_eq!(kind(b"", reset).await, "ReadError");
    assert_eq!(
        kind(b"hello there\r\n\r\n", drop).await,
        "RemoteProtocolError"
    );
    assert_eq!(kind(half, drop).await, "RemoteProtocolError");
    assert_eq!(kind(half, reset).await, "ReadError");
    assert_eq!(kind(bad, drop).await, "RemoteProtocolError");
    assert_eq!(kind(short, drop).await, "RemoteProtocolError");
    assert_eq!(kind(b"", keep_open).await, "ReadTimeout");
    assert_eq!(kind(half, keep_open).await, "ReadTimeout");
}

#[tokio::test]
async fn nobody_listening_is_a_connect_failure() {
    let (listener, url) = listen().await;
    drop(listener);
    let error = post(&Net::default(), LIMITS, &url, Bytes::new())
        .await
        .unwrap_err();
    assert_eq!(error.kind, "ConnectError");
    assert!(!error.detail.contains("http"), "{error:?}");
}

#[tokio::test]
async fn an_answer_before_the_whole_request_is_used() {
    for _ in 0..20 {
        let (listener, url) = listen().await;
        let serving = tokio::spawn(async move {
            let (mut stream, _) = listener.accept().await.unwrap();
            read_head(&mut stream).await;
            stream.write_all(TOO_LARGE).await.unwrap();
        });
        let limits = Limits {
            silence: Duration::from_secs(5),
            ..LIMITS
        };
        let outcome = post(&Net::default(), limits, &url, vec![b'x'; BIG].into()).await;
        assert_eq!(outcome, Ok((413, b"too large".to_vec())));
        serving.await.unwrap();
    }
}

#[tokio::test]
async fn the_connection_of_an_early_answer_is_not_used_again() {
    let (listener, url) = listen().await;
    tokio::spawn(async move {
        let (mut stream, _) = listener.accept().await.unwrap();
        read_head(&mut stream).await;
        // It neither says that it closes nor does so.
        stream.write_all(OK).await.unwrap();
        let (mut second, _) = listener.accept().await.unwrap();
        read_head(&mut second).await;
        second.write_all(OK).await.unwrap();
        keep_open(stream);
    });
    let client = Client::new(&Net::default(), LIMITS);
    for size in [BIG, 2] {
        let body = vec![b'x'; size].into();
        let mut response = client.post(&url, HeaderMap::new(), body).await.unwrap();
        while response.chunk().await.unwrap().is_some() {}
        assert_eq!(response.status(), 200);
    }
}

#[tokio::test]
async fn sending_and_waiting_have_a_clock_each() {
    let (listener, url) = listen().await;
    tokio::spawn(async move {
        let (mut stream, _) = listener.accept().await.unwrap();
        read_head(&mut stream).await;
        let mut left = BIG;
        tokio::time::sleep(SOON * 2 / 3).await;
        while left > 0 {
            left -= stream.read(&mut vec![0; 1 << 20]).await.unwrap();
        }
        tokio::time::sleep(SOON * 2 / 3).await;
        stream.write_all(OK).await.unwrap();
    });
    let started = Instant::now();
    let outcome = post(&Net::default(), LIMITS, &url, vec![b'x'; BIG].into()).await;
    assert_eq!(outcome, Ok((200, b"ok".to_vec())));
    assert!(started.elapsed() > SOON);
}

#[tokio::test]
async fn a_server_that_reads_nothing_runs_out_of_time() {
    let (listener, url) = listen().await;
    tokio::spawn(async move {
        let (stream, _) = listener.accept().await.unwrap();
        keep_open(stream);
    });
    let outcome = post(&Net::default(), LIMITS, &url, vec![b'x'; BIG].into()).await;
    assert_eq!(outcome.unwrap_err().kind, "WriteTimeout");
}

fn through(scheme: &str, listener: &TcpListener, auth: bool) -> Net {
    Net {
        proxy: Some(NetProxy {
            scheme: scheme.into(),
            host: "127.0.0.1".into(),
            port: listener.local_addr().unwrap().port(),
            auth: auth.then(|| ("an".to_owned(), "b:ế".to_owned())),
        }),
        ..Net::default()
    }
}

/// `an:b:ế`
const SIGNED: &str = "Basic YW46Yjrhur8=";

#[tokio::test]
async fn an_http_proxy_gets_the_whole_address_or_a_tunnel() {
    let (listener, _) = listen().await;
    let net = through("http", &listener, true);
    let (tell, told) = oneshot::channel();
    tokio::spawn(async move {
        let (mut stream, _) = listener.accept().await.unwrap();
        let plain = read_head(&mut stream).await;
        stream.write_all(OK).await.unwrap();
        let (mut stream, _) = listener.accept().await.unwrap();
        let tunnel = read_head(&mut stream).await;
        stream
            .write_all(b"HTTP/1.1 407 Proxy Authentication Required\r\n\r\n")
            .await
            .unwrap();
        tell.send((plain, tunnel)).unwrap();
    });
    let plain = post(&net, LIMITS, "http://ai.invalid/v1?a=b", Bytes::new()).await;
    assert_eq!(plain, Ok((200, b"ok".to_vec())));
    let refused = post(&net, LIMITS, "https://ai.invalid/v1", Bytes::new()).await;
    let problem = Problem::new("ProxyError", "407 Proxy Authentication Required");
    assert_eq!(refused, Err(problem));
    let (plain, tunnel) = told.await.unwrap();
    assert!(
        plain.starts_with("POST http://ai.invalid/v1?a=b HTTP/1.1\r\n"),
        "{plain}"
    );
    assert!(
        plain.contains(&format!("proxy-authorization: {SIGNED}\r\n")),
        "{plain}"
    );
    assert!(
        tunnel.starts_with("CONNECT ai.invalid:443 HTTP/1.1\r\nHost: ai.invalid:443\r\n"),
        "{tunnel}"
    );
    assert!(
        tunnel.contains(&format!("Proxy-Authorization: {SIGNED}\r\n")),
        "{tunnel}"
    );
}

#[tokio::test]
async fn a_client_of_reqwest_gets_the_same_proxy() {
    let (listener, _) = listen().await;
    let net = through("http", &listener, true);
    let serving = tokio::spawn(async move {
        let (mut stream, _) = listener.accept().await.unwrap();
        let head = read_head(&mut stream).await;
        stream.write_all(OK).await.unwrap();
        head
    });
    let client = thinkos_http::reqwest_builder(&net)
        .unwrap()
        .build()
        .unwrap();
    let answer = client.post("http://ai.invalid/mcp").send().await.unwrap();
    assert_eq!(answer.bytes().await.unwrap(), "ok");
    let head = serving.await.unwrap();
    assert!(
        head.starts_with("POST http://ai.invalid/mcp HTTP/1.1\r\n"),
        "{head}"
    );
    assert!(
        head.contains(&format!("proxy-authorization: {SIGNED}\r\n")),
        "{head}"
    );
}

#[tokio::test]
async fn a_socks_proxy_looks_the_name_up() {
    let (listener, _) = listen().await;
    let net = through("socks5", &listener, true);
    let (tell, told) = oneshot::channel();
    tokio::spawn(async move {
        let (mut stream, _) = listener.accept().await.unwrap();
        let mut seen = vec![0; 3];
        stream.read_exact(&mut seen).await.unwrap();
        stream.write_all(&[5, 2]).await.unwrap();
        let mut signed = vec![0; 10];
        stream.read_exact(&mut signed).await.unwrap();
        stream.write_all(&[1, 0]).await.unwrap();
        let mut asked = vec![0; 17];
        stream.read_exact(&mut asked).await.unwrap();
        stream
            .write_all(&[5, 0, 0, 1, 0, 0, 0, 0, 0, 0])
            .await
            .unwrap();
        let head = read_head(&mut stream).await;
        stream.write_all(OK).await.unwrap();
        tell.send((seen, signed, asked, head)).unwrap();
    });
    let outcome = post(&net, LIMITS, "http://ai.invalid/v1", Bytes::new()).await;
    assert_eq!(outcome, Ok((200, b"ok".to_vec())));
    let (seen, signed, asked, head) = told.await.unwrap();
    assert_eq!(seen, [5, 1, 2]);
    assert_eq!(
        signed,
        [&[1, 2][..], b"an", &[5], "b:ế".as_bytes()].concat()
    );
    assert_eq!(
        asked,
        [&[5, 1, 0, 3, 10][..], b"ai.invalid", &[0, 80]].concat()
    );
    assert!(
        head.starts_with("POST /v1 HTTP/1.1\r\n") && !head.contains("roxy"),
        "{head}"
    );
}

#[tokio::test]
async fn without_certificates_plain_http_works_and_https_does_not() {
    let net = Net {
        ca_file: Some("no such file".into()),
        ..Net::default()
    };
    let (listener, url) = listen().await;
    tokio::spawn(async move {
        let (mut stream, _) = listener.accept().await.unwrap();
        read_head(&mut stream).await;
        stream.write_all(OK).await.unwrap();
        let _second = listener.accept().await;
    });
    assert!(post(&net, LIMITS, &url, Bytes::new()).await.is_ok());
    let secure = url.replace("http:", "https:");
    let error = post(&net, LIMITS, &secure, Bytes::new()).await.unwrap_err();
    assert_eq!(error.kind, "ConnectError");
    assert!(error.detail.contains("certificates"), "{error:?}");
}
