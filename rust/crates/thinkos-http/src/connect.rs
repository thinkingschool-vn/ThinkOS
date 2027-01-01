//! From an address to a connection: directly or through the proxy, with TLS where the address says so.

use std::future::Future;
use std::io;
use std::pin::Pin;
use std::sync::Arc;
use std::task::{Context, Poll};
use std::time::Duration;

use hyper::Uri;
use hyper::rt::{Read, ReadBufCursor, Write};
use hyper_util::client::legacy::connect::{Connected, Connection, HttpConnector};
use hyper_util::rt::TokioIo;
use rustls::ClientConfig;
use rustls::pki_types::ServerName;
use thinkos_types::line::{Net, NetProxy};
use tokio::io::{AsyncRead, AsyncWrite};
use tokio::time::timeout;
use tokio_rustls::TlsConnector;
use tower_service::Service;

use crate::client::Limits;
use crate::timed::{Health, Timed};
use crate::{Problem, proxy};

pub trait Io: AsyncRead + AsyncWrite + Send + Unpin {}
impl<T: AsyncRead + AsyncWrite + Send + Unpin> Io for T {}

type BoxedIo = Box<dyn Io>;

/// A connection a request can go over.
pub struct Link {
    io: TokioIo<BoxedIo>,
    /// It ends at an HTTP proxy, which reads the whole address in the request.
    to_proxy: bool,
    health: Health,
}

#[derive(Clone)]
pub struct Connector {
    net: Arc<Net>,
    tls: Result<Arc<ClientConfig>, Problem>,
    tcp: HttpConnector,
    limits: Limits,
}

impl Connector {
    pub fn new(net: &Net, tls: Result<Arc<ClientConfig>, Problem>, limits: Limits) -> Self {
        let mut tcp = HttpConnector::new();
        tcp.enforce_http(false);
        tcp.set_nodelay(true);
        Self {
            net: Arc::new(net.clone()),
            tls,
            tcp,
            limits,
        }
    }

    async fn connect(mut self, target: Uri) -> Result<Link, Problem> {
        let is_https = target.scheme_str() == Some("https");
        let host = target.host().unwrap_or_default().to_owned();
        let name = bare(&host);
        let port = target.port_u16().unwrap_or(if is_https { 443 } else { 80 });
        let net = Arc::clone(&self.net);
        let health = Health::default();
        let mut to_proxy = false;
        let io: BoxedIo = match &net.proxy {
            None => self.reach(name, port, &health).await?,
            Some(proxy) => {
                let io = self.reach_proxy(proxy, &health).await?;
                match proxy.scheme.as_str() {
                    "socks5" | "socks5h" => through_socks(io, name, port, proxy).await?,
                    _ if is_https => through_tunnel(io, &format!("{host}:{port}"), proxy).await?,
                    _ => {
                        to_proxy = true;
                        io
                    }
                }
            }
        };
        let io = if is_https {
            self.secure(io, name).await?
        } else {
            io
        };
        Ok(Link {
            io: TokioIo::new(io),
            to_proxy,
            health,
        })
    }

    async fn reach_proxy(&mut self, proxy: &NetProxy, health: &Health) -> Result<BoxedIo, Problem> {
        let io = self.reach(&proxy.host, proxy.port, health).await?;
        match proxy.scheme.as_str() {
            "https" => self.secure(io, &proxy.host).await,
            "http" | "socks5" | "socks5h" => Ok(io),
            other => Err(Problem::new(
                "ProxyError",
                format!("a proxy of the kind '{other}' is not known here"),
            )),
        }
    }

    async fn reach(&mut self, host: &str, port: u16, health: &Health) -> Result<BoxedIo, Problem> {
        let host = match host.contains(':') {
            true => format!("[{host}]"),
            false => host.to_owned(),
        };
        let address: Uri = format!("http://{host}:{port}")
            .parse()
            .map_err(|_| Problem::new("InvalidURL", "Invalid URL"))?;
        let connecting = async {
            self.tcp
                .call(address)
                .await
                .map_err(|e| Problem::named("ConnectError", &e))
        };
        let stream = within(self.limits.connect, connecting).await?;
        let stream = eager(stream.into_inner(), health.clone())
            .map_err(|error| Problem::of_connect(&error))?;
        Ok(Box::new(Timed::new(
            stream,
            self.limits.silence,
            health.clone(),
        )))
    }

    async fn secure(&self, io: BoxedIo, host: &str) -> Result<BoxedIo, Problem> {
        let config = self.tls.clone()?;
        let name = ServerName::try_from(host.to_owned())
            .map_err(|_| Problem::new("InvalidURL", "Invalid URL"))?;
        let shaking_hands = async {
            let io = TlsConnector::from(config).connect(name, io).await;
            io.map_err(|error| Problem::of_connect(&error))
        };
        Ok(Box::new(within(self.limits.connect, shaking_hands).await?))
    }
}

#[cfg(windows)]
use crate::eager::eager;

/// Other systems keep what has arrived when the other side resets the connection.
#[cfg(not(windows))]
fn eager(stream: tokio::net::TcpStream, _: Health) -> io::Result<tokio::net::TcpStream> {
    Ok(stream)
}

/// An IPv6 address without the brackets it has in an address.
fn bare(host: &str) -> &str {
    host.trim_start_matches('[').trim_end_matches(']')
}

async fn through_tunnel(
    mut io: BoxedIo,
    target: &str,
    proxy: &NetProxy,
) -> Result<BoxedIo, Problem> {
    proxy::tunnel(&mut io, target, proxy).await?;
    Ok(io)
}

async fn through_socks(
    mut io: BoxedIo,
    host: &str,
    port: u16,
    proxy: &NetProxy,
) -> Result<BoxedIo, Problem> {
    proxy::socks(&mut io, host, port, proxy).await?;
    Ok(io)
}

async fn within<T>(
    limit: Duration,
    work: impl Future<Output = Result<T, Problem>>,
) -> Result<T, Problem> {
    timeout(limit, work)
        .await
        .unwrap_or_else(|_| Err(Problem::new("ConnectTimeout", "")))
}

impl Service<Uri> for Connector {
    type Response = Link;
    type Error = Problem;
    type Future = Pin<Box<dyn Future<Output = Result<Link, Problem>> + Send>>;

    fn poll_ready(&mut self, _: &mut Context<'_>) -> Poll<Result<(), Problem>> {
        Poll::Ready(Ok(()))
    }

    fn call(&mut self, target: Uri) -> Self::Future {
        Box::pin(self.clone().connect(target))
    }
}

impl Connection for Link {
    fn connected(&self) -> Connected {
        Connected::new()
            .proxy(self.to_proxy)
            .extra(self.health.clone())
    }
}

impl Read for Link {
    fn poll_read(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: ReadBufCursor<'_>,
    ) -> Poll<io::Result<()>> {
        Pin::new(&mut self.io).poll_read(cx, buf)
    }
}

impl Write for Link {
    fn poll_write(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &[u8],
    ) -> Poll<io::Result<usize>> {
        Pin::new(&mut self.io).poll_write(cx, buf)
    }

    fn poll_write_vectored(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        bufs: &[io::IoSlice<'_>],
    ) -> Poll<io::Result<usize>> {
        Pin::new(&mut self.io).poll_write_vectored(cx, bufs)
    }

    fn is_write_vectored(&self) -> bool {
        self.io.is_write_vectored()
    }

    fn poll_flush(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.io).poll_flush(cx)
    }

    fn poll_shutdown(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.io).poll_shutdown(cx)
    }
}
