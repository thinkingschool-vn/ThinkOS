//! The server over a real socket, and the binary when it cannot start.

use std::{
    io::{self, Read, Write},
    net::{SocketAddr, TcpListener as StdListener, TcpStream, ToSocketAddrs},
    process::{Command, Output},
    time::Duration,
};

use thinkos_server::{App, Config, ServeError, bind, serve};
use tokio::sync::{oneshot, watch};

fn local(port: u16) -> Config {
    Config {
        host: "127.0.0.1".into(),
        port,
        python: Default::default(),
        app_root: Default::default(),
        rust_reads: true,
        rust_engine: Default::default(),
        forwarded_allow_ips: String::new(),
    }
}

fn request(address: SocketAddr) -> io::Result<String> {
    let mut stream = TcpStream::connect(address)?;
    stream.set_read_timeout(Some(Duration::from_secs(10)))?;
    stream.write_all(b"GET /healthz HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")?;
    let mut answer = String::new();
    stream.read_to_string(&mut answer)?;
    Ok(answer)
}

fn run_binary(name: &str, value: &str) -> io::Result<Output> {
    Command::new(env!("CARGO_BIN_EXE_thinkos-server"))
        .env("THINKOS_HOST", "127.0.0.1")
        // Never started here: given so that the launch options load without an installation around the test.
        .env("THINKOS_PYTHON", "unused")
        .env("THINKOS_APP_ROOT", ".")
        .env(name, value)
        .env("RUST_LOG", "off")
        .output()
}

fn assert_clean_failure(output: &Output, reason: &str) {
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert_eq!(output.status.code(), Some(1), "{stderr}");
    assert!(stderr.contains(reason), "{stderr}");
    assert!(!stderr.contains("panicked"), "{stderr}");
}

#[tokio::test(flavor = "multi_thread")]
async fn answers_then_stops_when_asked() {
    let listener = bind(&local(0)).await.unwrap();
    let address = listener.local_addr().unwrap();
    assert!(address.ip().is_loopback());
    let (stop, stopped) = oneshot::channel::<()>();
    // The health check needs no Python side.
    let (_python, none) = watch::channel(None);
    let server = tokio::spawn(serve(listener, App::new(none, "."), async {
        stopped.await.ok();
    }));

    let answer = tokio::task::spawn_blocking(move || request(address))
        .await
        .unwrap()
        .unwrap();
    assert!(answer.starts_with("HTTP/1.1 200"), "{answer}");
    assert!(answer.contains(r#""status":"ok""#), "{answer}");

    stop.send(()).unwrap();
    server.await.unwrap().unwrap();
    // The tests of this file run side by side, and one of them may be listening on the freed port by now. So the check
    // is that this server no longer answers there, not that nobody does.
    let after = tokio::task::spawn_blocking(move || request(address))
        .await
        .unwrap();
    assert!(
        !after.is_ok_and(|answer| answer.starts_with("HTTP/1.1 200")),
        "still answering after the stop"
    );
}

#[tokio::test]
async fn a_busy_port_is_an_error_with_the_address() {
    let taken = StdListener::bind("127.0.0.1:0").unwrap();
    let port = taken.local_addr().unwrap().port();
    let error = bind(&local(port)).await.unwrap_err();
    assert!(matches!(error, ServeError::Bind { .. }));
    assert!(error.to_string().contains(&format!("127.0.0.1:{port}")));
}

#[tokio::test]
async fn localhost_means_every_address_it_stands_for() {
    let listeners = bind(&Config {
        host: "localhost".into(),
        ..local(0)
    })
    .await
    .unwrap();
    let port = listeners.local_addr().unwrap().port();
    let (_python, none) = watch::channel(None);
    let server = tokio::spawn(serve(
        listeners,
        App::new(none, "."),
        std::future::pending(),
    ));
    let addresses = ("localhost", port).to_socket_addrs().unwrap();
    for address in addresses {
        // Twice each: whoever is asked first must not matter.
        for _ in 0..2 {
            let answer = tokio::task::spawn_blocking(move || request(address))
                .await
                .unwrap();
            match answer {
                Ok(answer) => assert!(answer.starts_with("HTTP/1.1 200"), "{address}: {answer}"),
                // Not on a machine without IPv6.
                Err(error) => assert!(address.is_ipv6(), "{address}: {error}"),
            }
        }
    }
    server.abort();
}

#[tokio::test]
async fn localhost_with_one_address_taken_is_an_error() {
    let taken = StdListener::bind("127.0.0.1:0").unwrap();
    let port = taken.local_addr().unwrap().port();
    let config = Config {
        host: "localhost".into(),
        ..local(port)
    };
    assert!(bind(&config).await.is_err());
}

#[test]
fn the_binary_reports_a_busy_port_without_a_panic() {
    let taken = StdListener::bind("127.0.0.1:0").unwrap();
    let port = taken.local_addr().unwrap().port();
    let output = run_binary("THINKOS_PORT", &port.to_string()).unwrap();
    assert_clean_failure(&output, &format!("cannot listen on 127.0.0.1:{port}"));
}

#[test]
fn the_binary_reports_a_bad_port_without_a_panic() {
    let output = run_binary("THINKOS_PORT", "abc").unwrap();
    assert_clean_failure(&output, "THINKOS_PORT");
}
