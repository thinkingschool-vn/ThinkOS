//! The handshakes that turn a connection to a proxy into one to the server behind it.

use std::io;
use std::net::IpAddr;

use base64::Engine;
use base64::engine::general_purpose::STANDARD;
use hyper::header::HeaderValue;
use thinkos_types::line::NetProxy;
use tokio::io::{AsyncRead, AsyncReadExt, AsyncWrite, AsyncWriteExt};

use crate::Problem;

const LONGEST_HEAD: usize = 64 * 1024;
const HEAD_END: &[u8] = b"\r\n\r\n";

const SOCKS: u8 = 5;
const NO_SIGN_IN: u8 = 0;
const PASSWORD: u8 = 2;

fn refused(why: impl Into<String>) -> Problem {
    Problem::new("ProxyError", why)
}

fn broken(error: io::Error) -> Problem {
    Problem::of(&error)
}

/// The value of `Proxy-Authorization`, marked so that no log shows it.
pub fn basic_auth(proxy: &NetProxy) -> Option<HeaderValue> {
    let (user, password) = proxy.auth.as_ref()?;
    let encoded = STANDARD.encode(format!("{user}:{password}"));
    let mut value = HeaderValue::from_str(&format!("Basic {encoded}")).ok()?;
    value.set_sensitive(true);
    Some(value)
}

/// `CONNECT` of an HTTP proxy. `target` is `host:port`.
pub async fn tunnel<S>(io: &mut S, target: &str, proxy: &NetProxy) -> Result<(), Problem>
where
    S: AsyncRead + AsyncWrite + Unpin,
{
    let mut request = format!("CONNECT {target} HTTP/1.1\r\nHost: {target}\r\nAccept: */*\r\n");
    let auth = basic_auth(proxy);
    if let Some(auth) = auth.as_ref().and_then(|value| value.to_str().ok()) {
        request += &format!("Proxy-Authorization: {auth}\r\n");
    }
    request += "\r\n";
    io.write_all(request.as_bytes()).await.map_err(broken)?;
    io.flush().await.map_err(broken)?;
    let head = read_head(io).await?;
    let line = head.lines().next().unwrap_or_default();
    let status = line.split_once(' ').map_or("", |(_, status)| status);
    if line.starts_with("HTTP/1.") && status.starts_with('2') {
        return Ok(());
    }
    Err(refused(status.trim()))
}

async fn read_head(io: &mut (impl AsyncRead + Unpin)) -> Result<String, Problem> {
    let mut head = Vec::new();
    while !head.ends_with(HEAD_END) {
        if head.len() > LONGEST_HEAD {
            return Err(refused("the answer of the proxy is too long"));
        }
        // One by one: what follows belongs to the server behind the proxy.
        head.push(io.read_u8().await.map_err(broken)?);
    }
    Ok(String::from_utf8_lossy(&head).into_owned())
}

/// SOCKS5. The proxy looks the name up, as with httpx.
pub async fn socks<S>(io: &mut S, host: &str, port: u16, proxy: &NetProxy) -> Result<(), Problem>
where
    S: AsyncRead + AsyncWrite + Unpin,
{
    let method = if proxy.auth.is_some() {
        PASSWORD
    } else {
        NO_SIGN_IN
    };
    send(io, &[SOCKS, 1, method]).await?;
    let [_, chosen] = receive(io).await?;
    if chosen != method {
        return Err(refused("the proxy wants another way to sign in"));
    }
    if let Some((user, password)) = &proxy.auth {
        let mut words = vec![1];
        push_text(&mut words, user)?;
        push_text(&mut words, password)?;
        send(io, &words).await?;
        let [_, status] = receive(io).await?;
        if status != 0 {
            return Err(refused("Invalid username/password"));
        }
    }
    let mut ask = vec![SOCKS, 1, 0];
    match host.parse() {
        Ok(IpAddr::V4(address)) => {
            ask.push(1);
            ask.extend(address.octets());
        }
        Ok(IpAddr::V6(address)) => {
            ask.push(4);
            ask.extend(address.octets());
        }
        Err(_) => {
            ask.push(3);
            push_text(&mut ask, host)?;
        }
    }
    ask.extend(port.to_be_bytes());
    send(io, &ask).await?;
    let [_, reply, _, kind] = receive(io).await?;
    if reply != 0 {
        return Err(refused(format!("the proxy could not connect: {reply}")));
    }
    let address = match kind {
        1 => 4,
        4 => 16,
        _ => usize::from(receive::<1>(io).await?[0]),
    };
    let mut rest = vec![0; address + 2];
    io.read_exact(&mut rest).await.map_err(broken)?;
    Ok(())
}

fn push_text(out: &mut Vec<u8>, text: &str) -> Result<(), Problem> {
    let len = u8::try_from(text.len()).map_err(|_| refused("a name is too long for the proxy"))?;
    out.push(len);
    out.extend(text.as_bytes());
    Ok(())
}

async fn send(io: &mut (impl AsyncWrite + Unpin), bytes: &[u8]) -> Result<(), Problem> {
    io.write_all(bytes).await.map_err(broken)?;
    io.flush().await.map_err(broken)
}

async fn receive<const N: usize>(io: &mut (impl AsyncRead + Unpin)) -> Result<[u8; N], Problem> {
    let mut bytes = [0; N];
    io.read_exact(&mut bytes).await.map_err(broken)?;
    Ok(bytes)
}
